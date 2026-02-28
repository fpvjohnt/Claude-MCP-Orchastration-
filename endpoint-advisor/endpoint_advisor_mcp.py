#!/usr/bin/env python3
"""
Endpoint Advisor MCP Server
Provides intelligent analysis and recommendations for MCP tool ecosystem
"""

import asyncio
import json
import os
from typing import Any, Dict, List
from datetime import datetime

from mcp.server import Server
from mcp.types import Tool, TextContent

from telemetry_db import TelemetryDB
from analyzer import EndpointAnalyzer
from recommender import EndpointRecommender


# Initialize MCP server
app = Server("endpoint-advisor-mcp")

# Load configuration
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.json")
with open(CONFIG_PATH, 'r') as f:
    CONFIG = json.load(f)

# Initialize database
db = TelemetryDB()


@app.list_tools()
async def list_tools() -> list[Tool]:
    """List available Endpoint Advisor tools"""
    return [
        Tool(
            name="inventory_tools",
            description="List all discovered MCP tools with metadata across all registered servers",
            inputSchema={
                "type": "object",
                "properties": {
                    "server_filter": {
                        "type": "string",
                        "description": "Optional server name to filter results (e.g., 'tableau', 'servicenow')"
                    },
                    "category_filter": {
                        "type": "string",
                        "description": "Optional category to filter results"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="log_tool_usage",
            description="Manually log a tool usage event for telemetry tracking",
            inputSchema={
                "type": "object",
                "properties": {
                    "server_name": {
                        "type": "string",
                        "description": "Name of the MCP server"
                    },
                    "tool_name": {
                        "type": "string",
                        "description": "Name of the tool that was used"
                    },
                    "duration_ms": {
                        "type": "number",
                        "description": "Duration in milliseconds"
                    },
                    "success": {
                        "type": "boolean",
                        "description": "Whether the tool call succeeded"
                    },
                    "error_message": {
                        "type": "string",
                        "description": "Error message if the call failed"
                    }
                },
                "required": ["server_name", "tool_name", "success"]
            }
        ),
        Tool(
            name="get_usage_stats",
            description="Query tool usage statistics for a specific server or tool over a time period",
            inputSchema={
                "type": "object",
                "properties": {
                    "server_name": {
                        "type": "string",
                        "description": "Server name to query (optional)"
                    },
                    "tool_name": {
                        "type": "string",
                        "description": "Tool name to query (optional)"
                    },
                    "days": {
                        "type": "integer",
                        "description": "Number of days to look back (default: 30)"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="analyze_gaps",
            description="Identify missing endpoints based on workflow taxonomy and CRUD patterns",
            inputSchema={
                "type": "object",
                "properties": {
                    "workflow": {
                        "type": "string",
                        "description": "Specific workflow to analyze (optional, analyzes all if not provided)"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="analyze_overlaps",
            description="Find duplicate or overlapping functionality across MCP servers",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        Tool(
            name="recommend_endpoints",
            description="Suggest new tools to build, ranked by ROI and priority",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of recommendations (default: 10)"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="recommend_routing",
            description="Given a task description, recommend the best existing tool to use",
            inputSchema={
                "type": "object",
                "properties": {
                    "task_description": {
                        "type": "string",
                        "description": "Natural language description of the task to accomplish"
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Number of recommendations to return (default: 5)"
                    }
                },
                "required": ["task_description"]
            }
        ),
        Tool(
            name="score_endpoint",
            description="Calculate ROI and reliability scores for a specific endpoint",
            inputSchema={
                "type": "object",
                "properties": {
                    "server_name": {
                        "type": "string",
                        "description": "MCP server name"
                    },
                    "tool_name": {
                        "type": "string",
                        "description": "Tool name"
                    },
                    "score_type": {
                        "type": "string",
                        "description": "Type of score to calculate: 'roi' or 'reliability' (default: 'roi')",
                        "enum": ["roi", "reliability"]
                    }
                },
                "required": ["server_name", "tool_name"]
            }
        ),
        Tool(
            name="export_report",
            description="Generate a comprehensive analysis report of the MCP ecosystem",
            inputSchema={
                "type": "object",
                "properties": {
                    "include_gaps": {
                        "type": "boolean",
                        "description": "Include gap analysis (default: true)"
                    },
                    "include_overlaps": {
                        "type": "boolean",
                        "description": "Include overlap analysis (default: true)"
                    },
                    "include_recommendations": {
                        "type": "boolean",
                        "description": "Include endpoint recommendations (default: true)"
                    },
                    "include_stats": {
                        "type": "boolean",
                        "description": "Include usage statistics (default: true)"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="configure_taxonomy",
            description="View or update workflow categories and mappings in the taxonomy",
            inputSchema={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "Action to perform: 'view' or 'update'",
                        "enum": ["view", "update"]
                    },
                    "workflow_name": {
                        "type": "string",
                        "description": "Workflow name to update (required for 'update' action)"
                    },
                    "config": {
                        "type": "string",
                        "description": "JSON string of workflow configuration (required for 'update' action)"
                    }
                },
                "required": ["action"]
            }
        )
    ]


@app.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    """Handle tool calls"""
    
    try:
        if name == "inventory_tools":
            return await handle_inventory_tools(arguments)
        elif name == "log_tool_usage":
            return await handle_log_tool_usage(arguments)
        elif name == "get_usage_stats":
            return await handle_get_usage_stats(arguments)
        elif name == "analyze_gaps":
            return await handle_analyze_gaps(arguments)
        elif name == "analyze_overlaps":
            return await handle_analyze_overlaps(arguments)
        elif name == "recommend_endpoints":
            return await handle_recommend_endpoints(arguments)
        elif name == "recommend_routing":
            return await handle_recommend_routing(arguments)
        elif name == "score_endpoint":
            return await handle_score_endpoint(arguments)
        elif name == "export_report":
            return await handle_export_report(arguments)
        elif name == "configure_taxonomy":
            return await handle_configure_taxonomy(arguments)
        else:
            return [TextContent(type="text", text=f"Unknown tool: {name}")]
    
    except Exception as e:
        return [TextContent(type="text", text=f"Error: {str(e)}")]


async def handle_inventory_tools(arguments: Dict) -> list[TextContent]:
    """Handle inventory_tools tool call"""
    server_filter = arguments.get("server_filter")
    category_filter = arguments.get("category_filter")
    
    # Get all registered tools from database
    all_tools = await db.get_all_tools()
    
    # Apply filters
    filtered_tools = all_tools
    if server_filter:
        filtered_tools = [t for t in filtered_tools if t['server_name'] == server_filter]
    if category_filter:
        filtered_tools = [t for t in filtered_tools if t.get('category') == category_filter]
    
    if not filtered_tools:
        return [TextContent(type="text", text="No tools found matching the criteria.")]
    
    # Format output
    result = f"📦 Found {len(filtered_tools)} tool(s)\n\n"
    
    # Group by server
    by_server = {}
    for tool in filtered_tools:
        server = tool['server_name']
        if server not in by_server:
            by_server[server] = []
        by_server[server].append(tool)
    
    for server, tools in by_server.items():
        result += f"## {server} ({len(tools)} tools)\n\n"
        for tool in tools:
            result += f"### {tool['tool_name']}\n"
            if tool.get('description'):
                result += f"  - Description: {tool['description']}\n"
            if tool.get('category'):
                result += f"  - Category: {tool['category']}\n"
            result += f"  - Last Updated: {tool['updated_at']}\n\n"
    
    return [TextContent(type="text", text=result)]


async def handle_log_tool_usage(arguments: Dict) -> list[TextContent]:
    """Handle log_tool_usage tool call"""
    server_name = arguments.get("server_name")
    tool_name = arguments.get("tool_name")
    duration_ms = arguments.get("duration_ms")
    success = arguments.get("success", True)
    error_message = arguments.get("error_message")
    
    await db.log_usage(
        server_name=server_name,
        tool_name=tool_name,
        duration_ms=duration_ms,
        success=success,
        error_message=error_message
    )
    
    status = "✅ Success" if success else "❌ Failed"
    return [TextContent(
        type="text",
        text=f"{status} - Logged usage for {server_name}.{tool_name}"
    )]


async def handle_get_usage_stats(arguments: Dict) -> list[TextContent]:
    """Handle get_usage_stats tool call"""
    server_name = arguments.get("server_name")
    tool_name = arguments.get("tool_name")
    days = arguments.get("days", 30)
    
    stats = await db.get_usage_stats(
        server_name=server_name,
        tool_name=tool_name,
        days=days
    )
    
    # Format output
    scope = f"{server_name}.{tool_name}" if server_name and tool_name else \
            server_name or "All Tools"
    
    result = f"📊 Usage Statistics for {scope} (Last {days} days)\n\n"
    result += f"Total Calls: {stats['total_calls']}\n"
    result += f"Successful: {stats['successful_calls']} ({stats['success_rate']:.1%})\n"
    result += f"Failed: {stats['failed_calls']} ({stats['error_rate']:.1%})\n\n"
    
    if stats['avg_duration_ms']:
        result += f"Average Duration: {stats['avg_duration_ms']:.1f}ms\n"
        result += f"Min Duration: {stats['min_duration_ms']:.1f}ms\n"
        result += f"Max Duration: {stats['max_duration_ms']:.1f}ms\n\n"
    
    # Get top tools
    top_tools = await db.get_top_tools(limit=10, days=days)
    if top_tools and not (server_name and tool_name):
        result += "## Top Tools by Usage\n\n"
        for i, tool in enumerate(top_tools, 1):
            result += f"{i}. {tool['server_name']}.{tool['tool_name']}\n"
            result += f"   - Calls: {tool['usage_count']}\n"
            result += f"   - Success Rate: {tool['success_rate']:.1%}\n"
            result += f"   - Avg Duration: {tool['avg_duration']:.1f}ms\n\n"
    
    return [TextContent(type="text", text=result)]


async def handle_analyze_gaps(arguments: Dict) -> list[TextContent]:
    """Handle analyze_gaps tool call"""
    workflow_filter = arguments.get("workflow")
    
    # Get tools and create analyzer
    all_tools = await db.get_all_tools()
    
    taxonomy = CONFIG['workflow_taxonomy']
    if workflow_filter:
        if workflow_filter not in taxonomy:
            return [TextContent(type="text", text=f"Workflow '{workflow_filter}' not found in taxonomy")]
        taxonomy = {workflow_filter: taxonomy[workflow_filter]}
    
    analyzer = EndpointAnalyzer(all_tools)
    gaps = analyzer.analyze_gaps(taxonomy)
    
    if not gaps:
        return [TextContent(type="text", text="✅ No gaps found! Your MCP ecosystem is well-covered.")]
    
    # Format output
    result = f"🔍 Gap Analysis - Found {len(gaps)} gap(s)\n\n"
    
    for i, gap in enumerate(gaps, 1):
        severity_emoji = "🔴" if gap['severity'] == 'high' else "🟡"
        result += f"{i}. {severity_emoji} {gap['workflow']} ({gap['server']})\n"
        result += f"   - Missing Operations: {', '.join(gap['missing_operations'])}\n"
        result += f"   - Existing Operations: {', '.join(gap['existing_operations'])}\n"
        result += f"   - Severity: {gap['severity']}\n"
        if gap.get('type') == 'incomplete_crud':
            result += f"   - Type: Incomplete CRUD pattern for {gap.get('resource', 'resource')}\n"
        result += "\n"
    
    return [TextContent(type="text", text=result)]


async def handle_analyze_overlaps(arguments: Dict) -> list[TextContent]:
    """Handle analyze_overlaps tool call"""
    all_tools = await db.get_all_tools()
    
    analyzer = EndpointAnalyzer(all_tools)
    overlaps = analyzer.analyze_overlaps()
    
    if not overlaps:
        return [TextContent(type="text", text="✅ No overlaps found! All tools are unique.")]
    
    # Format output
    result = f"🔄 Overlap Analysis - Found {len(overlaps)} overlap(s)\n\n"
    
    for i, overlap in enumerate(overlaps, 1):
        result += f"{i}. {overlap['signature']} ({overlap['duplicate_count']} duplicates)\n"
        for tool in overlap['tools']:
            result += f"   - {tool['server']}.{tool['tool']}\n"
            if tool['description']:
                result += f"     {tool['description'][:80]}...\n"
        result += f"   💡 {overlap['recommendation']}\n\n"
    
    return [TextContent(type="text", text=result)]


async def handle_recommend_endpoints(arguments: Dict) -> list[TextContent]:
    """Handle recommend_endpoints tool call"""
    limit = arguments.get("limit", 10)
    
    # Get tools and perform gap analysis
    all_tools = await db.get_all_tools()
    taxonomy = CONFIG['workflow_taxonomy']
    
    analyzer = EndpointAnalyzer(all_tools)
    gaps = analyzer.analyze_gaps(taxonomy)
    
    # Generate recommendations
    recommender = EndpointRecommender(all_tools, taxonomy=taxonomy)
    recommendations = recommender.recommend_new_endpoints(gaps, limit=limit)
    
    if not recommendations:
        return [TextContent(type="text", text="No new endpoints recommended at this time.")]
    
    # Format output
    result = f"💡 Top {len(recommendations)} Endpoint Recommendations\n\n"
    
    for i, rec in enumerate(recommendations, 1):
        priority_emoji = {
            'critical': '🔴',
            'high': '🟠', 
            'medium': '🟡',
            'low': '🟢'
        }.get(rec['priority'], '⚪')
        
        result += f"{i}. {priority_emoji} {rec['recommended_tool']} ({rec['server']})\n"
        result += f"   - Description: {rec['description']}\n"
        result += f"   - Rationale: {rec['rationale']}\n"
        result += f"   - Priority: {rec['priority']} (Score: {rec['priority_score']:.1f})\n"
        result += f"   - Estimated ROI: {rec['estimated_roi']:.1f}\n\n"
    
    return [TextContent(type="text", text=result)]


async def handle_recommend_routing(arguments: Dict) -> list[TextContent]:
    """Handle recommend_routing tool call"""
    task_description = arguments.get("task_description")
    top_k = arguments.get("top_k", 5)
    
    # Get tools and usage stats
    all_tools = await db.get_all_tools()
    
    # Build usage stats dict
    usage_stats = {}
    for tool in all_tools:
        stats = await db.get_usage_stats(
            server_name=tool['server_name'],
            tool_name=tool['tool_name'],
            days=30
        )
        key = f"{tool['server_name']}.{tool['tool_name']}"
        usage_stats[key] = stats
    
    # Get recommendations
    recommender = EndpointRecommender(all_tools, usage_stats=usage_stats)
    recommendations = recommender.recommend_tool_for_task(task_description, top_k=top_k)
    
    if not recommendations:
        return [TextContent(
            type="text",
            text=f"No suitable tools found for task: '{task_description}'"
        )]
    
    # Format output
    result = f"🎯 Routing Recommendations for: \"{task_description}\"\n\n"
    
    for i, rec in enumerate(recommendations, 1):
        result += f"{i}. {rec['server']}.{rec['tool']} (Score: {rec['relevance_score']:.1f})\n"
        if rec['description']:
            result += f"   - {rec['description']}\n"
        result += f"   - Success Rate: {rec['success_rate']:.1%}\n"
        result += f"   - Avg Duration: {rec['avg_duration_ms']:.0f}ms\n"
        result += f"   - Usage Count: {rec['usage_count']}\n\n"
    
    return [TextContent(type="text", text=result)]


async def handle_score_endpoint(arguments: Dict) -> list[TextContent]:
    """Handle score_endpoint tool call"""
    server_name = arguments.get("server_name")
    tool_name = arguments.get("tool_name")
    score_type = arguments.get("score_type", "roi")
    
    # Get tool and usage stats
    all_tools = await db.get_all_tools()
    tool = next((t for t in all_tools 
                 if t['server_name'] == server_name and t['tool_name'] == tool_name), None)
    
    if not tool:
        return [TextContent(
            type="text",
            text=f"Tool not found: {server_name}.{tool_name}"
        )]
    
    stats = await db.get_usage_stats(
        server_name=server_name,
        tool_name=tool_name,
        days=30
    )
    
    # Calculate score
    analyzer = EndpointAnalyzer(all_tools)
    
    if score_type == "roi":
        satisfaction = await db.get_avg_satisfaction(server_name, tool_name)
        score = analyzer.score_endpoint_roi(
            server_name, tool_name, stats, satisfaction
        )
    else:
        score = analyzer.score_endpoint_reliability(
            server_name, tool_name, stats
        )
    
    # Format output
    result = f"📈 {score_type.upper()} Score for {server_name}.{tool_name}\n\n"
    result += f"Score: {score:.1f}/100\n\n"
    result += "Metrics:\n"
    result += f"- Total Calls: {stats['total_calls']}\n"
    result += f"- Success Rate: {stats['success_rate']:.1%}\n"
    result += f"- Error Rate: {stats['error_rate']:.1%}\n"
    if stats['avg_duration_ms']:
        result += f"- Avg Duration: {stats['avg_duration_ms']:.1f}ms\n"
    
    if score_type == "roi":
        satisfaction = await db.get_avg_satisfaction(server_name, tool_name)
        result += f"- User Satisfaction: {satisfaction:.1f}/5.0\n"
    
    return [TextContent(type="text", text=result)]


async def handle_export_report(arguments: Dict) -> list[TextContent]:
    """Handle export_report tool call"""
    include_gaps = arguments.get("include_gaps", True)
    include_overlaps = arguments.get("include_overlaps", True)
    include_recommendations = arguments.get("include_recommendations", True)
    include_stats = arguments.get("include_stats", True)
    
    # Get tools
    all_tools = await db.get_all_tools()
    
    # Initialize analyzers
    analyzer = EndpointAnalyzer(all_tools)
    recommender = EndpointRecommender(all_tools, taxonomy=CONFIG['workflow_taxonomy'])
    
    # Build report
    report = f"# MCP Endpoint Advisor Report\n"
    report += f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
    
    # Summary
    summary = analyzer.generate_summary_report()
    report += f"## Executive Summary\n\n"
    report += f"- Total Tools: {summary['total_tools']}\n"
    report += f"- Servers: {len(summary['servers'])}\n"
    report += f"- Categories: {len(summary['categories'])}\n\n"
    
    for server, count in summary['tools_per_server'].items():
        report += f"- {server}: {count} tools\n"
    report += "\n"
    
    # Usage stats
    if include_stats:
        report += "## Usage Statistics (Last 30 Days)\n\n"
        top_tools = await db.get_top_tools(limit=5, days=30)
        if top_tools:
            report += "### Top 5 Tools\n\n"
            for i, tool in enumerate(top_tools, 1):
                report += f"{i}. {tool['server_name']}.{tool['tool_name']}\n"
                report += f"   - Calls: {tool['usage_count']}\n"
                report += f"   - Success: {tool['success_rate']:.1%}\n\n"
        
        error_patterns = await db.get_error_patterns(days=30)
        if error_patterns:
            report += "### Top Error Patterns\n\n"
            for err in error_patterns[:5]:
                report += f"- {err['server_name']}.{err['tool_name']}\n"
                report += f"  Error: {err['error_message'][:100]}\n"
                report += f"  Count: {err['error_count']}\n\n"
    
    # Gap analysis
    if include_gaps:
        gaps = analyzer.analyze_gaps(CONFIG['workflow_taxonomy'])
        report += f"## Gap Analysis\n\n"
        report += f"Found {len(gaps)} gap(s)\n\n"
        for gap in gaps:
            report += f"- {gap['workflow']}: Missing {', '.join(gap['missing_operations'])}\n"
    
    # Overlap analysis
    if include_overlaps:
        overlaps = analyzer.analyze_overlaps()
        report += f"\n## Overlap Analysis\n\n"
        report += f"Found {len(overlaps)} overlap(s)\n\n"
        for overlap in overlaps:
            report += f"- {overlap['signature']}: {overlap['duplicate_count']} tools\n"
    
    # Recommendations
    if include_recommendations:
        gaps = analyzer.analyze_gaps(CONFIG['workflow_taxonomy'])
        recommendations = recommender.recommend_new_endpoints(gaps, limit=5)
        report += f"\n## Top Recommendations\n\n"
        for i, rec in enumerate(recommendations, 1):
            report += f"{i}. {rec['recommended_tool']} ({rec['priority']})\n"
            report += f"   {rec['description']}\n\n"
    
    return [TextContent(type="text", text=report)]


async def handle_configure_taxonomy(arguments: Dict) -> list[TextContent]:
    """Handle configure_taxonomy tool call"""
    action = arguments.get("action")
    
    if action == "view":
        taxonomy = CONFIG['workflow_taxonomy']
        result = "📋 Workflow Taxonomy Configuration\n\n"
        
        for workflow, config in taxonomy.items():
            result += f"## {workflow}\n"
            result += f"Description: {config['description']}\n"
            result += f"Server: {config['server']}\n"
            result += f"Operations: {', '.join(config['operations'])}\n"
            result += f"Resources: {', '.join(config.get('resources', []))}\n"
            result += f"Priority: {config['priority']}\n\n"
        
        return [TextContent(type="text", text=result)]
    
    elif action == "update":
        workflow_name = arguments.get("workflow_name")
        config_str = arguments.get("config")
        
        if not workflow_name or not config_str:
            return [TextContent(
                type="text",
                text="Error: workflow_name and config are required for update action"
            )]
        
        try:
            new_config = json.loads(config_str)
            CONFIG['workflow_taxonomy'][workflow_name] = new_config
            
            # Save to file
            with open(CONFIG_PATH, 'w') as f:
                json.dump(CONFIG, f, indent=2)
            
            return [TextContent(
                type="text",
                text=f"✅ Updated workflow '{workflow_name}' in taxonomy"
            )]
        except json.JSONDecodeError as e:
            return [TextContent(
                type="text",
                text=f"Error: Invalid JSON config - {str(e)}"
            )]
    
    return [TextContent(type="text", text="Invalid action")]


async def main():
    """Run the MCP server"""
    from mcp.server.stdio import stdio_server
    
    # Initialize database
    await db.initialize()
    
    # Register tools from config
    for server_key, server_config in CONFIG['mcp_servers'].items():
        # This is a placeholder - in production, you'd dynamically discover tools
        # For now, register from known servers
        pass
    
    async with stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options()
        )


if __name__ == "__main__":
    asyncio.run(main())
