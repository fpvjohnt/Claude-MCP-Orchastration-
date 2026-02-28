# Excel MCP

The Excel MCP server is installed via pip as a standalone package.

## Installation

```bash
pip install excel-mcp-server
```

## Claude Desktop Config

```json
"excel-mcp": {
  "command": "/path/to/venv/bin/excel-mcp-server",
  "args": ["stdio"],
  "env": {
    "EXCEL_FILES_PATH": "~/Desktop"
  }
}
```
