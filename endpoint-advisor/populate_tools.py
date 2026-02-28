#!/usr/bin/env python3
"""
Helper script to populate the tool registry with tools from your MCP servers
Run this once to initialize the database with your existing tools
"""

import asyncio
import json
from telemetry_db import TelemetryDB


# Sample tools from your Tableau MCP
TABLEAU_TOOLS = [
    {
        "server_name": "tableau",
        "tool_name": "list_workbooks",
        "description": "List all Tableau workbooks on the server. Returns workbook names, IDs, project names, and creation dates.",
        "category": "tableau_validation"
    },
    {
        "server_name": "tableau",
        "tool_name": "get_workbook_details",
        "description": "Get detailed information about a specific workbook including all views/dashboards it contains.",
        "category": "tableau_validation"
    },
    {
        "server_name": "tableau",
        "tool_name": "publish_workbook",
        "description": "Publish or update a Tableau workbook (.twb or .twbx file) to the server.",
        "category": "publishing_deployment"
    },
    {
        "server_name": "tableau",
        "tool_name": "list_datasources",
        "description": "List all data sources on the Tableau server.",
        "category": "tableau_validation"
    },
    {
        "server_name": "tableau",
        "tool_name": "refresh_datasource",
        "description": "Trigger a refresh of a specific data source.",
        "category": "publishing_deployment"
    },
    {
        "server_name": "tableau",
        "tool_name": "download_workbook",
        "description": "Download a workbook file from Tableau Server.",
        "category": "publishing_deployment"
    },
]

TABLEAU_DESKTOP_TOOLS = [
    {
        "server_name": "tableau_desktop",
        "tool_name": "check_status",
        "description": "Check if Tableau Desktop is running and get workbook info.",
        "category": "tableau_validation"
    },
    {
        "server_name": "tableau_desktop",
        "tool_name": "take_screenshot",
        "description": "Take a screenshot of the Tableau Desktop window.",
        "category": "tableau_validation"
    },
    {
        "server_name": "tableau_desktop",
        "tool_name": "analyze_workbook",
        "description": "Analyze workbook XML structure for data sources and connections.",
        "category": "tableau_validation"
    },
    {
        "server_name": "tableau_desktop",
        "tool_name": "validate_connections",
        "description": "Validate all data connections in a workbook.",
        "category": "tableau_validation"
    },
]

# Sample tools for other servers (placeholders - you can customize these)
SERVICENOW_TOOLS = [
    {
        "server_name": "servicenow",
        "tool_name": "get_incidents",
        "description": "Retrieve incident records from ServiceNow.",
        "category": "snow_metrics"
    },
    {
        "server_name": "servicenow",
        "tool_name": "get_incident_metrics",
        "description": "Get metrics and statistics for incidents.",
        "category": "snow_metrics"
    },
]

JIRA_TOOLS = [
    {
        "server_name": "jira",
        "tool_name": "list_issues",
        "description": "List issues from Jira projects.",
        "category": "jira_breakfix"
    },
    {
        "server_name": "jira",
        "tool_name": "export_issues",
        "description": "Export Jira issues to a file.",
        "category": "jira_breakfix"
    },
]

LOOKER_TOOLS = [
    {
        "server_name": "looker",
        "tool_name": "list_dashboards",
        "description": "List all Looker dashboards.",
        "category": "executive_reporting"
    },
    {
        "server_name": "looker",
        "tool_name": "run_query",
        "description": "Execute a Looker query.",
        "category": "executive_reporting"
    },
]

PANDAS_TOOLS = [
    {
        "server_name": "pandas",
        "tool_name": "create_dataframe",
        "description": "Create a new pandas DataFrame.",
        "category": "data_analysis"
    },
    {
        "server_name": "pandas",
        "tool_name": "analyze_dataframe",
        "description": "Perform analysis on a DataFrame.",
        "category": "data_analysis"
    },
]


async def populate_all_tools():
    """Populate the database with all known tools"""
    db = TelemetryDB()
    
    # Initialize database
    print("Initializing database...")
    await db.initialize()
    
    # Combine all tools
    all_tools = (
        TABLEAU_TOOLS + 
        TABLEAU_DESKTOP_TOOLS + 
        SERVICENOW_TOOLS + 
        JIRA_TOOLS + 
        LOOKER_TOOLS + 
        PANDAS_TOOLS
    )
    
    print(f"\nRegistering {len(all_tools)} tools...")
    
    for tool in all_tools:
        await db.register_tool(
            server_name=tool["server_name"],
            tool_name=tool["tool_name"],
            description=tool["description"],
            category=tool["category"]
        )
        print(f"  ✓ {tool['server_name']}.{tool['tool_name']}")
    
    print(f"\n✅ Successfully registered {len(all_tools)} tools!")
    
    # Add some sample usage data for demonstration
    print("\nAdding sample usage data...")
    
    sample_usage = [
        ("tableau", "list_workbooks", 245.3, True),
        ("tableau", "list_workbooks", 198.7, True),
        ("tableau", "get_workbook_details", 532.1, True),
        ("tableau", "refresh_datasource", 12450.0, True),
        ("tableau", "publish_workbook", 8230.0, True),
        ("tableau", "publish_workbook", 9120.0, False, "Connection timeout"),
        ("tableau_desktop", "check_status", 102.3, True),
        ("servicenow", "get_incident_metrics", 1250.0, True),
        ("jira", "list_issues", 890.0, True),
    ]
    
    for usage in sample_usage:
        server, tool, duration, success = usage[:4]
        error = usage[4] if len(usage) > 4 else None
        
        await db.log_usage(
            server_name=server,
            tool_name=tool,
            duration_ms=duration,
            success=success,
            error_message=error
        )
    
    print(f"✅ Added {len(sample_usage)} sample usage records!")
    
    # Add sample satisfaction ratings
    print("\nAdding sample satisfaction ratings...")
    
    await db.add_satisfaction_rating("tableau", "list_workbooks", 5, "Very fast and reliable")
    await db.add_satisfaction_rating("tableau", "refresh_datasource", 4, "Works well but can be slow")
    await db.add_satisfaction_rating("tableau", "publish_workbook", 3, "Sometimes times out")
    
    print("✅ Added sample satisfaction ratings!")
    
    print("\n" + "="*60)
    print("Database setup complete!")
    print("="*60)
    print("\nYou can now use the endpoint-advisor MCP tools:")
    print("  - inventory_tools()")
    print("  - get_usage_stats()")
    print("  - analyze_gaps()")
    print("  - recommend_endpoints()")
    print("  - recommend_routing(task_description='...')")
    print("\nSee README.md for full documentation.")


if __name__ == "__main__":
    asyncio.run(populate_all_tools())
