"""
Spark Session Management
Handles creation, configuration, and lifecycle of SparkSession
"""

import logging
from typing import Optional
from pyspark.sql import SparkSession
from pyspark import SparkConf
from core import config

logger = logging.getLogger(__name__)

# Global Spark session instance
_spark_session: Optional[SparkSession] = None


def get_spark_session(force_new: bool = False) -> SparkSession:
    """
    Get or create Spark session with configuration from environment
    
    Args:
        force_new: Force creation of new session (stops existing one)
        
    Returns:
        SparkSession: Configured Spark session
    """
    global _spark_session
    
    if force_new and _spark_session:
        logger.info("Stopping existing Spark session")
        _spark_session.stop()
        _spark_session = None
    
    if _spark_session is None:
        logger.info(f"Creating new Spark session: {config.SPARK_APP_NAME}")
        _spark_session = _create_spark_session()
    
    return _spark_session


def _create_spark_session() -> SparkSession:
    """Create a new Spark session with all configurations"""
    
    # Build SparkConf
    conf = SparkConf()
    
    # Basic Configuration
    conf.set("spark.app.name", config.SPARK_APP_NAME)
    conf.set("spark.master", config.SPARK_MASTER)
    
    # Memory Configuration
    conf.set("spark.driver.memory", config.SPARK_DRIVER_MEMORY)
    conf.set("spark.executor.memory", config.SPARK_EXECUTOR_MEMORY)
    conf.set("spark.executor.cores", config.SPARK_EXECUTOR_CORES)
    
    # Performance Tuning
    conf.set("spark.sql.shuffle.partitions", str(config.SPARK_SHUFFLE_PARTITIONS))
    conf.set("spark.default.parallelism", str(config.SPARK_DEFAULT_PARALLELISM))
    
    # Dynamic Allocation
    if config.SPARK_DYNAMIC_ALLOCATION:
        conf.set("spark.dynamicAllocation.enabled", "true")
        conf.set("spark.shuffle.service.enabled", "true")
    
    # UI Configuration
    if not config.SPARK_UI_ENABLED:
        conf.set("spark.ui.enabled", "false")
    else:
        conf.set("spark.ui.port", config.SPARK_UI_PORT)
    
    # Delta Lake Support
    if config.ENABLE_DELTA_LAKE:
        logger.info("Enabling Delta Lake support")
        conf.set("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        conf.set("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
    
    # Iceberg Support
    if config.ENABLE_ICEBERG:
        logger.info("Enabling Apache Iceberg support")
        conf.set("spark.sql.extensions", "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions")
        conf.set("spark.sql.catalog.spark_catalog", "org.apache.iceberg.spark.SparkSessionCatalog")
        conf.set("spark.sql.catalog.spark_catalog.type", "hive")
        conf.set("spark.sql.catalog.local", "org.apache.iceberg.spark.SparkCatalog")
        conf.set("spark.sql.catalog.local.type", "hadoop")
        conf.set("spark.sql.catalog.local.warehouse", str(config.OUTPUT_DIR / "iceberg-warehouse"))
    
    # Create SparkSession
    builder = SparkSession.builder.config(conf=conf)
    
    # Enable Hive support if needed
    if config.SPARK_CLUSTER_MODE != "local":
        builder = builder.enableHiveSupport()
    
    spark = builder.getOrCreate()
    
    # Set log level
    spark.sparkContext.setLogLevel(config.SPARK_LOG_LEVEL)
    
    logger.info(f"Spark session created successfully")
    logger.info(f"Spark version: {spark.version}")
    logger.info(f"Spark master: {spark.sparkContext.master}")
    logger.info(f"Spark app name: {spark.sparkContext.appName}")
    
    return spark


def stop_spark_session():
    """Stop the global Spark session"""
    global _spark_session
    
    if _spark_session:
        logger.info("Stopping Spark session")
        _spark_session.stop()
        _spark_session = None
    else:
        logger.warning("No active Spark session to stop")


def get_spark_info() -> dict:
    """
    Get information about the current Spark session
    
    Returns:
        dict: Spark session information including version, config, and status
    """
    global _spark_session
    
    if _spark_session is None:
        return {
            "status": "not_initialized",
            "message": "No active Spark session"
        }
    
    sc = _spark_session.sparkContext
    
    info = {
        "status": "active",
        "app_name": sc.appName,
        "app_id": sc.applicationId,
        "spark_version": _spark_session.version,
        "master": sc.master,
        "spark_user": sc.sparkUser(),
        "default_parallelism": sc.defaultParallelism,
        "ui_web_url": sc.uiWebUrl,
        "configuration": {
            "driver_memory": sc.getConf().get("spark.driver.memory"),
            "executor_memory": sc.getConf().get("spark.executor.memory"),
            "executor_cores": sc.getConf().get("spark.executor.cores"),
            "shuffle_partitions": sc.getConf().get("spark.sql.shuffle.partitions"),
        }
    }
    
    return info


def restart_spark_session() -> dict:
    """
    Restart the Spark session with current configuration
    
    Returns:
        dict: Status and info about the new session
    """
    try:
        stop_spark_session()
        spark = get_spark_session(force_new=True)
        
        return {
            "success": True,
            "message": "Spark session restarted successfully",
            "session_info": get_spark_info()
        }
    except Exception as e:
        logger.error(f"Failed to restart Spark session: {e}")
        return {
            "success": False,
            "error": str(e)
        }
