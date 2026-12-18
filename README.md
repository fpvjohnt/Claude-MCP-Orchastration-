# Claude Desktop MCP orchestration

A collection of Python services that connect Claude Desktop to operational data and analytics tools through the Model Context Protocol (MCP). The orchestrator coordinates multi-step workflows across SQL, Jira, pandas, R and reporting tools.

**[Service overview](MCP_SERVICES_OVERVIEW.md) · [Setup instructions](MCP_SETUP.md) · [Orchestrator code](orchestrator/)**

For example, a SQL query can feed a pandas analysis and then an Excel export. The service boundaries let each stage be configured separately. Live integrations require access to the corresponding data sources.

## Architecture

```
Claude Desktop (stdio)
    ├── orchestrator          ← coordinates all services below
    ├── sql-mcp               ← ServiceNow SQL via REST API
    ├── nvrcam-mcp            ← NVR/Camera SQL via REST API
    ├── victor-db-mcp         ← Direct SQL Server (multi-server)
    ├── jirapull-mcp          ← Jira ticket integration
    ├── pandas-mcp            ← Data analysis & charting
    ├── r-mcp                 ← R statistical computing
    ├── scala-spark-mcp       ← Apache Spark processing
    ├── data-validation-mcp   ← Data quality & reconciliation
    ├── tableau-mcp           ← Tableau Server integration
    ├── tableau-desktop       ← Tableau Desktop automation
    ├── looker-mcp            ← Looker Studio support
    ├── excel-mcp             ← Excel read/write
    ├── endpoint-advisor      ← Workflow guidance
    └── video-stream-mcp      ← Camera snapshot capture
```

All servers use **stdio transport** (required by Claude Desktop). Servers that need remote data (sql-mcp, nvrcam-mcp) communicate with FastAPI REST APIs running on backend VMs.

## Quick Start

### Prerequisites
- Python 3.10+
- Claude Desktop
- Git

### 1. Clone the repo
```bash
git clone https://github.com/fpvjohnt/Claude-MCP-Orchastration-.git
cd Claude-MCP-Orchastration-
```

### 2. Create a virtual environment
```bash
python3 -m venv venv
source venv/bin/activate      # Mac/Linux
# venv\Scripts\activate       # Windows

pip install -r requirements.txt
```

Or create per-service venvs if you prefer isolation (see each subfolder's `requirements.txt`).

### 3. Configure Claude Desktop

Copy the example config and edit paths:

**Mac:** `~/Library/Application Support/Claude/claude_desktop_config.json`
**Windows:** `%APPDATA%\Claude\claude_desktop_config.json`

See `claude_desktop_config.example.json` for the full template. Replace:
- `<PYTHON_PATH>` → your venv Python path
- `<REPO_PATH>` → where you cloned this repo

**Mac example:**
```json
"sql": {
  "command": "/path/to/venv/bin/python",
  "args": ["/path/to/Claude-MCP-Orchastration-/sql-mcp/sql_mcp_client.py"],
  "env": {}
}
```

**Windows example:**
```json
"sql": {
  "command": "C:\\path\\to\\venv\\Scripts\\python.exe",
  "args": ["C:\\path\\to\\Claude-MCP-Orchastration-\\sql-mcp\\sql_mcp_client.py"],
  "env": {}
}
```

### 4. Restart Claude Desktop

After saving the config, restart Claude Desktop. The MCP servers will appear in the tools menu.

## MCP Servers

### Data Extraction
| Server | Description | Key Tools |
|--------|-------------|-----------|
| **sql-mcp** | ServiceNow SQL via FastAPI REST bridge | `execute_query`, `list_tables`, `get_table_info`, `export_query_csv` |
| **nvrcam-mcp** | NVR/Camera data via ACVSCore REST API | `get_offline_cameras`, `get_cameras_by_store`, `execute_query` |
| **victor-db-mcp** | Direct SQL Server queries (multi-server) | `execute_query`, `list_databases`, `list_tables` |
| **jirapull-mcp** | Jira ticket pull and analysis | `pull_tickets`, `get_ticket`, `query_open_tickets` |

### Data Processing
| Server | Description | Key Tools |
|--------|-------------|-----------|
| **pandas-mcp** | Pandas data wrangling and charts | `run_pandas_code_tool`, `generate_chartjs_tool` |
| **r-mcp** | R statistical computing | `execute_r_code_tool`, `install_r_package_tool` |
| **scala-spark-mcp** | Apache Spark for large datasets | `execute_spark_code`, `spark_sql` |
| **data-validation-mcp** | Data quality and reconciliation | Integrity checks, cross-source validation |

### Visualization & Export
| Server | Description | Key Tools |
|--------|-------------|-----------|
| **tableau-mcp** | Tableau Server management | `list_workbooks`, `publish_workbook`, `refresh_extract` |
| **tableau-desktop** | Tableau Desktop automation | Workbook creation, local editing |
| **looker-mcp** | Looker Studio integration | Report assistance, browser automation |
| **excel-mcp** | Excel file operations | `read_excel`, `write_excel` |

### Operations
| Server | Description | Key Tools |
|--------|-------------|-----------|
| **orchestrator** | Cross-MCP workflow coordination | `health_check`, `create_workflow_plan`, `list_available_services` |
| **endpoint-advisor** | Workflow guidance and recommendations | Endpoint checks, workflow guidance |
| **video-stream-mcp** | Camera snapshot capture | Stream capture, snapshot tools |

## Orchestrator

The orchestrator coordinates workflows across all MCP services. Key tools:

- **`health_check`** — Pings all services to verify scripts exist and remote APIs respond
- **`create_workflow_plan`** — Generates a multi-step plan using the right MCP services
- **`incident_camera_triage_workflow`** — End-to-end incident + camera triage
- **`sql_to_pandas_workflow`** — Extract → Analyze → Export pattern
- **`sql_to_r_workflow`** — Extract → Statistical analysis → Visualize
- **`list_available_services`** — Shows all available MCP services and capabilities

## Remote API Setup (SQL/NVRCAM)

The `sql-mcp` and `nvrcam-mcp` servers connect to FastAPI REST APIs running on backend VMs. If you're setting up a new environment:

1. Deploy the FastAPI server on your VM (connects to SQL Server via ODBC)
2. Update `SQL_SERVER_URL` in `sql-mcp/sql_mcp_client.py` to point to your VM's IP:port
3. The FastAPI server should expose: `GET /tables`, `POST /query`, `GET /table-info/{name}`

## Contributing

1. Each MCP server lives in its own directory
2. Include a `requirements.txt` in each directory
3. All servers must use **stdio transport** for Claude Desktop compatibility
4. Test with `python -c "exec(open('server.py').read())"` to verify imports
