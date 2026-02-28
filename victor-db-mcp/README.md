# Victor DB MCP

Read-only MCP server for querying Victor VMS (Video Management System) SQL Server databases at Nordstrom. Connects directly via `pyodbc` + ODBC Driver 18 using Windows Authentication — no passwords stored.

## Tools

| Tool | Description |
|------|-------------|
| `execute_query` | Run a read-only SQL query with automatic row cap and timeout |
| `list_tables` | List all tables and views in the current database |
| `get_table_info` | Get column names, types, and nullability for a table |
| `list_databases` | List all databases on a server |
| `switch_server` | Change the active server/database for the session |
| `connection_status` | Show current server, database, and available servers |

## Production Safety

These are live production databases under heavy 24/7 load. Multiple layers prevent damage:

- **Keyword blocklist** — `INSERT`, `DELETE`, `DROP`, `EXEC`, etc. rejected before reaching the server
- **Bracket bypass protection** — `[DELETE]` also caught
- **READ UNCOMMITTED** — no shared locks on prod tables
- **No autocommit** — writes roll back on connection close
- **Query timeout** — prevents runaway queries from holding worker threads (default: 120s)
- **Row cap** — results capped at 10,000 rows to prevent buffer pool cache pollution
- **Lock timeout** — metadata queries fail fast (5s) instead of hanging during DDL operations
- **Parameterized queries** — `get_table_info` uses `?` placeholders, not string concatenation
- **Metadata caching** — `list_tables` and `get_table_info` cached for 5 minutes to reduce round-trips

## Configuration

All settings via environment variables (all optional):

| Variable | Default | Description |
|----------|---------|-------------|
| `SQL_SERVERS` | 6 hardcoded VMS servers | Comma-separated server list |
| `SQL_DEFAULT_SERVER` | First in list | Initial active server |
| `SQL_DEFAULT_DATABASE` | `master` | Initial active database |
| `SQL_ODBC_DRIVER` | `ODBC Driver 18 for SQL Server` | ODBC driver name |
| `SQL_QUERY_TIMEOUT` | `120` | Query timeout in seconds |
| `SQL_MAX_ROWS` | `10000` | Max rows returned per query |

## Setup

```bash
pip install -r requirements.txt
```

Requires:
- Python 3.10+
- ODBC Driver 18 for SQL Server
- Windows AD credentials (Trusted_Connection)

## MCP Client Config

### VS Code (portable — recommended for repo clones)

Add to `.vscode/mcp.json` at the repo root:

```json
{
  "servers": {
    "victor-db": {
      "command": "python",
      "args": ["${workspaceFolder}/victor_db-mcp/victor_db_mcp.py"]
    }
  }
}
```

### Claude Desktop (absolute path required)

In `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "victor-db": {
      "command": "python",
      "args": ["C:/work/###Victor/APP00230-victor-scripts/victor_db-mcp/victor_db_mcp.py"]
    }
  }
}
```

## Discovery Workflow

1. `connection_status` — confirm which server you're on
2. `list_databases` — find the Victor VMS database name
3. `switch_server` — set the target database
4. `list_tables` — get full table inventory
5. `get_table_info` on small config tables first (cameras, sites, recorders)
6. `execute_query` with `SELECT TOP 10 *` on large tables (events, recordings)

**Never run unfiltered queries against event/recording/audit tables.** These can have hundreds of millions of rows.

## Related

- [SQL_MCP_CODE_REVIEW.md](SQL_MCP_CODE_REVIEW.md) — detailed code review with Victor VMS domain context, volume expectations, and safety guidelines
