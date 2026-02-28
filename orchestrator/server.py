#!/usr/bin/env python3
"""
MCP Orchestrator Server
Coordinates workflows across ServiceNow/Jira, NVR/Camera, SQL, Pandas, R,
Tableau, Excel, and other MCP services.
"""

import logging
import json
import asyncio
import tempfile
import os
import httpx
from datetime import datetime
from logging.handlers import RotatingFileHandler
from fastmcp import FastMCP

# Configure logging
LOG_DIR = os.path.expanduser("~/mcp-servers/orchestrator/logs")
LOG_FILE = os.path.join(LOG_DIR, "orchestrator.log")
LOG_LEVEL = "INFO"
LOG_MAX_BYTES = 10 * 1024 * 1024  # 10MB
LOG_BACKUP_COUNT = 3

def setup_logging():
    """Configure logging"""
    os.makedirs(LOG_DIR, exist_ok=True)
    
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    
    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding='utf-8'
    )
    file_handler.setFormatter(formatter)
    
    logging.basicConfig(
        level=getattr(logging, LOG_LEVEL, logging.INFO),
        handlers=[
            file_handler,
            logging.StreamHandler()
        ]
    )

setup_logging()
logger = logging.getLogger(__name__)

# Create MCP server
mcp = FastMCP("data-orchestrator")


SERVICE_CATALOG = {
    "sql": {
        "description": "ServiceNow SQL REST wrapper",
        "capabilities": ["query execution", "table listing", "schema inspection"],
        "use_for": "Extracting ServiceNow ticket/incident records via SQL REST API",
    },
    "jirapull": {
        "description": "Jira integration and exports",
        "capabilities": ["ticket pull", "validation", "summaries"],
        "use_for": "Jira issue analytics and operational reporting",
    },
    "nvrcam": {
        "description": "ACVSCore NVR/camera SQL REST wrapper",
        "capabilities": ["device status", "camera lookup", "table/query access"],
        "use_for": "Store camera/NVR operational status and health checks",
    },
    "victor-db": {
        "description": "Direct Victor SQL Server MCP",
        "capabilities": ["multi-server SQL", "schema discovery", "read-only queries"],
        "use_for": "Regional Victor server querying and investigations",
    },
    "data-validation": {
        "description": "Data validation and reconciliation MCP",
        "capabilities": ["integrity checks", "cross-source validation"],
        "use_for": "Validating report quality and reconciling cross-system data",
    },
    "pandas-mcp": {
        "description": "Pandas data analysis and transformation",
        "capabilities": ["data wrangling", "metric calculations", "chart generation"],
        "use_for": "MTTR/SLA/CSAT calculations and transformations",
    },
    "scala-spark": {
        "description": "Spark-based large-scale data processing",
        "capabilities": ["distributed transforms", "large dataset processing"],
        "use_for": "Processing bigger historical datasets efficiently",
    },
    "r-mcp": {
        "description": "R statistical computing",
        "capabilities": ["advanced stats", "modeling", "statistical tests"],
        "use_for": "Statistical modeling and deeper analysis",
    },
    "tableau": {
        "description": "Tableau Server integration",
        "capabilities": ["workbook mgmt", "publishing", "refresh"],
        "use_for": "Publishing and refreshing dashboard assets",
    },
    "tableau-desktop": {
        "description": "Tableau Desktop automation",
        "capabilities": ["workbook creation", "desktop automation"],
        "use_for": "Authoring/adjusting local Tableau artifacts",
    },
    "looker-mcp": {
        "description": "Looker Studio MCP",
        "capabilities": ["report assistance", "browser automation"],
        "use_for": "Looker Studio dashboard support",
    },
    "excel-mcp": {
        "description": "Excel operations MCP",
        "capabilities": ["read/write workbooks", "export ops"],
        "use_for": "Excel deliverables and handoffs",
    },
    "endpoint-advisor": {
        "description": "Endpoint and workflow advisory MCP",
        "capabilities": ["workflow guidance", "endpoint checks"],
        "use_for": "Operational workflow guidance",
    },
    "video-stream": {
        "description": "Video stream capture MCP",
        "capabilities": ["camera snapshots", "stream capture"],
        "use_for": "Capturing camera snapshots and video stream frames",
    },
}

# Remote API endpoints to health-check
_REMOTE_ENDPOINTS = {
    "sql": "http://10.16.15.179:8787/tables",
    "nvrcam": "http://10.11.211.80:8787/tables",
}

