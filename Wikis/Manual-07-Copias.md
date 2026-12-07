# Copias de seguridad y cambio de PC

## Copia manual

```
secondbrain backup                       # todo el cerebro, en data/backups
secondbrain backup mi-copia.zip          # destino concreto
secondbrain backup --proyecto X          # solo un proyecto
```

La copia es un zip independiente del almacén: proyectos, nodos, relaciones, notas, backlog, aportes y documentos originales (tope 100 MB). **No** incluye código fuente, modelos, vectores (se recalculan), contenedores ni la configuración, y deja fuera archivos de nombre sensible (no revisa el contenido). Contiene tus notas y aportes: trátala como privada. Por seguridad no se guarda dentro de un proyecto salvo con `--aqui`.

## Restaurar

```
secondbrain restore copia.zip --base D:\proyectos
secondbrain restore copia.zip --ruta nombre=D:\ruta\nombre
```

- `--base`: carpeta donde están ahora los proyectos.
- `--ruta nombre=carpeta`: ruta de un proyecto concreto (repetible).
- `--sin-carpeta`: restaura aunque falten carpetas.
- Una copia completa solo se restaura en un cerebro **vacío**. La de **un proyecto** también en uno que ya tiene otros distintos; nunca escribe en proyectos que no declara.
- Restaurar nunca sobrescribe archivos ni añade notas a un vault existente.

## Cambiar de PC

1. En el viejo: `secondbrain backup`.
2. En el nuevo: clona tus proyectos, arranca SecondBrain y ejecuta `secondbrain restore copia.zip --base <carpeta>`.

## Cambiar de almacén (SQLite ⇄ Docker)

Cambiar de almacén no mueve los datos: haz `backup` antes y `restore` después.

## Copias automáticas (opcional)

En el configurador (`start.bat setup`) activa una copia cada N horas. Se guardan como `secondbrain-auto-<fecha>.zip` en `data/backups`; se conservan las 7 más recientes (`backup_keep`) y **solo** se borran las que llevan ese nombre: las manuales no se tocan.
