# Scala/Spark MCP Server

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Apache Spark 3.5+](https://img.shields.io/badge/spark-3.5+-orange.svg)](https://spark.apache.org/)

**Distributed data processing and analytics through Model Context Protocol (MCP)**

A comprehensive MCP server that enables AI assistants like Claude to execute Apache Spark workloads for large-scale data processing, SQL analytics, and machine learning pipelines.

---

## ✨ Key Features

- 🚀 **Distributed Computing** - Process petabyte-scale datasets with Apache Spark
- 💻 **PySpark Integration** - Execute PySpark code with security sandboxing
- 🔍 **Spark SQL** - Run SQL queries on distributed datasets
- 📊 **Multiple Formats** - CSV, Parquet, JSON, ORC, Avro, Delta Lake support
- ⚡ **Performance** - Caching, partitioning, and optimization tools
- 🛡️ **Security** - Sandboxed code execution with blacklist protection
- 🎯 **Easy Integration** - Simple MCP protocol integration with Claude Desktop/Warp

---

## 🎯 What is Scala/Spark?

**Apache Spark** is a unified analytics engine for large-scale data processing. It provides:
- **Speed**: 100x faster than Hadoop MapReduce for in-memory processing
- **Scalability**: Process data from GBs to petabytes
- **Unified Platform**: Batch processing, streaming, ML, and graph processing
- **Multi-language**: Scala, Python (PySpark), Java, R, SQL

**Use Spark when:**
- Dataset size > 10GB (pandas can't handle it)
- Need distributed processing across multiple machines
- Processing streaming data (Kafka, Kinesis, etc.)
- Building ML pipelines on large datasets
- Need SQL analytics on big data

---

## 🛠️ Installation

### Prerequisites

- **Python 3.10+**
- **Java 8 or 11** (required for Spark)
- **4GB+ RAM** recommended for local Spark

### Step 1: Verify Java Installation

```bash
java -version
# Should show Java 8 or 11
```

If Java is not installed:
```bash
# macOS
brew install openjdk@11

# Ubuntu/Debian
sudo apt-get install openjdk-11-jdk

# Set JAVA_HOME
export JAVA_HOME=$(/usr/libexec/java_home -v 11)  # macOS
export JAVA_HOME=/usr/lib/jvm/java-11-openjdk-amd64  # Linux
```

### Step 2: Clone and Install Dependencies

```bash
# Navigate to the scala-spark-mcp directory
cd scala-spark-mcp

# Create virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### Step 3: Configure Environment (Optional)

```bash
# Copy example configuration
cp .env.example .env

# Edit .env with your settings
nano .env
```

### Step 4: Test Installation

```bash
# Test the server
python server.py
```

---

## 🔧 Configuration

### Environment Variables

Key configuration options in `.env`:

```bash
# Spark Master
SPARK_MASTER=local[*]  # Use all CPU cores locally

# Memory Settings
SPARK_DRIVER_MEMORY=4g  # Driver memory
SPARK_EXECUTOR_MEMORY=4g  # Executor memory

# Performance
SPARK_SHUFFLE_PARTITIONS=200  # Parallelism level

# UI
SPARK_UI_ENABLED=true  # Access Spark UI at http://localhost:4040
```

### Cluster Modes

#### Local Mode (Default)
```bash
SPARK_MASTER=local[*]  # All cores
SPARK_MASTER=local[4]  # 4 cores
```

#### Standalone Cluster
```bash
SPARK_MASTER=spark://master-host:7077
SPARK_CLUSTER_MODE=standalone
```

#### YARN Cluster
```bash
SPARK_MASTER=yarn
SPARK_CLUSTER_MODE=yarn
SPARK_DEPLOY_MODE=client
```

#### Kubernetes
```bash
SPARK_MASTER=k8s://https://kubernetes-api:443
SPARK_CLUSTER_MODE=k8s
```

---

## 🚀 MCP Tools

The server exposes 11 powerful tools for Spark/Scala operations:

### 1. **get_session_info**
Get Spark session information (version, master, memory, UI URL).

```json
{
  "tool": "get_session_info"
}
```

### 2. **execute_pyspark**
Execute PySpark code with security checks.

```json
{
  "tool": "execute_pyspark",
  "args": {
    "code": "df = spark.read.csv('data.csv', header=True)\nresult = df.groupBy('category').count()"
  }
}
```

### 3. **run_spark_sql**
Run SQL queries on registered datasets.

```json
{
  "tool": "run_spark_sql",
  "args": {
    "query": "SELECT category, COUNT(*) as count FROM sales GROUP BY category"
  }
}
```

### 4. **read_data_file**
Load data files into Spark DataFrames.

```json
{
  "tool": "read_data_file",
  "args": {
    "file_path": "/path/to/data.csv",
    "format": "csv",
    "options": {"header": "true", "inferSchema": "true"}
  }
}
```

**Supported Formats:**
- CSV (`.csv`)
- Parquet (`.parquet`)
- JSON (`.json`)
- ORC (`.orc`)
- Avro (`.avro`)
- Delta Lake (`.delta`)

### 5. **write_data_file**
Write DataFrames to files.

```json
{
  "tool": "write_data_file",
  "args": {
    "temp_view_name": "sales_data",
    "output_path": "/output/sales.parquet",
    "format": "parquet",
    "mode": "overwrite",
    "partition_by": ["year", "month"]
  }
}
```

### 6. **dataframe_stats**
Get statistical summary of DataFrames.

```json
{
  "tool": "dataframe_stats",
  "args": {
    "temp_view_name": "sales_data"
  }
}
```

### 7. **list_temp_views**
List all registered temporary views/tables.

```json
{
  "tool": "list_temp_views"
}
```

### 8. **optimize_dataframe**
Optimize DataFrame performance (caching, repartitioning).

```json
{
  "tool": "optimize_dataframe",
  "args": {
    "temp_view_name": "large_dataset",
    "operation": "cache"
  }
}
```

**Operations:**
- `cache` - Cache in memory
- `persist` - Persist with storage level
- `unpersist` - Remove from cache
- `repartition` - Repartition data

### 9. **restart_session**
Restart Spark session (clear state).

```json
{
  "tool": "restart_session"
}
```

### 10. **execute_scala**
Execute Scala code (limited - requires additional setup).

```json
{
  "tool": "execute_scala",
  "args": {
    "scala_code": "val df = spark.read.csv(\"data.csv\")"
  }
}
```

---

## 💡 Usage Examples

### Example 1: Load and Analyze CSV Data

```
You: "Load sales_data.csv and show me top 10 products by revenue"

Claude (via MCP):
1. Calls read_data_file("sales_data.csv", "csv")
2. Calls run_spark_sql("SELECT product, SUM(revenue) as total_revenue 
   FROM sales_data GROUP BY product ORDER BY total_revenue DESC LIMIT 10")
3. Returns results
```

### Example 2: Process Large Parquet Dataset

```
You: "Process the 50GB transaction log, filter for errors, and save as parquet"

Claude (via MCP):
1. Calls read_data_file("/data/transactions.parquet", "parquet")
2. Calls run_spark_sql("SELECT * FROM transactions WHERE status = 'ERROR'")
3. Calls write_data_file("filtered_view", "/output/errors.parquet")
```

### Example 3: PySpark Transformation

```
You: "Apply PySpark transformations to clean the dataset"

Claude (via MCP):
Calls execute_pyspark with:
```python
from pyspark.sql.functions import col, trim, upper

df = spark.table("raw_data")
df_cleaned = df.filter(col("age") > 0) \
               .withColumn("name", trim(upper(col("name")))) \
               .dropDuplicates(["id"])
df_cleaned.createOrReplaceTempView("cleaned_data")
result = df_cleaned.count()
```

### Example 4: Performance Optimization

```
You: "Cache the frequently accessed dataset for faster queries"

Claude (via MCP):
1. Calls optimize_dataframe("large_dataset", "cache")
2. Dataset now cached in memory for faster access
```

---

## 🔍 Spark UI Monitoring

When `SPARK_UI_ENABLED=true`, access the Spark UI at:

**http://localhost:4040**

The UI shows:
- Jobs and stages
- Storage (cached DataFrames)
- Environment configuration
- Executors and tasks
- SQL query plans

---

## 📊 Performance Tips

### 1. Partitioning
```python
# Good: Repartition large datasets
df = df.repartition(200)  # 200 partitions

# Bad: Too few partitions
df = df.repartition(4)  # Underutilized
```

### 2. Caching
```python
# Cache frequently accessed DataFrames
df.cache()
df.count()  # Materialize cache
```

### 3. File Formats
- **Parquet**: Best for analytics (columnar, compressed)
- **CSV**: Human-readable but slow
- **ORC**: Good for Hive integration
- **Delta Lake**: ACID transactions, time travel

### 4. Memory Management
```bash
# Increase memory for large datasets
SPARK_DRIVER_MEMORY=8g
SPARK_EXECUTOR_MEMORY=16g
```

---

## 🔒 Security

### Code Execution Security

The server implements security checks:

**Blacklisted Operations:**
- File system access (`os.`, `open()`)
- System commands (`subprocess.`)
- Code evaluation (`eval()`, `exec()`)
- Dangerous imports (`import os`, `import sys`)

### File Access

Only configured file paths and formats are allowed.

---

## 🐛 Troubleshooting

### Issue: "JAVA_HOME not set"

**Solution:**
```bash
export JAVA_HOME=$(/usr/libexec/java_home -v 11)  # macOS
export JAVA_HOME=/usr/lib/jvm/java-11-openjdk-amd64  # Linux
```

### Issue: "Out of Memory"

**Solution:**
```bash
# Increase memory in .env
SPARK_DRIVER_MEMORY=8g
SPARK_EXECUTOR_MEMORY=8g
```

### Issue: "Too many partitions"

**Solution:**
```bash
# Reduce shuffle partitions
SPARK_SHUFFLE_PARTITIONS=50
```

### Issue: "Spark UI not accessible"

**Solution:**
```bash
# Check if port 4040 is available
SPARK_UI_PORT=4041  # Try different port
```

---

## 📁 Project Structure

```
scala-spark-mcp/
├── server.py              # Main MCP server
├── core/
│   ├── config.py         # Configuration management
│   ├── spark_session.py  # Spark session lifecycle
│   ├── execution.py      # Code execution engine
│   └── __init__.py
├── logs/                 # Application logs
├── output/               # Default output directory
├── checkpoints/          # Streaming checkpoints
├── requirements.txt      # Python dependencies
├── .env.example         # Configuration template
└── README.md            # This file
```

---

## 🆚 Scala/Spark vs Pandas

| Feature | Spark | Pandas |
|---------|-------|--------|
| **Data Size** | Petabytes | < 10GB |
| **Processing** | Distributed | Single machine |
| **Speed (big data)** | Excellent | Poor |
| **Learning Curve** | Steep | Gentle |
| **SQL Support** | Native | Limited |
| **Streaming** | Yes | No |
| **ML at Scale** | MLlib | scikit-learn |

**Use Spark when:**
- Data doesn't fit in memory
- Need distributed processing
- Processing streaming data
- Working with data lakes

**Use Pandas when:**
- Data < 10GB
- Quick prototyping
- Interactive analysis
- Simple transformations

---

## 📄 License

This project is licensed under the MIT License.

---

## 🌟 Credits

Built for enterprise data teams using Claude Desktop/Warp with Apache Spark integration.

---

## 📧 Support

For issues or questions:
- Check the [Troubleshooting](#-troubleshooting) section
- Review Spark documentation: https://spark.apache.org/docs/latest/
- Open an issue on GitHub

---

**Made with ❤️ for large-scale data processing**

[⬆ Back to top](#scalaspark-mcp-server)

---

## 📊 NEW: Dashboard Server

The Spark MCP now includes an **embedded Flask web server** that serves interactive HTML dashboards from your Spark analytics!

### Quick Start

```python
# Start the server
start_dashboard_server()  # http://localhost:8080

# Create a dashboard
read_data_file("sales.csv")
create_dashboard("sales", "Sales Analysis")
# Returns: http://localhost:8080/dashboard/{id}
```

### Dashboard Tools (5 new tools)

1. **start_dashboard_server** - Start web server on port 8080
2. **create_dashboard** - Create dashboard from Spark view
3. **create_sql_dashboard** - Execute SQL + create dashboard
4. **get_dashboard_server_status** - Check server status
5. **stop_dashboard_server** - Stop the server

**See DASHBOARD_QUICK_START.md and DASHBOARD_GUIDE.md for full documentation.**