@mcp.tool()
def create_workflow_plan(
    description: str,
    data_sources: list = None,
    output_format: str = "report"
) -> dict:
    """Create a workflow plan that coordinates multiple MCP services.
    
    This tool helps you design data workflows that span:
    - ServiceNow/Jira extraction
    - NVR/camera health and incident context
    - Data processing/validation
    - Visualization and exports
    
    Args:
        description: What you want to accomplish
        data_sources: List of data sources to use (sql, excel, etc.)
        output_format: Desired output (report, dashboard, excel, tableau)
    
    Returns:
        dict: Workflow plan with steps and recommended MCP services
    """
    try:
        logger.info(f"Creating workflow plan: {description}")
        
        workflow = {
            "workflow_id": f"wf_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
            "description": description,
            "data_sources": data_sources or [],
            "output_format": output_format,
            "recommended_steps": [],
            "mcp_services_needed": []
        }
        
        # Analyze and recommend workflow steps
        desc_lower = description.lower()
        
        # Step 1: Data Extraction
        if any(word in desc_lower for word in ['servicenow', 'incident', 'ticket', 'sla', 'csat', 'mttr']):
            workflow["recommended_steps"].append({
                "step": 1,
                "action": "Extract incident/ticket data from ServiceNow SQL API",
                "mcp_service": "sql",
                "tools": ["execute_query", "get_table_info"]
            })
            workflow["mcp_services_needed"].append("sql")

        if any(word in desc_lower for word in ['jira', 'epic', 'sprint']):
            workflow["recommended_steps"].append({
                "step": 1,
                "action": "Pull Jira ticket data",
                "mcp_service": "jirapull",
                "tools": ["pull/export/query Jira ticket tools"]
            })
            workflow["mcp_services_needed"].append("jirapull")
        if any(word in desc_lower for word in ['sql', 'database', 'query', 'table']):
            workflow["recommended_steps"].append({
                "step": 1,
                "action": "Extract data from SQL Server",
                "mcp_service": "sql",
                "tools": ["list_tables", "execute_query", "get_table_info"]
            })
            if "sql" not in workflow["mcp_services_needed"]:
                workflow["mcp_services_needed"].append("sql")

        if any(word in desc_lower for word in ['nvr', 'camera', 'acvscore', 'victor']):
            workflow["recommended_steps"].append({
                "step": 1,
                "action": "Get NVR/camera operational status context",
                "mcp_service": "nvrcam or victor-db",
                "tools": ["get_offline_cameras", "get_cameras_by_store", "execute_query"]
            })
            workflow["mcp_services_needed"].extend(["nvrcam", "victor-db"])
        
        if any(word in desc_lower for word in ['excel', 'csv', 'spreadsheet']):
            workflow["recommended_steps"].append({
                "step": 1,
                "action": "Read data from Excel/CSV files",
                "mcp_service": "pandas-mcp or excel-mcp",
                "tools": ["read_metadata_tool", "read_excel"]
            })
            workflow["mcp_services_needed"].extend(["pandas-mcp", "excel-mcp"])
        
        # Step 2: Data Processing
        if any(word in desc_lower for word in ['analyze', 'process', 'transform', 'clean', 'merge']):
            workflow["recommended_steps"].append({
                "step": 2,
                "action": "Process and analyze data with Pandas",
                "mcp_service": "pandas-mcp",
                "tools": ["run_pandas_code_tool", "interpret_column_data"]
            })
            if "pandas-mcp" not in workflow["mcp_services_needed"]:
                workflow["mcp_services_needed"].append("pandas-mcp")

        if any(word in desc_lower for word in ['validate', 'reconcile', 'quality', 'checksum']):
            workflow["recommended_steps"].append({
                "step": 3,
                "action": "Validate and reconcile data outputs",
                "mcp_service": "data-validation",
                "tools": ["validation and reconciliation tools"]
            })
            workflow["mcp_services_needed"].append("data-validation")
        
        # Step 3: Statistical Analysis
        if any(word in desc_lower for word in ['statistical', 'regression', 'model', 'r ', 'anova', 'distribution']):
            workflow["recommended_steps"].append({
                "step": 3,
                "action": "Run statistical analysis with R",
                "mcp_service": "r-mcp",
                "tools": ["execute_r_code_tool", "install_r_package_tool"]
            })
            workflow["mcp_services_needed"].append("r-mcp")
        
        # Step 4: Visualization
        if any(word in desc_lower for word in ['visualize', 'chart', 'graph', 'dashboard', 'tableau']):
            if 'tableau' in desc_lower:
                workflow["recommended_steps"].append({
                    "step": 4,
                    "action": "Create Tableau visualization",
                    "mcp_service": "tableau or tableau-desktop",
                    "tools": ["publish_workbook", "download_workbook", "list_workbooks"]
                })
                workflow["mcp_services_needed"].extend(["tableau", "tableau-desktop"])
            else:
                workflow["recommended_steps"].append({
                    "step": 4,
                    "action": "Generate charts with Pandas",
                    "mcp_service": "pandas-mcp",
                    "tools": ["generate_chartjs_tool"]
                })
        
        # Step 5: Output
        if output_format == "excel":
            workflow["recommended_steps"].append({
                "step": 5,
                "action": "Export results to Excel",
                "mcp_service": "excel-mcp",
                "tools": ["write_excel", "create_workbook"]
            })
            if "excel-mcp" not in workflow["mcp_services_needed"]:
                workflow["mcp_services_needed"].append("excel-mcp")
        
        if output_format == "dashboard":
            workflow["recommended_steps"].append({
                "step": 5,
                "action": "Create dashboard",
                "mcp_service": "looker-mcp or tableau",
                "tools": ["create_dashboard", "publish_workbook"]
            })
        
        # Add Jira tracking if project/tracking mentioned
        if any(word in desc_lower for word in ['track', 'jira', 'ticket', 'project']):
            workflow["recommended_steps"].append({
                "step": "tracking",
                "action": "Track work in Jira",
                "mcp_service": "jirapull",
                "tools": ["create_issue", "update_issue"]
            })
            if "jirapull" not in workflow["mcp_services_needed"]:
                workflow["mcp_services_needed"].append("jirapull")

        # De-duplicate while preserving order
        seen = set()
        deduped = []
        for svc in workflow["mcp_services_needed"]:
            if svc not in seen:
                deduped.append(svc)
                seen.add(svc)
        workflow["mcp_services_needed"] = deduped
        
        workflow["status"] = "SUCCESS"
        workflow["message"] = f"Workflow plan created with {len(workflow['recommended_steps'])} steps"
        workflow["execution_model"] = (
            "assistant-coordinated multi-MCP execution: run each step in order and pass outputs "
            "from one MCP to the next."
        )
        
        logger.info(f"Workflow plan created: {workflow['workflow_id']}")
        return workflow
        
    except Exception as e:
        logger.error(f"Error creating workflow plan: {str(e)}")
        return {
            "status": "ERROR",
            "error": str(e)
        }


