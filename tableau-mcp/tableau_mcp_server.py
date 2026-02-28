#!/usr/bin/env python3
"""
Tableau MCP Server
Provides tools to interact with Tableau Server via the REST API
"""

import asyncio
import os
import sys
from typing import Any

import tableauserverclient as TSC
from mcp.server import Server
from mcp.types import (
    Resource,
    Tool,
    TextContent,
    ImageContent,
    EmbeddedResource,
)

# Initialize MCP server
app = Server("tableau-mcp")

# Tableau Server configuration from environment variables
TABLEAU_SERVER = os.getenv("TABLEAU_SERVER", "https://tableau.nordstrom.com")
TABLEAU_SITE = os.getenv("TABLEAU_SITE", "")
TABLEAU_TOKEN_NAME = os.getenv("TABLEAU_TOKEN_NAME")
TABLEAU_TOKEN_VALUE = os.getenv("TABLEAU_TOKEN_VALUE")


def get_tableau_server():
    """Create and return a configured Tableau Server connection"""
    if not TABLEAU_TOKEN_NAME or not TABLEAU_TOKEN_VALUE:
        raise ValueError(
            "TABLEAU_TOKEN_NAME and TABLEAU_TOKEN_VALUE must be set in environment variables"
        )
    
    server = TSC.Server(TABLEAU_SERVER, use_server_version=True)
    return server


def get_tableau_auth():
    """Create and return Tableau authentication object"""
    return TSC.PersonalAccessTokenAuth(
        TABLEAU_TOKEN_NAME, TABLEAU_TOKEN_VALUE, TABLEAU_SITE
    )


@app.list_tools()
async def list_tools() -> list[Tool]:
    """List available Tableau tools"""
    return [
        Tool(
            name="list_workbooks",
            description="List all Tableau workbooks on the server. Returns workbook names, IDs, project names, and creation dates.",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        Tool(
            name="get_workbook_details",
            description="Get detailed information about a specific workbook including all views/dashboards it contains.",
            inputSchema={
                "type": "object",
                "properties": {
                    "workbook_name": {
                        "type": "string",
                        "description": "The name of the workbook to get details for",
                    }
                },
                "required": ["workbook_name"],
            },
        ),
        Tool(
            name="publish_workbook",
            description="Publish or update a Tableau workbook (.twb or .twbx file) to the server. Use 'Overwrite' mode to update existing workbooks.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Absolute path to the .twb or .twbx file to publish",
                    },
                    "workbook_name": {
                        "type": "string",
                        "description": "Name for the workbook on Tableau Server",
                    },
                    "project_name": {
                        "type": "string",
                        "description": "Name of the project to publish to (optional, defaults to 'Default')",
                    },
                    "mode": {
                        "type": "string",
                        "description": "Publication mode: 'CreateNew' or 'Overwrite' (default: 'Overwrite')",
                        "enum": ["CreateNew", "Overwrite"],
                    },
                },
                "required": ["file_path", "workbook_name"],
            },
        ),
        Tool(
            name="list_datasources",
            description="List all data sources on the Tableau server.",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        Tool(
            name="refresh_datasource",
            description="Trigger a refresh of a specific data source.",
            inputSchema={
                "type": "object",
                "properties": {
                    "datasource_name": {
                        "type": "string",
                        "description": "The name of the data source to refresh",
                    }
                },
                "required": ["datasource_name"],
            },
        ),
        Tool(
            name="download_workbook",
            description="Download a workbook file from Tableau Server.",
            inputSchema={
                "type": "object",
                "properties": {
                    "workbook_name": {
                        "type": "string",
                        "description": "The name of the workbook to download",
                    },
                    "save_path": {
                        "type": "string",
                        "description": "Directory path where the workbook should be saved (optional, defaults to current directory)",
                    },
                },
                "required": ["workbook_name"],
            },
        ),
    ]


