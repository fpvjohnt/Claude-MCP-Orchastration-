# Endpoint Advisor MCP

An intelligent MCP server that analyzes your MCP tool ecosystem, tracks usage patterns, identifies gaps and overlaps, and recommends optimal tools and new endpoints to build.

## Overview

The Endpoint Advisor MCP acts as a "meta-MCP" that helps you manage and optimize your collection of MCP servers. It provides:

- **Tool Inventory**: Centralized registry of all your MCP tools
- **Usage Telemetry**: Track which tools are used, how often, success rates, and performance
- **Gap Analysis**: Identify missing endpoints based on workflow patterns and CRUD completeness
- **Overlap Detection**: Find duplicate functionality across different MCPs
- **Smart Routing**: Recommend the best tool for a given task based on historical data
- **Endpoint Recommendations**: Data-driven suggestions for new tools to build
- **ROI & Reliability Scoring**: Quantify the value and reliability of each endpoint

## Features

### 1. Tool Inventory Management
Track all tools across your MCP ecosystem:
- Tableau Server & Desktop (workbooks, data sources, dashboards)
- ServiceNow (incidents, metrics)
- Jira (issues, sprints)
- Looker (reports, queries)
- Pandas (data analysis)

### 2. Telemetry & Analytics
Collect usage data including:
- Call frequency
- Success/failure rates
- Latency metrics
- Error patterns
- User satisfaction ratings

### 3. Intelligent Analysis
- **Gap Analysis**: Detect missing CRUD operations, incomplete workflows
- **Overlap Detection**: Find duplicate tools that could be consolidated
- **Pattern Recognition**: Identify common usage patterns and bottlenecks

### 4. Smart Recommendations
- **Routing**: "I need to refresh a Tableau data source" → Recommends `tableau.refresh_datasource`
- **New Endpoints**: Suggests high-ROI tools to build next based on gaps
- **Consolidation**: Recommends which overlapping tools to keep/deprecate

## Installation

```bash
cd /Users/nrjs/mcp-servers/endpoint-advisor
pip install -r requirements.txt
```

## Configuration

### 1. Update `config.json`
Register your MCP servers and define workflow taxonomies:

```json
{
  "mcp_servers": {
    "tableau": {
      "name": "Tableau",
      "path": "/Users/nrjs/mcp-servers/tableau",
      "primary_resources": ["workbook", "datasource", "dashboard"]
    }
  },
  "workflow_taxonomy": {
    "tableau_validation": {
      "description": "Validate Tableau workbooks",
      "server": "tableau",
      "operations": ["list", "get", "analyze", "validate"],
      "priority": "high"
    }
  }
}
```

### 2. Add to Warp Configuration
Merge `warp_config.json` into your Warp settings or use directly:

```bash
# Copy the server config
cat warp_config.json
```

## Usage

### Available Tools

#### 1. `inventory_tools`
List all registered MCP tools with metadata.

```python
# List all tools
inventory_tools()

# Filter by server
inventory_tools(server_filter="tableau")

# Filter by category
inventory_tools(category_filter="tableau_validation")
```

#### 2. `log_tool_usage`
Manually log tool usage for telemetry.

```python
log_tool_usage(
    server_name="tableau",
    tool_name="list_workbooks",
    duration_ms=245.6,
    success=True
)
```

#### 3. `get_usage_stats`
Query usage statistics.

```python
# All tools, last 30 days
get_usage_stats()

# Specific tool
get_usage_stats(
    server_name="tableau",
    tool_name="refresh_datasource",
    days=30
)
```

#### 4. `analyze_gaps`
Identify missing endpoints.

```python
# Analyze all workflows
analyze_gaps()

# Analyze specific workflow
analyze_gaps(workflow="tableau_validation")
```

#### 5. `analyze_overlaps`
Find duplicate functionality.

```python
analyze_overlaps()
```

#### 6. `recommend_endpoints`
Get recommendations for new tools to build.

```python
recommend_endpoints(limit=10)
```

#### 7. `recommend_routing`
Find the best tool for a task.

```python
recommend_routing(
    task_description="download a Tableau workbook",
    top_k=3
)
```

#### 8. `score_endpoint`
Calculate ROI or reliability scores.

```python
score_endpoint(
    server_name="tableau",
    tool_name="publish_workbook",
    score_type="roi"  # or "reliability"
)
```

#### 9. `export_report`
Generate comprehensive analysis report.

```python
export_report(
    include_gaps=True,
    include_overlaps=True,
    include_recommendations=True,
    include_stats=True
)
```

#### 10. `configure_taxonomy`
View or update workflow taxonomy.

