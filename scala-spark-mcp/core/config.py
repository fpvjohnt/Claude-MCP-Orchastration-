"""
Scala/Spark MCP Server Configuration
Centralized configuration for Spark settings, security, and resource management
"""

import os
import logging
from pathlib import Path
from logging.handlers import RotatingFileHandler
from mcp.server import FastMCP

# Initialize FastMCP
mcp = FastMCP("scala-spark-mcp")

# ============================================================================
# PATHS
# ============================================================================
BASE_DIR = Path(__file__).parent.parent
LOGS_DIR = BASE_DIR / "logs"
OUTPUT_DIR = BASE_DIR / "output"
CHECKPOINTS_DIR = BASE_DIR / "checkpoints"

# Create directories
LOGS_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)
CHECKPOINTS_DIR.mkdir(exist_ok=True)

# ============================================================================
# LOGGING CONFIGURATION
# ============================================================================
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
LOG_FILE = LOGS_DIR / "spark_mcp.log"
LOG_MAX_BYTES = int(os.getenv("LOG_MAX_BYTES", 10 * 1024 * 1024))  # 10MB
LOG_BACKUP_COUNT = int(os.getenv("LOG_BACKUP_COUNT", 5))

# ============================================================================
# SPARK CONFIGURATION
# ============================================================================

# Spark Session Settings
SPARK_APP_NAME = os.getenv("SPARK_APP_NAME", "MCP-Spark-Server")
SPARK_MASTER = os.getenv("SPARK_MASTER", "local[*]")  # local[*] uses all cores
SPARK_LOG_LEVEL = os.getenv("SPARK_LOG_LEVEL", "WARN")

# Memory Settings
SPARK_DRIVER_MEMORY = os.getenv("SPARK_DRIVER_MEMORY", "4g")
SPARK_EXECUTOR_MEMORY = os.getenv("SPARK_EXECUTOR_MEMORY", "4g")
SPARK_EXECUTOR_CORES = os.getenv("SPARK_EXECUTOR_CORES", "2")

# Spark UI and Monitoring
SPARK_UI_PORT = os.getenv("SPARK_UI_PORT", "4040")
SPARK_UI_ENABLED = os.getenv("SPARK_UI_ENABLED", "true").lower() == "true"

# Advanced Spark Settings
SPARK_SHUFFLE_PARTITIONS = int(os.getenv("SPARK_SHUFFLE_PARTITIONS", "200"))
SPARK_DEFAULT_PARALLELISM = int(os.getenv("SPARK_DEFAULT_PARALLELISM", "8"))
SPARK_DYNAMIC_ALLOCATION = os.getenv("SPARK_DYNAMIC_ALLOCATION", "false").lower() == "true"

# Cluster Configuration (for connecting to external clusters)
SPARK_CLUSTER_MODE = os.getenv("SPARK_CLUSTER_MODE", "local")  # local, yarn, k8s, mesos
SPARK_DEPLOY_MODE = os.getenv("SPARK_DEPLOY_MODE", "client")  # client or cluster

# Delta Lake / Iceberg Support
ENABLE_DELTA_LAKE = os.getenv("ENABLE_DELTA_LAKE", "false").lower() == "true"
ENABLE_ICEBERG = os.getenv("ENABLE_ICEBERG", "false").lower() == "true"

# Databricks Configuration (optional)
DATABRICKS_HOST = os.getenv("DATABRICKS_HOST", "")
DATABRICKS_TOKEN = os.getenv("DATABRICKS_TOKEN", "")
DATABRICKS_CLUSTER_ID = os.getenv("DATABRICKS_CLUSTER_ID", "")

# ============================================================================
# SECURITY & LIMITS
# ============================================================================

# Code Execution Security
MAX_EXECUTION_TIME = int(os.getenv("MAX_EXECUTION_TIME", "300"))  # 5 minutes
MAX_RESULT_SIZE_MB = int(os.getenv("MAX_RESULT_SIZE_MB", "100"))
ENABLE_CODE_EXECUTION = os.getenv("ENABLE_CODE_EXECUTION", "true").lower() == "true"

# Blacklist for dangerous operations
BLACKLIST_KEYWORDS = [
    "os.",
    "sys.",
    "subprocess.",
    "eval(",
    "exec(",
    "compile(",
    "__import__",
    "open(",
    "file(",
    "input(",
    "raw_input(",
    "execfile(",
    "reload(",
]

# File Access Restrictions
MAX_FILE_SIZE_MB = int(os.getenv("MAX_FILE_SIZE_MB", "500"))
ALLOWED_FILE_EXTENSIONS = [".csv", ".parquet", ".json", ".orc", ".avro", ".txt", ".delta"]

# ============================================================================
# DATA FORMAT SETTINGS
# ============================================================================

# CSV Settings
CSV_HEADER = os.getenv("CSV_HEADER", "true").lower() == "true"
CSV_INFER_SCHEMA = os.getenv("CSV_INFER_SCHEMA", "true").lower() == "true"
CSV_SEPARATOR = os.getenv("CSV_SEPARATOR", ",")

# Parquet Settings
PARQUET_COMPRESSION = os.getenv("PARQUET_COMPRESSION", "snappy")  # snappy, gzip, lzo, brotli

# Output Settings
DEFAULT_OUTPUT_FORMAT = os.getenv("DEFAULT_OUTPUT_FORMAT", "parquet")  # parquet, csv, json
DEFAULT_WRITE_MODE = os.getenv("DEFAULT_WRITE_MODE", "overwrite")  # overwrite, append, ignore, error

# ============================================================================
# STREAMING CONFIGURATION
# ============================================================================

STREAMING_TRIGGER_INTERVAL = os.getenv("STREAMING_TRIGGER_INTERVAL", "5 seconds")
STREAMING_CHECKPOINT_LOCATION = CHECKPOINTS_DIR / "streaming"
STREAMING_CHECKPOINT_LOCATION.mkdir(exist_ok=True)

# Kafka Settings (optional)
KAFKA_BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "")

# ============================================================================
# ML / MLlib CONFIGURATION
# ============================================================================

ML_MODEL_PATH = BASE_DIR / "models"
ML_MODEL_PATH.mkdir(exist_ok=True)

# ============================================================================
# FEATURE FLAGS
# ============================================================================

ENABLE_STREAMING = os.getenv("ENABLE_STREAMING", "true").lower() == "true"
ENABLE_ML_PIPELINE = os.getenv("ENABLE_ML_PIPELINE", "true").lower() == "true"
ENABLE_SQL_QUERIES = os.getenv("ENABLE_SQL_QUERIES", "true").lower() == "true"
ENABLE_SCALA_CODE = os.getenv("ENABLE_SCALA_CODE", "true").lower() == "true"

# ============================================================================
# LOGGING SETUP
# ============================================================================

def setup_logging():
    """Configure logging for the Spark MCP server"""
    log_dir = os.path.dirname(LOG_FILE)
    os.makedirs(log_dir, exist_ok=True)
    
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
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
    
    return LOG_FILE


logger = logging.getLogger(__name__)
