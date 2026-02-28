#!/usr/bin/env python3
"""
NVRCAM MCP Client Wrapper for ACVSCore SQL Server REST API
Connects to http://10.11.211.80:8787 REST endpoints
For NVR and Camera data queries
Optimized with connection pooling and caching
"""

import sys
import json
import asyncio
import httpx
import time
import re
from urllib.parse import quote
from typing import Any, Optional
from mcp.server.stdio import stdio_server
from mcp.server import Server
from mcp.types import Tool, TextContent
import os

# Remote ACVSCore SQL server configuration
SQL_SERVER_URL = os.environ.get("NVRCAM_SQL_SERVER_URL", "http://10.11.211.80:8787")
QUERY_TIMEOUT_SECONDS = float(os.environ.get("NVRCAM_QUERY_TIMEOUT", "120"))
MAX_ROWS = int(os.environ.get("NVRCAM_MAX_ROWS", "500"))
MAX_KEEPALIVE_CONNECTIONS = int(os.environ.get("NVRCAM_MAX_KEEPALIVE_CONNECTIONS", "5"))
MAX_CONNECTIONS = int(os.environ.get("NVRCAM_MAX_CONNECTIONS", "10"))
CACHE_TTL_SECONDS = int(os.environ.get("NVRCAM_CACHE_TTL_SECONDS", "300"))

# Global client with connection pooling (reuse connections)
_http_client: Optional[httpx.AsyncClient] = None
# Simple in-memory cache with TTL
_cache: dict[str, dict[str, Any]] = {}

_BLOCKED_WRITE = {
    "INSERT", "UPDATE", "DELETE", "MERGE", "UPSERT",
    "TRUNCATE", "BULK",
}
_BLOCKED_DDL = {
    "CREATE", "ALTER", "DROP", "RENAME",
}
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


def _cache_get(cache_key: str) -> Optional[dict]:
    entry = _cache.get(cache_key)
    if not entry:
        return None
    age = time.time() - entry.get("timestamp", 0)
    if age >= entry.get("ttl", CACHE_TTL_SECONDS):
        _cache.pop(cache_key, None)
        return None
    print(f"Cache hit for {cache_key} (age: {age:.1f}s)", file=sys.stderr)
    return entry.get("data")


def _cache_set(cache_key: str, data: dict, ttl: int = CACHE_TTL_SECONDS) -> None:
    _cache[cache_key] = {"data": data, "timestamp": time.time(), "ttl": ttl}


def _clamp_limit(limit: Any, default: int = MAX_ROWS) -> int:
    if limit is None:
        return default
    try:
        parsed = int(limit)
    except (TypeError, ValueError):
        return default
    return max(1, min(parsed, MAX_ROWS))


def _validate_readonly(query: str) -> None:
    cleaned = re.sub(r'--[^\n]*', ' ', query or "")
    cleaned = re.sub(r'/\*.*?\*/', ' ', cleaned, flags=re.DOTALL)
    tokens = re.split(r'[\s(),;]+', cleaned)
    for token in tokens:
        upper = token.strip("[]").upper().strip()
        if upper in _ALL_BLOCKED:
            if upper in _BLOCKED_WRITE:
                category = "data modification"
            elif upper in _BLOCKED_DDL:
                category = "schema modification"
            else:
                category = "administrative operation"
            raise PermissionError(
                f"READ-ONLY MODE: '{upper}' ({category}) is not allowed. "
                "Only SELECT/read queries are permitted."
            )


def _validate_identifier(value: str, field_name: str, allow_dot: bool = False) -> str:
    if value is None:
        raise ValueError(f"{field_name} is required")
    pattern = r'^[A-Za-z0-9_ ]+$' if not allow_dot else r'^[A-Za-z0-9_. ]+$'
    if not re.fullmatch(pattern, value):
        raise ValueError(f"Invalid {field_name}: {value}")
    return value


def _validate_ip_like(value: str) -> str:
    if value is None:
        raise ValueError("ip_address is required")
    if not re.fullmatch(r'^[0-9A-Fa-f:.]+$', value):
        raise ValueError(f"Invalid ip_address: {value}")
    return value


def _normalize_store_number(store_number: str) -> str:
    if store_number is None:
        raise ValueError("store_number is required")
    digits = "".join(ch for ch in store_number if ch.isdigit())
    if not digits:
        raise ValueError("store_number must include at least one digit")
    return digits.lstrip("0") or "0"


