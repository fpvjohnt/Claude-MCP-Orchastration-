"""
Looker Studio Tool Implementations
Additional tools to be integrated into looker_mcp_server.py

These are the 18 new Looker Studio-specific tools.
Copy these methods into the LookerMCPServer class in looker_mcp_server.py
"""

# Add these methods to the LookerMCPServer class, right before async def run(self):

async def _generate_dashboard_template(self, args):
    """Generate Looker Studio dashboard template"""
    industry = args["industry"]
    use_case = args["use_case"]
    
    response = f"## 📊 {industry.title()} - {use_case.title()} Dashboard Template\n\n"
    
    templates = {
        "retail": {
            "sales dashboard": {
                "kpis": ["Total Revenue", "Units Sold", "Average Order Value", "YoY Growth %"],
                "charts": [
                    {"type": "Time Series", "title": "Revenue Trend", "dim": "Date", "metric": "Revenue"},
                    {"type": "Bar Chart", "title": "Top Products", "dim": "Product", "metric": "Revenue"},
                    {"type": "Geo Map", "title": "Sales by Region", "dim": "Region", "metric": "Revenue"},
                    {"type": "Table", "title": "Detailed Orders", "dims": ["Date", "Product", "Customer"], "metrics": ["Revenue", "Units"]},
                ]
            }
        },
        "saas": {
            "marketing analytics": {
                "kpis": ["Total Leads", "Conversion Rate", "Cost Per Lead", "MQL to SQL %"],
                "charts": [
                    {"type": "Time Series", "title": "Lead Generation Trend", "dim": "Date", "metric": "Leads"},
                    {"type": "Funnel", "title": "Conversion Funnel", "stages": ["Visitors", "Leads", "MQLs", "SQLs", "Customers"]},
                    {"type": "Bar Chart", "title": "Leads by Channel", "dim": "Channel", "metric": "Leads"},
                    {"type": "Scatter", "title": "Cost vs Conversion", "x": "Cost Per Lead", "y": "Conversion Rate"},
                ]
            }
        },
        "operations": {
            "operations kpis": {
                "kpis": ["On-Time Delivery %", "Avg Processing Time", "Error Rate", "Capacity Utilization"],
                "charts": [
                    {"type": "Scorecard", "title": "Daily Performance", "metric": "On-Time %"},
                    {"type": "Time Series", "title": "Processing Time Trend", "dim": "Date", "metric": "Avg Time"},
                    {"type": "Bar Chart", "title": "Performance by Team", "dim": "Team", "metric": "Efficiency"},
                    {"type": "Table", "title": "Issue Log", "dims": ["Date", "Issue Type", "Status"], "metrics": ["Count", "Resolution Time"]},
                ]
            }
        }
    }
    
    # Try to find matching template
    template = templates.get(industry.lower(), {}).get(use_case.lower())
    
    if not template:
        # Generic template
        template = {
            "kpis": ["KPI 1", "KPI 2", "KPI 3", "KPI 4"],
            "charts": [
                {"type": "Time Series", "title": "Trend Over Time"},
                {"type": "Bar Chart", "title": "Comparison by Category"},
                {"type": "Table", "title": "Detailed Data"},
            ]
        }
    
    response += "### 🎯 KPI Scorecards (Top Row):\n\n"
    for i, kpi in enumerate(template["kpis"], 1):
        response += f"{i}. **{kpi}**\n"
    
    response += "\n### 📊 Chart Recommendations:\n\n"
    for i, chart in enumerate(template["charts"], 1):
        response += f"{i}. **{chart['title']}** ({chart['type']})\n"
        if 'dim' in chart:
            response += f"   - Dimension: {chart['dim']}\n"
        if 'metric' in chart:
            response += f"   - Metric: {chart['metric']}\n"
        response += "\n"
    
    response += "### 🏗️ Setup Instructions:\n\n"
    response += "1. **Create New Report** in Looker Studio\n"
    response += "2. **Connect Data Source** (BigQuery, Sheets, etc.)\n"
    response += "3. **Add KPI Scorecards** at the top in 4-column layout\n"
    response += "4. **Add Charts** from recommendations above\n"
    response += "5. **Add Date Range Control** (top-right)\n"
    response += "6. **Style** with consistent colors and fonts\n"
    response += "7. **Test** with different date ranges and filters\n\n"
    
    response += "### 💡 Pro Tips:\n"
    response += "- Use consistent time periods across all charts\n"
    response += "- Add drill-down capabilities to charts\n"
    response += "- Include data refresh timestamp\n"
    response += "- Test mobile view before sharing\n"
    
    return [{"type": "text", "text": response}]