```python
# View current taxonomy
configure_taxonomy(action="view")

# Update a workflow
configure_taxonomy(
    action="update",
    workflow_name="new_workflow",
    config='{"description": "...", "server": "tableau", "operations": ["list", "get"]}'
)
```

## Workflow Taxonomy

The taxonomy defines expected operations for each workflow category:

### Tableau Validation
- **Operations**: list, get, analyze, validate
- **Resources**: workbook, datasource, connection
- **Priority**: High

### SNOW Metrics
- **Operations**: list, get, create, update, analyze
- **Resources**: incident, metric
- **Priority**: High

### Jira Break/Fix
- **Operations**: list, get, create, update, download
- **Resources**: issue, sprint
- **Priority**: Medium

### Executive Reporting
- **Operations**: list, get, create, download
- **Resources**: report, dashboard
- **Priority**: High

### Data Analysis
- **Operations**: create, update, analyze
- **Resources**: dataframe
- **Priority**: Medium

### Publishing/Deployment
- **Operations**: create, update, upload, refresh
- **Resources**: workbook, datasource
- **Priority**: Medium

## Scoring Algorithms

### ROI Score (0-100)
```
ROI = (usage_frequency × success_rate × satisfaction) / (latency + error_rate + 0.1)
```

Factors:
- **Usage Frequency**: How often the tool is called
- **Success Rate**: Percentage of successful calls
- **Satisfaction**: User ratings (1-5 scale)
- **Latency**: Average response time
- **Error Rate**: Percentage of failed calls

### Reliability Score (0-100)
```
Reliability = (successful_calls / total_calls) × (1 - timeout_rate) × uptime
```

Factors:
- **Success Rate**: Percentage of successful calls
- **Timeout Rate**: Percentage of calls that timeout
- **Uptime**: Service availability percentage

## Database Schema

The MCP uses SQLite for telemetry storage:

### Tables
- **tool_registry**: Registered MCP tools
- **tool_usage**: Usage event logs
- **satisfaction_ratings**: User feedback
- **recommendations**: Generated endpoint suggestions

### Data Retention
- Default: 90 days
- Configurable via `telemetry_settings.retention_days`

## Example Workflows

### 1. Initial Setup
```python
# Register tools from your Tableau MCP
# (This would be automated via discovery in production)

# Manually register a tool
db.register_tool(
    server_name="tableau",
    tool_name="list_workbooks",
    description="List all workbooks on Tableau Server",
    category="tableau_validation"
)
```

### 2. Track Usage
```python
# After calling a tool, log it
log_tool_usage(
    server_name="tableau",
    tool_name="list_workbooks",
    duration_ms=320.5,
    success=True
)
```

### 3. Weekly Analysis
```python
# Check gaps in your MCP ecosystem
gaps = analyze_gaps()

# Get recommendations for new endpoints
recommendations = recommend_endpoints(limit=5)

# Generate comprehensive report
report = export_report()
```

### 4. Task Routing
```python
# User asks: "How do I refresh my Tableau data?"
routing = recommend_routing(
    task_description="refresh tableau data source"
)
# Returns: tableau.refresh_datasource
```

## Integration Examples

### With Tableau MCP
```python
# After discovering Tableau tools
for tool in tableau_tools:
    await db.register_tool(
        server_name="tableau",
        tool_name=tool.name,
        description=tool.description,
        category="tableau_operations"
    )
```

### With ServiceNow MCP
```python
# Log incident queries
await db.log_usage(
    server_name="servicenow",
    tool_name="get_incident_metrics",
    duration_ms=1250,
    success=True
)
```

## Roadmap

- [ ] Auto-discovery of MCP tools via introspection
- [ ] Real-time telemetry streaming
- [ ] Machine learning for better routing recommendations
- [ ] Visual dashboard for analytics
- [ ] Cost tracking per endpoint
- [ ] A/B testing framework for tools
- [ ] Integration with existing observability platforms

## Architecture

```
endpoint-advisor/
├── endpoint_advisor_mcp.py   # Main MCP server
├── telemetry_db.py           # Database operations
├── analyzer.py               # Gap/overlap/scoring analysis
├── recommender.py            # Routing & recommendations
├── config.json               # Tool registry & taxonomy
├── schema.sql                # Database schema
├── requirements.txt          # Python dependencies
├── warp_config.json          # Warp integration
└── README.md                 # This file
```

## Contributing

To extend the taxonomy or add new analysis algorithms:

1. Update `config.json` with new workflow definitions
2. Add analysis logic to `analyzer.py`
3. Update recommendation algorithms in `recommender.py`
4. Register new tools in the database

## Support

For issues or questions:
- Check the database: `sqlite3 telemetry.db`
- Review logs in the MCP output
- Verify configuration in `config.json`

## License

Internal use only.
