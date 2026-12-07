# Conectar una IA

SecondBrain habla MCP sobre HTTP en `http://127.0.0.1:<puerto>/mcp`. El servicio tiene que estar arrancado.

## Claude Code

```
claude mcp add --scope user --transport http secondbrain http://127.0.0.1:8765/mcp
```

Cambia `8765` por tu puerto. Con `--scope user` queda disponible en todos tus proyectos. `secondbrain mcp-config` imprime la línea con tu puerto.

## Otros clientes con MCP por HTTP

```json
{ "mcpServers": { "secondbrain": { "url": "http://127.0.0.1:8765/mcp" } } }
```

Probado con Claude Code; Cursor y otros, sin probar.

## La skill `/secondbrain` (Claude Code)

```
secondbrain skill
```

Instala la skill en `~/.claude/skills/secondbrain`. Abre una sesión nueva y escribe `/secondbrain`. Ofrece `sync`, `query`, `path` y `explain`. Aquí **la IA redacta la respuesta**, así que gasta tokens; los comandos de terminal equivalentes no.

## Qué pueden hacer las IA

Buscar, recorrer el grafo, leer fragmentos de código, crear y leer notas, gestionar el backlog, ingerir documentos y **aportar** nodos y relaciones al grafo. La lista completa está en la [referencia MCP](Tecnica-03-MCP-y-API.md).

## Si el cliente falla con `peer unexpectedly closed connection`

Ver [Solución de problemas](Manual-09-Problemas.md).