def _normalize_store_filter(store_filter: str) -> str:
    if store_filter is None:
        return "%"
    if not re.fullmatch(r'^[A-Za-z0-9_%\- ]+$', store_filter):
        raise ValueError(f"Invalid store_filter: {store_filter}")
    return store_filter


def _escape_sql_literal(value: str) -> str:
    return value.replace("'", "''")


def _safe_table_endpoint(schema: str, table_name: str) -> str:
    safe_schema = _validate_identifier(schema or "dbo", "schema")
    safe_table = _validate_identifier(table_name, "table_name")
    return f"/tables/{quote(safe_schema, safe='')}/{quote(safe_table, safe='')}"

def get_http_client() -> httpx.AsyncClient:
    """Get or create persistent HTTP client with connection pooling"""
    global _http_client
    if _http_client is None:
        _http_client = httpx.AsyncClient(
            timeout=QUERY_TIMEOUT_SECONDS,
            limits=httpx.Limits(
                max_keepalive_connections=MAX_KEEPALIVE_CONNECTIONS,
                max_connections=MAX_CONNECTIONS,
                keepalive_expiry=30.0
            )
        )
    return _http_client

async def call_sql_api(
    endpoint: str, 
    method: str = "GET", 
    data: Optional[dict] = None,
    use_cache: bool = False,
    cache_key: Optional[str] = None
) -> dict:
    """Call remote ACVSCore SQL server REST API with connection pooling and optional caching"""
    # Check cache if enabled
    if use_cache and cache_key:
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached
    
    client = get_http_client()
    try:
        if method == "GET":
            response = await client.get(f"{SQL_SERVER_URL}{endpoint}")
        elif method == "POST":
            response = await client.post(f"{SQL_SERVER_URL}{endpoint}", json=data)
        else:
            raise ValueError(f"Unsupported method: {method}")
        
        if response.status_code == 200:
            result = response.json()
            
            # Cache result if enabled
            if use_cache and cache_key:
                _cache_set(cache_key, result)
                print(f"Cached {cache_key}", file=sys.stderr)
            
            return result
        else:
            error_text = response.text
            raise Exception(f"HTTP {response.status_code}: {error_text}")
    except httpx.TimeoutException as e:
        print(f"Request timeout after {QUERY_TIMEOUT_SECONDS}s: {e}", file=sys.stderr)
        raise TimeoutError(
            f"Query timeout - the query took longer than {QUERY_TIMEOUT_SECONDS} seconds. "
            "Try simplifying the query or adding LIMIT/TOP clause."
        )
    except httpx.ConnectError as e:
        print(f"Connection failed: {e}", file=sys.stderr)
        raise Exception(f"Cannot connect to ACVSCore server at {SQL_SERVER_URL}. Make sure the server is running on the VM.")
    except Exception as e:
        print(f"API call failed: {e}", file=sys.stderr)
        raise


# Create MCP server instance
server = Server("nvrcam-mcp")


