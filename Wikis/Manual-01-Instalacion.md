# Instalación y primer arranque

## Requisitos

- Windows 10/11 (probado), Linux o macOS (probado en CI solo Linux y Windows).
- [uv](https://docs.astral.sh/uv/) — gestiona Python 3.12 y las dependencias. En Windows, `start.bat` ofrece instalarlo con `winget`.
- Unos 1,5 GB libres: dependencias y el modelo de búsqueda por significado (~490 MB, se descarga la primera vez).
- Docker Desktop **solo** si quieres el [modo Docker](Manual-08-Docker.md). No es necesario.

## Arrancar

**Windows:** doble clic en `start.bat`.
**Otros sistemas:** `uv run --python 3.12 secondbrain start`.

La primera vez se abre el **configurador**, que pregunta:

1. **Carpeta de datos** (por defecto `data/` junto al repositorio): base de datos, documentos, modelos, copias.
2. **Puerto** (por defecto `8765`). Si lo usa otro programa, SecondBrain lo avisa; elige otro.
3. **Búsqueda por significado** (sí/no).
4. **Copias automáticas** (cada cuántas horas; 0 = desactivadas).
5. **Almacén**: `sqlite` (recomendado) o `docker`.

Se guarda en `secondbrain.local.json`. Para cambiarlo más tarde: `start.bat setup` (o `secondbrain setup`).

Cuando veas `SecondBrain 0.1.0 en http://127.0.0.1:<puerto>/mcp` el servicio está listo. **Déjalo abierto**: los comandos, la web y las IA hablan con él.

## Usar los comandos desde cualquier carpeta

- **Windows:** añade la carpeta `bin` del repositorio al `PATH` (después de haber arrancado una vez con `start.bat`).
- **Otros sistemas:** `uv run secondbrain ...` desde el repositorio.

## Arrancar con la sesión de Windows (opcional)

```
secondbrain autostart install      # status / uninstall también
```

Crea `SecondBrain.vbs` en la carpeta Inicio y lo lanza sin ventana. No se hace nunca solo.

## Versión portable (Windows)

Para llevarlo a otro PC sin instalar nada, genera el paquete (ver [Desarrollo](Tecnica-06-Desarrollo.md#empaquetado-portable)) y copia la carpeta `dist/SecondBrain`. Se abre con `Iniciar.cmd`; los datos viven en su subcarpeta `data`. Los comandos se usan con `SecondBrain.cmd`, por ejemplo `SecondBrain.cmd query "..."`.

## Comprobar que funciona

Abre `http://127.0.0.1:<puerto>/` en el navegador: debe aparecer la web. Después, [conecta una IA](Manual-02-Conectar-una-IA.md).
