# MCP Services Overview

## Total MCP Servers: 10

All servers are configured, connected, and working together as a unified data analytics ecosystem.

---

## 1. SQL MCP
**Location:** `/Users/nrjs/mcp-servers/sql_mcp_client.py`  
**Remote API:** `http://10.16.15.179:8787`  
**Purpose:** SQL Server database access via REST API

### Tools:
- `list_tables` - List all tables in database
- `execute_query` - Run SQL queries
- `get_table_info` - Get table schema information

### Use Cases:
- Extract data from SQL Server
- Query ServiceNow incident data
- Database schema inspection

---

## 2. Pandas MCP
**Location:** `/Users/nrjs/mcp-servers/pandas-mcp/`  
**Purpose:** Data analysis, transformation, and visualization with Python Pandas

### Tools:
- `read_metadata_tool` - Read Excel/CSV metadata
- `run_pandas_code_tool` - Execute pandas code
- `interpret_column_data` - Analyze column values
- `generate_chartjs_tool` - Create visualizations

### Use Cases:
- Data cleaning and transformation
- Statistical analysis
- Data merging and aggregation
- Chart generation

---

## 3. R MCP
**Location:** `/Users/nrjs/mcp-servers/r-mcp/`  
**Purpose:** Statistical computing and modeling with R

### Tools:
- `execute_r_code_tool` - Run R code
- `list_r_packages` - List installed R packages
- `install_r_package_tool` - Install CRAN packages
- `check_r_version` - Check R version

### Use Cases:
- Statistical modeling (regression, ANOVA)
- Hypothesis testing
- Advanced statistical visualization
- Time series analysis

---

## 4. Tableau Server MCP
**Location:** `/Users/nrjs/mcp-servers/tableau/tableau_mcp_server.py`  
**Server:** `https://tableau.nordstrom.com`  
**Purpose:** Tableau Server workbook management

### Tools:
- `list_workbooks` - List all workbooks
- `list_datasources` - List data sources
- `get_workbook_details` - Get workbook info
- `download_workbook` - Download workbooks
- `publish_workbook` - Publish/update workbooks
- `refresh_datasource` - Refresh data sources

### Use Cases:
- Workbook deployment
- Data source management
- Automated publishing

---

## 5. Tableau Desktop MCP
**Location:** `/Users/nrjs/mcp-servers/tableau/tableau_desktop_mcp.py`  
**Purpose:** Tableau Desktop automation and UI control

### Tools:
- `check_tableau_status` - Check if running
- `launch_tableau` - Launch application
- `get_workbook_info` - Get current workbook
- `inspect_ui` - Inspect UI elements
- `take_screenshot` - Capture screenshots
- `analyze_screen` - Screenshot + analysis
- `open_workbook` - Open workbook files
- `quit_tableau` - Close application

### Use Cases:
- Workbook creation/modification
- UI automation
- Visual debugging

---

## 6. Excel MCP
**Location:** `/Users/nrjs/mcp-servers/excel-mcp/`  
**Files Path:** `/Users/nrjs/Desktop`  
**Purpose:** Excel file operations

### Tools:
- Read Excel files
- Write Excel files
- Format spreadsheets
- Manage workbooks

### Use Cases:
- Data export to Excel
- Excel report generation
- Spreadsheet automation

---

## 7. Jira MCP (JiraPull)
**Location:** `/Users/nrjs/Desktop/JiraPull/`  
**Purpose:** Jira issue tracking and project management

### Tools:
- Issue creation
- Issue updates
- Project management
- Ticket tracking

### Use Cases:
- Track work items
- Create tickets from analysis
- Project coordination

---

## 8. Looker MCP
**Location:** `/Users/nrjs/Desktop/LookerMCP/`  
**Purpose:** Looker analytics platform integration

### Tools:
- Dashboard creation
- Data exploration
- Report generation

### Use Cases:
- Business intelligence dashboards
- Interactive data exploration

---

