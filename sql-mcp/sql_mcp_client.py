#!/usr/bin/env python3
"""
MCP Client Wrapper for Remote SQL Server REST API
Connects to http://10.16.15.179:8787 REST endpoints
Optimized with connection pooling and caching
"""

import sys
import json
import asyncio
import csv
import httpx
import time
from typing import Any, Optional
from pathlib import Path
from datetime import datetime
from mcp.server.stdio import stdio_server
from mcp.server import Server
from mcp.types import Tool, TextContent, Resource
import os

# Remote SQL server configuration
SQL_SERVER_URL = "http://10.16.15.179:8787"

# Default export folder (Jira Weekly Pull on Desktop)
JIRA_WEEKLY_PULL_FOLDER = Path.home() / "Desktop" / "Jira Weekly Pull"

def get_export_path(filename: Optional[str] = None) -> Path:
    """Get export path in Jira Weekly Pull folder (creates folder if needed)."""
    JIRA_WEEKLY_PULL_FOLDER.mkdir(exist_ok=True)
    if filename:
        return JIRA_WEEKLY_PULL_FOLDER / filename
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    return JIRA_WEEKLY_PULL_FOLDER / f"sql_export_{timestamp}.csv"

# Global client with connection pooling (reuse connections)
_http_client: Optional[httpx.AsyncClient] = None

# Simple cache for tables list (expires after 5 minutes)
_cache = {
    "tables": {"data": None, "timestamp": 0, "ttl": 300}  # 5 min TTL
}

def get_http_client() -> httpx.AsyncClient:
    """Get or create persistent HTTP client with connection pooling"""
    global _http_client
    if _http_client is None:
        _http_client = httpx.AsyncClient(
            timeout=120.0,  # Increased to 2 minutes for complex queries
            limits=httpx.Limits(
                max_keepalive_connections=5,
                max_connections=10,
                keepalive_expiry=30.0
            )
        )
    return _http_client

async def call_sql_api(
    endpoint: str, 
    method: str = "GET", 
    data: dict = None,
    use_cache: bool = False,
    cache_key: str = None
) -> dict:
    """Call remote SQL server REST API with connection pooling and optional caching"""
    # Check cache if enabled
    if use_cache and cache_key and cache_key in _cache:
        cache_entry = _cache[cache_key]
        if cache_entry["data"] is not None:
            age = time.time() - cache_entry["timestamp"]
            if age < cache_entry["ttl"]:
                print(f"Cache hit for {cache_key} (age: {age:.1f}s)", file=sys.stderr)
                return cache_entry["data"]
    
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
            if use_cache and cache_key and cache_key in _cache:
                _cache[cache_key]["data"] = result
                _cache[cache_key]["timestamp"] = time.time()
                print(f"Cached {cache_key}", file=sys.stderr)
            
            return result
        else:
            error_text = response.text
            # Provide helpful suggestions for common errors
            if "Invalid column name 'u_jira_key'" in error_text:
                error_text += "\n\nSuggestion: Use 'u_jira_issue_key' instead of 'u_jira_key'"
            elif "Invalid column name 'u_consolidated_to'" in error_text:
                error_text += "\n\nSuggestion: Column 'u_consolidated_to' does not exist in the incident table"
            elif "Invalid column name 'u_consolidated_from'" in error_text:
                error_text += "\n\nSuggestion: Column 'u_consolidated_from' does not exist in the incident table"
            elif "Invalid column name 'u_consolidated'" in error_text:
                error_text += "\n\nSuggestion: Column 'u_consolidated' does not exist in the incident table"
            elif "Invalid column name 'u_store_number'" in error_text:
                error_text += "\n\nSuggestion: Column 'u_store_number' does not exist in the incident table"
            elif "Invalid column name 'u_opened_by_group'" in error_text:
                error_text += "\n\nSuggestion: Column 'u_opened_by_group' does not exist. Use 'opened_by' field and join with sys_user table."
            elif "Invalid column name 'u_parent_incident'" in error_text:
                error_text += "\n\nSuggestion: Column 'u_parent_incident' does not exist in the incident table."
            elif "Invalid column name 'u_transferred_from'" in error_text:
                error_text += "\n\nSuggestion: Column 'u_transferred_from' does not exist in the incident table."
            elif "Invalid object name 'sys_audit'" in error_text:
                error_text += "\n\nSuggestion: Table 'sys_audit' does not exist. Available tables can be seen with list_tables tool."
            elif "has no attribute 'timeout'" in error_text or "Cursor" in error_text:
                error_text += "\n\nSuggestion: FastAPI server error - the VM server needs to be updated. The cursor timeout issue needs to be fixed on the Windows side."
            raise Exception(f"HTTP {response.status_code}: {error_text}")
    except httpx.TimeoutException as e:
        print(f"Request timeout after 120s: {e}", file=sys.stderr)
        raise Exception(f"Query timeout - the query took longer than 120 seconds. Try simplifying the query or adding LIMIT/TOP clause.")
    except httpx.ConnectError as e:
        print(f"Connection failed: {e}", file=sys.stderr)
        raise Exception(f"Cannot connect to FastAPI server at {SQL_SERVER_URL}. Make sure the server is running on the VM.")
    except Exception as e:
        print(f"API call failed: {e}", file=sys.stderr)
        raise


# Create MCP server instance
server = Server("sql-mcp-wrapper")

# Path to schema documentation
SCHEMA_DOC_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "INCIDENT_TABLE_SCHEMA.md")


