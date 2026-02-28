"""
Integration Module for Scala/Spark MCP
Enables seamless integration with SQL databases and Jira data
"""

import logging
from typing import Dict, Any, Optional
from pathlib import Path

from core.spark_session import get_spark_session

logger = logging.getLogger(__name__)


def load_from_sql(
    jdbc_url: str,
    table_name: str,
    properties: Optional[Dict[str, str]] = None
) -> Dict[str, Any]:
    """
    Load data from SQL database into Spark DataFrame
    
    Args:
        jdbc_url: JDBC connection URL (e.g., jdbc:postgresql://localhost:5432/mydb)
        table_name: Name of the table or SQL query to load
        properties: JDBC connection properties (user, password, driver)
    
    Returns:
        dict: Load status and DataFrame info
    """
    try:
        spark = get_spark_session()
        
        if properties is None:
            properties = {}
        
        logger.info(f"Loading data from SQL: {table_name}")
        
        # Load data via JDBC
        df = spark.read.jdbc(
            url=jdbc_url,
            table=table_name,
            properties=properties
        )
        
        # Register as temp view
        view_name = table_name.replace('.', '_').replace(' ', '_')
        df.createOrReplaceTempView(view_name)
        
        # Get metadata
        row_count = df.count()
        
        return {
            "success": True,
            "source": "sql_database",
            "temp_view_name": view_name,
            "row_count": row_count,
            "columns": df.columns,
            "message": f"SQL data loaded into Spark. Use view '{view_name}' for analysis."
        }
        
    except Exception as e:
        logger.error(f"Failed to load from SQL: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e)
        }


def load_jira_export(
    csv_path: str,
    auto_clean: bool = True
) -> Dict[str, Any]:
    """
    Load Jira export CSV into Spark for large-scale analysis
    
    Args:
        csv_path: Path to Jira export CSV file
        auto_clean: Automatically clean and parse Jira-specific fields
    
    Returns:
        dict: Load status and DataFrame info
    """
    try:
        spark = get_spark_session()
        
        logger.info(f"Loading Jira export: {csv_path}")
        
        # Load CSV with proper options
        df = spark.read.csv(
            csv_path,
            header=True,
            inferSchema=True,
            multiLine=True,  # Handle multi-line fields
            escape='"'
        )
        
        if auto_clean:
            # Clean common Jira fields
            from pyspark.sql.functions import col, trim, regexp_replace, to_date
            
            # Trim whitespace from all string columns
            string_cols = [field.name for field in df.schema.fields 
                          if str(field.dataType) == "StringType"]
            
            for col_name in string_cols:
                df = df.withColumn(col_name, trim(col(col_name)))
            
            # Parse dates if present
            date_columns = ['created', 'updated', 'resolved', 'resolution_date']
            for date_col in date_columns:
                if date_col in df.columns:
                    df = df.withColumn(
                        date_col, 
                        to_date(col(date_col), "yyyy-MM-dd'T'HH:mm:ss")
                    )
        
        # Register as temp view
        view_name = Path(csv_path).stem.replace('-', '_').replace('.', '_')
        df.createOrReplaceTempView(view_name)
        
        # Get stats
        row_count = df.count()
        
        return {
            "success": True,
            "source": "jira_export",
            "temp_view_name": view_name,
            "row_count": row_count,
            "columns": df.columns,
            "auto_cleaned": auto_clean,
            "message": f"Jira data loaded into Spark. Use view '{view_name}' for analysis."
        }
        
    except Exception as e:
        logger.error(f"Failed to load Jira export: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e)
        }


