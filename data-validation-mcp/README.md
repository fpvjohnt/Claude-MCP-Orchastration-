# Data Validation MCP

A comprehensive validation and data quality MCP server that ensures 100% data integrity for Tableau, Looker, and other BI tools.

## 🎯 Purpose

This MCP acts as a **quality gate** for your data workflows, ensuring:
- ✅ 100% data integrity with checksums and validation
- ✅ Prevention of hallucinated or corrupted data
- ✅ BI platform readiness (Tableau, Looker/BigQuery)
- ✅ Cross-system data consistency
- ✅ Comprehensive audit trails

## 🚀 Key Features

### 1. Data Quality Scoring (0-100)
- **Completeness**: Measures missing data
- **Consistency**: Validates data types
- **Uniqueness**: Detects duplicates
- **Validity**: Checks required fields

### 2. Platform-Specific Validation
- **Tableau**: Column headers, date formats, special characters
- **Looker/BigQuery**: Reserved keywords, naming rules, compatibility

### 3. Cross-System Validation
- Compare datasets from different systems (e.g., Jira ↔ ServiceNow)
- Identify missing records and value mismatches
- Calculate sync percentages

### 4. Comprehensive Reporting
- Markdown and JSON reports
- Saved to `~/Desktop/Validation Reports`
- Includes checksums for audit trails

## 📦 Installation

### 1. Set up Python environment

```bash
cd /Users/nrjs/Desktop/claude-mcp-collection/data-validation-mcp
python3 -m venv venv
source venv/bin/activate
pip install mcp
```

### 2. Add to Claude Desktop Configuration

Edit `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "data-validation": {
      "command": "/Users/nrjs/Desktop/claude-mcp-collection/data-validation-mcp/venv/bin/python",
      "args": [
        "/Users/nrjs/Desktop/claude-mcp-collection/data-validation-mcp/validation_mcp_server.py"
      ],
      "env": {}
    }
  }
}
```

### 3. Restart Claude Desktop

## 🛠️ Available Tools

### `validate_csv_file`
Comprehensive CSV validation with quality scoring

**Example:**
```
Validate the file at ~/Desktop/Jira Weekly Pull/jira_tickets_20250213.csv 
with required fields: ticket_key, status, summary
```

**Returns:**
- Structure validation (row count, column count, malformed rows)
- Data quality score (0-100 with grade A+ to F)
- Component scores (completeness, consistency, uniqueness, validity)
- Duplicate detection
- Checksum for integrity verification

---

### `validate_tableau_readiness`
Check if CSV is ready for Tableau import

**Example:**
```
Check if ~/Desktop/data/sales_data.csv is ready for Tableau.
Required columns: date, store_number, sales_amount
```

**Returns:**
- Tableau compatibility status
- Header validation (special characters, spaces)
- Required column verification
- Date format validation
- Recommendations

---

### `validate_looker_readiness`
Check if CSV is ready for Looker/BigQuery

**Example:**
```
Validate ~/Desktop/data/user_data.csv for Looker/BigQuery import
```

**Returns:**
- BigQuery compatibility status
- Reserved keyword checks
- Column naming rule validation
- Recommendations for partitioning and optimization

---

### `compare_two_datasets`
Compare two CSV files for data sync validation

**Example:**
```
Compare Jira export at ~/Desktop/jira_tickets.csv 
with ServiceNow export at ~/Desktop/servicenow_incidents.csv
using 'ticket_key' as the key column
```

**Returns:**
- Sync percentage
- Missing records in each system
- Value mismatches for common records
- Sync status and recommendations

---

### `generate_full_validation_report`
Generate comprehensive validation report (all checks)

**Example:**
```
Generate a full validation report for ~/Desktop/Jira Weekly Pull/jira_tickets_20250213.csv
with required fields: ticket_key, summary, status
and Tableau required columns: ticket_key, summary, store_number, created, updated
```

**Returns:**
- Complete validation report in Markdown format
- All validation checks combined
- Saved to `~/Desktop/Validation Reports/`
- Includes all recommendations

---

### `check_data_freshness`
Verify file has been recently updated

**Example:**
```
Check if ~/Desktop/data/daily_metrics.csv is fresh (max 24 hours old)
```

**Returns:**
- File age in hours
- Freshness status
- Last modified timestamp
- Recommendations

## 📊 Integration with Existing MCPs

### With Jira MCP
```
1. Pull Jira tickets using JiraPull MCP
2. Validate the exported CSV using data-validation MCP
3. Check Tableau readiness before importing
```

### With Looker MCP
```
1. Export data to CSV
2. Validate for BigQuery compatibility
3. Check for reserved keywords and naming issues
```

### Cross-System Validation
```
1. Export from Jira
2. Export from ServiceNow (via SQL MCP)
3. Compare both datasets to ensure sync
```

## 🎓 Usage Examples

### Example 1: Basic CSV Validation
```
Validate ~/Desktop/data.csv and check for:
- Required fields: id, name, email
- Unique key columns: id
```

**Response includes:**
- Quality score: 94.5/100 (A)
- Completeness: 98.2/100
- Consistency: 95.0/100
- Uniqueness: 100/100 (no duplicates)
- Validity: 95.0/100

