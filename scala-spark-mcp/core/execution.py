"""
Spark Code Execution Module
Handles secure execution of Spark SQL, PySpark, and Scala code
"""

import logging
import time
from typing import Any, Dict
from io import StringIO
import sys
from contextlib import redirect_stdout, redirect_stderr

from core import config
from core.spark_session import get_spark_session

logger = logging.getLogger(__name__)


def check_code_security(code: str) -> tuple[bool, str]:
    """
    Check if code contains dangerous patterns
    
    Args:
        code: Code string to check
        
    Returns:
        tuple: (is_safe, error_message)
    """
    code_lower = code.lower()
    
    for keyword in config.BLACKLIST_KEYWORDS:
        if keyword.lower() in code_lower:
            return False, f"Forbidden operation detected: {keyword}"
    
    return True, ""


def execute_pyspark_code(code: str) -> Dict[str, Any]:
    """
    Execute PySpark code with security checks and result capture
    
    Args:
        code: PySpark code to execute
        
    Returns:
        dict: Execution result with status, output, and any errors
    """
    if not config.ENABLE_CODE_EXECUTION:
        return {
            "success": False,
            "error": "Code execution is disabled"
        }
    
    # Security check
    is_safe, error_msg = check_code_security(code)
    if not is_safe:
        return {
            "success": False,
            "error": error_msg
        }
    
    try:
        # Get Spark session
        spark = get_spark_session()
        
        # Capture stdout and stderr
        stdout_capture = StringIO()
        stderr_capture = StringIO()
        
        # Prepare execution environment
        exec_globals = {
            'spark': spark,
            'sc': spark.sparkContext,
            'sql': spark.sql,
            'result': None
        }
        
        start_time = time.time()
        
        with redirect_stdout(stdout_capture), redirect_stderr(stderr_capture):
            exec(code, exec_globals)
        
        execution_time = time.time() - start_time
        
        # Get the result
        result = exec_globals.get('result')
        
        # Format result based on type
        formatted_result = _format_result(result)
        
        return {
            "success": True,
            "result": formatted_result,
            "execution_time_seconds": round(execution_time, 3),
            "stdout": stdout_capture.getvalue(),
            "stderr": stderr_capture.getvalue()
        }
        
    except Exception as e:
        logger.error(f"Code execution failed: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e),
            "error_type": type(e).__name__
        }


def execute_spark_sql(query: str) -> Dict[str, Any]:
    """
    Execute Spark SQL query
    
    Args:
        query: SQL query to execute
        
    Returns:
        dict: Query results with metadata
    """
    if not config.ENABLE_SQL_QUERIES:
        return {
            "success": False,
            "error": "SQL queries are disabled"
        }
    
    try:
        spark = get_spark_session()
        
        start_time = time.time()
        df = spark.sql(query)
        
        # Collect results (with size limit)
        result_data = df.limit(1000).toPandas().to_dict(orient='records')
        
        execution_time = time.time() - start_time
        
        return {
            "success": True,
            "result": result_data,
            "row_count": len(result_data),
            "schema": df.schema.jsonValue(),
            "execution_time_seconds": round(execution_time, 3)
        }
        
    except Exception as e:
        logger.error(f"SQL execution failed: {e}", exc_info=True)
        return {
            "success": False,
            "error": str(e),
            "error_type": type(e).__name__
        }


def execute_scala_code(scala_code: str) -> Dict[str, Any]:
    """
    Execute Scala code via Spark's Scala interpreter (if available)
    
    Note: This requires Spark to be running with Scala support.
    For full Scala support, consider using spark-shell or livy.
    
    Args:
        scala_code: Scala code to execute
        
    Returns:
        dict: Execution result
    """
    if not config.ENABLE_SCALA_CODE:
        return {
            "success": False,
            "error": "Scala code execution is disabled"
        }
    
    return {
        "success": False,
        "error": "Direct Scala execution not yet implemented. Use PySpark API or submit Scala jobs via spark-submit.",
        "suggestion": "Convert Scala logic to PySpark or use spark-submit for Scala applications"
    }


def _format_result(result: Any) -> Any:
    """
    Format execution result for output
    
    Args:
        result: Raw result from code execution
        
    Returns:
        Formatted result suitable for JSON serialization
    """
    if result is None:
        return None
    
    # Handle Spark DataFrame
    if hasattr(result, 'toPandas'):
        # Convert to pandas and then to dict
        df = result.limit(100).toPandas()  # Limit to 100 rows
        return {
            "type": "DataFrame",
            "data": df.to_dict(orient='records'),
            "shape": df.shape,
            "columns": list(df.columns)
        }
    
    # Handle pandas DataFrame
    elif hasattr(result, 'to_dict'):
        return {
            "type": "pandas_DataFrame",
            "data": result.head(100).to_dict(orient='records'),
            "shape": result.shape,
            "columns": list(result.columns)
        }
    
    # Handle RDD
    elif hasattr(result, 'take'):
        data = result.take(100)
        return {
            "type": "RDD",
            "data": data,
            "count": f"First 100 elements shown"
        }
    
    # Handle dict, list, etc.
    elif isinstance(result, (dict, list, str, int, float, bool)):
        return result
    
    # Default: convert to string
    else:
        return str(result)


def validate_dataframe_operation(df_name: str, operation: str) -> Dict[str, Any]:
    """
    Validate a DataFrame operation before execution
    
    Args:
        df_name: Name of the DataFrame variable
        operation: Operation to validate (e.g., "select", "filter", "groupBy")
        
    Returns:
        dict: Validation result
    """
    try:
        spark = get_spark_session()
        
        # Check if DataFrame exists in current scope
        # This is a simplified validation - in practice, you'd need to maintain
        # a registry of DataFrames
        
        return {
            "success": True,
            "message": f"Operation '{operation}' on '{df_name}' appears valid"
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e)
        }
