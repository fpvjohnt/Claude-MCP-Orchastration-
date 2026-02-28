# Pandas and Excel MCP Setup

## Overview
You now have two new MCP servers configured for CSV and Excel data workflows:

### 1. Pandas MCP Server
**Location:** `/Users/nrjs/mcp-servers/pandas-mcp`
**Purpose:** Advanced data analysis, transformation, and visualization

**Capabilities:**
- CSV file reading and metadata extraction
- Pandas code execution for data manipulation
- Interactive chart generation (bar, line, pie charts)
- Statistical analysis and data transformations
- Memory-optimized processing for large files

**Tools Available:**
- `extract_metadata` - Analyze CSV/Excel structure and types
- `execute_pandas_code` - Run pandas operations on your data
- `generate_chart` - Create interactive visualizations

### 2. Excel MCP Server
**Location:** `/Users/nrjs/mcp-servers/excel-mcp`
**Purpose:** Excel file manipulation without Microsoft Excel

**Capabilities:**
- Create, read, and modify Excel workbooks (.xlsx, .xlsm)
- Worksheet operations (create, rename, delete)
- Cell reading/writing with formulas
- Formatting (fonts, colors, borders, alignment)
- Charts, pivot tables, and Excel tables
- Data validation and conditional formatting

**Default Excel Files Path:** `/Users/nrjs/Desktop`

## Configuration

Your Claude Desktop config at `~/Library/Application Support/Claude/claude_desktop_config.json` now includes:

```json
"pandas-mcp": {
  "command": "/Users/nrjs/mcp-servers/pandas-mcp/venv/bin/python",
  "args": ["/Users/nrjs/mcp-servers/pandas-mcp/server.py"],
  "env": {}
},
"excel-mcp": {
  "command": "/Users/nrjs/mcp-servers/excel-mcp/venv/bin/python",
  "args": ["-m", "excel_mcp"],
  "env": {
    "EXCEL_FILES_PATH": "/Users/nrjs/Desktop"
  }
}
```

## Removed
- **ServiceNow MCP** has been removed from the configuration

## Usage Examples

### Pandas MCP
```
"Analyze this CSV file and show me the summary statistics"
"Clean this dataset and remove duplicate rows"
"Create a bar chart showing sales by region"
"Merge these two CSV files on the customer_id column"
```

### Excel MCP
```
"Create a new Excel workbook with a summary sheet"
"Add a pivot table to analyze this data"
"Format column A as currency with 2 decimal places"
"Create a chart from the data in range A1:D10"
```

## Workflow Integration

### Your Complete Analytics Stack:
1. **Data Collection:** Jira (JiraPull) → Export CSV
2. **Data Processing:** Pandas MCP → Clean/transform CSV
3. **Data Storage:** Excel MCP → Create formatted workbooks
4. **Visualization:** Tableau/Looker → Dashboards
5. **Collaboration:** Slack/Confluence → Share insights

## Next Steps

1. **Restart Claude Desktop** to load the new MCP servers
2. Look for "pandas-mcp" and "excel-mcp" in the MCP tools list
3. Try analyzing a CSV file or creating an Excel workbook

## Troubleshooting

### Pandas MCP Issues
- Charts are saved to: `/Users/nrjs/mcp-servers/pandas-mcp/charts/`
- Logs available at: `/Users/nrjs/mcp-servers/pandas-mcp/logs/`

### Excel MCP Issues
- Change Excel files path by updating `EXCEL_FILES_PATH` in config
- Supported formats: .xlsx, .xlsm, .xltx, .xltm

## Documentation
- Pandas MCP: https://github.com/marlonluo2018/pandas-mcp-server
- Excel MCP: https://github.com/haris-musa/excel-mcp-server
