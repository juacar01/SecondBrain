"""Comprueba si algun programa del equipo altera las respuestas HTTP locales de rutas MCP.

Solo usa sockets sobre 127.0.0.1; no depende de SecondBrain ni de ninguna libreria.
Uso:  uv run --python 3.12 --no-project python scripts/diagnostico_red.py
"""

import socket
import threading


def probar(ruta: str) -> bool:
    cuerpo = b'{"hola":"' + b"a" * 200 + b'"}'
    enviado = (b"HTTP/1.1 200 OK\r\ncontent-length: %d\r\ncontent-type: application/json\r\n"
               b"connection: close\r\n\r\n" % len(cuerpo)) + cuerpo
    servidor = socket.socket()
    servidor.bind(("127.0.0.1", 0))
    servidor.listen(1)

    def responder() -> None:
        conexion, _ = servidor.accept()
        conexion.recv(65536)
        conexion.sendall(enviado)
        conexion.close()

    hilo = threading.Thread(target=responder, daemon=True)
    hilo.start()
    cliente = socket.create_connection(("127.0.0.1", servidor.getsockname()[1]))
    cliente.settimeout(5)
    cliente.sendall(f"POST {ruta} HTTP/1.1\r\nHost: x\r\nContent-Length: 0\r\n\r\n".encode())
    recibido = b""
    while trozo := cliente.recv(65536):
        recibido += trozo
    cliente.close()
    hilo.join()
    servidor.close()
    return recibido == enviado


if __name__ == "__main__":
    resultados = {ruta: probar(ruta) for ruta in ("/prueba", "/mcp")}
    for ruta, intacta in resultados.items():
        print(f"{ruta:8} {'intacta' if intacta else 'ALTERADA'}")
    if not resultados["/mcp"]:
        print("\nUn programa de este equipo (antivirus, proxy, VPN...) modifica las respuestas de /mcp.\n"
              "Los clientes MCP por HTTP pueden fallar con 'peer unexpectedly closed connection'.")
    raise SystemExit(0 if all(resultados.values()) else 1)