## 9. Endpoint Advisor MCP
**Location:** `/Users/nrjs/mcp-servers/endpoint-advisor/`  
**Purpose:** Endpoint and workflow management

### Tools:
- Workflow orchestration
- Endpoint monitoring
- Tool inventory

### Use Cases:
- Manage MCP endpoints
- Workflow coordination
- Service discovery

---

## 10. Orchestrator MCP (NEW!)
**Location:** `/Users/nrjs/mcp-servers/orchestrator/`  
**Purpose:** Coordinate workflows across ALL MCP services

### Tools:
- `create_workflow_plan` - Design multi-service workflows
- `sql_to_pandas_workflow` - SQL → Pandas → Export
- `sql_to_r_workflow` - SQL → R → Visualize
- `pandas_to_tableau_workflow` - Data → Transform → Dashboard
- `list_available_services` - Show all MCP capabilities

### Use Cases:
- **End-to-end analytics pipelines**
- **Cross-service data workflows**
- **Automated reporting**

---

## Common Workflow Patterns

### 1. SQL → Pandas → Excel
**Extract data, analyze it, export to spreadsheet**
```
1. SQL MCP: execute_query
2. Pandas MCP: run_pandas_code_tool
3. Excel MCP: export to spreadsheet
```

### 2. SQL → R → Tableau
**Query data, run statistical model, visualize**
```
1. SQL MCP: execute_query
2. R MCP: execute_r_code_tool (regression/modeling)
3. Tableau Desktop: create_visualization
```

### 3. Excel → Pandas → Tableau
**Load file, transform data, create dashboard**
```
1. Pandas MCP: read_metadata_tool
2. Pandas MCP: run_pandas_code_tool (transformations)
3. Tableau Desktop: open_workbook
```

### 4. Full Analytics Pipeline
**SQL → Pandas → R → Tableau → Jira**
```
1. SQL MCP: Extract data
2. Pandas MCP: Clean and prepare
3. R MCP: Statistical analysis
4. Tableau: Create visualizations
5. Jira MCP: Track project
```

---

## How They Work Together

The **Orchestrator MCP** acts as a coordinator that helps you:

1. **Plan workflows** across multiple services
2. **Chain operations** (output of one → input to next)
3. **Automate pipelines** that span SQL, Python, R, and Tableau
4. **Track everything** in Jira

### Example Unified Workflow:

**Goal:** Analyze incident trends and create dashboard

```
Orchestrator → SQL → Pandas → R → Tableau → Jira
     ↓           ↓       ↓      ↓       ↓       ↓
   Plan     Extract  Clean  Model  Visualize Track
```

**Steps:**
1. Use Orchestrator to create workflow plan
2. SQL MCP extracts incident data
3. Pandas MCP cleans and aggregates
4. R MCP performs trend analysis
5. Tableau creates interactive dashboard
6. Jira MCP tracks the project

---

## Configuration File
Location: `~/Library/Application Support/Claude/claude_desktop_config.json`

All 10 servers are configured and auto-start with Claude Desktop.

---

## Testing Status

✅ **All 10 servers are connected and operational**

Last verified: 2026-02-01 01:42 UTC

### Logs Location:
`~/Library/Logs/Claude/mcp-server-*.log`

---

## Quick Reference

| Service | Best For | Output Types |
|---------|----------|--------------|
| SQL | Data extraction | Tables, query results |
| Pandas | Data transformation | DataFrames, charts |
| R | Statistical analysis | Models, plots |
| Tableau | Dashboards | Interactive viz |
| Excel | Reports | Spreadsheets |
| Jira | Project tracking | Tickets |
| Looker | BI dashboards | Reports |
| Orchestrator | Workflow coordination | Multi-step pipelines |

---

## Getting Started

To use the unified ecosystem, simply ask Claude to:
- "Query SQL, analyze with pandas, and create a Tableau dashboard"
- "Use the orchestrator to plan a workflow for incident analysis"
- "Extract data from SQL, run regression in R, and export to Excel"

The orchestrator will automatically coordinate the appropriate services!