@mcp.tool()
def incident_camera_triage_workflow(
    incident_id: str = "",
    store_number: str = "",
    include_jira: bool = True
) -> dict:
    """Build an end-to-end triage workflow for ServiceNow incidents + NVR/camera health.

    Args:
        incident_id: ServiceNow incident identifier (optional but recommended)
        store_number: Store number for camera correlation (optional but recommended)
        include_jira: Include Jira pull/correlation step

    Returns:
        dict: Ordered cross-MCP execution plan.
    """
    try:
        steps = [
            {
                "step": 1,
                "service": "sql",
                "action": "get incident context",
                "tool_hint": "execute_query",
                "example": (
                    f"SELECT TOP 1 * FROM incident WHERE number = '{incident_id}'"
                    if incident_id else
                    "SELECT TOP 1 * FROM incident ORDER BY sys_created_on DESC"
                ),
            },
            {
                "step": 2,
                "service": "nvrcam",
                "action": "pull camera/NVR status for store",
                "tool_hint": "get_cameras_by_store or get_offline_cameras",
                "example": (
                    f"get_cameras_by_store(store_number='{store_number}')"
                    if store_number else
                    "get_offline_cameras(include_degraded=true)"
                ),
            },
            {
                "step": 3,
                "service": "pandas-mcp",
                "action": "join incident + camera status and compute triage indicators",
                "tool_hint": "run_pandas_code_tool",
            },
            {
                "step": 4,
                "service": "data-validation",
                "action": "validate row counts and key joins",
                "tool_hint": "validation tools",
            },
        ]

        if include_jira:
            steps.append(
                {
                    "step": 5,
                    "service": "jirapull",
                    "action": "correlate with Jira incidents/epics and confirm assignment",
                    "tool_hint": "jira query/pull tools",
                }
            )

        steps.append(
            {
                "step": 6 if include_jira else 5,
                "service": "tableau or looker-mcp",
                "action": "publish triage dashboard/report",
                "tool_hint": "tableau/looker publishing tools",
            }
        )

        return {
            "status": "SUCCESS",
            "workflow": "incident_camera_triage",
            "inputs": {"incident_id": incident_id, "store_number": store_number, "include_jira": include_jira},
            "mcp_services_needed": [
                "sql",
                "nvrcam",
                "pandas-mcp",
                "data-validation",
                "jirapull" if include_jira else None,
                "tableau or looker-mcp",
            ],
            "steps": steps,
            "execution_model": "assistant-coordinated multi-MCP execution",
        }
    except Exception as e:
        logger.error(f"Error creating incident_camera_triage_workflow: {str(e)}")
        return {"status": "ERROR", "error": str(e)}

