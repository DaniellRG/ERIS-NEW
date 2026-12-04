# Conectar clientes MCP a ERIS

ERIS expone sus 528 tools como servidor MCP (Model Context Protocol) vía **stdio** o **HTTP**.

---

## Opción A: Stdio (Claude Desktop, Cursor, Continue.dev)

Este modo es el más simple: Claude Desktop lanza ERIS como subproceso y se comunica por stdin/stdout.

### Configuración en Claude Desktop

Archivo: `%APPDATA%\Claude\claude_desktop_config.json` (Windows)

```json
{
  "mcpServers": {
    "eris": {
      "command": "C:\\Users\\danie\\OneDrive\\Documentos\\ERIS\\ERIS-NEW\\.venv\\Scripts\\python.exe",
      "args": ["-m", "core.mcp_server"],
      "cwd": "C:\\Users\\danie\\OneDrive\\Documentos\\ERIS\\ERIS-NEW"
    }
  }
}
```

Reinicia Claude Desktop. ERIS aparecerá en el panel de tools con sus 528 herramientas.

---

## Opción B: HTTP (cualquier cliente, curl, agentes externos)

Inicia el servidor HTTP:

```powershell
# En el directorio del proyecto
.venv\Scripts\python.exe -m core.mcp_server --http 8899
```

O desde Python al arrancar ERIS:

```python
from core.mcp_server import start_mcp_http_background
start_mcp_http_background(host="127.0.0.1", port=8899)
```

### Endpoints

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/health` | Estado del servidor y número de tools |
| POST | `/mcp` | JSON-RPC 2.0 — requests y responses |
| GET | `/mcp/sse` | SSE stream (ping keepalive) |

### Autenticación

El servidor usa el mismo Bearer token que el resto de ERIS (`ERIS_MOBILE_TOKEN`).  
Con clientes sin auth, solo accesible desde localhost (127.0.0.1).

### Ejemplos con curl

```bash
# Health check
curl http://127.0.0.1:8899/health

# Listar tools
curl -X POST http://127.0.0.1:8899/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'

# Llamar una tool (ejemplo: web_search)
curl -X POST http://127.0.0.1:8899/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"web_search","arguments":{"query":"clima Buenos Aires"}}}'
```

### Configuración en Cursor (HTTP mode)

En `.cursor/mcp.json` del proyecto:

```json
{
  "mcpServers": {
    "eris": {
      "url": "http://127.0.0.1:8899/mcp",
      "headers": {
        "Authorization": "Bearer TU_ERIS_MOBILE_TOKEN"
      }
    }
  }
}
```

---

## Configuración del puerto y token

En `config/api_keys.json`:

```json
{
  "mcp_http_port": 8899,
  "ERIS_MOBILE_TOKEN": "tu_token_secreto"
}
```

---

## Iniciar MCP HTTP automáticamente con ERIS

En `main.py`, dentro de `ErisLive.__init__` o al arrancar, agregar:

```python
from core.mcp_server import start_mcp_http_background
start_mcp_http_background()
```

Esto inicia el servidor en background cuando ERIS arranca.
