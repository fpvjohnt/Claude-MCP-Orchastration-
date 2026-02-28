#!/usr/bin/env python3
"""
MCP Server for Victor VMS SQL Server — Direct Local Connection

Connects to Nordstrom Victor VMS SQL Server instances using Windows Authentication
(AD credentials). Supports multiple servers with on-the-fly server switching.

These are the backend databases for Victor VMS (Video Management System) by
Tyco/Johnson Controls — the video surveillance platform across Nordstrom's
physical security infrastructure. The databases contain camera config, recording
metadata, events/alarms, operator activity, and site topology.

IMPORTANT: These are production databases under heavy 24/7 load. This MCP
enforces read-only access with multiple safety layers:
  - SQL keyword blocklist (rejects writes before they reach the server)
  - READ UNCOMMITTED isolation (no shared locks on prod tables)
  - No autocommit (writes roll back on connection close)
  - Query timeout (prevents runaway queries from holding worker threads)
  - Row cap (prevents buffer pool cache pollution + context window blowout)

Approach: Direct connection via pyodbc + ODBC Driver 18. Windows Auth means
no passwords in config — your AD login is used automatically via
Trusted_Connection=yes.

Servers available:
  d0319p1262 through d0319p1267.nordstrom.net
"""

import sys
import json
import re
import asyncio
import traceback
import pyodbc
import time
from typing import Any
from mcp.server.stdio import stdio_server
from mcp.server import Server
from mcp.types import Tool, TextContent
import os

# ── Configuration ──────────────────────────────────────────────────────────────
# SQL Server instances. Override via SQL_SERVERS env var (comma-separated).
# Falls back to these defaults if the env var is not set.
_DEFAULT_SERVERS = [
    "d0319p1262.nordstrom.net",
    "d0319p1263.nordstrom.net",
    "d0319p1264.nordstrom.net",
    "d0319p1265.nordstrom.net",
    "d0319p1266.nordstrom.net",
    "d0319p1267.nordstrom.net",
]
_env_servers = os.environ.get("SQL_SERVERS", "")
SQL_SERVERS = [s.strip() for s in _env_servers.split(",") if s.strip()] if _env_servers else _DEFAULT_SERVERS

# Default to the first server; override via SQL_DEFAULT_SERVER env var
DEFAULT_SERVER = os.environ.get("SQL_DEFAULT_SERVER", SQL_SERVERS[0])

# Default database; override via SQL_DEFAULT_DATABASE env var
DEFAULT_DATABASE = os.environ.get("SQL_DEFAULT_DATABASE", "master")

# ODBC driver — prefer 18, fall back to 17, then generic
ODBC_DRIVER = os.environ.get("SQL_ODBC_DRIVER", "ODBC Driver 18 for SQL Server")

# Query timeout in seconds (default 2 minutes)
QUERY_TIMEOUT = int(os.environ.get("SQL_QUERY_TIMEOUT", "120"))

# Maximum rows returned per query — protects against buffer pool cache pollution
# on busy prod servers and context-window blowout in Claude. Override via env var.
MAX_ROWS = int(os.environ.get("SQL_MAX_ROWS", "10000"))

# ── Read-Only Enforcement ──────────────────────────────────────────────────────
# These are PRODUCTION databases. We enforce read-only at multiple layers:
#   1. SQL keyword blocklist — rejects queries before they ever reach the server
#   2. SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED — adds WITH (NOLOCK)
#      behavior to avoid blocking production workloads
#   3. No conn.commit() — even if a write somehow slipped through, it wouldn't
#      be committed (pyodbc autocommit is off by default)
#
# Why a blocklist instead of "only allow SELECT"? Because legitimate read-only
# queries use CTEs (WITH), temp table SELECTs (SELECT INTO #temp), and
# INFORMATION_SCHEMA views. A pure allowlist would be too restrictive.
# The blocklist catches all T-SQL write/DDL/admin verbs.

