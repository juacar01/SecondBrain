# La web

Con el servicio arrancado, abre `http://127.0.0.1:<puerto>/` (`localhost` también vale).

## Qué puedes hacer

- **Proyectos:** registrar la carpeta de un proyecto, sincronizarlo y ver el estado del trabajo.
- **Buscador:** igual que `secondbrain query`.
- **Grafo:** exploración por vecindad. Nunca se carga entero: como mucho ~120 elementos alrededor del elemento elegido.
- **Notas:** lectura.
- **Backlog:** lectura.
- **Relaciones:** las de proyecto a proyecto, de solo lectura; pulsar el nombre de otro proyecto lo abre.
- **Documentos:** lista, subida (con OCR opcional) y estado de los trabajos.

Notas y backlog son de **solo lectura** en la web: las escriben las IA.

## Privacidad

- No usa CDN ni descarga nada: los archivos van dentro del paquete.
- Todo el texto de proyectos y notas se pinta como texto, y la política de seguridad de la página solo permite cargar recursos del propio servicio.
- Solo escucha en `127.0.0.1`.