async def _guide_data_source_connection(self, args):
    """Guide for connecting data sources to Looker Studio"""
    source_type = args["source_type"]
    
    response = f"## 🔗 Connecting {source_type} to Looker Studio\n\n"
    
    guides = {
        "BigQuery": {
            "steps": [
                "Open your Looker Studio report",
                "Click 'Resource' → 'Manage added data sources' → 'Add a data source'",
                "Search for and select 'BigQuery'",
                "Authorize Looker Studio to access your Google Cloud project",
                "Select: Project → Dataset → Table",
                "Click 'Connect' in top-right",
                "Configure field types and aggregations if needed",
                "Click 'Add to Report'"
            ],
            "tips": [
                "Use partitioned tables for better performance",
                "Apply filters at data source level to reduce costs",
                "Create custom queries for complex joins",
                "Cache frequently used queries"
            ]
        },
        "Google Sheets": {
            "steps": [
                "Open your Looker Studio report",
                "Click 'Add Data' → 'Google Sheets'",
                "Select the spreadsheet from your Drive",
                "Choose the specific sheet/tab",
                "Select if data has headers (usually yes)",
                "Click 'Add'",
                "Configure field types in data source settings"
            ],
            "tips": [
                "Keep sheets under 100MB for best performance",
                "Use named ranges for dynamic data",
                "Remove unnecessary columns/rows",
                "Format data as a proper table (no merged cells)"
            ]
        },
        "CSV Upload": {
            "steps": [
                "Open your Looker Studio report",
                "Click 'Create' → 'Data source'",
                "Select 'File Upload'",
                "Choose your CSV file (max 100MB)",
                "Map column types",
                "Click 'Connect'",
                "Add to your report"
            ],
            "tips": [
                "CSV is not refreshable - use for static data only",
                "For regular updates, use Google Sheets or BigQuery instead",
                "Ensure CSV is UTF-8 encoded",
                "First row should be column headers"
            ]
        },
        "MySQL": {
            "steps": [
                "Ensure your MySQL database is accessible (not behind firewall)",
                "In Looker Studio, click 'Create' → 'Data Source'",
                "Search for 'MySQL'",
                "Enter connection details: Host, Port (3306), Database",
                "Choose authentication: Username/Password or SSL",
                "Test connection",
                "Select tables or write custom SQL",
                "Click 'Connect'"
            ],
            "tips": [
                "Whitelist Looker Studio IP ranges if using firewall",
                "Use read-only database user for security",
                "Index frequently filtered columns",
                "Consider creating views for complex queries"
            ]
        }
    }
    
    guide = guides.get(source_type, {
        "steps": [
            "Open Looker Studio report",
            "Click 'Add Data'",
            f"Search for '{source_type}' connector",
            "Follow the connector-specific authentication flow",
            "Select your data",
            "Configure fields and add to report"
        ],
        "tips": [
            "Check Looker Studio's connector gallery for specific instructions",
            "Ensure you have necessary permissions",
            "Test with small dataset first"
        ]
    })
    
    response += "### 📝 Step-by-Step:\n\n"
    for i, step in enumerate(guide["steps"], 1):
        response += f"{i}. {step}\n"
    
    response += "\n### 💡 Tips & Best Practices:\n\n"
    for tip in guide["tips"]:
        response += f"- {tip}\n"
    
    response += "\n### 🔧 Troubleshooting:\n\n"
    response += "**Common Issues:**\n"
    response += "- **Authentication Failed:** Check permissions and credentials\n"
    response += "- **Data Not Showing:** Verify table/sheet permissions\n"
    response += "- **Slow Performance:** Apply filters at source level\n"
    response += "- **Schema Changes:** Refresh fields in data source settings\n\n"
    
    response += "**Need Help?**\n"
    response += "- Check Looker Studio Community for connector-specific issues\n"
    response += "- Use 'Report an issue' in Looker Studio for bugs\n"
    
    return [{"type": "text", "text": response}]