# Statements that modify data
_BLOCKED_WRITE = {
    "INSERT", "UPDATE", "DELETE", "MERGE", "UPSERT",
    "TRUNCATE", "BULK",
}
# Statements that modify schema
_BLOCKED_DDL = {
    "CREATE", "ALTER", "DROP", "RENAME",
}
# Admin / dangerous operations
_BLOCKED_ADMIN = {
    "EXEC", "EXECUTE", "CALL",
    "GRANT", "REVOKE", "DENY",
    "BACKUP", "RESTORE",
    "SHUTDOWN", "KILL",
    "DBCC", "RECONFIGURE",
    "OPENROWSET", "OPENDATASOURCE", "OPENQUERY",
    "XP_CMDSHELL", "SP_CONFIGURE",
}
_ALL_BLOCKED = _BLOCKED_WRITE | _BLOCKED_DDL | _BLOCKED_ADMIN


def _validate_readonly(query: str) -> None:
    """
    Reject any query that contains a blocked keyword as a standalone SQL verb.

    We tokenize on whitespace and check the uppercase form of each token against
    the blocklist. This catches things like:
        "DELETE FROM incident"        -> blocked (DELETE)
        "EXEC sp_who"                 -> blocked (EXEC)
        "DROP TABLE foo"              -> blocked (DROP)
        "SELECT deleted_flag FROM t"  -> allowed ('deleted_flag' != 'DELETE')

    We also strip SQL comments (-- and /* */) first so an attacker can't hide
    a verb inside a comment trick.
    """
    # Strip single-line comments (-- ...)
    cleaned = re.sub(r'--[^\n]*', ' ', query)
    # Strip multi-line comments (/* ... */)
    cleaned = re.sub(r'/\*.*?\*/', ' ', cleaned, flags=re.DOTALL)

    # Tokenize: split on whitespace, parens, semicolons, commas
    tokens = re.split(r'[\s(),;]+', cleaned)

    for token in tokens:
        # Strip T-SQL bracket delimiters — [DELETE] should still match DELETE.
        # Without this, bracketed identifiers bypass the blocklist.
        upper = token.strip("[]").upper().strip()
        if upper in _ALL_BLOCKED:
            # Categorize for a helpful error message
            if upper in _BLOCKED_WRITE:
                category = "data modification"
            elif upper in _BLOCKED_DDL:
                category = "schema modification"
            else:
                category = "administrative operation"
            raise PermissionError(
                f"READ-ONLY MODE: '{upper}' ({category}) is not allowed. "
                f"These are production databases — only SELECT/read queries are permitted."
            )


# ── Connection state ───────────────────────────────────────────────────────────
# Tracks the currently-active server and database so the user can switch
# mid-session with the switch_server tool.
_active_server: str = DEFAULT_SERVER
_active_database: str = DEFAULT_DATABASE

# Simple cache for table lists and table info (avoids re-querying metadata repeatedly)
_cache: dict = {}


def _build_connection_string(server: str | None = None, database: str | None = None) -> str:
    """
    Build an ODBC connection string.

    Uses Trusted_Connection=yes so your Windows/AD login is used automatically.
    TrustServerCertificate=yes is needed for ODBC Driver 18, which defaults to
    requiring encrypted connections — without it, self-signed certs on internal
    servers would cause connection failures.
    """
    srv = server or _active_server
    db = database or _active_database
    return (
        f"DRIVER={{{ODBC_DRIVER}}};"
        f"SERVER={srv};"
        f"DATABASE={db};"
        f"Trusted_Connection=yes;"
        f"TrustServerCertificate=yes;"
    )