@server.list_tools()
async def list_tools() -> list[Tool]:
    """List available NVRCAM SQL tools"""
    return [
        Tool(
            name="list_tables",
            description="List all tables in the ACVSCore SQL Server database (NVR/Camera data)",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        Tool(
            name="connection_status",
            description="Show active API endpoint, timeout, row cap, and cache status.",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        Tool(
            name="execute_query",
            description=(
                "Execute a read-only SQL query on the ACVSCore database for NVR/Camera data. "
                "Blocked SQL verbs include INSERT/UPDATE/DELETE/DROP/EXEC and other write/admin operations. "
                f"Results are capped at max {MAX_ROWS} rows."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "sql": {
                        "type": "string",
                        "description": "SQL query to execute (SELECT/WITH only)"
                    },
                    "limit": {
                        "type": "integer",
                        "description": f"Max rows to return (default {MAX_ROWS}, max {MAX_ROWS})",
                        "default": MAX_ROWS
                    }
                },
                "required": ["sql"]
            }
        ),
        Tool(
            name="get_table_info",
            description="Get column information (names, types, nullability, defaults) for a specific table in the ACVSCore database. Optionally specify schema.",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Name of the table"
                    },
                    "schema": {
                        "type": "string",
                        "description": "Schema name (default: dbo)",
                        "default": "dbo"
                    }
                },
                "required": ["table_name"]
            }
        ),
        Tool(
            name="list_views",
            description="List all views in the ACVSCore SQL Server database",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        Tool(
            name="describe_table",
            description="Get detailed column info (columns, types, nullability, defaults) for a table. Optionally specify schema.",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Name of the table"
                    },
                    "schema": {
                        "type": "string",
                        "description": "Schema name (default: dbo)",
                        "default": "dbo"
                    }
                },
                "required": ["table_name"]
            }
        ),
        Tool(
            name="get_primary_keys",
            description="Get primary key column(s) for a table. Optionally specify schema.",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Name of the table"
                    },
                    "schema": {
                        "type": "string",
                        "description": "Schema name (default: dbo)",
                        "default": "dbo"
                    }
                },
                "required": ["table_name"]
            }
        ),
        Tool(
            name="get_cameras_by_store",
            description="Get all cameras/NVRs for a specific store number. Returns device name, IP, status, health, and model. Use this to check camera/NVR status when investigating store incidents.",
            inputSchema={
                "type": "object",
                "properties": {
                    "store_number": {
                        "type": "string",
                        "description": "Store number (e.g., '773', '0773')"
                    }
                },
                "required": ["store_number"]
            }
        ),
        Tool(
            name="get_camera_status",
            description="Get detailed status for a specific camera/NVR by name or IP. Returns communication status, health, alert status, and last modified time.",
            inputSchema={
                "type": "object",
                "properties": {
                    "device_name": {
                        "type": "string",
                        "description": "Device name (e.g., 'NVR077301') - optional if providing IP"
                    },
                    "ip_address": {
                        "type": "string",
                        "description": "Camera/NVR IP address - optional if providing device name"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="get_offline_cameras",
            description="Get all cameras/NVRs that are currently offline (CommunicationStatus = 1) or degraded (CurrentHealth > 1). Returns store-level summary for incident correlation.",
            inputSchema={
                "type": "object",
                "properties": {
                    "store_filter": {
                        "type": "string",
                        "description": "Optional: filter by store number pattern (e.g., '077%' for stores starting with 077)"
                    },
                    "include_degraded": {
                        "type": "boolean",
                        "description": "Include devices with degraded health (default: true)",
                        "default": True
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="get_device_health_summary",
            description="Get health summary for stores: total devices, online/offline count, degraded count. Use this for bulk health checks and proactive monitoring.",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Max stores to return (default: 50)",
                        "default": 50
                    }
                },
                "required": []
            }
        )
    ]


@server.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    """Execute NVRCAM SQL tool by calling ACVSCore REST API"""
    try:
        args = arguments or {}
        if name == "list_tables":
            result = await call_sql_api("/tables", use_cache=True, cache_key="tables")
        elif name == "list_views":
            result = await call_sql_api("/views", use_cache=True, cache_key="views")
        elif name == "execute_query":
            sql = args.get("sql", "")
            if not sql.strip():
                raise ValueError("sql is required")
            _validate_readonly(sql)
            limit = _clamp_limit(args.get("limit"), default=MAX_ROWS)
            result = await call_sql_api("/query", method="POST", data={"sql": sql, "limit": limit})
        elif name == "get_table_info" or name == "describe_table":
            table_name = _validate_identifier(args.get("table_name"), "table_name")
            schema = _validate_identifier(args.get("schema", "dbo"), "schema")
            endpoint = _safe_table_endpoint(schema, table_name)
            cache_key = f"tableinfo:{schema}:{table_name}"
            result = await call_sql_api(endpoint, use_cache=True, cache_key=cache_key)
        elif name == "get_primary_keys":
            table_name = _validate_identifier(args.get("table_name"), "table_name")
            schema = _validate_identifier(args.get("schema", "dbo"), "schema")
            endpoint = f"{_safe_table_endpoint(schema, table_name)}/keys"
            result = await call_sql_api(endpoint, use_cache=True, cache_key=f"keys:{schema}:{table_name}")
        elif name == "get_cameras_by_store":
            store_number = _escape_sql_literal(_normalize_store_number(args.get("store_number")))
            sql = f"""
                SELECT d.Name, d.CommunicationStatus, d.CurrentHealth, d.Enabled,
                       vc.CameraIPAddress, vc.AlertStatus, vc.Model, vc.Manufacturer,
                       d.LastModifiedTime
                FROM dbo.Device d
                JOIN Video.VideoCamera vc ON d.ObjectID = vc.ObjectID
                WHERE d.Name LIKE '%{store_number}%'
                ORDER BY d.Name
            """
            _validate_readonly(sql)
            result = await call_sql_api("/query", method="POST", data={"sql": sql, "limit": MAX_ROWS})
        elif name == "get_camera_status":
            device_name = args.get("device_name")
            ip_address = args.get("ip_address")
            if device_name:
                safe_name = _escape_sql_literal(_validate_identifier(device_name, "device_name", allow_dot=True))
                where_clause = f"d.Name = '{safe_name}'"
            elif ip_address:
                safe_ip = _escape_sql_literal(_validate_ip_like(ip_address))
                where_clause = f"vc.CameraIPAddress = '{safe_ip}'"
            else:
                raise ValueError("Must provide either device_name or ip_address")
            sql = f"""
                SELECT d.Name, d.CommunicationStatus, d.CurrentHealth, d.Enabled,
                       vc.CameraIPAddress, vc.AlertStatus, vc.Model, vc.Manufacturer,
                       d.LastModifiedTime, d.ExternalID
                FROM dbo.Device d
                JOIN Video.VideoCamera vc ON d.ObjectID = vc.ObjectID
                WHERE {where_clause}
            """
            _validate_readonly(sql)
            result = await call_sql_api("/query", method="POST", data={"sql": sql, "limit": 10})
        elif name == "get_offline_cameras":
            store_filter = _escape_sql_literal(_normalize_store_filter(args.get("store_filter", "%")))
            include_degraded = bool(args.get("include_degraded", True))
            health_condition = "d.CurrentHealth > 1" if include_degraded else "1=0"
            sql = f"""
                SELECT d.Name, d.CommunicationStatus, d.CurrentHealth, d.Enabled,
                       vc.CameraIPAddress, vc.AlertStatus, vc.Model,
                       d.LastModifiedTime,
                       SUBSTRING(d.Name, 4, 4) AS StoreNumber
                FROM dbo.Device d
                JOIN Video.VideoCamera vc ON d.ObjectID = vc.ObjectID
                WHERE (d.CommunicationStatus = 1 OR {health_condition})
                  AND d.Name LIKE '{store_filter}'
                ORDER BY d.Name
            """
            _validate_readonly(sql)
            result = await call_sql_api("/query", method="POST", data={"sql": sql, "limit": MAX_ROWS})
        elif name == "get_device_health_summary":
            limit = _clamp_limit(args.get("limit"), default=50)
            sql = f"""
                SELECT 
                    SUBSTRING(d.Name, 4, 4) AS StoreNumber,
                    COUNT(*) AS TotalDevices,
                    SUM(CASE WHEN d.CommunicationStatus = 2 THEN 1 ELSE 0 END) AS OnlineCount,
                    SUM(CASE WHEN d.CommunicationStatus = 1 THEN 1 ELSE 0 END) AS OfflineCount,
                    SUM(CASE WHEN d.CurrentHealth > 1 THEN 1 ELSE 0 END) AS DegradedCount
                FROM dbo.Device d
                JOIN Video.VideoCamera vc ON d.ObjectID = vc.ObjectID
                WHERE d.Name LIKE 'NVR%'
                GROUP BY SUBSTRING(d.Name, 4, 4)
                HAVING SUM(CASE WHEN d.CommunicationStatus = 1 OR d.CurrentHealth > 1 THEN 1 ELSE 0 END) > 0
                ORDER BY OfflineCount DESC, DegradedCount DESC
            """
            _validate_readonly(sql)
            result = await call_sql_api("/query", method="POST", data={"sql": sql, "limit": limit})
        elif name == "connection_status":
            result = {
                "sql_server_url": SQL_SERVER_URL,
                "query_timeout_seconds": QUERY_TIMEOUT_SECONDS,
                "max_rows": MAX_ROWS,
                "cache_keys": sorted(_cache.keys()),
                "cache_ttl_seconds": CACHE_TTL_SECONDS,
                "authentication": "handled by ACVSCore REST API"
            }
        else:
            return [TextContent(
                type="text",
                text=json.dumps({"error": f"Unknown tool: {name}"})
            )]
        
        return [TextContent(
            type="text",
            text=json.dumps(result, default=str)
        )]
            
    except Exception as e:
        exc_type = type(e).__name__
        error_msg = f"[{exc_type}] Error calling tool {name}: {str(e)}"
        print(error_msg, file=sys.stderr)
        return [TextContent(
            type="text",
            text=json.dumps({"error": error_msg})
        )]


async def cleanup():
    """Cleanup HTTP client on shutdown"""
    global _http_client
    if _http_client is not None:
        await _http_client.aclose()
        _http_client = None

async def main():
    """Run the NVRCAM MCP server"""
    try:
        async with stdio_server() as (read_stream, write_stream):
            await server.run(
                read_stream,
                write_stream,
                server.create_initialization_options()
            )
    finally:
        await cleanup()


if __name__ == "__main__":
    asyncio.run(main())