@mcp.tool()
def sql_to_pandas_workflow(
    sql_query: str,
    analysis_code: str = None,
    export_path: str = None
) -> dict:
    """Execute a workflow that queries SQL and analyzes with Pandas.
    
    This is a common pattern: Extract from SQL → Analyze with Pandas → Export
    
    Args:
        sql_query: SQL query to execute
        analysis_code: Optional pandas code to run on results
        export_path: Optional path to export results
    
    Returns:
        dict: Workflow execution guide
    """
    return {
        "workflow": "sql_to_pandas",
        "steps": [
            {
                "step": 1,
                "service": "sql",
                "action": "execute_query",
                "params": {"query": sql_query},
                "note": "Use SQL MCP to run query and get results"
            },
            {
                "step": 2,
                "service": "pandas-mcp",
                "action": "run_pandas_code_tool",
                "params": {"code": analysis_code} if analysis_code else {},
                "note": "Process SQL results with Pandas"
            },
            {
                "step": 3,
                "service": "excel-mcp" if export_path else "pandas-mcp",
                "action": "export_results",
                "note": f"Export to {export_path}" if export_path else "Display results"
            }
        ],
        "instructions": "Execute each step in sequence, passing data between services"
    }

@mcp.tool()
def sql_to_r_workflow(
    sql_query: str,
    r_analysis_code: str,
    output_type: str = "plot"
) -> dict:
    """Execute a workflow that queries SQL and analyzes with R.
    
    Pattern: Extract from SQL → Statistical analysis with R → Visualize
    
    Args:
        sql_query: SQL query to execute
        r_analysis_code: R code for statistical analysis
        output_type: Type of output (plot, model, summary)
    
    Returns:
        dict: Workflow execution guide
    """
    return {
        "workflow": "sql_to_r",
        "steps": [
            {
                "step": 1,
                "service": "sql",
                "action": "execute_query",
                "params": {"query": sql_query}
            },
            {
                "step": 2,
                "service": "r-mcp",
                "action": "execute_r_code_tool",
                "params": {"code": r_analysis_code},
                "note": "Run statistical analysis in R"
            },
            {
                "step": 3,
                "service": "tableau-desktop" if output_type == "dashboard" else "r-mcp",
                "action": "create_visualization",
                "note": f"Create {output_type} output"
            }
        ],
        "instructions": "Chain SQL → R → Visualization for statistical workflows"
    }

@mcp.tool()
def pandas_to_tableau_workflow(
    data_file: str,
    pandas_transforms: str = None,
    tableau_output: str = "dashboard"
) -> dict:
    """Execute a workflow from data file through Pandas to Tableau.
    
    Pattern: Load data → Transform with Pandas → Visualize in Tableau
    
    Args:
        data_file: Path to data file (CSV/Excel)
        pandas_transforms: Optional pandas transformation code
        tableau_output: Type of Tableau output
    
    Returns:
        dict: Workflow execution guide
    """
    return {
        "workflow": "pandas_to_tableau",
        "steps": [
            {
                "step": 1,
                "service": "pandas-mcp",
                "action": "read_metadata_tool",
                "params": {"file_path": data_file}
            },
            {
                "step": 2,
                "service": "pandas-mcp",
                "action": "run_pandas_code_tool",
                "params": {"code": pandas_transforms} if pandas_transforms else {},
                "note": "Transform data with Pandas"
            },
            {
                "step": 3,
                "service": "excel-mcp",
                "action": "export_intermediate",
                "note": "Save transformed data for Tableau"
            },
            {
                "step": 4,
                "service": "tableau-desktop",
                "action": "open_workbook or create_visualization",
                "note": f"Create {tableau_output} in Tableau"
            }
        ],
        "instructions": "Transform data with Pandas, then visualize in Tableau"
    }