### Example 2: Tableau Readiness Check
```
I need to import ~/Desktop/sales_report.csv into Tableau.
Check if it's ready and needs columns: date, store_id, revenue
```

**Response:**
- ✅ Tableau Ready
- All required columns present
- ⚠️ Warning: Column 'store id' contains spaces - recommend using 'store_id'
- Recommendation: Configure data source refresh schedule

### Example 3: Cross-System Validation
```
Compare my Jira export with ServiceNow to see if they're in sync
File 1: ~/Desktop/Jira Weekly Pull/jira_tickets_20250213.csv
File 2: ~/Desktop/servicenow_export.csv
Key: ticket_key
```

**Response:**
- Sync Percentage: 97.3%
- Missing in ServiceNow: 12 tickets
- Missing in Jira: 3 tickets
- Value Mismatches: 8 status differences
- Status: ⚠️ Sync issues detected (2.7% discrepancy)

### Example 4: Full Validation Report
```
Generate a complete validation report for 
~/Desktop/monthly_data.csv including all checks
```

**Response:**
Comprehensive Markdown report saved to:
`~/Desktop/Validation Reports/monthly_data_validation_20250213_193420.md`

Report includes:
- Overall Data Quality (score + grade)
- File Structure Analysis
- Tableau Readiness
- Looker/BigQuery Readiness
- All Recommendations

## 📈 Data Quality Scoring

### Score Components (25 points each)

**Completeness (25 points)**
- Measures percentage of non-empty cells
- Deducts points for missing data

**Consistency (25 points)**
- Checks data type consistency per column
- Validates against expected schema if provided

**Uniqueness (25 points)**
- Detects duplicate rows or key violations
- Full points if no duplicates found

**Validity (25 points)**
- Ensures required fields are present
- Validates field formats and ranges

### Grading Scale
- **A+ (95-100)**: Excellent data quality
- **A (90-94)**: Very good, minor issues
- **B+ (85-89)**: Good, some issues to address
- **B (80-84)**: Acceptable, needs improvement
- **C+ (75-79)**: Below standard, significant issues
- **C (70-74)**: Poor, major issues
- **D (60-69)**: Very poor, extensive problems
- **F (<60)**: Unacceptable, requires immediate attention

## 🔍 Best Practices

### 1. Always Validate Before Import
Run validation checks on all CSV files before importing to Tableau or Looker.

### 2. Set Up Required Fields
Define which fields are critical for your use case to ensure completeness.

### 3. Check Data Freshness
For automated refreshes, verify files are being updated as expected.

### 4. Cross-System Validation
When syncing data between systems (Jira ↔ ServiceNow), regularly compare exports.

### 5. Keep Validation Reports
Save reports for audit trails and trend analysis.

### 6. Address Issues Promptly
Fix data quality issues as soon as they're identified to prevent downstream problems.

## 🔗 Works With

- ✅ **JiraPull MCP**: Validate Jira exports
- ✅ **Looker MCP**: Validate before BigQuery import
- ✅ **Tableau MCP**: Validate before Tableau Server upload
- ✅ **Pandas MCP**: Validate transformed data
- ✅ **Excel MCP**: Validate Excel-to-CSV conversions
- ✅ **SQL MCP**: Cross-validate SQL query results

## 📝 Output Locations

- **Validation Reports**: `~/Desktop/Validation Reports/`
- **Report Format**: Markdown (.md) and JSON
- **Naming**: `{filename}_validation_{timestamp}.md`

## 🆘 Troubleshooting

### Issue: "File not found"
- Ensure absolute paths are used
- Check file permissions

### Issue: "Encoding error"
- CSV must be UTF-8 encoded
- Try converting file encoding first

### Issue: Low quality score
- Review component scores to identify the problem area
- Check validation report for specific issues

### Issue: Tableau/Looker not ready
- Fix column naming issues
- Remove special characters from headers
- Ensure date formats are consistent

## 🎯 Use Cases

1. **Pre-Import Validation**: Check data before loading into BI tools
2. **Data Pipeline Quality Gates**: Ensure ETL outputs meet standards
3. **Cross-System Sync Verification**: Validate data consistency
4. **Audit and Compliance**: Generate validation trails
5. **Data Quality Monitoring**: Track quality scores over time
6. **Issue Prevention**: Catch problems before they reach dashboards

## 📊 Example Workflow

```
User: "I just pulled Jira tickets to ~/Desktop/Jira Weekly Pull/jira_tickets_20250213.csv"

1. Validate CSV structure and quality
2. Check Tableau readiness
3. Compare with previous export to detect anomalies
4. Generate full validation report
5. Import to Tableau if validation passes
```

## 🚀 What's Next?

This validation MCP ensures your data is **100% accurate** before it reaches your dashboards, preventing:
- ❌ Hallucinated data
- ❌ Duplicate records
- ❌ Missing required fields
- ❌ Type inconsistencies
- ❌ Cross-system sync issues

All validated data comes with **checksums** and **comprehensive reports** for full audit trails.