def join_datasets(
    left_view: str,
    right_view: str,
    join_column: str,
    join_type: str = "inner",
    output_view: str = None
) -> Dict[str, Any]:
    """
    Join two datasets (e.g., SQL + Jira data) in Spark
    
    Args:
        left_view: Name of left DataFrame/view
        right_view: Name of right DataFrame/view
        join_column: Column name to join on
        join_type: Type of join - inner, left, right, outer
        output_view: Name for output view (optional)
    
    Returns:
        dict: Join status and result info
    """
    try:
        spark = get_spark_session()
        
        logger.info(f"Joining {left_view} and {right_view} on {join_column}")
        
        # Get DataFrames
        left_df = spark.table(left_view)
        right_df = spark.table(right_view)
        
        # Perform join
        result_df = left_df.join(
            right_df,
            on=join_column,
            how=join_type
        )
        
        # Register result
        if output_view is None:
            output_view = f"{left_view}_{right_view}_joined"
        
        result_df.createOrReplaceTempView(output_view)
        
        # Get stats
        row_count = result_df.count()
        
        return {
            "success": True,
            "output_view": output_view,
            "row_count": row_count,
            "columns": result_df.columns,
            "join_type": join_type,
            "message": f"Datasets joined successfully. Use view '{output_view}' for analysis."
        }
        
    except Exception as e:
        logger.error(f"Failed to join datasets: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e)
        }


def aggregate_across_sources(
    views: list,
    group_by_column: str,
    agg_columns: Dict[str, str]
) -> Dict[str, Any]:
    """
    Aggregate data across multiple sources (SQL, Jira, CSV, etc.)
    
    Args:
        views: List of view names to aggregate
        group_by_column: Column to group by
        agg_columns: Dict of {column: aggregation} e.g., {"count": "sum", "value": "avg"}
    
    Returns:
        dict: Aggregation results
    """
    try:
        spark = get_spark_session()
        
        logger.info(f"Aggregating across {len(views)} sources")
        
        # Union all views
        dfs = [spark.table(view) for view in views]
        combined_df = dfs[0]
        
        for df in dfs[1:]:
            combined_df = combined_df.union(df)
        
        # Perform aggregation
        from pyspark.sql import functions as F
        
        agg_exprs = []
        for col, agg_func in agg_columns.items():
            if agg_func == "sum":
                agg_exprs.append(F.sum(col).alias(f"{col}_sum"))
            elif agg_func == "avg":
                agg_exprs.append(F.avg(col).alias(f"{col}_avg"))
            elif agg_func == "count":
                agg_exprs.append(F.count(col).alias(f"{col}_count"))
            elif agg_func == "min":
                agg_exprs.append(F.min(col).alias(f"{col}_min"))
            elif agg_func == "max":
                agg_exprs.append(F.max(col).alias(f"{col}_max"))
        
        result_df = combined_df.groupBy(group_by_column).agg(*agg_exprs)
        
        # Register result
        result_df.createOrReplaceTempView("aggregated_result")
        
        # Get preview
        preview = result_df.limit(20).toPandas().to_dict(orient='records')
        
        return {
            "success": True,
            "output_view": "aggregated_result",
            "row_count": result_df.count(),
            "preview": preview,
            "message": "Data aggregated successfully across sources."
        }
        
    except Exception as e:
        logger.error(f"Failed to aggregate: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e)
        }


def export_to_sql(
    view_name: str,
    jdbc_url: str,
    table_name: str,
    mode: str = "overwrite",
    properties: Optional[Dict[str, str]] = None
) -> Dict[str, Any]:
    """
    Export Spark DataFrame back to SQL database
    
    Args:
        view_name: Spark view to export
        jdbc_url: JDBC connection URL
        table_name: Target table name
        mode: Write mode - overwrite, append, ignore, error
        properties: JDBC connection properties
    
    Returns:
        dict: Export status
    """
    try:
        spark = get_spark_session()
        
        if properties is None:
            properties = {}
        
        logger.info(f"Exporting {view_name} to SQL table {table_name}")
        
        df = spark.table(view_name)
        
        # Write to SQL
        df.write.jdbc(
            url=jdbc_url,
            table=table_name,
            mode=mode,
            properties=properties
        )
        
        return {
            "success": True,
            "view_name": view_name,
            "target_table": table_name,
            "mode": mode,
            "message": f"Data exported successfully to SQL table '{table_name}'"
        }
        
    except Exception as e:
        logger.error(f"Failed to export to SQL: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e)
        }
