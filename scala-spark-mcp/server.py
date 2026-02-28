#!/usr/bin/env python3
"""
Scala/Spark MCP Server
Provides Apache Spark and Scala functionality through Model Context Protocol
"""

import logging
import json
from pathlib import Path
from typing import Any, Dict

from core.config import mcp, setup_logging
from core.spark_session import (
    get_spark_session,
    stop_spark_session,
    get_spark_info,
    restart_spark_session
)
from core.execution import (
    execute_pyspark_code,
    execute_spark_sql,
    execute_scala_code
)
from core.integrations import (
    load_from_sql,
    load_jira_export,
    join_datasets,
    aggregate_across_sources,
    export_to_sql
)
from core.web_server import (
    start_server,
    stop_server,
    publish_dashboard,
    generate_html_report,
    get_server_status
)
from core import config
import uuid

# Setup logging
setup_logging()
logger = logging.getLogger(__name__)

logger.info(f"Starting Scala/Spark MCP Server")
logger.info(f"Spark Master: {config.SPARK_MASTER}")
logger.info(f"Driver Memory: {config.SPARK_DRIVER_MEMORY}")


@mcp.tool()
def get_session_info() -> Dict[str, Any]:
    """
    Get information about the current Spark session including version, configuration, and status.
    
    Returns:
        dict: Spark session information with status, version, master URL, memory settings, and UI URL
    """
    try:
        logger.info("Fetching Spark session information")
        return get_spark_info()
    except Exception as e:
        logger.error(f"Failed to get session info: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def restart_session() -> Dict[str, Any]:
    """
    Restart the Spark session with current configuration.
    Useful when you need to clear state or apply new configuration changes.
    
    Returns:
        dict: Status of restart operation and new session info
    """
    try:
        logger.info("Restarting Spark session")
        return restart_spark_session()
    except Exception as e:
        logger.error(f"Failed to restart session: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def execute_pyspark(code: str) -> Dict[str, Any]:
    """
    Execute PySpark code with security checks.
    Assign final result to 'result' variable for output.
    
    Args:
        code: PySpark code string (must assign result to 'result' variable)
    
    Example:
        df = spark.read.csv("data.csv", header=True)
        result = df.groupBy("category").count()
    
    Returns:
        dict: Execution result with data, execution time, and any output/errors
    """
    try:
        logger.info("Executing PySpark code")
        logger.debug(f"Code: {code[:200]}...")  # Log first 200 chars
        return execute_pyspark_code(code)
    except Exception as e:
        logger.error(f"PySpark execution failed: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def run_spark_sql(query: str) -> Dict[str, Any]:
    """
    Execute Spark SQL query and return results.
    Results are limited to 1000 rows for safety.
    
    Args:
        query: SQL query string
    
    Example:
        SELECT category, COUNT(*) as count
        FROM sales
        GROUP BY category
        ORDER BY count DESC
    
    Returns:
        dict: Query results with row data, schema, and execution time
    """
    try:
        logger.info("Executing Spark SQL query")
        logger.debug(f"Query: {query}")
        return execute_spark_sql(query)
    except Exception as e:
        logger.error(f"SQL execution failed: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def read_data_file(
    file_path: str,
    format: str = "csv",
    options: Dict[str, str] = None
) -> Dict[str, Any]:
    """
    Read data file into Spark DataFrame and return metadata and preview.
    
    Args:
        file_path: Path to data file (supports local, HDFS, S3 paths)
        format: File format - csv, parquet, json, orc, avro, delta (default: csv)
        options: Format-specific options (e.g., {"header": "true", "inferSchema": "true"} for CSV)
    
    Returns:
        dict: File metadata including schema, row count, and data preview
    """
    try:
        spark = get_spark_session()
        
        # Default options
        if options is None:
            options = {}
        
        # Add default CSV options if format is CSV and not specified
        if format.lower() == "csv" and "header" not in options:
            options["header"] = "true"
        if format.lower() == "csv" and "inferSchema" not in options:
            options["inferSchema"] = "true"
        
        logger.info(f"Reading {format} file: {file_path}")
        
        # Read file
        df = spark.read.format(format).options(**options).load(file_path)
        
        # Register as temporary view for SQL queries
        view_name = Path(file_path).stem.replace('-', '_').replace('.', '_')
        df.createOrReplaceTempView(view_name)
        
        # Get metadata
        row_count = df.count()
        schema = df.schema.jsonValue()
        preview = df.limit(10).toPandas().to_dict(orient='records')
        
        return {
            "success": True,
            "file_path": file_path,
            "format": format,
            "temp_view_name": view_name,
            "row_count": row_count,
            "column_count": len(df.columns),
            "columns": df.columns,
            "schema": schema,
            "preview": preview,
            "message": f"Data loaded successfully. Use view name '{view_name}' in SQL queries."
        }
        
    except Exception as e:
        logger.error(f"Failed to read file: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e),
            "error_type": type(e).__name__
        }


@mcp.tool()
def write_data_file(
    temp_view_name: str,
    output_path: str,
    format: str = "parquet",
    mode: str = "overwrite",
    partition_by: list = None
) -> Dict[str, Any]:
    """
    Write DataFrame to file in specified format.
    
    Args:
        temp_view_name: Name of temporary view or table to write
        output_path: Output file path (local, HDFS, S3, etc.)
        format: Output format - parquet, csv, json, orc, delta (default: parquet)
        mode: Write mode - overwrite, append, ignore, error (default: overwrite)
        partition_by: List of columns to partition by (optional)
    
    Returns:
        dict: Write operation status and output details
    """
    try:
        spark = get_spark_session()
        
        logger.info(f"Writing view '{temp_view_name}' to {format} file: {output_path}")
        
        # Get DataFrame from temp view
        df = spark.table(temp_view_name)
        
        # Write with partitioning if specified
        writer = df.write.format(format).mode(mode)
        
        if partition_by:
            writer = writer.partitionBy(*partition_by)
        
        writer.save(output_path)
        
        return {
            "success": True,
            "output_path": output_path,
            "format": format,
            "mode": mode,
            "partitioned_by": partition_by,
            "message": f"Data written successfully to {output_path}"
        }
        
    except Exception as e:
        logger.error(f"Failed to write file: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e),
            "error_type": type(e).__name__
        }


@mcp.tool()
def dataframe_stats(temp_view_name: str) -> Dict[str, Any]:
    """
    Get comprehensive statistics for a DataFrame.
    
    Args:
        temp_view_name: Name of temporary view/table
    
    Returns:
        dict: Statistical summary including count, mean, stddev, min, max, percentiles
    """
    try:
        spark = get_spark_session()
        
        logger.info(f"Calculating statistics for view: {temp_view_name}")
        
        df = spark.table(temp_view_name)
        
        # Basic stats
        summary = df.describe().toPandas().to_dict(orient='records')
        
        # Row count
        row_count = df.count()
        
        # Column types
        schema = {field.name: str(field.dataType) for field in df.schema.fields}
        
        # Null counts
        null_counts = df.select([
            (df[col].isNull().cast("int")).alias(col) 
            for col in df.columns
        ]).agg(*[
            spark.sql.functions.sum(col).alias(col) 
            for col in df.columns
        ]).collect()[0].asDict()
        
        return {
            "success": True,
            "view_name": temp_view_name,
            "row_count": row_count,
            "column_count": len(df.columns),
            "schema": schema,
            "null_counts": null_counts,
            "summary_statistics": summary
        }
        
    except Exception as e:
        logger.error(f"Failed to calculate stats: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def list_temp_views() -> Dict[str, Any]:
    """
    List all temporary views/tables available in the current Spark session.
    
    Returns:
        dict: List of temporary views with their names
    """
    try:
        spark = get_spark_session()
        
        temp_views = spark.catalog.listTables()
        view_list = [
            {
                "name": view.name,
                "database": view.database,
                "is_temporary": view.isTemporary
            }
            for view in temp_views
        ]
        
        return {
            "success": True,
            "temp_views": view_list,
            "count": len(view_list)
        }
        
    except Exception as e:
        logger.error(f"Failed to list views: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def optimize_dataframe(
    temp_view_name: str,
    operation: str = "cache"
) -> Dict[str, Any]:
    """
    Optimize DataFrame performance through caching, persistence, or repartitioning.
    
    Args:
        temp_view_name: Name of temporary view to optimize
        operation: Optimization operation - cache, persist, unpersist, repartition, coalesce
    
    Returns:
        dict: Optimization operation status
    """
    try:
        spark = get_spark_session()
        df = spark.table(temp_view_name)
        
        logger.info(f"Optimizing view '{temp_view_name}' with operation: {operation}")
        
        if operation == "cache":
            df.cache()
            message = f"View '{temp_view_name}' cached in memory"
        
        elif operation == "persist":
            df.persist()
            message = f"View '{temp_view_name}' persisted"
        
        elif operation == "unpersist":
            df.unpersist()
            message = f"View '{temp_view_name}' unpersisted"
        
        elif operation == "repartition":
            df = df.repartition(config.SPARK_SHUFFLE_PARTITIONS)
            df.createOrReplaceTempView(temp_view_name)
            message = f"View '{temp_view_name}' repartitioned to {config.SPARK_SHUFFLE_PARTITIONS} partitions"
        
        else:
            return {
                "success": False,
                "error": f"Unknown operation: {operation}. Use: cache, persist, unpersist, repartition"
            }
        
        return {
            "success": True,
            "operation": operation,
            "message": message
        }
        
    except Exception as e:
        logger.error(f"Optimization failed: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def execute_scala(scala_code: str) -> Dict[str, Any]:
    """
    Execute Scala code (currently limited - use PySpark API instead).
    
    Note: Direct Scala execution requires additional setup. For production use,
    consider using spark-submit or Apache Livy for Scala job submission.
    
    Args:
        scala_code: Scala code string
    
    Returns:
        dict: Execution status (currently returns not implemented message)
    """
    try:
        logger.info("Scala code execution requested")
        return execute_scala_code(scala_code)
    except Exception as e:
        logger.error(f"Scala execution failed: {e}")
        return {
            "success": False,
            "error": str(e)
        }


# ============================================================================
# INTEGRATION TOOLS (SQL, Jira, Multi-source)
# ============================================================================

@mcp.tool()
def load_sql_to_spark(
    jdbc_url: str,
    table_name: str,
    user: str = "",
    password: str = "",
    driver: str = "org.postgresql.Driver"
) -> Dict[str, Any]:
    """
    Load data from SQL database into Spark for large-scale processing.
    Works with PostgreSQL, MySQL, SQL Server, BigQuery, etc.
    
    Args:
        jdbc_url: JDBC URL (e.g., jdbc:postgresql://localhost:5432/mydb)
        table_name: Table name or SQL query wrapped in parentheses
        user: Database username
        password: Database password
        driver: JDBC driver class name
    
    Example:
        jdbc_url: "jdbc:postgresql://localhost:5432/sales_db"
        table_name: "orders"
        OR
        table_name: "(SELECT * FROM orders WHERE date > '2024-01-01') AS orders"
    
    Returns:
        dict: Load status and temp view name for further processing
    """
    try:
        properties = {
            "driver": driver
        }
        if user:
            properties["user"] = user
        if password:
            properties["password"] = password
        
        return load_from_sql(jdbc_url, table_name, properties)
    except Exception as e:
        logger.error(f"SQL load failed: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def load_jira_data(
    csv_path: str,
    auto_clean: bool = True
) -> Dict[str, Any]:
    """
    Load Jira export CSV into Spark for analysis of large ticket datasets.
    Automatically handles Jira-specific formatting and field types.
    
    Args:
        csv_path: Path to Jira CSV export file
        auto_clean: Auto-clean dates, trim whitespace, parse fields
    
    Returns:
        dict: Load status and temp view name
    """
    try:
        return load_jira_export(csv_path, auto_clean)
    except Exception as e:
        logger.error(f"Jira load failed: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def join_data_sources(
    left_view: str,
    right_view: str,
    join_column: str,
    join_type: str = "inner",
    output_view: str = None
) -> Dict[str, Any]:
    """
    Join two datasets from different sources (SQL + Jira, CSV + SQL, etc.).
    
    Args:
        left_view: Name of first dataset/view
        right_view: Name of second dataset/view
        join_column: Column to join on (must exist in both)
        join_type: inner, left, right, outer, left_anti, left_semi
        output_view: Name for joined result (optional)
    
    Example:
        Join SQL sales data with Jira tickets on store_number:
        left_view="sales_data", right_view="jira_tickets", join_column="store_number"
    
    Returns:
        dict: Join status and output view name
    """
    try:
        return join_datasets(left_view, right_view, join_column, join_type, output_view)
    except Exception as e:
        logger.error(f"Join failed: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def aggregate_multi_source(
    views: list,
    group_by_column: str,
    agg_columns: Dict[str, str]
) -> Dict[str, Any]:
    """
    Aggregate data across multiple sources (SQL, Jira, CSV, etc.).
    
    Args:
        views: List of view names to combine
        group_by_column: Column to group by
        agg_columns: Aggregations - {"column": "function"}
            Functions: sum, avg, count, min, max
    
    Example:
        views=["sales_q1", "sales_q2", "sales_q3"],
        group_by_column="region",
        agg_columns={"revenue": "sum", "orders": "count"}
    
    Returns:
        dict: Aggregated results with preview
    """
    try:
        return aggregate_across_sources(views, group_by_column, agg_columns)
    except Exception as e:
        logger.error(f"Aggregation failed: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def export_spark_to_sql(
    view_name: str,
    jdbc_url: str,
    table_name: str,
    mode: str = "overwrite",
    user: str = "",
    password: str = ""
) -> Dict[str, Any]:
    """
    Export Spark processed data back to SQL database.
    
    Args:
        view_name: Spark view/table to export
        jdbc_url: Target database JDBC URL
        table_name: Target table name
        mode: overwrite, append, ignore, error
        user: Database username
        password: Database password
    
    Returns:
        dict: Export status
    """
    try:
        properties = {}
        if user:
            properties["user"] = user
        if password:
            properties["password"] = password
        
        return export_to_sql(view_name, jdbc_url, table_name, mode, properties)
    except Exception as e:
        logger.error(f"SQL export failed: {e}")
        return {
            "success": False,
            "error": str(e)
        }


# ============================================================================
# WEB DASHBOARD TOOLS
# ============================================================================

@mcp.tool()
def start_dashboard_server(port: int = 8080) -> Dict[str, Any]:
    """
    Start embedded web server for serving interactive Spark analytics dashboards.
    Once started, dashboards can be viewed in your browser.
    
    Args:
        port: Port to run server on (default: 8080)
    
    Returns:
        dict: Server status and URL (e.g., http://localhost:8080)
    
    Example:
        Server will be accessible at http://localhost:8080
        Individual dashboards at http://localhost:8080/dashboard/{id}
    """
    try:
        logger.info(f"Starting dashboard server on port {port}")
        result = start_server(port)
        return result
    except Exception as e:
        logger.error(f"Failed to start dashboard server: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def stop_dashboard_server() -> Dict[str, Any]:
    """
    Stop the dashboard web server.
    
    Returns:
        dict: Server stop status
    """
    try:
        logger.info("Stopping dashboard server")
        return stop_server()
    except Exception as e:
        logger.error(f"Failed to stop dashboard server: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def get_dashboard_server_status() -> Dict[str, Any]:
    """
    Get current status of the dashboard web server.
    
    Returns:
        dict: Server running status, port, URL, and dashboard count
    """
    try:
        return get_server_status()
    except Exception as e:
        logger.error(f"Failed to get server status: {e}")
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def create_dashboard(
    temp_view_name: str,
    title: str,
    description: str = "",
    max_rows: int = 100
) -> Dict[str, Any]:
    """
    Create an interactive HTML dashboard from a Spark DataFrame/view.
    Returns a URL that can be opened in the browser.
    
    IMPORTANT: Start the dashboard server first using start_dashboard_server()
    
    Args:
        temp_view_name: Name of Spark view/table to visualize
        title: Dashboard title
        description: Brief description of the dashboard
        max_rows: Maximum rows to include in dashboard (default: 100)
    
    Returns:
        dict: Dashboard URL and status
    
    Example:
        1. Read data: read_data_file("sales.csv")
        2. Start server: start_dashboard_server()
        3. Create dashboard: create_dashboard("sales", "Sales Analysis")
        4. Open returned URL in browser: http://localhost:8080/dashboard/{id}
    """
    try:
        spark = get_spark_session()
        
        # Check if server is running
        status = get_server_status()
        if not status.get("running"):
            return {
                "success": False,
                "error": "Dashboard server not running. Start it with start_dashboard_server()"
            }
        
        logger.info(f"Creating dashboard for view: {temp_view_name}")
        
        # Get DataFrame
        df = spark.table(temp_view_name)
        
        # Convert to list of dicts
        data = df.limit(max_rows).toPandas().to_dict(orient='records')
        
        # Generate HTML
        html = generate_html_report(title, data)
        
        # Publish dashboard
        dashboard_id = str(uuid.uuid4())[:8]
        result = publish_dashboard(
            dashboard_id=dashboard_id,
            title=title,
            html_content=html,
            description=description or f"Analysis of {temp_view_name}"
        )
        
        return result
        
    except Exception as e:
        logger.error(f"Failed to create dashboard: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e)
        }


@mcp.tool()
def create_sql_dashboard(
    sql_query: str,
    title: str,
    description: str = ""
) -> Dict[str, Any]:
    """
    Execute a Spark SQL query and create an interactive dashboard from the results.
    Combines SQL execution and dashboard creation in one step.
    
    IMPORTANT: Start the dashboard server first using start_dashboard_server()
    
    Args:
        sql_query: Spark SQL query to execute
        title: Dashboard title
        description: Brief description
    
    Returns:
        dict: Dashboard URL and query results
    
    Example:
        Query: "SELECT category, COUNT(*) as count FROM sales GROUP BY category"
        Returns interactive dashboard at: http://localhost:8080/dashboard/{id}
    """
    try:
        # Check if server is running
        status = get_server_status()
        if not status.get("running"):
            return {
                "success": False,
                "error": "Dashboard server not running. Start it with start_dashboard_server()"
            }
        
        logger.info(f"Executing SQL and creating dashboard: {title}")
        
        # Execute SQL
        sql_result = execute_spark_sql(sql_query)
        
        if not sql_result.get("success"):
            return sql_result
        
        # Get result data
        data = sql_result.get("data", [])
        
        if not data:
            return {
                "success": False,
                "error": "Query returned no results"
            }
        
        # Generate HTML
        html = generate_html_report(title, data)
        
        # Publish dashboard
        dashboard_id = str(uuid.uuid4())[:8]
        result = publish_dashboard(
            dashboard_id=dashboard_id,
            title=title,
            html_content=html,
            description=description or "SQL query results"
        )
        
        result["query"] = sql_query
        result["row_count"] = len(data)
        
        return result
        
    except Exception as e:
        logger.error(f"Failed to create SQL dashboard: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e)
        }


# Run the server
if __name__ == "__main__":
    logger.info("Scala/Spark MCP Server starting...")
    logger.info(f"Log file: {config.LOG_FILE}")
    logger.info(f"Output directory: {config.OUTPUT_DIR}")
    logger.info(f"Spark UI enabled: {config.SPARK_UI_ENABLED}")
    
    mcp.run()