@mcp.tool()
async def health_check(services: list = None) -> dict:
    """Check the health of all (or specific) MCP services.

    Verifies:
    - Local MCP scripts exist on disk
    - Remote REST APIs are reachable

    Args:
        services: Optional list of service names to check. Checks all if omitted.

    Returns:
        dict: Per-service health status
    """
    targets = services or list(SERVICE_CATALOG.keys())
    results = {}

    # Map service -> local script path (matches claude_desktop_config.json)
    _LOCAL_SCRIPTS = {
        "sql": "/Users/nrjs/mcp-servers/sql_mcp_client.py",
        "tableau": "/Users/nrjs/mcp-servers/tableau/tableau_mcp_server.py",
        "tableau-desktop": "/Users/nrjs/mcp-servers/tableau/tableau_desktop_mcp.py",
        "jirapull": "/Users/nrjs/Desktop/JiraPull/mcp_server.py",
        "looker-mcp": "/Users/nrjs/Desktop/LookerMCP/looker_mcp_server.py",
        "pandas-mcp": "/Users/nrjs/mcp-servers/pandas-mcp/server.py",
        "excel-mcp": "/Users/nrjs/mcp-servers/excel-mcp/venv/bin/excel-mcp-server",
        "endpoint-advisor": "/Users/nrjs/mcp-servers/endpoint-advisor/endpoint_advisor_mcp.py",
        "r-mcp": "/Users/nrjs/mcp-servers/r-mcp/server.py",
        "orchestrator": "/Users/nrjs/mcp-servers/orchestrator/server.py",
        "scala-spark": "/Users/nrjs/Desktop/claude-mcp-collection/scala-spark-mcp/server.py",
        "data-validation": "/Users/nrjs/Desktop/claude-mcp-collection/data-validation-mcp/validation_mcp_server.py",
        "nvrcam": "/Users/nrjs/Desktop/claude-mcp-collection/nvrcam-mcp/nvrcam_mcp_client.py",
        "victor-db": "/Users/nrjs/Desktop/APP00230-victor-scripts/victor_db-mcp/victor_db_mcp.py",
        "video-stream": "/Users/nrjs/Desktop/claude-mcp-collection/video-stream-mcp/video_stream_mcp.py",
    }

    async with httpx.AsyncClient(timeout=5.0) as client:
        for svc in targets:
            status = {"service": svc, "script_exists": False, "api_reachable": None}

            # Check local script
            script = _LOCAL_SCRIPTS.get(svc)
            if script:
                status["script_exists"] = os.path.isfile(script)
                status["script_path"] = script

            # Check remote API if applicable
            endpoint = _REMOTE_ENDPOINTS.get(svc)
            if endpoint:
                try:
                    resp = await client.get(endpoint)
                    status["api_reachable"] = resp.status_code == 200
                    status["api_url"] = endpoint
                except Exception as e:
                    status["api_reachable"] = False
                    status["api_error"] = str(e)

            status["healthy"] = status["script_exists"] and (status["api_reachable"] is not False)
            results[svc] = status

    healthy_count = sum(1 for s in results.values() if s["healthy"])
    total = len(results)

    return {
        "status": "ALL_HEALTHY" if healthy_count == total else "DEGRADED",
        "healthy": healthy_count,
        "total": total,
        "services": results,
    }


@mcp.tool()
def list_available_services() -> dict:
    """List all available MCP services and their capabilities.
    
    Returns:
        dict: Complete list of MCP services and what they can do
    """
    return {
        "mcp_services": SERVICE_CATALOG,
        "common_workflows": [
            "ServiceNow SQL + Jira + NVRCAM → Pandas → Validation → Tableau",
            "Victor-DB regional query → Pandas/Spark → Validation → Looker/Tableau",
            "SQL → Pandas → Excel (Extract, Analyze, Export)",
            "SQL → R → Tableau (Query, Model, Visualize)",
            "Incident triage: SQL → NVRCAM → Jira → Dashboard",
        ],
        "notes": [
            "This orchestrator provides cross-MCP workflow plans.",
            "Execution is assistant-coordinated: run tools across MCP servers in sequence.",
        ],
    }

def main():
    """Run the orchestrator MCP server"""
    try:
        logger.info("Starting Data Orchestrator MCP server")
        mcp.run()
    except Exception as e:
        logger.error(f"Server failed to start: {str(e)}")
        raise

if __name__ == "__main__":
    main()