@server.list_resources()
async def list_resources() -> list[Resource]:
    """List available resources including schema documentation"""
    return [
        Resource(
            uri="schema://incident",
            name="Incident Table Schema",
            description="Complete schema reference for the ServiceNow incident table including valid columns and common errors to avoid",
            mimeType="text/markdown"
        )
    ]


@server.read_resource()
async def read_resource(uri: str) -> str:
    """Read resource content"""
    if uri == "schema://incident":
        try:
            with open(SCHEMA_DOC_PATH, 'r') as f:
                return f.read()
        except FileNotFoundError:
            return "# Schema documentation not found\n\nPlease use get_table_info tool to query table structure."
    else:
        raise ValueError(f"Unknown resource: {uri}")


@server.list_tools()
async def list_tools() -> list[Tool]:
    """List available SQL tools"""
    return [
        Tool(
            name="list_tables",
            description="List all tables in the SQL Server database",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        Tool(
            name="execute_query",
            description="Execute a SQL query on the database. IMPORTANT: Read the 'Incident Table Schema' resource first to see valid column names and avoid common errors. Many u_ columns like u_consolidated_to, u_consolidated, u_store_number, u_opened_by_group do NOT exist.",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "SQL query to execute"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max rows to return (default 200, max 5000)",
                        "default": 200
                    },
                    "offset": {
                        "type": "integer",
                        "description": "Rows to skip before returning results (default 0)",
                        "default": 0
                    },
                    "timeout_seconds": {
                        "type": "integer",
                        "description": "Query timeout in seconds (default 120, max 300)",
                        "default": 120
                    }
                },
                "required": ["query"]
            }
        ),
        Tool(
            name="get_table_info",
            description="Get information about a specific table",
            inputSchema={
                "type": "object",
                "properties": {
                    "table_name": {
                        "type": "string",
                        "description": "Name of the table"
                    }
                },
                "required": ["table_name"]
            }
        ),
        Tool(
            name="export_query_csv",
            description="Execute a SQL query and export results to the Jira Weekly Pull folder on your Desktop. Returns the saved file path.",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "SQL query to execute"
                    },
                    "filename": {
                        "type": "string",
                        "description": "Optional CSV filename (saved to ~/Desktop/Jira Weekly Pull)"
                    },
                    "chunk_size": {
                        "type": "integer",
                        "description": "Rows per page to fetch (default 5000, max 5000)",
                        "default": 5000
                    },
                    "timeout_seconds": {
                        "type": "integer",
                        "description": "Query timeout in seconds for each page (default 120, max 300)",
                        "default": 120
                    }
                },
                "required": ["query"]
            }
        )
    ]


@server.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    """Execute SQL tool by calling REST API (with caching for list_tables)"""
    try:
        if name == "list_tables":
            # Use cache for tables list (refreshes every 5 minutes)
            result = await call_sql_api("/tables", use_cache=True, cache_key="tables")
        elif name == "execute_query":
            query = arguments.get("query")
            limit = arguments.get("limit")
            offset = arguments.get("offset")
            timeout_seconds = arguments.get("timeout_seconds")
            payload = {"query": query}
            if limit is not None:
                payload["limit"] = limit
            if offset is not None:
                payload["offset"] = offset
            if timeout_seconds is not None:
                payload["timeout_seconds"] = timeout_seconds
            result = await call_sql_api("/query", method="POST", data=payload)
        elif name == "get_table_info":
            table_name = arguments.get("table_name")
            result = await call_sql_api(f"/table-info/{table_name}")
        elif name == "export_query_csv":
            query = arguments.get("query")
            filename = arguments.get("filename")
            chunk_size = arguments.get("chunk_size", 5000)
            timeout_seconds = arguments.get("timeout_seconds", 120)

            export_path = get_export_path(filename)

            offset = 0
            total_rows = 0
            wrote_header = False
            columns = None

            with open(export_path, "w", newline="", encoding="utf-8") as f:
                writer = None
                while True:
                    payload = {
                        "query": query,
                        "limit": chunk_size,
                        "offset": offset,
                        "timeout_seconds": timeout_seconds
                    }
                    page = await call_sql_api("/query", method="POST", data=payload)
                    rows = page.get("data", [])
                    if not rows:
                        break

                    if columns is None and rows:
                        if isinstance(rows[0], dict):
                            columns = list(rows[0].keys())
                            writer = csv.DictWriter(f, fieldnames=columns)
                        else:
                            columns = []
                            writer = csv.writer(f)

                    if not wrote_header and isinstance(writer, csv.DictWriter):
                        writer.writeheader()
                        wrote_header = True
                    elif not wrote_header and isinstance(writer, csv.writer):
                        if columns:
                            writer.writerow(columns)
                        wrote_header = True

                    if isinstance(rows[0], dict):
                        writer.writerows(rows)
                    else:
                        writer.writerows(rows)

                    total_rows += len(rows)

                    has_more = page.get("has_more")
                    applied_limit = page.get("applied_limit", chunk_size)
                    if not has_more or len(rows) < applied_limit:
                        break
                    offset += applied_limit

            result = {
                "exported": True,
                "file_path": str(export_path),
                "row_count": total_rows,
                "truncated": False
            }
        else:
            return [TextContent(
                type="text",
                text=json.dumps({"error": f"Unknown tool: {name}"})
            )]
        
        # Return the result
        return [TextContent(
            type="text",
            text=json.dumps(result, indent=2)
        )]
            
    except Exception as e:
        error_msg = f"Error calling tool {name}: {str(e)}"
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
    """Run the MCP server"""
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