async def _setup_data_blend(self, args):
    """Setup data blending in Looker Studio"""
    primary = args["primary_source"]
    secondary = args["secondary_source"]
    join_key = args["join_key"]
    
    response = f"## 🔀 Data Blending Guide\n\n"
    response += f"**Primary Source:** {primary}\n"
    response += f"**Secondary Source:** {secondary}\n"
    response += f"**Join Key:** {join_key}\n\n"
    
    response += "### 📋 Steps to Create Data Blend:\n\n"
    response += "1. **Start with a chart** that uses your primary data source\n\n"
    response += "2. **Access Blend Data:**\n"
    response += "   - Select the chart\n"
    response += "   - In Data tab, click 'Blend Data' button\n"
    response += "   - This creates a new blended data source\n\n"
    
    response += "3. **Configure Primary Source:**\n"
    response += f"   - Should already be set to {primary}\n"
    response += f"   - Add '{join_key}' as a dimension\n"
    response += "   - Add any other dimensions/metrics you need\n\n"
    
    response += "4. **Add Secondary Source:**\n"
    response += "   - Click 'Add Another Data Source'\n"
    response += f"   - Select {secondary}\n"
    response += f"   - Join Configuration: Match '{join_key}' from both sources\n"
    response += "   - Add metrics from secondary source\n\n"
    
    response += "5. **Configure Join:**\n"
    response += "   - **Left Outer Join (Default):** Keeps all rows from primary, matching rows from secondary\n"
    response += "   - **Inner Join:** Only rows that match in both\n"
    response += "   - **Full Outer Join:** All rows from both sources\n"
    response += "   - **Cross Join:** Cartesian product (rarely used)\n\n"
    
    response += "6. **Add to Chart:**\n"
    response += "   - The blended data source is now available\n"
    response += "   - Add dimensions and metrics from both sources\n\n"
    
    response += "### ⚠️ Important Considerations:\n\n"
    response += f"**Join Key '{join_key}':**\n"
    response += "- Must have matching data types in both sources\n"
    response += "- Values must match exactly (case-sensitive)\n"
    response += "- Missing values will result in nulls (in left/right joins)\n\n"
    
    response += "**Performance:**\n"
    response += "- Blends can be slower than pre-joined data\n"
    response += "- Consider joining data in BigQuery before visualizing\n"
    response += "- Apply filters to reduce data volume\n\n"
    
    response += "**Common Pitfalls:**\n"
    response += "- ❌ Join key has different names in each source\n"
    response += "- ❌ Join key has different data types\n"
    response += "- ❌ Unexpected null values in join key\n"
    response += "- ❌ Many-to-many relationships causing row multiplication\n\n"
    
    response += "### 💡 Best Practices:\n"
    response += "- Test with small data samples first\n"
    response += "- Verify row counts match expectations\n"
    response += "- Document blend logic for team members\n"
    response += "- Consider creating views in your database instead\n"
    
    return [{"type": "text", "text": response}]

# Continue with remaining tools...
# Due to message length, I'll provide the rest in a separate response

print("Looker Studio Tools loaded successfully!")
print("Copy the methods above into looker_mcp_server.py LookerMCPServer class")