def _execute_query(query: str, server: str | None = None, database: str | None = None) -> dict:
    """
    Execute a SQL query synchronously and return results as a dict.

    Why synchronous? pyodbc doesn't support async natively. We run this in a
    thread (via asyncio.to_thread) so it doesn't block the MCP event loop.
    The connection is opened and closed per-query — for an MCP tool that runs
    occasional queries, this is simpler than pooling and avoids stale connections.
    """
    conn_str = _build_connection_string(server, database)
    # ── Read-only gate: reject writes before they touch the server ──
    _validate_readonly(query)

    conn = None
    cursor = None
    try:
        conn = pyodbc.connect(conn_str, timeout=30, autocommit=False)
        # Apply query timeout — prevents runaway queries from holding worker
        # threads and memory grants on busy production servers indefinitely.
        # Note: timeout is set on the connection, not the cursor. The timeout=30
        # in connect() is the login timeout; conn.timeout is the query timeout.
        conn.timeout = QUERY_TIMEOUT
        cursor = conn.cursor()
        # READ UNCOMMITTED avoids taking shared locks on prod tables,
        # which prevents this tool from blocking production transactions.
        cursor.execute("SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED")
        # SET LOCK_TIMEOUT prevents metadata queries (INFORMATION_SCHEMA,
        # sys.databases, etc.) from hanging indefinitely when schema stability
        # locks are held by DDL operations like index rebuilds.
        cursor.execute("SET LOCK_TIMEOUT 5000")
        cursor.execute(query)

        # If the query returns rows (SELECT, etc.), fetch them with a safety cap.
        # We fetch MAX_ROWS + 1 to detect whether there are more rows beyond
        # the cap — if so, we warn the user and suggest adding TOP or WHERE.
        if cursor.description:
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchmany(MAX_ROWS + 1)
            truncated = len(rows) > MAX_ROWS
            if truncated:
                rows = rows[:MAX_ROWS]
            result = {
                "server": server or _active_server,
                "database": database or _active_database,
                "columns": columns,
                "rows": [list(row) for row in rows],
                "row_count": len(rows)
            }
            if truncated:
                result["warning"] = (
                    f"Result truncated to {MAX_ROWS} rows. There are additional "
                    f"rows not shown. Use TOP, WHERE, or date filters to narrow "
                    f"your query. Override limit with SQL_MAX_ROWS env var."
                )
            return result
        else:
            # If we get here, the query returned no result set.
            # This shouldn't happen for legitimate read-only queries, but
            # some SET commands or CTEs with no output land here.
            return {
                "server": server or _active_server,
                "database": database or _active_database,
                "message": "Query executed (no result set returned).",
                "row_count": 0
            }
    except PermissionError:
        raise  # Re-raise read-only violations without wrapping
    except pyodbc.Error as e:
        raise Exception(str(e))
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def _list_tables(server: str | None = None, database: str | None = None) -> dict:
    """List all user tables in the current database."""
    query = """
        SELECT TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE
        FROM INFORMATION_SCHEMA.TABLES
        ORDER BY TABLE_SCHEMA, TABLE_NAME
    """
    return _execute_query(query, server, database)