@app.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    """Handle tool calls"""
    
    server = get_tableau_server()
    tableau_auth = get_tableau_auth()
    
    try:
        if name == "list_workbooks":
            with server.auth.sign_in(tableau_auth):
                all_workbooks, pagination = server.workbooks.get()
                
                if not all_workbooks:
                    return [TextContent(type="text", text="No workbooks found on the server.")]
                
                result = f"Found {pagination.total_available} workbook(s):\n\n"
                for wb in all_workbooks:
                    result += f"📊 {wb.name}\n"
                    result += f"   - ID: {wb.id}\n"
                    result += f"   - Project: {wb.project_name}\n"
                    result += f"   - Created: {wb.created_at}\n"
                    result += f"   - Updated: {wb.updated_at}\n"
                    result += f"   - Owner ID: {wb.owner_id}\n\n"
                
                return [TextContent(type="text", text=result)]
        
        elif name == "get_workbook_details":
            workbook_name = arguments.get("workbook_name")
            
            with server.auth.sign_in(tableau_auth):
                all_workbooks, _ = server.workbooks.get()
                
                # Find the workbook by name
                workbook = next((wb for wb in all_workbooks if wb.name == workbook_name), None)
                
                if not workbook:
                    return [TextContent(
                        type="text",
                        text=f"Workbook '{workbook_name}' not found. Use list_workbooks to see available workbooks."
                    )]
                
                # Populate views (worksheets/dashboards)
                server.workbooks.populate_views(workbook)
                server.workbooks.populate_connections(workbook)
                
                result = f"📊 Workbook: {workbook.name}\n\n"
                result += f"ID: {workbook.id}\n"
                result += f"Project: {workbook.project_name}\n"
                result += f"Created: {workbook.created_at}\n"
                result += f"Updated: {workbook.updated_at}\n"
                result += f"Size: {workbook.size} bytes\n"
                result += f"Show Tabs: {workbook.show_tabs}\n\n"
                
                if workbook.views:
                    result += "Views/Dashboards:\n"
                    for view in workbook.views:
                        result += f"  - {view.name} (ID: {view.id})\n"
                else:
                    result += "No views found.\n"
                
                if workbook.connections:
                    result += "\nData Connections:\n"
                    for conn in workbook.connections:
                        result += f"  - {conn.datasource_name} ({conn.connection_type})\n"
                
                return [TextContent(type="text", text=result)]
        
        elif name == "publish_workbook":
            file_path = arguments.get("file_path")
            workbook_name = arguments.get("workbook_name")
            project_name = arguments.get("project_name", "Default")
            mode = arguments.get("mode", "Overwrite")
            
            # Validate file exists
            if not os.path.exists(file_path):
                return [TextContent(
                    type="text",
                    text=f"Error: File not found at {file_path}"
                )]
            
            # Validate file extension
            if not (file_path.endswith(".twb") or file_path.endswith(".twbx")):
                return [TextContent(
                    type="text",
                    text="Error: File must be a .twb or .twbx file"
                )]
            
            with server.auth.sign_in(tableau_auth):
                # Find the project
                all_projects, _ = server.projects.get()
                project = next((p for p in all_projects if p.name == project_name), None)
                
                if not project:
                    return [TextContent(
                        type="text",
                        text=f"Error: Project '{project_name}' not found. Available projects: {', '.join([p.name for p in all_projects])}"
                    )]
                
                # Create workbook item
                new_workbook = TSC.WorkbookItem(name=workbook_name, project_id=project.id)
                
                # Set publish mode
                publish_mode = TSC.Server.PublishMode.Overwrite if mode == "Overwrite" else TSC.Server.PublishMode.CreateNew
                
                # Publish the workbook
                published_workbook = server.workbooks.publish(
                    new_workbook,
                    file_path,
                    mode=publish_mode
                )
                
                return [TextContent(
                    type="text",
                    text=f"✅ Successfully published workbook '{published_workbook.name}' (ID: {published_workbook.id}) to project '{project_name}'"
                )]
        
        elif name == "list_datasources":
            with server.auth.sign_in(tableau_auth):
                all_datasources, pagination = server.datasources.get()
                
                if not all_datasources:
                    return [TextContent(type="text", text="No data sources found on the server.")]
                
                result = f"Found {pagination.total_available} data source(s):\n\n"
                for ds in all_datasources:
                    result += f"📁 {ds.name}\n"
                    result += f"   - ID: {ds.id}\n"
                    result += f"   - Project: {ds.project_name}\n"
                    result += f"   - Type: {ds.datasource_type}\n"
                    result += f"   - Created: {ds.created_at}\n\n"
                
                return [TextContent(type="text", text=result)]
        
        elif name == "refresh_datasource":
            datasource_name = arguments.get("datasource_name")
            
            with server.auth.sign_in(tableau_auth):
                all_datasources, _ = server.datasources.get()
                
                # Find the data source by name
                datasource = next((ds for ds in all_datasources if ds.name == datasource_name), None)
                
                if not datasource:
                    return [TextContent(
                        type="text",
                        text=f"Data source '{datasource_name}' not found. Use list_datasources to see available data sources."
                    )]
                
                # Trigger refresh
                job = server.datasources.refresh(datasource)
                
                return [TextContent(
                    type="text",
                    text=f"✅ Refresh started for data source '{datasource_name}' (Job ID: {job.id})"
                )]
        
        elif name == "download_workbook":
            workbook_name = arguments.get("workbook_name")
            save_path = arguments.get("save_path", ".")
            
            with server.auth.sign_in(tableau_auth):
                all_workbooks, _ = server.workbooks.get()
                
                # Find the workbook by name
                workbook = next((wb for wb in all_workbooks if wb.name == workbook_name), None)
                
                if not workbook:
                    return [TextContent(
                        type="text",
                        text=f"Workbook '{workbook_name}' not found. Use list_workbooks to see available workbooks."
                    )]
                
                # Download the workbook
                file_path = server.workbooks.download(workbook.id, filepath=save_path)
                
                return [TextContent(
                    type="text",
                    text=f"✅ Successfully downloaded workbook to: {file_path}"
                )]
        
        else:
            return [TextContent(type="text", text=f"Unknown tool: {name}")]
    
    except Exception as e:
        return [TextContent(type="text", text=f"Error: {str(e)}")]


async def main():
    """Run the MCP server"""
    from mcp.server.stdio import stdio_server
    
    async with stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options()
        )


if __name__ == "__main__":
    asyncio.run(main())
