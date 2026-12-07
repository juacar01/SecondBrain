# Solución de problemas

| Síntoma | Causa probable | Qué hacer |
|---|---|---|
| `Connection refused` / `ECONNREFUSED` al usar la IA o los comandos | El servicio no está arrancado | `start.bat` o `secondbrain start` y déjalo abierto |
| Aviso de puerto ocupado | Otro programa usa el puerto | `start.bat setup` y elige otro; actualiza la conexión MCP |
| `peer unexpectedly closed connection` | Un antivirus o proxy altera las respuestas HTTP locales del protocolo MCP | Ejecuta `uv run --python 3.12 --no-project python scripts/diagnostico_red.py`. Si dice `ALTERADA`, añade exclusión para `127.0.0.1` |
| La búsqueda por significado no devuelve nada nuevo | Los vectores se calculan en segundo plano / el modelo aún se descarga | Espera; mientras tanto busca por palabras |
| `secondbrain` no se reconoce | `bin` no está en el `PATH` | Añádelo, o usa `uv run secondbrain ...` |
| Con Docker: el servicio no arranca | Docker no responde | Inicia Docker Desktop y `secondbrain docker status`. No cae a SQLite |
| El OCR no reconoce tildes | Limitación del modelo de CPU | Es un respaldo; revisa el texto |
| Un archivo no se indexa | Más de 2 MB, ignorado por `.gitignore`/`.graphifyignore` o de nombre sensible | Revisa esas tres causas |
| `uv` falla por certificados (red corporativa) | Certificados del sistema | `UV_SYSTEM_CERTS=1` o `uv ... --system-certs` |
| La base no abre tras actualizar | El modelo de búsqueda cambió y la base migra (recalcula vectores) | Es normal; el código anterior ya no abre una base migrada. Haz `backup` antes de actualizar |