def _get_table_info(table_name: str, server: str | None = None, database: str | None = None) -> dict:
    """
    Get column details for a specific table using parameterized queries.

    Why parameterized? The old code used f-string interpolation into the WHERE
    clause. Even though a character allowlist blocked quotes, parameterized
    queries eliminate injection as a class — the DB engine never interprets
    user-supplied data as SQL structure. It's defense in depth, not defense
    by character matching.
    """
    # Sanitize: reject anything that isn't alphanumeric, underscore, dot, or space
    safe_name = "".join(c for c in table_name if c.isalnum() or c in ("_", ".", " "))
    if safe_name != table_name:
        raise Exception(f"Invalid table name: {table_name}")

    # Build the parameterized query based on schema.table vs. just table
    if "." in safe_name:
        schema, tbl = safe_name.rsplit(".", 1)
        query = """
            SELECT 
                COLUMN_NAME,
                DATA_TYPE,
                CHARACTER_MAXIMUM_LENGTH,
                IS_NULLABLE,
                COLUMN_DEFAULT
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?
            ORDER BY ORDINAL_POSITION
        """
        params = (schema, tbl)
    else:
        query = """
            SELECT 
                COLUMN_NAME,
                DATA_TYPE,
                CHARACTER_MAXIMUM_LENGTH,
                IS_NULLABLE,
                COLUMN_DEFAULT
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = ?
            ORDER BY ORDINAL_POSITION
        """
        params = (safe_name,)

    # Execute with parameterized query — separate connection since _execute_query
    # takes raw SQL strings and we need parameter binding here.
    conn_str = _build_connection_string(server, database)
    conn = None
    cursor = None
    try:
        conn = pyodbc.connect(conn_str, timeout=30, autocommit=False)
        conn.timeout = QUERY_TIMEOUT
        cursor = conn.cursor()
        cursor.execute("SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED")
        cursor.execute("SET LOCK_TIMEOUT 5000")
        cursor.execute(query, params)
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        return {
            "server": server or _active_server,
            "database": database or _active_database,
            "columns": columns,
            "rows": [list(row) for row in rows],
            "row_count": len(rows)
        }
    except pyodbc.Error as e:
        raise Exception(str(e))
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def _list_databases(server: str | None = None) -> dict:
    """List all databases on the server."""
    query = "SELECT name, state_desc FROM sys.databases ORDER BY name"
    return _execute_query(query, server, "master")


# ── MCP Server ─────────────────────────────────────────────────────────────────
server_app = Server("victor-db-mcp")


