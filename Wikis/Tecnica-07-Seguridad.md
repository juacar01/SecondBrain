# Seguridad

## Qué hace

- Solo escucha en `127.0.0.1`; sin autenticación, porque no sale del equipo. **No lo expongas a la red** (túneles, `0.0.0.0`).
- La web no usa CDN y su política de seguridad solo permite recursos del propio servicio; el texto de proyectos y notas se pinta como texto.
- Escribe únicamente en `.SecondBrain/` (o el vault existente) y en la carpeta de datos.
- No indexa ni lee archivos de nombre sensible (claves, certificados, `.env`, licencias) y no guarda valores de claves como `token` o `password` de los JSON.
- Las notas rechazan textos con aspecto de clave o token.
- La conversión de documentos corre en un proceso aparte y sin red; solo se aceptan archivos de la carpeta del proyecto o de su inbox.
- Los contenedores del modo Docker solo publican en `127.0.0.1`; las credenciales se generan al crearlos.

## Qué no hace

- Los filtros por nombre y por patrón **no detectan secretos escritos dentro del código** ni garantizan nada.
- `.SecondBrain/` se versiona con el proyecto: en un repositorio público, las notas también son públicas.
- Las copias de seguridad contienen notas y aportes: trátalas como privadas.
- Un proceso local con acceso a `127.0.0.1` puede hablar con el servicio.

## Informar de un fallo

Abre un *issue* en GitHub sin datos sensibles; si es una vulnerabilidad, descríbela en general sin un exploit funcional.
