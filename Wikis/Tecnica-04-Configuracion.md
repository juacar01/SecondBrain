# Configuración

## `secondbrain.local.json`

Se crea con el configurador, en la carpeta del repositorio (o en `SECONDBRAIN_HOME`; si no hay `pyproject.toml`, en `~/.secondbrain`). Está en `.gitignore`.

| Clave | Por defecto | Descripción |
|---|---|---|
| `data_dir` | `data` | Carpeta de datos. Una ruta relativa se resuelve contra la carpeta de SecondBrain |
| `port` | `8765` | Puerto en `127.0.0.1` |
| `semantic_search` | `true` | Búsqueda por significado |
| `backup_hours` | `0` | Copia automática cada N horas (0 = desactivada). Solo se escribe si se activa |
| `backup_keep` | `7` | Copias automáticas que se conservan |
| `store` | `sqlite` | `sqlite` o `docker` |

## Carpeta de datos

```
data/
  secondbrain.db        base SQLite (también en modo Docker: configuración, cola, fragmentos)
  documents/            originales y Markdown de los documentos ingeridos
  inbox/<proyecto>/     documentos pendientes de ingerir
  jobs.json             cola de ingesta (se retoma al reiniciar)
  models/fastembed/     modelo de búsqueda
  backups/              copias (manuales y secondbrain-auto-*.zip)
  docker.json           credenciales de los contenedores (modo Docker; privado)
```

## Dentro de cada proyecto

```
<proyecto>/.SecondBrain/
  proyecto.json         nombre del proyecto (sin rutas absolutas)
  <Carpeta>-vault/      notas y backlog (Obsidian)
  aportes.jsonl         lo que las IA añadieron al grafo
```

SecondBrain solo escribe aquí (o en el vault existente).