@server_app.list_tools()
async def list_tools() -> list[Tool]:
    """
    Expose 6 tools:
    - list_tables, execute_query, get_table_info  (core query tools)
    - switch_server, list_databases, connection_status  (multi-server support)
    """
    return [
        Tool(
            name="list_tables",
            description="List all tables and views in the current database. Optionally specify a different server/database.",
            inputSchema={
                "type": "object",
                "properties": {
                    "server": {
                        "type": "string",
                        "description": f"SQL Server hostname (default: active server). Available: {', '.join(SQL_SERVERS)}"
                    },
                    "database": {
                        "type": "string",
                        "description": f"Database name (default: {DEFAULT_DATABASE})"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="execute_query",
            description=(
                "Execute a read-only SQL query against Victor VMS databases. "
                "Uses the active server/database unless overridden. "
                "SAFETY: Use TOP and WHERE clauses on large tables (events, recordings, audit). "
                "Results are capped at {max_rows} rows.".format(max_rows=MAX_ROWS)
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "SQL SELECT query to execute. READ-ONLY: INSERT/UPDATE/DELETE/DROP/EXEC and other write operations are blocked."
                    },
                    "server": {
                        "type": "string",
                        "description": f"SQL Server hostname (default: active server). Available: {', '.join(SQL_SERVERS)}"
                    },
                    "database": {
                        "type": "string",
                        "description": f"Database name (default: {DEFAULT_DATABASE})"
                    }
                },
                "required": ["query"]
            }
        ),
        Tool(
            name="get_table_info",
            description="Get column names, types, and nullability for a specific table.",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Table name (e.g. 'Camera' or 'dbo.Event'). Use list_tables first to discover available tables."
                    },
                    "server": {
                        "type": "string",
                        "description": "SQL Server hostname (default: active server)"
                    },
                    "database": {
                        "type": "string",
                        "description": f"Database name (default: {DEFAULT_DATABASE})"
                    }
                },
                "required": ["table_name"]
            }
        ),
        Tool(
            name="switch_server",
            description=(
                "Switch the active SQL Server and/or database for subsequent queries. "
                "This persists for the session — all future queries use the new server/database "
                "unless overridden per-query."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "server": {
                        "type": "string",
                        "description": f"SQL Server hostname. Available: {', '.join(SQL_SERVERS)}"
                    },
                    "database": {
                        "type": "string",
                        "description": "Database name to switch to"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="list_databases",
            description="List all databases on a SQL Server instance.",
            inputSchema={
                "type": "object",
                "properties": {
                    "server": {
                        "type": "string",
                        "description": "SQL Server hostname (default: active server)"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="connection_status",
            description="Show the currently active server, database, and list of all available servers.",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
    ]


@server_app.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    """Route tool calls to the appropriate handler, running DB ops in a thread."""
    global _active_server, _active_database

    try:
        srv = arguments.get("server") if arguments else None
        db = arguments.get("database") if arguments else None

        if name == "list_tables":
            # Use cache when querying the same server+database
            cache_key = f"tables_{srv or _active_server}_{db or _active_database}"
            now = time.time()
            cached = _cache.get(cache_key)
            if cached and cached.get("data") and (now - cached.get("timestamp", 0) < 300):
                result = cached["data"]
                print(f"Cache hit for {cache_key}", file=sys.stderr)
            else:
                result = await asyncio.to_thread(_list_tables, srv, db)
                _cache[cache_key] = {"data": result, "timestamp": now}

        elif name == "execute_query":
            query = arguments.get("query", "")
            result = await asyncio.to_thread(_execute_query, query, srv, db)

        elif name == "get_table_info":
            table_name = arguments.get("table_name", "")
            # Cache table info — schema metadata rarely changes, and each
            # uncached call is a full TCP/TLS/Kerberos round-trip on a busy box.
            cache_key = f"tableinfo_{srv or _active_server}_{db or _active_database}_{table_name}"
            now = time.time()
            cached = _cache.get(cache_key)
            if cached and cached.get("data") and (now - cached.get("timestamp", 0) < 300):
                result = cached["data"]
                print(f"Cache hit for {cache_key}", file=sys.stderr)
            else:
                result = await asyncio.to_thread(_get_table_info, table_name, srv, db)
                _cache[cache_key] = {"data": result, "timestamp": now}

        elif name == "list_databases":
            result = await asyncio.to_thread(_list_databases, srv)

        elif name == "switch_server":
            if srv:
                _active_server = srv
            if db:
                _active_database = db
            # Invalidate table cache since context changed
            _cache.clear()
            result = {
                "message": "Switched successfully",
                "active_server": _active_server,
                "active_database": _active_database
            }

        elif name == "connection_status":
            result = {
                "active_server": _active_server,
                "active_database": _active_database,
                "available_servers": SQL_SERVERS,
                "odbc_driver": ODBC_DRIVER,
                "authentication": "Windows Authentication (AD)"
            }

        else:
            return [TextContent(type="text", text=json.dumps({"error": f"Unknown tool: {name}"}))]

        # Serialize — pyodbc can return datetime/Decimal objects that json.dumps
        # can't handle by default, so we use default=str as a fallback.
        # Compact JSON (no indent) to minimize payload size through MCP stdio —
        # Claude parses JSON natively, so pretty-printing adds no value.
        return [TextContent(
            type="text",
            text=json.dumps(result, default=str)
        )]

    except Exception as e:
        # Include exception type so Claude can distinguish between permission
        # errors (blocked query), SQL errors (bad syntax), and connection errors.
        exc_type = type(e).__name__
        error_msg = f"[{exc_type}] Error calling tool {name}: {str(e)}"
        # Log full traceback to stderr for debugging — only the summary goes to Claude.
        traceback.print_exc(file=sys.stderr)
        return [TextContent(type="text", text=json.dumps({"error": error_msg}))]


# ── Entry point ────────────────────────────────────────────────────────────────
async def main():
    """Run the MCP server over stdio."""
    async with stdio_server() as (read_stream, write_stream):
        await server_app.run(
            read_stream,
            write_stream,
            server_app.create_initialization_options()
        )


if __name__ == "__main__":
    print(f"Starting victor-db-mcp | Server: {_active_server} | DB: {_active_database}", file=sys.stderr)
    asyncio.run(main())
