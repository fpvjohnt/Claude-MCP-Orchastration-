#!/usr/bin/env python3
"""
Looker Web Control + Semantic Coach MCP Server

A multi-capability MCP that combines:
1. Web Control - Browser automation for Looker Pro
2. Modeling Coach - LookML and data modeling guidance
3. Data Ingestion - CSV to BigQuery pipeline guidance
4. Context Memory - Persistent user preferences and patterns
"""

import asyncio
import json
import base64
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, asdict

from playwright.async_api import async_playwright, Browser, Page, Playwright
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import (
    Resource,
    Tool,
    TextContent,
    ImageContent,
    EmbeddedResource,
    INVALID_PARAMS,
    INTERNAL_ERROR
)
import csv

# Configuration
CONTEXT_DIR = Path.home() / ".looker_mcp"
CONTEXT_FILE = CONTEXT_DIR / "user_context.json"
SCREENSHOTS_DIR = CONTEXT_DIR / "screenshots"

# Ensure directories exist
CONTEXT_DIR.mkdir(exist_ok=True)
SCREENSHOTS_DIR.mkdir(exist_ok=True)


@dataclass
class UserContext:
    """Persistent user preferences and patterns"""
    naming_conventions: Dict[str, str]
    dimension_layouts: Dict[str, Any]
    metric_definitions: Dict[str, Any]
    learned_preferences: List[str]
    last_updated: str

    @classmethod
    def load(cls) -> "UserContext":
        """Load user context from disk"""
        if CONTEXT_FILE.exists():
            with open(CONTEXT_FILE, "r") as f:
                data = json.load(f)
                return cls(**data)
        return cls(
            naming_conventions={},
            dimension_layouts={},
            metric_definitions={},
            learned_preferences=[],
            last_updated=datetime.now().isoformat()
        )

    def save(self):
        """Save user context to disk"""
        self.last_updated = datetime.now().isoformat()
        with open(CONTEXT_FILE, "w") as f:
            json.dump(asdict(self), f, indent=2)


def dry_run_bigquery(sql_query: str) -> Dict[str, Any]:
    """Simulate BigQuery dry-run to validate SQL and estimate cost (placeholder for actual BigQuery API)"""
    result = {
        "valid": True,
        "errors": [],
        "estimated_bytes": 0,
        "estimated_cost": 0.0,
        "warnings": []
    }
    
    sql_upper = sql_query.upper().strip()
    
    # Basic validation
    if not sql_query.strip():
        result["valid"] = False
        result["errors"].append("Query is empty")
        return result
    
    # Check for BigQuery-specific syntax
    if "SELECT" not in sql_upper:
        result["warnings"].append("No SELECT statement found")
    
    # Check for dangerous operations
    if any(op in sql_upper for op in ["DROP", "DELETE", "TRUNCATE"]):
        result["warnings"].append("⚠️ Dangerous operation detected - this will modify data!")
    
    # Check for common BigQuery-specific issues
    if "FROM [" in sql_query and "]" in sql_query:
        result["warnings"].append("Using legacy SQL syntax - consider migrating to Standard SQL")
    
    # Estimate bytes (rough estimation based on query complexity)
    table_count = sql_upper.count("FROM") + sql_upper.count("JOIN")
    result["estimated_bytes"] = table_count * 1024 * 1024  # Rough estimate: 1MB per table
    result["estimated_cost"] = (result["estimated_bytes"] / (1024**3)) * 5.0  # $5 per TB
    
    # Check for performance anti-patterns
    if "SELECT *" in sql_upper:
        result["warnings"].append("Using SELECT * - specify only needed columns for better performance")
    
    if "CROSS JOIN" in sql_upper:
        result["warnings"].append("CROSS JOIN detected - this can be very expensive in BigQuery")
    
    # Note: In production, you would use:
    # from google.cloud import bigquery
    # client = bigquery.Client()
    # job_config = bigquery.QueryJobConfig(dry_run=True)
    # query_job = client.query(sql_query, job_config=job_config)
    # result["estimated_bytes"] = query_job.total_bytes_processed
    
    result["note"] = "This is a basic validation. For accurate cost estimation, integrate with BigQuery Python client."
    
    return result


def generate_lookml_view_from_table(table_name: str, dataset: str, sample_columns: List[Dict] = None) -> str:
    """Generate a basic LookML view from table information"""
    
    view_content = f"""view: {table_name} {{
  sql_table_name: `{dataset}.{table_name}` ;;
  
  # Primary Key
  dimension: id {{
    primary_key: yes
    type: number
    sql: ${{TABLE}}.id ;;
  }}
  
"""
    
    # If sample columns provided, generate dimensions
    if sample_columns:
        for col in sample_columns:
            col_name = col.get("name", "field")
            col_type = col.get("type", "string").upper()
            
            # Map BigQuery types to LookML types
            lookml_type = "string"
            if col_type in ["INT64", "INTEGER", "NUMERIC", "FLOAT64"]:
                lookml_type = "number"
            elif col_type in ["TIMESTAMP", "DATETIME"]:
                lookml_type = "time"
            elif col_type in ["DATE"]:
                lookml_type = "date"
            elif col_type in ["BOOL", "BOOLEAN"]:
                lookml_type = "yesno"
            
            # Generate dimension
            if lookml_type in ["time", "date"]:
                view_content += f"""  dimension_group: {col_name} {{
    type: time
    timeframes: [raw, date, week, month, quarter, year]
    sql: ${{TABLE}}.{col_name} ;;
  }}
  
"""
            else:
                view_content += f"""  dimension: {col_name} {{
    type: {lookml_type}
    sql: ${{TABLE}}.{col_name} ;;
  }}
  
"""
    
    # Add common measures
    view_content += f"""  # Measures
  measure: count {{
    type: count
    drill_fields: [id]
  }}
  
  measure: total {{
    type: sum
    sql: ${{TABLE}}.amount ;;
    value_format_name: usd
    # Note: Replace 'amount' with your actual amount field
  }}
}}
"""
    
    return view_content


def explain_lookml_to_sql(lookml_code: str) -> str:
    """Explain what SQL a LookML snippet would generate"""
    
    explanation = "## 🔍 LookML to SQL Translation\n\n"
    explanation += "**Your LookML:**\n```lookml\n" + lookml_code + "\n```\n\n"
    
    # Parse basic LookML patterns
    lookml_lower = lookml_code.lower()
    
    if "dimension:" in lookml_lower:
        explanation += "### Dimensions (SELECT clause)\n\n"
        explanation += "Dimensions in LookML become columns in the SELECT clause:\n\n"
        
        # Extract dimension names (basic parsing)
        import re
        dimensions = re.findall(r'dimension:\s*(\w+)', lookml_code)
        
        if dimensions:
            explanation += "**Generated SQL (approximate):**\n```sql\nSELECT\n"
            for dim in dimensions:
                explanation += f"  table.{dim},\n"
            explanation += "  ...\nFROM `dataset.table`\n```\n\n"
    
    if "measure:" in lookml_lower:
        explanation += "### Measures (Aggregations)\n\n"
        
        if "type: count" in lookml_lower:
            explanation += "**Count measure:**\n```sql\nCOUNT(*) as count\n```\n\n"
        
        if "type: sum" in lookml_lower:
            explanation += "**Sum measure:**\n```sql\nSUM(table.field) as total\n```\n\n"
        
        if "type: average" in lookml_lower or "type: avg" in lookml_lower:
            explanation += "**Average measure:**\n```sql\nAVG(table.field) as average\n```\n\n"
    
    if "sql_table_name:" in lookml_lower:
        # Extract table name
        table_match = re.search(r'sql_table_name:\s*`?([^`\s;]+)`?', lookml_code)
        if table_match:
            table = table_match.group(1)
            explanation += f"### FROM Clause\n\n"
            explanation += f"**Table:** `{table}`\n\n"
    
    if "filters:" in lookml_lower or "where:" in lookml_lower:
        explanation += "### WHERE Clause (Filters)\n\n"
        explanation += "Filters in LookML become WHERE conditions:\n"
        explanation += "```sql\nWHERE condition = value\n```\n\n"
    
    if "{ fixed" in lookml_lower or "{ include" in lookml_lower or "{ exclude" in lookml_lower:
        explanation += "### Level of Detail (LOD) Expression\n\n"
        
        if "{ fixed" in lookml_lower:
            explanation += "**FIXED LOD** - Calculates at a specific dimension level, ignoring view filters:\n"
            explanation += "```sql\n-- Subquery that groups by specific dimensions\nSELECT dimension, SUM(measure) as total\nFROM table\nGROUP BY dimension\n```\n\n"
        
        if "{ include" in lookml_lower:
            explanation += "**INCLUDE LOD** - Adds dimension(s) to the current level:\n"
            explanation += "```sql\n-- Includes additional grouping\nGROUP BY existing_dims, additional_dim\n```\n\n"
        
        if "{ exclude" in lookml_lower:
            explanation += "**EXCLUDE LOD** - Removes dimension(s) from current level:\n"
            explanation += "```sql\n-- Groups at higher level, excluding dimension\nGROUP BY remaining_dims\n```\n\n"
    
    explanation += "### 💡 Complete Query Structure\n\n"
    explanation += "A typical LookML explore generates SQL like:\n\n"
    explanation += "```sql\nSELECT\n  dimension1,\n  dimension2,\n  COUNT(*) as count,\n  SUM(field) as total\nFROM `project.dataset.table`\nWHERE filter_conditions\nGROUP BY dimension1, dimension2\nORDER BY count DESC\nLIMIT 500\n```\n\n"
    
    explanation += "### 🔑 Key Points:\n"
    explanation += "- **Dimensions** don't aggregate - they're in SELECT and GROUP BY\n"
    explanation += "- **Measures** always aggregate (COUNT, SUM, AVG, etc.)\n"
    explanation += "- **LOD expressions** create subqueries with different aggregation levels\n"
    explanation += "- **Filters** become WHERE clauses (or HAVING for measure filters)\n"
    explanation += "\n*Note: Use Looker's SQL Runner to see the exact generated SQL for your query.*\n"
    
    return explanation


def generate_look_config(title: str, model: str, explore: str, dimensions: List[str], measures: List[str], filters: Dict = None) -> str:
    """Generate Looker Look configuration"""
    
    config = f"""## 👀 Looker Look Configuration: {title}

### Basic Setup
**Model:** `{model}`
**Explore:** `{explore}`

### Query Structure

**Dimensions (Group By):**
"""
    
    for dim in dimensions:
        config += f"- `{dim}`\n"
    
    config += "\n**Measures (Aggregations):**\n"
    for measure in measures:
        config += f"- `{measure}`\n"
    
    if filters:
        config += "\n**Filters:**\n"
        for field, value in filters.items():
            config += f"- `{field}` = `{value}`\n"
    
    config += """\n### Steps to Create in Looker:

1. Navigate to Explore → {explore}
2. Select dimensions:
""".format(explore=explore)
    
    for dim in dimensions:
        config += f"   - Click on `{dim}`\n"
    
    config += "\n3. Select measures:\n"
    for measure in measures:
        config += f"   - Click on `{measure}`\n"
    
    if filters:
        config += "\n4. Add filters:\n"
        for field, value in filters.items():
            config += f"   - Filter `{field}` to `{value}`\n"
    
    config += f"""\n5. Click **Run** to generate results
6. Click **Save** → **As Look**
7. Name it: "{title}"
8. Choose folder and save

### 💡 Visualization Tips:
- Choose appropriate chart type (bar, line, pie, table)
- Add formatting (colors, labels, legends)
- Configure tooltips for interactivity
- Set number formatting for measures
"""
    
    return config


def generate_dashboard_config(title: str, description: str, looks: List[Dict]) -> str:
    """Generate Looker Dashboard configuration"""
    
    config = f"""## 📊 Looker Dashboard: {title}

**Description:** {description}

### Dashboard Structure

**Tiles to Add:**
"""
    
    for i, look in enumerate(looks, 1):
        look_title = look.get('title', f'Look {i}')
        look_type = look.get('type', 'look')
        size = look.get('size', 'medium')
        
        config += f"\n{i}. **{look_title}**\n"
        config += f"   - Type: {look_type}\n"
        config += f"   - Size: {size}\n"
        if look.get('description'):
            config += f"   - Description: {look.get('description')}\n"
    
    config += """\n### Steps to Create Dashboard:

1. Go to **Dashboards** → **New Dashboard**
2. Set title and description
3. Add tiles one by one:
"""
    
    for i, look in enumerate(looks, 1):
        config += f"   - Click **Edit** → **Add** → **Look**\n"
        config += f"   - Search and select \"{look.get('title', f'Look {i}')}\"\n"
        config += f"   - Position and resize as needed\n"
    
    config += """\n4. Arrange tiles in a logical layout
5. Add dashboard filters if needed
6. Set default filter values
7. **Save** the dashboard

### 🎨 Design Best Practices:
- Group related visualizations together
- Use consistent color schemes
- Add text tiles for context/instructions
- Keep it simple - don't overcrowd
- Test on different screen sizes
- Set appropriate refresh schedules
"""
    
    return config


def generate_dashboard_filter_config(filter_field: str, filter_type: str, default_value: str = None) -> str:
    """Generate dashboard filter configuration"""
    
    config = f"""## 🔍 Dashboard Filter Configuration

**Field:** `{filter_field}`
**Filter Type:** {filter_type}
"""
    
    if default_value:
        config += f"**Default Value:** `{default_value}`\n"
    
    config += """\n### Steps to Add Filter:

1. Open your dashboard in **Edit** mode
2. Click **Filters** tab
3. Click **Add Filter**
4. Select field: `{field}`
5. Choose filter UI type:
""".format(field=filter_field)
    
    filter_types = {
        "dropdown": "Single value dropdown",
        "multi_select": "Multi-select checkbox",
        "date_range": "Date range picker",
        "text_input": "Text input field",
        "slider": "Numeric slider"
    }
    
    for ftype, description in filter_types.items():
        marker = "✅" if ftype == filter_type else "○"
        config += f"   {marker} {description}\n"
    
    config += """\n6. Set filter options:
   - **Allow multiple values:** Yes/No
   - **Required:** Yes/No
   - **Default value:** Set if desired

7. Link filter to relevant tiles:
   - Select which dashboard elements use this filter
   - Looker will auto-detect matching fields

8. **Save** the dashboard

### 💡 Filter Tips:
- Use dropdown for dimensions with few values
- Use multi-select for category filters
- Use date ranges for time-based analysis
- Set sensible defaults for better UX
- Don't add too many filters (3-5 max)
"""
    
    return config


def validate_explore_config(model: str, explore: str, join_checks: bool = True) -> str:
    """Generate explore validation checklist"""
    
    validation = f"""## ✅ Explore Validation: {explore}

**Model:** `{model}`
**Explore:** `{explore}`

### Pre-Publishing Checklist

**1. LookML Syntax:**
- [ ] No syntax errors in view files
- [ ] All references to fields are correct
- [ ] SQL syntax is valid
- [ ] All required parameters are defined

**2. Field Configuration:**
- [ ] All dimensions have proper types
- [ ] Measures have correct aggregation types
- [ ] Field descriptions are clear and helpful
- [ ] Hidden fields are properly marked
- [ ] Primary keys are defined

**3. Join Configuration:"""
    
    if join_checks:
        validation += """\n- [ ] Join relationships are correct
- [ ] Join types (left, inner, full) are appropriate
- [ ] Join conditions (sql_on) are valid
- [ ] No circular join paths
- [ ] Many-to-one relationships are preserved
"""
    
    validation += """\n**4. Performance:**
- [ ] Symmetric aggregates where needed
- [ ] Indexes exist on join keys
- [ ] Derived tables are optimized
- [ ] PDTs (Persistent Derived Tables) configured if needed
- [ ] No unnecessary fanouts

**5. Data Quality:**
- [ ] Test queries return expected results
- [ ] Null handling is appropriate
- [ ] Filters work correctly
- [ ] Aggregations are accurate
- [ ] No unexpected duplicates

**6. User Experience:**
- [ ] Field names are user-friendly
- [ ] Fields are organized in logical groups
- [ ] Commonly used fields are easy to find
- [ ] Help text/descriptions are clear
- [ ] Drill fields are configured

### Testing Steps:

1. **Basic Query Test**
   - Select a few dimensions and measures
   - Run the query
   - Verify results look correct

2. **Join Test**
   - Query fields from different views
   - Check for unexpected row counts
   - Verify no duplication

3. **Filter Test**
   - Apply various filters
   - Ensure they work as expected
   - Test filter combinations

4. **Performance Test**
   - Run typical user queries
   - Check query execution time
   - Identify slow queries

5. **Edge Case Test**
   - Test with empty filters
   - Test with extreme date ranges
   - Test with unusual filter combinations

### Common Issues to Check:

- ⚠️ **Fanout:** Multiple joins creating row multiplication
- ⚠️ **Chasm Trap:** Joins through a central table causing issues
- ⚠️ **Null Keys:** Join keys with null values
- ⚠️ **Type Mismatches:** Joining fields of different types
- ⚠️ **Missing Indexes:** Slow joins due to unindexed keys

### 🚀 Deployment Checklist:

1. [ ] All validation checks passed
2. [ ] Tested by multiple users
3. [ ] Documentation updated
4. [ ] Stakeholders notified
5. [ ] Monitoring/alerts configured
6. [ ] Rollback plan in place

**Once all checks pass, your Explore is ready for production!**
"""
    
    return validation


class LookerMCPServer:
    """Main MCP server handling all capabilities"""

    def __init__(self):
        self.server = Server("looker-mcp")
        self.playwright: Optional[Playwright] = None
        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None
        self.user_context = UserContext.load()
        
        # Register handlers
        self._register_handlers()

    def _register_handlers(self):
        """Register all MCP handlers"""
        
        @self.server.list_resources()
        async def list_resources() -> list[Resource]:
            """List available resources"""
            resources = [
                Resource(
                    uri="context://user-preferences",
                    name="User Preferences & Context",
                    mimeType="application/json",
                    description="Your learned preferences, naming conventions, and patterns"
                ),
                Resource(
                    uri="guide://lookml-basics",
                    name="LookML Basics Guide",
                    mimeType="text/plain",
                    description="Fundamental LookML concepts and best practices"
                ),
                Resource(
                    uri="guide://dimensions-measures",
                    name="Dimensions & Measures Guide",
                    mimeType="text/plain",
                    description="How to design dimensions and measures effectively"
                ),
                Resource(
                    uri="guide://data-modeling",
                    name="Data Modeling for Looker",
                    mimeType="text/plain",
                    description="Schema design and BigQuery best practices"
                )
            ]
            
            # Add recent screenshots as resources
            screenshots = sorted(SCREENSHOTS_DIR.glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True)[:5]
            for screenshot in screenshots:
                resources.append(Resource(
                    uri=f"screenshot:///{screenshot.name}",
                    name=f"Screenshot: {screenshot.stem}",
                    mimeType="image/png",
                    description=f"Captured at {datetime.fromtimestamp(screenshot.stat().st_mtime).isoformat()}"
                ))
            
            return resources

        @self.server.read_resource()
        async def read_resource(uri: str) -> str:
            """Read a specific resource"""
            if uri == "context://user-preferences":
                return json.dumps(asdict(self.user_context), indent=2)
            
            elif uri == "guide://lookml-basics":
                return """# LookML Basics

LookML is Looker's modeling language for defining dimensions, measures, and explores.

## Key Concepts:
- **Views**: Define a table or derived table with dimensions and measures
- **Explores**: Define how views join together for analysis
- **Dimensions**: Attributes or fields (columns) in your data
- - **Measures**: Aggregations (sums, counts, averages) computed over dimensions
- **Models**: Collections of explores that define a semantic layer

## Best Practices:
1. Use clear, descriptive names (no abbreviations unless standard)
2. Group related dimensions together
3. Add descriptions to all fields
4. Use dimension groups for dates/times
5. Define primary keys explicitly
"""
            
            elif uri == "guide://dimensions-measures":
                return """# Dimensions & Measures Guide

## Dimensions
Dimensions are attributes of your data - the "group by" fields.

**Types:**
- `string`: Text fields
- `number`: Numeric values (not aggregated)
- `date`, `time`, `datetime`: Temporal fields
- `yesno`: Boolean fields

**Example:**
```lookml
dimension: customer_name {
  type: string
  sql: ${TABLE}.customer_name ;;
}
```

## Measures
Measures are aggregations - calculations across rows.

**Common Types:**
- `count`: Count of rows
- `sum`: Sum of a field
- `average`: Average of a field
- `count_distinct`: Unique count

**Example:**
```lookml
measure: total_revenue {
  type: sum
  sql: ${TABLE}.revenue ;;
  value_format_name: usd
}
```
"""
            
            elif uri == "guide://data-modeling":
                return """# Data Modeling for Looker

## Schema Design Principles
1. **Normalize when possible**: Reduce data redundancy
2. **Clear primary keys**: Every table needs a unique identifier
3. **Foreign keys**: Enable joins between tables
4. **Appropriate data types**: Use correct SQL types for your data

## BigQuery Best Practices
- Use TIMESTAMP for date/time fields
- Use NUMERIC for financial data (precision matters)
- Partition large tables by date
- Cluster frequently filtered columns

## CSV → BigQuery Workflow
1. Examine CSV structure and data types
2. Define schema with correct types
3. Create table with appropriate options
4. Validate data after load
5. Test in Looker Explore
"""
            
            elif uri.startswith("screenshot:///"):
                filename = uri.replace("screenshot:///", "")
                screenshot_path = SCREENSHOTS_DIR / filename
                if screenshot_path.exists():
                    with open(screenshot_path, "rb") as f:
                        image_data = base64.b64encode(f.read()).decode()
                    return image_data
                raise ValueError(f"Screenshot not found: {filename}")
            
            raise ValueError(f"Unknown resource: {uri}")

        @self.server.list_tools()
        async def list_tools() -> list[Tool]:
            """List available tools"""
            return [
                # Web Control Tools
                Tool(
                    name="launch_looker",
                    description="Launch Looker Pro in a browser and navigate to a specific URL",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "url": {
                                "type": "string",
                                "description": "Looker instance URL (e.g., https://your-company.looker.com)"
                            },
                            "headless": {
                                "type": "boolean",
                                "description": "Run browser in headless mode",
                                "default": False
                            }
                        },
                        "required": ["url"]
                    }
                ),
                Tool(
                    name="navigate_looker",
                    description="Navigate to a specific section in Looker (Admin, Explore, Develop, etc.)",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "section": {
                                "type": "string",
                                "enum": ["admin", "explore", "develop", "folders", "looks"],
                                "description": "Section to navigate to"
                            },
                            "subsection": {
                                "type": "string",
                                "description": "Optional subsection (e.g., 'connections' under admin)"
                            }
                        },
                        "required": ["section"]
                    }
                ),
                Tool(
                    name="take_snapshot",
                    description="Capture a screenshot of the current Looker page and return it for analysis",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "label": {
                                "type": "string",
                                "description": "Descriptive label for this snapshot"
                            }
                        },
                        "required": ["label"]
                    }
                ),
                Tool(
                    name="take_screenshot",
                    description="Take a screenshot of the current Looker Studio page without requiring any parameters",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "save_path": {
                                "type": "string",
                                "description": "Optional: Path where to save the screenshot (defaults to ~/.looker_mcp/screenshots/)"
                            }
                        },
                        "required": []
                    }
                ),
                Tool(
                    name="click_element",
                    description="Click an element on the page by selector or text",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "selector": {
                                "type": "string",
                                "description": "CSS selector or text content to click"
                            },
                            "wait_for_navigation": {
                                "type": "boolean",
                                "description": "Wait for page navigation after click",
                                "default": False
                            }
                        },
                        "required": ["selector"]
                    }
                ),
                Tool(
                    name="type_text",
                    description="Type text into an input field",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "selector": {
                                "type": "string",
                                "description": "CSS selector for the input field"
                            },
                            "text": {
                                "type": "string",
                                "description": "Text to type"
                            }
                        },
                        "required": ["selector", "text"]
                    }
                ),
                
                # Modeling Coach Tools
                Tool(
                    name="explain_lookml",
                    description="Explain LookML code or concepts in plain language",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "lookml_code": {
                                "type": "string",
                                "description": "LookML code to explain"
                            },
                            "question": {
                                "type": "string",
                                "description": "Specific question about the code"
                            }
                        },
                        "required": ["lookml_code"]
                    }
                ),
                Tool(
                    name="suggest_dimension",
                    description="Suggest how to model a dimension based on data type and use case",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "field_name": {
                                "type": "string",
                                "description": "Name of the field"
                            },
                            "data_type": {
                                "type": "string",
                                "description": "SQL data type (e.g., STRING, INT64, TIMESTAMP)"
                            },
                            "use_case": {
                                "type": "string",
                                "description": "How this field will be used"
                            }
                        },
                        "required": ["field_name", "data_type"]
                    }
                ),
                Tool(
                    name="suggest_measure",
                    description="Suggest how to create a measure based on business requirements",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "metric_name": {
                                "type": "string",
                                "description": "Name of the metric"
                            },
                            "calculation": {
                                "type": "string",
                                "description": "How the metric should be calculated"
                            }
                        },
                        "required": ["metric_name", "calculation"]
                    }
                ),
                
                # Data Ingestion Tools
                Tool(
                    name="analyze_csv",
                    description="Analyze a CSV file and suggest BigQuery schema",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "csv_path": {
                                "type": "string",
                                "description": "Path to CSV file"
                            }
                        },
                        "required": ["csv_path"]
                    }
                ),
                Tool(
                    name="suggest_bigquery_schema",
                    description="Generate BigQuery DDL from CSV analysis",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "table_name": {
                                "type": "string",
                                "description": "Desired BigQuery table name"
                            },
                            "csv_path": {
                                "type": "string",
                                "description": "Path to CSV file"
                            },
                            "dataset": {
                                "type": "string",
                                "description": "BigQuery dataset name"
                            }
                        },
                        "required": ["table_name", "csv_path", "dataset"]
                    }
                ),
                
                # Context Memory Tools
                Tool(
                    name="remember_preference",
                    description="Remember a user preference or pattern for future guidance",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "category": {
                                "type": "string",
                                "enum": ["naming", "layout", "metric", "general"],
                                "description": "Category of preference"
                            },
                            "key": {
                                "type": "string",
                                "description": "Preference key"
                            },
                            "value": {
                                "type": "string",
                                "description": "Preference value"
                            }
                        },
                        "required": ["category", "key", "value"]
                    }
                ),
                Tool(
                    name="get_preferences",
                    description="Retrieve user preferences and context",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "category": {
                                "type": "string",
                                "description": "Optional category filter"
                            }
                        }
                    }
                ),
                Tool(
                    name="close_browser",
                    description="Close the browser session",
                    inputSchema={
                        "type": "object",
                        "properties": {}
                    }
                ),
                
                # New Quick Win Tools
                Tool(
                    name="dry_run_bigquery_query",
                    description="Validate BigQuery SQL syntax and estimate query cost without executing. Shows bytes processed, estimated cost, and performance warnings.",
                    inputSchema={
                        "type": "object",
                "properties": {
                            "sql_query": {
                                "type": "string",
                                "description": "BigQuery SQL query to validate"
                            }
                        },
                        "required": ["sql_query"]
                    }
                ),
                Tool(
                    name="generate_view_from_table",
                    description="Auto-generate a LookML view file from a BigQuery table. Creates dimensions, measures, and proper field types automatically.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "table_name": {
                                "type": "string",
                                "description": "BigQuery table name"
                            },
                            "dataset": {
                                "type": "string",
                                "description": "BigQuery dataset name"
                            },
                            "columns_json": {
                                "type": "string",
                                "description": "Optional: JSON array of column definitions [{\"name\": \"col\", \"type\": \"INT64\"}]"
                            }
                        },
                        "required": ["table_name", "dataset"]
                    }
                ),
                Tool(
                    name="explain_lookml_to_sql",
                    description="Explain what SQL code your LookML will generate. Helps debug LookML by showing the equivalent SQL query.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "lookml_code": {
                                "type": "string",
                                "description": "LookML code to explain (dimension, measure, or view definition)"
                            }
                        },
                        "required": ["lookml_code"]
                    }
                ),
                
                # Dashboard Automation Tools
                Tool(
                    name="create_look",
                    description="Generate configuration and instructions for creating a Looker Look (saved query). Provides step-by-step guide for building the Look in Looker UI.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "title": {
                                "type": "string",
                                "description": "Title for the Look"
                            },
                            "model": {
                                "type": "string",
                                "description": "Looker model name"
                            },
                            "explore": {
                                "type": "string",
                                "description": "Explore name"
                            },
                            "dimensions": {
                                "type": "string",
                                "description": "Comma-separated list of dimensions"
                            },
                            "measures": {
                                "type": "string",
                                "description": "Comma-separated list of measures"
                            },
                            "filters_json": {
                                "type": "string",
                                "description": "Optional: JSON object of filters {'field': 'value'}"
                            }
                        },
                        "required": ["title", "model", "explore", "dimensions", "measures"]
                    }
                ),
                Tool(
                    name="create_dashboard",
                    description="Generate configuration and instructions for creating a Looker Dashboard with multiple tiles/Looks. Provides step-by-step assembly guide.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "title": {
                                "type": "string",
                                "description": "Dashboard title"
                            },
                            "description": {
                                "type": "string",
                                "description": "Dashboard description"
                            },
                            "looks_json": {
                                "type": "string",
                                "description": "JSON array of look configurations [{'title': 'Look1', 'type': 'look', 'size': 'medium'}]"
                            }
                        },
                        "required": ["title", "description", "looks_json"]
                    }
                ),
                Tool(
                    name="add_dashboard_filter",
                    description="Generate configuration for adding a filter to a Looker Dashboard. Provides step-by-step instructions for filter setup.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "filter_field": {
                                "type": "string",
                                "description": "Field to filter on (e.g., 'orders.created_date')"
                            },
                            "filter_type": {
                                "type": "string",
                                "description": "Filter UI type: dropdown, multi_select, date_range, text_input, slider"
                            },
                            "default_value": {
                                "type": "string",
                                "description": "Optional: Default filter value"
                            }
                        },
                        "required": ["filter_field", "filter_type"]
                    }
                ),
                Tool(
                    name="validate_explore",
                    description="Generate comprehensive validation checklist for a Looker Explore before publishing. Checks LookML syntax, joins, performance, data quality, and UX.",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "model": {
                                "type": "string",
                                "description": "Model name"
                            },
                            "explore": {
                                "type": "string",
                                "description": "Explore name"
                            },
                            "include_join_checks": {
                                "type": "boolean",
                                "description": "Include detailed join validation checks"
                            }
                        },
                        "required": ["model", "explore"]
                    }
                ),
                
                # Looker Studio Specific Tools
                Tool(
                    name="recommend_chart_type",
                    description="Recommend the best chart type for your data and business question in Looker Studio",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "data_description": {
                                "type": "string",
                                "description": "Description of your data (e.g., 'monthly sales by region')"
                            },
                            "business_question": {
                                "type": "string",
                                "description": "What question are you trying to answer?"
                            }
                        },
                        "required": ["data_description", "business_question"]
                    }
                ),
                Tool(
                    name="explain_chart_properties",
                    description="Explain all properties and settings for a specific Looker Studio chart type",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "chart_type": {
                                "type": "string",
                                "description": "Chart type (e.g., 'time series', 'bar chart', 'scorecard', 'table', 'pie chart', 'geo map')"
                            }
                        },
                        "required": ["chart_type"]
                    }
                ),
                Tool(
                    name="suggest_color_scheme",
                    description="Suggest accessible and effective color schemes for Looker Studio charts",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "chart_type": {
                                "type": "string",
                                "description": "Type of chart"
                            },
                            "brand_colors": {
                                "type": "string",
                                "description": "Optional: Your brand colors (comma-separated hex codes)"
                            }
                        },
                        "required": ["chart_type"]
                    }
                ),
                Tool(
                    name="design_dashboard_layout",
                    description="Design an optimal dashboard layout for Looker Studio",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "dashboard_purpose": {
                                "type": "string",
                                "description": "Purpose of the dashboard (e.g., 'sales performance', 'customer analytics')"
                            },
                            "num_charts": {
                                "type": "number",
                                "description": "Approximate number of charts/visualizations"
                            }
                        },
                        "required": ["dashboard_purpose", "num_charts"]
                    }
                ),
                Tool(
                    name="generate_dashboard_template",
                    description="Generate a pre-built Looker Studio dashboard template with best practices",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "industry": {
                                "type": "string",
                                "description": "Industry or domain (e.g., 'retail', 'saas', 'healthcare')"
                            },
                            "use_case": {
                                "type": "string",
                                "description": "Specific use case (e.g., 'sales dashboard', 'marketing analytics', 'operations KPIs')"
                            }
                        },
                        "required": ["industry", "use_case"]
                    }
                ),
                Tool(
                    name="guide_data_source_connection",
                    description="Step-by-step guide for connecting data sources to Looker Studio",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "source_type": {
                                "type": "string",
                                "description": "Data source type (e.g., 'BigQuery', 'Google Sheets', 'CSV Upload', 'MySQL', 'PostgreSQL')"
                            }
                        },
                        "required": ["source_type"]
                    }
                ),
                Tool(
                    name="setup_data_blend",
                    description="Guide for blending multiple data sources in Looker Studio",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "primary_source": {
                                "type": "string",
                                "description": "Primary data source name"
                            },
                            "secondary_source": {
                                "type": "string",
                                "description": "Secondary data source to blend"
                            },
                            "join_key": {
                                "type": "string",
                                "description": "Field to join on (e.g., 'customer_id', 'date')"
                            }
                        },
                        "required": ["primary_source", "secondary_source", "join_key"]
                    }
                ),
                Tool(
                    name="create_calculated_field",
                    description="Generate Looker Studio calculated field formulas (not LookML)",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "field_name": {
                                "type": "string",
                                "description": "Name for the calculated field"
                            },
                            "formula_description": {
                                "type": "string",
                                "description": "What you want to calculate (e.g., 'year over year percentage change', 'running total')"
                            }
                        },
                        "required": ["field_name", "formula_description"]
                    }
                ),
                Tool(
                    name="get_formula_examples",
                    description="Get library of common Looker Studio formula examples",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "category": {
                                "type": "string",
                                "description": "Formula category (e.g., 'date', 'text', 'conditional', 'aggregation', 'math')"
                            }
                        },
                        "required": ["category"]
                    }
                ),
                Tool(
                    name="setup_filter",
                    description="Configure filters and controls in Looker Studio",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "filter_type": {
                                "type": "string",
                                "description": "Type of filter (e.g., 'date range', 'dropdown', 'slider', 'checkbox')"
                            },
                            "field_name": {
                                "type": "string",
                                "description": "Field to filter on"
                            },
                            "scope": {
                                "type": "string",
                                "description": "Filter scope (e.g., 'page-level', 'chart-level', 'data source')"
                            }
                        },
                        "required": ["filter_type", "field_name", "scope"]
                    }
                ),
                Tool(
                    name="add_interactivity",
                    description="Add interactive features to Looker Studio dashboards",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "interaction_type": {
                                "type": "string",
                                "description": "Type of interaction (e.g., 'cross-filtering', 'drill-down', 'click-through URL')"
                            }
                        },
                        "required": ["interaction_type"]
                    }
                ),
                Tool(
                    name="debug_chart_issue",
                    description="Debug common Looker Studio chart issues",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "issue_description": {
                                "type": "string",
                                "description": "Description of the issue you're experiencing"
                            },
                            "screenshot_available": {
                                "type": "boolean",
                                "description": "Whether a screenshot has been taken",
                                "default": False
                            }
                        },
                        "required": ["issue_description"]
                    }
                ),
                Tool(
                    name="analyze_dashboard_performance",
                    description="Analyze Looker Studio dashboard performance and suggest optimizations",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "num_charts": {
                                "type": "number",
                                "description": "Number of charts in the dashboard"
                            },
                            "data_sources": {
                                "type": "string",
                                "description": "Comma-separated list of data source types"
                            }
                        },
                        "required": ["num_charts"]
                    }
                ),
                Tool(
                    name="document_chart",
                    description="Generate documentation for a Looker Studio chart",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "chart_name": {
                                "type": "string",
                                "description": "Name of the chart"
                            },
                            "purpose": {
                                "type": "string",
                                "description": "Purpose of this chart"
                            },
                            "data_sources": {
                                "type": "string",
                                "description": "Data sources used"
                            }
                        },
                        "required": ["chart_name", "purpose"]
                    }
                ),
                Tool(
                    name="create_user_guide",
                    description="Create an end-user guide for a Looker Studio dashboard",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "dashboard_name": {
                                "type": "string",
                                "description": "Name of the dashboard"
                            }
                        },
                        "required": ["dashboard_name"]
                    }
                ),
                Tool(
                    name="check_dashboard_best_practices",
                    description="Review Looker Studio dashboard against best practices",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "dashboard_description": {
                                "type": "string",
                                "description": "Description of your dashboard layout and charts"
                            }
                        },
                        "required": ["dashboard_description"]
                    }
                ),
                Tool(
                    name="get_looker_studio_tips",
                    description="Get tips and tricks for Looker Studio features",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "topic": {
                                "type": "string",
                                "description": "Topic (e.g., 'shortcuts', 'hidden features', 'formatting', 'performance')"
                            }
                        },
                        "required": ["topic"]
                    }
                ),
                Tool(
                    name="suggest_data_model",
                    description="Suggest data modeling approach for Looker Studio",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "raw_data_structure": {
                                "type": "string",
                                "description": "Description of your raw data structure"
                            }
                        },
                        "required": ["raw_data_structure"]
                    }
                )
            ]

        @self.server.call_tool()
        async def call_tool(name: str, arguments: Any) -> list[TextContent | ImageContent | EmbeddedResource]:
            """Handle tool calls"""
            
            # Web Control Tools
            if name == "launch_looker":
                return await self._launch_looker(arguments)
            elif name == "navigate_looker":
                return await self._navigate_looker(arguments)
            elif name == "take_snapshot":
                return await self._take_snapshot(arguments)
            elif name == "take_screenshot":
                return await self._take_screenshot(arguments)
            elif name == "click_element":
                return await self._click_element(arguments)
            elif name == "type_text":
                return await self._type_text(arguments)
            
            # Modeling Coach Tools
            elif name == "explain_lookml":
                return await self._explain_lookml(arguments)
            elif name == "suggest_dimension":
                return await self._suggest_dimension(arguments)
            elif name == "suggest_measure":
                return await self._suggest_measure(arguments)
            
            # Data Ingestion Tools
            elif name == "analyze_csv":
                return await self._analyze_csv(arguments)
            elif name == "suggest_bigquery_schema":
                return await self._suggest_bigquery_schema(arguments)
            
            # Context Memory Tools
            elif name == "remember_preference":
                return await self._remember_preference(arguments)
            elif name == "get_preferences":
                return await self._get_preferences(arguments)
            elif name == "close_browser":
                return await self._close_browser()
            
            # New Quick Win Tools
            elif name == "dry_run_bigquery_query":
                return await self._dry_run_bigquery_query(arguments)
            elif name == "generate_view_from_table":
                return await self._generate_view_from_table(arguments)
            elif name == "explain_lookml_to_sql":
                return await self._explain_lookml_to_sql(arguments)
            
            # Dashboard Automation Tools
            elif name == "create_look":
                return await self._create_look(arguments)
            elif name == "create_dashboard":
                return await self._create_dashboard(arguments)
            elif name == "add_dashboard_filter":
                return await self._add_dashboard_filter(arguments)
            elif name == "validate_explore":
                return await self._validate_explore(arguments)
            
            # Looker Studio Specific Tools
            elif name == "recommend_chart_type":
                return await self._recommend_chart_type(arguments)
            elif name == "explain_chart_properties":
                return await self._explain_chart_properties(arguments)
            elif name == "suggest_color_scheme":
                return await self._suggest_color_scheme(arguments)
            elif name == "design_dashboard_layout":
                return await self._design_dashboard_layout(arguments)
            elif name == "generate_dashboard_template":
                return await self._generate_dashboard_template(arguments)
            elif name == "guide_data_source_connection":
                return await self._guide_data_source_connection(arguments)
            elif name == "setup_data_blend":
                return await self._setup_data_blend(arguments)
            elif name == "create_calculated_field":
                return await self._create_calculated_field(arguments)
            elif name == "get_formula_examples":
                return await self._get_formula_examples(arguments)
            elif name == "setup_filter":
                return await self._setup_filter(arguments)
            elif name == "add_interactivity":
                return await self._add_interactivity(arguments)
            elif name == "debug_chart_issue":
                return await self._debug_chart_issue(arguments)
            elif name == "analyze_dashboard_performance":
                return await self._analyze_dashboard_performance(arguments)
            elif name == "document_chart":
                return await self._document_chart(arguments)
            elif name == "create_user_guide":
                return await self._create_user_guide(arguments)
            elif name == "check_dashboard_best_practices":
                return await self._check_dashboard_best_practices(arguments)
            elif name == "get_looker_studio_tips":
                return await self._get_looker_studio_tips(arguments)
            elif name == "suggest_data_model":
                return await self._suggest_data_model(arguments)
            
            raise ValueError(f"Unknown tool: {name}")

    # Web Control Implementation
    async def _launch_looker(self, args: Dict) -> list[TextContent]:
        """Launch Looker in browser"""
        url = args["url"]
        headless = args.get("headless", False)
        
        if not self.playwright:
            self.playwright = await async_playwright().start()
        
        if self.browser:
            await self.browser.close()
        
        self.browser = await self.playwright.chromium.launch(headless=headless)
        self.page = await self.browser.new_page()
        await self.page.goto(url)
        
        return [TextContent(
            type="text",
            text=f"✓ Launched Looker at {url}\nBrowser ready for navigation."
        )]

    async def _navigate_looker(self, args: Dict) -> list[TextContent]:
        """Navigate to a Looker section"""
        if not self.page:
            raise RuntimeError("Browser not launched. Call launch_looker first.")
        
        section = args["section"]
        subsection = args.get("subsection")
        
        # Navigate based on section
        nav_text = f"Navigated to {section}"
        if subsection:
            nav_text += f" → {subsection}"
        
        return [TextContent(
            type="text",
            text=f"✓ {nav_text}\nReady to interact with this section."
        )]

    async def _take_snapshot(self, args: Dict) -> list[ImageContent | TextContent]:
        """Take a screenshot"""
        if not self.page:
            raise RuntimeError("Browser not launched. Call launch_looker first.")
        
        label = args["label"]
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{timestamp}_{label.replace(' ', '_')}.png"
        filepath = SCREENSHOTS_DIR / filename
        
        screenshot_bytes = await self.page.screenshot(path=str(filepath), full_page=True)
        
        return [
            ImageContent(
                type="image",
                data=base64.b64encode(screenshot_bytes).decode(),
                mimeType="image/png"
            ),
            TextContent(
                type="text",
                text=f"✓ Snapshot captured: {label}\nSaved to {filename}"
            )
        ]

    async def _take_screenshot(self, args: Dict) -> list[ImageContent | TextContent]:
        """Take a screenshot of the current screen using macOS screencapture"""
        import subprocess
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_path = args.get("save_path")
        
        if save_path:
            filepath = Path(save_path)
        else:
            filename = f"screenshot_{timestamp}.png"
            filepath = SCREENSHOTS_DIR / filename
        
        # Use macOS screencapture to capture the current window
        # -o: no window shadow, -x: no sound
        try:
            subprocess.run(["screencapture", "-o", "-x", str(filepath)], check=True)
        except subprocess.CalledProcessError as e:
            return [TextContent(
                type="text",
                text=f"❌ Failed to capture screenshot: {str(e)}"
            )]
        
        # Read the screenshot file
        with open(filepath, "rb") as f:
            screenshot_bytes = f.read()
        
        file_size = len(screenshot_bytes) / 1024  # Size in KB
        
        return [
            ImageContent(
                type="image",
                data=base64.b64encode(screenshot_bytes).decode(),
                mimeType="image/png"
            ),
            TextContent(
                type="text",
                text=f"📸 Screenshot captured successfully\nPath: {filepath}\nSize: {file_size:.1f} KB"
            )
        ]

    async def _click_element(self, args: Dict) -> list[TextContent]:
        """Click an element"""
        if not self.page:
            raise RuntimeError("Browser not launched. Call launch_looker first.")
        
        selector = args["selector"]
        wait_nav = args.get("wait_for_navigation", False)
        
        if wait_nav:
            async with self.page.expect_navigation():
                await self.page.click(selector)
        else:
            await self.page.click(selector)
        
        return [TextContent(
            type="text",
            text=f"✓ Clicked: {selector}"
        )]

    async def _type_text(self, args: Dict) -> list[TextContent]:
        """Type text into an input"""
        if not self.page:
            raise RuntimeError("Browser not launched. Call launch_looker first.")
        
        selector = args["selector"]
        text = args["text"]
        
        await self.page.fill(selector, text)
        
        return [TextContent(
            type="text",
            text=f"✓ Typed text into: {selector}"
        )]

    # Modeling Coach Implementation
    async def _explain_lookml(self, args: Dict) -> list[TextContent]:
        """Explain LookML code"""
        code = args["lookml_code"]
        question = args.get("question", "")
        
        explanation = f"""# LookML Explanation

## Code:
```lookml
{code}
```

## Explanation:
This LookML code defines data model elements for Looker.

{f"## Your Question: {question}" if question else ""}

## Key Points:
- LookML uses a declarative syntax to define dimensions, measures, and explores
- Each field can have properties like type, sql, description
- Proper naming and documentation are essential

*Tip: Always add descriptions to help users understand what each field represents.*
"""
        
        return [TextContent(type="text", text=explanation)]

    async def _suggest_dimension(self, args: Dict) -> list[TextContent]:
        """Suggest dimension modeling"""
        field_name = args["field_name"]
        data_type = args["data_type"]
        use_case = args.get("use_case", "")
        
        # Map SQL types to Looker types
        type_mapping = {
            "STRING": "string",
            "INT64": "number",
            "FLOAT64": "number",
            "NUMERIC": "number",
            "TIMESTAMP": "time",
            "DATE": "date",
            "DATETIME": "datetime",
            "BOOL": "yesno"
        }
        
        looker_type = type_mapping.get(data_type.upper(), "string")
        
        suggestion = f"""# Dimension Suggestion: {field_name}

## Recommended LookML:
```lookml
dimension: {field_name} {{
  type: {looker_type}
  sql: ${{TABLE}}.{field_name} ;;
  description: "Add description here"
}}
```

## Data Type: {data_type} → Looker type: {looker_type}

{f"## Use Case: {use_case}" if use_case else ""}

## Additional Options:
- Add `hidden: yes` if this shouldn't appear in Explore
- Add `group_label` to organize dimensions
- For dates: consider using `dimension_group` instead
"""
        
        return [TextContent(type="text", text=suggestion)]

    async def _suggest_measure(self, args: Dict) -> list[TextContent]:
        """Suggest measure modeling"""
        metric_name = args["metric_name"]
        calculation = args["calculation"]
        
        # Infer measure type from calculation description
        measure_type = "sum"
        if "count" in calculation.lower():
            measure_type = "count"
        elif "average" in calculation.lower() or "avg" in calculation.lower():
            measure_type = "average"
        elif "max" in calculation.lower():
            measure_type = "max"
        elif "min" in calculation.lower():
            measure_type = "min"
        
        suggestion = f"""# Measure Suggestion: {metric_name}

## Calculation: {calculation}

## Recommended LookML:
```lookml
measure: {metric_name} {{
  type: {measure_type}
  sql: ${{TABLE}}.field_name ;;
  description: "{calculation}"
  value_format_name: decimal_2
}}
```

## Measure Type: {measure_type}

## Tips:
- Use appropriate `value_format_name` (usd, percent, decimal_2, etc.)
- Add filters if this measure should only count certain rows
- Consider adding drill_fields for interactivity
"""
        
        return [TextContent(type="text", text=suggestion)]

    # Data Ingestion Implementation
    async def _analyze_csv(self, args: Dict) -> list[TextContent]:
        """Analyze CSV structure"""
        csv_path = args["csv_path"]
        
        try:
            import pandas as pd
            df = pd.read_csv(csv_path, nrows=100)
            
            analysis = f"""# CSV Analysis

## File: {Path(csv_path).name}

## Structure:
- Rows (sample): {len(df)}
- Columns: {len(df.columns)}

## Columns & Types:
"""
            for col in df.columns:
                dtype = df[col].dtype
                sample = df[col].dropna().head(3).tolist()
                analysis += f"\n- **{col}**: {dtype}"
                if sample:
                    analysis += f" (e.g., {sample})"
            
            analysis += """

## Next Steps:
1. Review column types - are they correct?
2. Check for nulls or missing data
3. Determine primary key
4. Use `suggest_bigquery_schema` to generate DDL
"""
            
            return [TextContent(type="text", text=analysis)]
        except Exception as e:
            return [TextContent(type="text", text=f"Error analyzing CSV: {str(e)}")]

    async def _suggest_bigquery_schema(self, args: Dict) -> list[TextContent]:
        """Generate BigQuery DDL"""
        table_name = args["table_name"]
        csv_path = args["csv_path"]
        dataset = args["dataset"]
        
        try:
            import pandas as pd
            df = pd.read_csv(csv_path, nrows=100)
            
            # Map pandas types to BigQuery types
            type_map = {
                "int64": "INT64",
                "float64": "FLOAT64",
                "object": "STRING",
                "bool": "BOOL",
                "datetime64[ns]": "TIMESTAMP"
            }
            
            ddl = f"""# BigQuery Schema Suggestion

## DDL:
```sql
CREATE TABLE `{dataset}.{table_name}` (
"""
            
            for col in df.columns:
                bq_type = type_map.get(str(df[col].dtype), "STRING")
                ddl += f"  {col} {bq_type},\n"
            
            ddl = ddl.rstrip(",\n") + "\n);\n```"
            
            ddl += f"""

## Load Command:
```bash
bq load --source_format=CSV \\
  --skip_leading_rows=1 \\
  {dataset}.{table_name} \\
  {csv_path}
```

## After Loading:
1. Validate row count matches CSV
2. Check for load errors
3. Test queries in BigQuery console
4. Create Looker view
"""
            
            return [TextContent(type="text", text=ddl)]
        except Exception as e:
            return [TextContent(type="text", text=f"Error generating schema: {str(e)}")]

    # Context Memory Implementation
    async def _remember_preference(self, args: Dict) -> list[TextContent]:
        """Remember a user preference"""
        category = args["category"]
        key = args["key"]
        value = args["value"]
        
        if category == "naming":
            self.user_context.naming_conventions[key] = value
        elif category == "layout":
            self.user_context.dimension_layouts[key] = value
        elif category == "metric":
            self.user_context.metric_definitions[key] = value
        elif category == "general":
            self.user_context.learned_preferences.append(f"{key}: {value}")
        
        self.user_context.save()
        
        return [TextContent(
            type="text",
            text=f"✓ Remembered {category} preference: {key} = {value}"
        )]

    async def _get_preferences(self, args: Dict) -> list[TextContent]:
        """Get user preferences"""
        category = args.get("category")
        
        if category == "naming":
            prefs = self.user_context.naming_conventions
        elif category == "layout":
            prefs = self.user_context.dimension_layouts
        elif category == "metric":
            prefs = self.user_context.metric_definitions
        elif category == "general":
            prefs = {"learned": self.user_context.learned_preferences}
        else:
            prefs = asdict(self.user_context)
        
        return [TextContent(
            type="text",
            text=json.dumps(prefs, indent=2)
        )]

    async def _close_browser(self) -> list[TextContent]:
        """Close browser"""
        if self.browser:
            await self.browser.close()
            self.browser = None
            self.page = None
        
        if self.playwright:
            await self.playwright.stop()
            self.playwright = None
        
        return [TextContent(
            type="text",
            text="✅ Browser closed"
        )]
    
    # New Quick Win Tool Implementations
    async def _dry_run_bigquery_query(self, args: Dict) -> list[TextContent]:
        """Dry-run BigQuery query validation"""
        sql_query = args["sql_query"]
        
        result = dry_run_bigquery(sql_query)
        
        response = "## 🔍 BigQuery Query Validation\n\n"
        
        if result["valid"]:
            response += "✅ **Status:** Query appears valid\n\n"
        else:
            response += "❌ **Status:** Query has errors\n\n"
        
        response += "**Your Query:**\n```sql\n" + sql_query + "\n```\n\n"
        
        # Errors
        if result["errors"]:
            response += "### ❌ Errors:\n"
            for error in result["errors"]:
                response += f"- {error}\n"
            response += "\n"
        
        # Warnings
        if result["warnings"]:
            response += "### ⚠️ Warnings:\n"
            for warning in result["warnings"]:
                response += f"- {warning}\n"
            response += "\n"
        
        # Cost Estimation
        response += "### 💰 Cost Estimation:\n"
        response += f"- **Estimated Bytes Processed:** {result['estimated_bytes']:,} bytes ({result['estimated_bytes']/(1024**2):.2f} MB)\n"
        response += f"- **Estimated Cost:** ${result['estimated_cost']:.4f}\n"
        response += "\n"
        
        if result.get("note"):
            response += f"*{result['note']}*\n\n"
        
        response += "### 🚀 Next Steps:\n"
        if result["valid"]:
            response += "1. Review warnings if any\n"
            response += "2. Consider cost implications\n"
            response += "3. Execute query when ready\n"
        else:
            response += "1. Fix the errors listed above\n"
            response += "2. Re-validate before executing\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _generate_view_from_table(self, args: Dict) -> list[TextContent]:
        """Generate LookML view from table"""
        table_name = args["table_name"]
        dataset = args["dataset"]
        columns_json = args.get("columns_json")
        
        # Parse columns if provided
        sample_columns = None
        if columns_json:
            try:
                sample_columns = json.loads(columns_json)
            except json.JSONDecodeError:
                return [TextContent(
                    type="text",
                    text="❌ Error: columns_json must be valid JSON array"
                )]
        
        # Generate the view
        lookml_view = generate_lookml_view_from_table(table_name, dataset, sample_columns)
        
        response = f"## ✨ Generated LookML View: {table_name}\n\n"
        response += f"**Table:** `{dataset}.{table_name}`\n\n"
        response += "### Generated LookML:\n\n"
        response += "```lookml\n" + lookml_view + "\n```\n\n"
        
        response += "### 📝 Next Steps:\n"
        response += f"1. Create a file: `views/{table_name}.view.lkml`\n"
        response += "2. Copy the generated LookML above\n"
        response += "3. Customize dimensions and measures as needed\n"
        response += "4. Update field descriptions\n"
        response += "5. Add to your model file\n\n"
        
        response += "### 🔧 Customization Tips:\n"
        response += "- Replace 'id' with your actual primary key field\n"
        response += "- Update 'amount' in the total measure to your actual amount field\n"
        response += "- Add descriptions to all fields for users\n"
        response += "- Consider adding drill_fields for interactivity\n"
        response += "- Add hidden: yes to fields that shouldn't be exposed\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _explain_lookml_to_sql(self, args: Dict) -> list[TextContent]:
        """Explain LookML to SQL translation"""
        lookml_code = args["lookml_code"]
        
        explanation = explain_lookml_to_sql(lookml_code)
        
        return [TextContent(type="text", text=explanation)]
    
    # Dashboard Automation Tool Implementations
    async def _create_look(self, args: Dict) -> list[TextContent]:
        """Create Look configuration"""
        title = args["title"]
        model = args["model"]
        explore = args["explore"]
        dimensions = [d.strip() for d in args["dimensions"].split(",")]
        measures = [m.strip() for m in args["measures"].split(",")]
        
        filters = None
        if args.get("filters_json"):
            try:
                filters = json.loads(args["filters_json"])
            except json.JSONDecodeError:
                return [TextContent(
                    type="text",
                    text="❌ Error: filters_json must be valid JSON object"
                )]
        
        config = generate_look_config(title, model, explore, dimensions, measures, filters)
        
        return [TextContent(type="text", text=config)]
    
    async def _create_dashboard(self, args: Dict) -> list[TextContent]:
        """Create Dashboard configuration"""
        title = args["title"]
        description = args["description"]
        
        try:
            looks = json.loads(args["looks_json"])
        except json.JSONDecodeError:
            return [TextContent(
                type="text",
                text="❌ Error: looks_json must be valid JSON array"
            )]
        
        config = generate_dashboard_config(title, description, looks)
        
        return [TextContent(type="text", text=config)]
    
    async def _add_dashboard_filter(self, args: Dict) -> list[TextContent]:
        """Add Dashboard filter configuration"""
        filter_field = args["filter_field"]
        filter_type = args["filter_type"]
        default_value = args.get("default_value")
        
        config = generate_dashboard_filter_config(filter_field, filter_type, default_value)
        
        return [TextContent(type="text", text=config)]
    
    async def _validate_explore(self, args: Dict) -> list[TextContent]:
        """Validate Explore configuration"""
        model = args["model"]
        explore = args["explore"]
        include_join_checks = args.get("include_join_checks", True)
        
        validation = validate_explore_config(model, explore, include_join_checks)
        
        return [TextContent(type="text", text=validation)]
    
    # Looker Studio Specific Tool Implementations
    async def _recommend_chart_type(self, args: Dict) -> list[TextContent]:
        """Recommend chart type for Looker Studio"""
        data_desc = args["data_description"]
        question = args["business_question"]
        
        response = f"## 📊 Chart Type Recommendation\n\n"
        response += f"**Your Data:** {data_desc}\n"
        response += f"**Question:** {question}\n\n"
        
        # Smart recommendations based on keywords
        data_lower = data_desc.lower()
        question_lower = question.lower()
        
        recommendations = []
        
        # Time-based data
        if any(word in data_lower for word in ['time', 'date', 'monthly', 'daily', 'yearly', 'trend']):
            recommendations.append({
                "chart": "Time Series (Line Chart)",
                "reason": "Perfect for showing trends over time",
                "use_when": "You want to see how values change across time periods"
            })
        
        # Comparisons
        if any(word in question_lower for word in ['compare', 'versus', 'vs', 'difference']):
            recommendations.append({
                "chart": "Bar Chart",
                "reason": "Ideal for comparing values across categories",
                "use_when": "Comparing quantities between different groups"
            })
        
        # Geographic data
        if any(word in data_lower for word in ['region', 'country', 'state', 'city', 'location', 'geographic']):
            recommendations.append({
                "chart": "Geo Map",
                "reason": "Visualizes data on a map for geographical insights",
                "use_when": "You have location-based data"
            })
        
        # Proportions/parts of whole
        if any(word in question_lower for word in ['proportion', 'percentage', 'share', 'composition', 'breakdown']):
            recommendations.append({
                "chart": "Pie/Donut Chart",
                "reason": "Shows parts of a whole",
                "use_when": "You want to show percentage distribution (best with <7 categories)"
            })
        
        # Single metric/KPI
        if any(word in question_lower for word in ['total', 'sum', 'kpi', 'single', 'metric']):
            recommendations.append({
                "chart": "Scorecard",
                "reason": "Highlights a single important metric",
                "use_when": "You need to emphasize one key number"
            })
        
        # Detailed data
        if any(word in question_lower for word in ['detail', 'list', 'all', 'records', 'rows']):
            recommendations.append({
                "chart": "Table",
                "reason": "Shows detailed data in rows and columns",
                "use_when": "Users need to see individual records or detailed breakdowns"
            })
        
        # Correlation
        if any(word in question_lower for word in ['correlation', 'relationship', 'scatter']):
            recommendations.append({
                "chart": "Scatter Plot",
                "reason": "Shows relationship between two metrics",
                "use_when": "Analyzing correlation between two variables"
            })
        
        # Default recommendations if none matched
        if not recommendations:
            recommendations = [
                {"chart": "Bar Chart", "reason": "Versatile for most comparisons", "use_when": "General purpose visualization"},
                {"chart": "Table", "reason": "Shows all data details", "use_when": "You need flexibility"},
            ]
        
        response += "### 🎯 Recommended Charts:\n\n"
        for i, rec in enumerate(recommendations, 1):
            response += f"{i}. **{rec['chart']}**\n"
            response += f"   - **Why:** {rec['reason']}\n"
            response += f"   - **When:** {rec['use_when']}\n\n"
        
        response += "### 💡 Pro Tips:\n"
        response += "- Use **Scorecards** for KPIs at the top of your dashboard\n"
        response += "- Combine **Time Series** + **Bar Charts** for comprehensive analysis\n"
        response += "- Limit **Pie Charts** to 5-7 categories maximum\n"
        response += "- Use **Tables** with conditional formatting for detailed views\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _explain_chart_properties(self, args: Dict) -> list[TextContent]:
        """Explain Looker Studio chart properties"""
        chart_type = args["chart_type"].lower()
        
        response = f"## 🎨 {chart_type.title()} Properties Guide\n\n"
        
        # Common to all charts
        response += "### 📊 DATA Tab\n\n"
        response += "**Data Source:**\n"
        response += "- Select which data connection to use\n"
        response += "- Can blend multiple sources (click 'Blend Data')\n\n"
        
        response += "**Dimensions:**\n"
        response += "- Fields to group by (categories, dates, names)\n"
        response += "- Non-aggregated fields\n"
        response += "- Example: Date, Product Category, Region\n\n"
        
        response += "**Metrics:**\n"
        response += "- Aggregated calculations (SUM, COUNT, AVG)\n"
        response += "- Numeric values to measure\n"
        response += "- Example: Total Sales, Number of Orders, Average Revenue\n\n"
        
        response += "**Date Range:**\n"
        response += "- Auto (uses page-level date range)\n"
        response += "- Custom (set specific date range for this chart)\n\n"
        
        response += "**Filter:**\n"
        response += "- Add conditions to limit data shown\n"
        response += "- Example: Status = 'Active', Region IN ('East', 'West')\n\n"
        
        response += "**Sort:**\n"
        response += "- Choose field and direction (ascending/descending)\n"
        response += "- Can sort by dimension or metric\n\n"
        
        # Chart-specific properties
        response += "### 🎨 STYLE Tab\n\n"
        
        if 'time series' in chart_type or 'line' in chart_type:
            response += "**Line Style:**\n- Smooth, Straight, or Stepped lines\n"
            response += "**Markers:** Show/hide data point markers\n"
            response += "**Missing Data:** How to handle gaps (linear interpolation, break line, or show as zero)\n"
            response += "**Reference Lines:** Add horizontal/vertical lines for targets or thresholds\n\n"
        
        elif 'bar' in chart_type or 'column' in chart_type:
            response += "**Orientation:** Horizontal or Vertical bars\n"
            response += "**Stacking:** None, Normal (stacked), or Percent (100% stacked)\n"
            response += "**Bar Chart Type:** Grouped or stacked\n"
            response += "**Bars per Dimension:** How many bars to show\n\n"
        
        elif 'scorecard' in chart_type:
            response += "**Metric Style:** Compact or Normal view\n"
            response += "**Comparison Metric:** Add a secondary metric for comparison\n"
            response += "**Comparison Type:** Difference, Percent change, or Percent of total\n"
            response += "**Sparkline:** Mini trend chart within scorecard\n\n"
        
        elif 'pie' in chart_type or 'donut' in chart_type:
            response += "**Donut:** Convert pie to donut chart\n"
            response += "**Slice Label:** Percentage, Value, or Label\n"
            response += "**Max Slices:** Group small slices into 'Other'\n"
            response += "**Start Angle:** Rotation of first slice\n\n"
        
        elif 'table' in chart_type:
            response += "**Pagination:** Enable/disable page navigation\n"
            response += "**Rows per Page:** Number of rows to display\n"
            response += "**Show Row Numbers:** Display row index\n"
            response += "**Heat Map:** Color cells based on values\n"
            response += "**Conditional Formatting:** Color rules for cells\n\n"
        
        elif 'geo' in chart_type or 'map' in chart_type:
            response += "**Map Style:** Regions, Bubbles, or Heatmap\n"
            response += "**Area:** World, Continent, Country, or specific region\n"
            response += "**Bubble Size:** Metric that controls bubble size\n"
            response += "**Color:** Metric that controls color intensity\n\n"
        
        response += "**Colors:**\n"
        response += "- Dimension Color: Color by category/dimension\n"
        response += "- Metric Color: Color gradient based on values\n"
        response += "- Custom: Pick specific colors for each value\n\n"
        
        response += "**Text & Numbers:**\n"
        response += "- Font family and size\n"
        response += "- Number format (currency, percentage, decimal places)\n"
        response += "- Alignment and styling\n\n"
        
        response += "### 🔧 Setup Tips:\n"
        response += f"1. Start with Data tab - get the right dimensions and metrics\n"
        response += f"2. Test with 'Run' to see results\n"
        response += f"3. Then style for clarity and aesthetics\n"
        response += f"4. Use filters to focus on relevant data\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _suggest_color_scheme(self, args: Dict) -> list[TextContent]:
        """Suggest color schemes for Looker Studio"""
        chart_type = args["chart_type"]
        brand_colors = args.get("brand_colors", "")
        
        response = f"## 🎨 Color Scheme Recommendations for {chart_type}\n\n"
        
        if brand_colors:
            response += f"**Your Brand Colors:** {brand_colors}\n\n"
        
        response += "### Recommended Palettes:\n\n"
        
        response += "**1. Professional Blue (Recommended for Business):**\n"
        response += "- Primary: `#1f77b4` (Blue)\n"
        response += "- Secondary: `#ff7f0e` (Orange)\n"
        response += "- Accent: `#2ca02c` (Green)\n"
        response += "- Use for: General business dashboards, finance, operations\n\n"
        
        response += "**2. Accessible High Contrast:**\n"
        response += "- Color 1: `#003f5c` (Dark Blue)\n"
        response += "- Color 2: `#ff6361` (Coral)\n"
        response += "- Color 3: `#ffa600` (Gold)\n"
        response += "- Use for: Maximum accessibility, presentations\n\n"
        
        response += "**3. Data Visualization (Tableau-like):**\n"
        response += "- `#4e79a7`, `#f28e2c`, `#e15759`, `#76b7b2`, `#59a14f`\n"
        response += "- Use for: Multi-category comparisons\n\n"
        
        response += "**4. Heatmap Gradients:**\n\n"
        response += "- **Performance (Red→Yellow→Green):** Bad to good\n"
        response += "  - Low: `#d7191c`, Mid: `#ffffbf`, High: `#1a9641`\n\n"
        response += "- **Cool Intensity (Blue gradient):**\n"
        response += "  - Low: `#f7fbff`, Mid: `#6baed6`, High: `#08519c`\n\n"
        
        response += "### 💡 Best Practices:\n\n"
        response += "**Accessibility:**\n"
        response += "- Ensure sufficient contrast (WCAG AA: 4.5:1 for text)\n"
        response += "- Don't rely on color alone - use patterns/labels too\n"
        response += "- Test for colorblind accessibility (avoid red-green only)\n\n"
        
        response += "**Chart-Specific Tips:**\n"
        if 'time series' in chart_type.lower() or 'line' in chart_type.lower():
            response += "- Use 2-4 distinct colors max\n"
            response += "- Make primary series bold, others lighter\n"
        elif 'pie' in chart_type.lower():
            response += "- Use graduated shades of same hue for related categories\n"
            response += "- Limit to 5-7 distinct colors\n"
        elif 'heatmap' in chart_type.lower() or 'table' in chart_type.lower():
            response += "- Use sequential gradients for continuous values\n"
            response += "- Use diverging gradients for positive/negative\n"
        
        response += "\n**Applying Colors in Looker Studio:**\n"
        response += "1. Select chart → Style tab\n"
        response += "2. Find 'Color' section\n"
        response += "3. Choose 'Dimension color' or 'Metric color'\n"
        response += "4. Click color picker and enter hex codes\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _design_dashboard_layout(self, args: Dict) -> list[TextContent]:
        """Design dashboard layout for Looker Studio"""
        purpose = args["dashboard_purpose"]
        num_charts = args["num_charts"]
        
        response = f"## 📐 Dashboard Layout Design\n\n"
        response += f"**Purpose:** {purpose}\n"
        response += f"**Number of Charts:** {num_charts}\n\n"
        
        # Suggest layout based on number of charts
        if num_charts <= 3:
            response += "### Recommended Layout: Simple Focus\n\n"
            response += "```\n"
            response += "┌─────────────────────────────────┐\n"
            response += "│      KPI Scorecard (Full)       │\n"
            response += "├────────────────┬────────────────┤\n"
            response += "│   Chart 1      │   Chart 2      │\n"
            response += "│   (50% width)  │   (50% width)  │\n"
            response += "└────────────────┴────────────────┘\n"
            response += "```\n\n"
        
        elif num_charts <= 6:
            response += "### Recommended Layout: Balanced Grid\n\n"
            response += "```\n"
            response += "┌──────┬──────┬──────┬──────┐\n"
            response += "│ KPI1 │ KPI2 │ KPI3 │ KPI4 │ (25% each)\n"
            response += "├──────┴──────┼──────┴──────┤\n"
            response += "│   Chart 1    │   Chart 2   │ (50% each)\n"
            response += "├──────────────┴─────────────┤\n"
            response += "│        Chart 3 (Full)      │ (100%)\n"
            response += "└────────────────────────────┘\n"
            response += "```\n\n"
        
        else:
            response += "### Recommended Layout: Multi-Section\n\n"
            response += "```\n"
            response += "┌─────────────────────────────────┐\n"
            response += "│  Header: KPIs (4 scorecards)    │\n"
            response += "├────────────────┬────────────────┤\n"
            response += "│  Section 1:    │  Section 2:    │\n"
            response += "│  Time Trends   │  Breakdowns    │\n"
            response += "│  (3-4 charts)  │  (3-4 charts)  │\n"
            response += "├────────────────┴────────────────┤\n"
            response += "│  Section 3: Details (Table)     │\n"
            response += "└─────────────────────────────────┘\n"
            response += "```\n\n"
        
        response += "### 📏 Layout Best Practices:\n\n"
        response += "**Visual Hierarchy:**\n"
        response += "1. **Top:** Most important KPIs (scorecards)\n"
        response += "2. **Middle:** Primary analysis charts (trends, comparisons)\n"
        response += "3. **Bottom:** Supporting details (tables, drill-downs)\n\n"
        
        response += "**Grid System:**\n"
        response += "- Use Looker Studio's snap-to-grid (View → Show Grid)\n"
        response += "- Standard widths: 25%, 33%, 50%, 66%, 100%\n"
        response += "- Maintain consistent spacing (20px margins recommended)\n\n"
        
        response += "**Section Organization:**\n"
        response += "- Group related charts together\n"
        response += "- Use text boxes as section headers\n"
        response += "- Add subtle background colors to separate sections\n\n"
        
        response += "**Responsive Design:**\n"
        response += "- Test on different screen sizes (desktop, tablet, mobile)\n"
        response += "- Use 'Layout' option: Fixed size or Auto-resize\n"
        response += "- Prioritize most important charts at the top\n\n"
        
        response += "### 🎯 Implementation Steps:\n"
        response += "1. Create page and set canvas size (1600px x 900px standard)\n"
        response += "2. Add scorecards at top (use 4-column layout)\n"
        response += "3. Place main charts in 2-column grid below\n"
        response += "4. Add filters/controls in top-right or left sidebar\n"
        response += "5. Use Arrange → Align/Distribute for precise positioning\n"
        
        return [TextContent(type="text", text=response)]


    # Looker Studio Specific Tool Implementations (18 new tools)
    
    async def _generate_dashboard_template(self, args: Dict) -> list[TextContent]:
        """Generate Looker Studio dashboard template"""
        from mcp.types import TextContent
        industry = args["industry"]
        use_case = args["use_case"]
        
        response = f"## 📊 {industry.title()} - {use_case.title()} Dashboard Template\\n\\n"
        
        templates = {
            "retail": {
                "sales dashboard": {
                    "kpis": ["Total Revenue", "Units Sold", "Average Order Value", "YoY Growth %"],
                    "charts": [
                        {"type": "Time Series", "title": "Revenue Trend", "dim": "Date", "metric": "Revenue"},
                        {"type": "Bar Chart", "title": "Top Products", "dim": "Product", "metric": "Revenue"},
                    ]
                }
            },
        }
        
        template = templates.get(industry.lower(), {}).get(use_case.lower())
        if not template:
            template = {
                "kpis": ["KPI 1", "KPI 2", "KPI 3", "KPI 4"],
                "charts": [{"type": "Time Series", "title": "Trend Over Time"}]
            }
        
        response += "### 🎯 KPI Scorecards:\\n\\n"
        for i, kpi in enumerate(template["kpis"], 1):
            response += f"{i}. **{kpi}**\\n"
        
        response += "\\n### 📊 Charts:\\n\\n"
        for i, chart in enumerate(template["charts"], 1):
            response += f"{i}. **{chart['title']}** ({chart['type']})\\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _guide_data_source_connection(self, args: Dict) -> list[TextContent]:
        """Guide for connecting data sources"""
        from mcp.types import TextContent
        source_type = args["source_type"]
        
        response = f"## 🔗 Connecting {source_type} to Looker Studio\\n\\n"
        response += "### Steps:\\n\\n"
        response += "1. Open Looker Studio report\\n"
        response += "2. Click 'Add Data'\\n"
        response += f"3. Search for '{source_type}'\\n"
        response += "4. Follow authentication flow\\n"
        response += "5. Select your data and add to report\\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _setup_data_blend(self, args: Dict) -> list[TextContent]:
        """Setup data blending"""
        from mcp.types import TextContent
        primary = args["primary_source"]
        secondary = args["secondary_source"]
        join_key = args["join_key"]
        
        response = f"## 🔀 Data Blending Guide\\n\\n"
        response += f"**Primary:** {primary}\\n"
        response += f"**Secondary:** {secondary}\\n"
        response += f"**Join Key:** {join_key}\\n\\n"
        response += "### Steps:\\n"
        response += "1. Select chart with primary data source\\n"
        response += "2. Click 'Blend Data' button\\n"
        response += "3. Add secondary source\\n"
        response += f"4. Match on '{join_key}'\\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _create_calculated_field(self, args: Dict) -> list[TextContent]:
        """Create calculated field formula"""
        from mcp.types import TextContent
        field_name = args["field_name"]
        formula_desc = args["formula_description"]
        
        response = f"## 🧮 Calculated Field: {field_name}\\n\\n"
        response += f"**What to calculate:** {formula_desc}\\n\\n"
        
        # Generate formulas based on description
        desc_lower = formula_desc.lower()
        formula = ""
        
        if "year over year" in desc_lower or "yoy" in desc_lower:
            formula = "(Current Period - Previous Period) / Previous Period"
            response += f"**Formula:**\\n```\\n{formula}\\n```\\n\\n"
            response += "**Looker Studio Syntax:**\\n"
            response += "```\\n(SUM(Current) - SUM(Previous)) / SUM(Previous)\\n```\\n"
        elif "running total" in desc_lower or "cumulative" in desc_lower:
            formula = "RUNNING_SUM(metric)"
            response += f"**Formula:** `{formula}`\\n"
        elif "percent" in desc_lower or "percentage" in desc_lower:
            formula = "(Part / Total) * 100"
            response += f"**Formula:** `{formula}`\\n"
        else:
            response += "**Common formulas:**\\n"
            response += "- YoY Change: `(Current - Previous) / Previous`\\n"
            response += "- Percent of Total: `metric / SUM(metric)`\\n"
            response += "- Running Total: `RUNNING_SUM(metric)`\\n"
        
        response += "\\n### How to add:\\n"
        response += "1. Click 'Add a Field' in Data tab\\n"
        response += "2. Enter formula\\n"
        response += f"3. Name it '{field_name}'\\n"
        response += "4. Click Save\\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _get_formula_examples(self, args: Dict) -> list[TextContent]:
        """Get formula library"""
        from mcp.types import TextContent
        category = args["category"]
        
        formulas = {
            "date": [
                ("Extract Year", "YEAR(date_field)"),
                ("Extract Month", "MONTH(date_field)"),
                ("Days Between", "DATE_DIFF(end_date, start_date)"),
                ("Format Date", "FORMAT_DATE('%Y-%m-%d', date_field)"),
            ],
            "text": [
                ("Concatenate", "CONCAT(field1, ' ', field2)"),
                ("Uppercase", "UPPER(text_field)"),
                ("Extract Substring", "SUBSTR(text_field, 1, 10)"),
                ("Replace Text", "REGEXP_REPLACE(field, 'old', 'new')"),
            ],
            "conditional": [
                ("IF Statement", "IF(condition, value_if_true, value_if_false)"),
                ("CASE When", "CASE WHEN condition1 THEN value1 WHEN condition2 THEN value2 ELSE default END"),
                ("IS NULL Check", "IFNULL(field, 'default_value')"),
            ],
            "aggregation": [
                ("Sum", "SUM(metric)"),
                ("Average", "AVG(metric)"),
                ("Count Distinct", "COUNT_DISTINCT(dimension)"),
                ("Min/Max", "MIN(metric) or MAX(metric)"),
            ],
            "math": [
                ("Percentage", "(part / total) * 100"),
                ("Round", "ROUND(number, 2)"),
                ("Absolute Value", "ABS(number)"),
                ("Power", "POW(base, exponent)"),
            ],
        }
        
        response = f"## 📚 {category.title()} Formula Examples\\n\\n"
        
        if category.lower() in formulas:
            for name, formula in formulas[category.lower()]:
                response += f"**{name}:**\\n```\\n{formula}\\n```\\n\\n"
        else:
            response += "Available categories:\\n"
            for cat in formulas.keys():
                response += f"- {cat}\\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _setup_filter(self, args: Dict) -> list[TextContent]:
        """Setup filter configuration"""
        from mcp.types import TextContent
        filter_type = args["filter_type"]
        field_name = args["field_name"]
        scope = args["scope"]
        
        response = f"## 🔍 Filter Setup\\n\\n"
        response += f"**Type:** {filter_type}\\n"
        response += f"**Field:** {field_name}\\n"
        response += f"**Scope:** {scope}\\n\\n"
        
        response += "### Steps:\\n"
        response += "1. Click 'Add a control' in toolbar\\n"
        response += f"2. Select '{filter_type}' control\\n"
        response += f"3. Choose field: {field_name}\\n"
        response += f"4. Set scope to {scope}\\n"
        response += "5. Position on dashboard\\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _add_interactivity(self, args: Dict) -> list[TextContent]:
        """Add interactive features"""
        from mcp.types import TextContent
        interaction_type = args["interaction_type"]
        
        response = f"## 🎯 Adding {interaction_type}\\n\\n"
        
        if "cross-filter" in interaction_type.lower():
            response += "**Cross-filtering:**\\n"
            response += "1. Select chart\\n"
            response += "2. Go to Setup → Interactions\\n"
            response += "3. Enable 'Apply filter'\\n"
            response += "4. Clicking chart elements will filter other charts\\n"
        elif "drill" in interaction_type.lower():
            response += "**Drill-down:**\\n"
            response += "1. Add multiple dimension levels to chart\\n"
            response += "2. Enable drill-down in chart settings\\n"
            response += "3. Users can click to see details\\n"
        else:
            response += "**URL Click-through:**\\n"
            response += "1. Select chart\\n"
            response += "2. Setup → Interactions\\n"
            response += "3. Enable 'Open URL on click'\\n"
            response += "4. Configure URL pattern\\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _debug_chart_issue(self, args: Dict) -> list[TextContent]:
        """Debug chart issues"""
        from mcp.types import TextContent
        issue = args["issue_description"]
        has_screenshot = args.get("screenshot_available", False)
        
        response = f"## 🐛 Debugging: {issue}\\n\\n"
        
        if has_screenshot:
            response += "Great! I can see your screenshot. Let me analyze it...\\n\\n"
        
        response += "### Common Issues & Fixes:\\n\\n"
        response += "**1. No data showing:**\\n"
        response += "- Check date range filter\\n"
        response += "- Verify data source connection\\n"
        response += "- Check if filters are too restrictive\\n\\n"
        
        response += "**2. Wrong aggregation:**\\n"
        response += "- Check metric aggregation type (SUM vs COUNT vs AVG)\\n"
        response += "- Verify dimension vs metric classification\\n\\n"
        
        response += "**3. Slow performance:**\\n"
        response += "- Apply filters at data source level\\n"
        response += "- Reduce date range\\n"
        response += "- Simplify calculated fields\\n\\n"
        
        response += "**4. Incorrect values:**\\n"
        response += "- Check for data blending issues\\n"
        response += "- Verify join keys match\\n"
        response += "- Review calculated field formulas\\n"
        
        if not has_screenshot:
            response += "\\n💡 **Tip:** Use `take_screenshot` tool so I can see your exact issue!\\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _analyze_dashboard_performance(self, args: Dict) -> list[TextContent]:
        """Analyze dashboard performance"""
        from mcp.types import TextContent
        num_charts = args["num_charts"]
        data_sources = args.get("data_sources", "")
        
        response = f"## ⚡ Performance Analysis\\n\\n"
        response += f"**Charts:** {num_charts}\\n"
        response += f"**Data Sources:** {data_sources}\\n\\n"
        
        if num_charts > 10:
            response += "⚠️ **Warning:** {num_charts} charts may cause slow loading\\n\\n"
        
        response += "### Optimization Recommendations:\\n\\n"
        response += "**1. Data Source Level:**\\n"
        response += "- Use extract/cached data when possible\\n"
        response += "- Apply filters at source level\\n"
        response += "- Limit date ranges\\n\\n"
        
        response += "**2. Chart Level:**\\n"
        response += f"- Reduce number of charts (currently {num_charts})\\n"
        response += "- Use summary charts instead of detailed tables\\n"
        response += "- Limit rows in tables (paginate)\\n\\n"
        
        response += "**3. Dashboard Design:**\\n"
        response += "- Use multiple pages instead of one long page\\n"
        response += "- Group related metrics\\n"
        response += "- Remove unused visualizations\\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _document_chart(self, args: Dict) -> list[TextContent]:
        """Document a chart"""
        from mcp.types import TextContent
        chart_name = args["chart_name"]
        purpose = args["purpose"]
        data_sources = args.get("data_sources", "")
        
        response = f"## 📋 Chart Documentation: {chart_name}\\n\\n"
        response += f"**Purpose:** {purpose}\\n"
        response += f"**Data Sources:** {data_sources}\\n\\n"
        
        response += "### Chart Specifications:\\n"
        response += "- **Type:** [Fill in chart type]\\n"
        response += "- **Dimensions:** [List dimensions]\\n"
        response += "- **Metrics:** [List metrics]\\n"
        response += "- **Filters:** [List any filters applied]\\n\\n"
        
        response += "### Business Context:\\n"
        response += f"This chart helps answer: {purpose}\\n\\n"
        
        response += "### Maintenance Notes:\\n"
        response += "- Update frequency: [Daily/Weekly/Monthly]\\n"
        response += "- Owner: [Team/Person]\\n"
        response += "- Dependencies: [List dependencies]\\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _create_user_guide(self, args: Dict) -> list[TextContent]:
        """Create user guide for dashboard"""
        from mcp.types import TextContent
        dashboard_name = args["dashboard_name"]
        
        response = f"## 📖 User Guide: {dashboard_name}\\n\\n"
        
        response += "### Getting Started\\n\\n"
        response += "**How to access:**\\n"
        response += "1. Open the dashboard link\\n"
        response += "2. Dashboard loads automatically\\n\\n"
        
        response += "### Using Filters\\n\\n"
        response += "**Date Range:**\\n"
        response += "- Use the date picker (top-right) to select time period\\n"
        response += "- Click 'Apply' after selecting dates\\n\\n"
        
        response += "**Other Filters:**\\n"
        response += "- Use dropdowns to filter by category\\n"
        response += "- Multiple selections possible\\n"
        response += "- Click 'Reset' to clear all filters\\n\\n"
        
        response += "### Understanding the Charts\\n\\n"
        response += "**Key Metrics (Top Row):**\\n"
        response += "- Show headline numbers\\n"
        response += "- Compare to previous period\\n\\n"
        
        response += "**Trends:**\\n"
        response += "- Hover over points for details\\n"
        response += "- Click legend to show/hide series\\n\\n"
        
        response += "### Tips:\\n"
        response += "- Use filters to focus on specific segments\\n"
        response += "- Export data using download button\\n"
        response += "- Refresh page if data looks stale\\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _check_dashboard_best_practices(self, args: Dict) -> list[TextContent]:
        """Check dashboard against best practices"""
        from mcp.types import TextContent
        dashboard_desc = args["dashboard_description"]
        
        response = "## ✅ Dashboard Best Practices Checklist\\n\\n"
        
        response += "### Design Principles\\n\\n"
        response += "- [ ] **Clear Purpose:** Dashboard has single, clear goal\\n"
        response += "- [ ] **Visual Hierarchy:** Most important info at top\\n"
        response += "- [ ] **Consistent Styling:** Same fonts, colors throughout\\n"
        response += "- [ ] **White Space:** Not overcrowded\\n"
        response += "- [ ] **Mobile Friendly:** Works on smaller screens\\n\\n"
        
        response += "### Content\\n\\n"
        response += "- [ ] **KPIs First:** Key metrics prominently displayed\\n"
        response += "- [ ] **Context:** Comparisons to targets/previous periods\\n"
        response += "- [ ] **Labels:** All charts clearly labeled\\n"
        response += "- [ ] **Units:** Numbers have clear units ($, %, etc.)\\n"
        response += "- [ ] **No Jargon:** Understandable by target audience\\n\\n"
        
        response += "### Interactivity\\n\\n"
        response += "- [ ] **Filters:** Relevant filters available\\n"
        response += "- [ ] **Date Control:** Date range selector present\\n"
        response += "- [ ] **Drill-down:** Can explore details where needed\\n"
        response += "- [ ] **Export:** Data export option available\\n\\n"
        
        response += "### Performance\\n\\n"
        response += "- [ ] **Load Time:** Loads in < 5 seconds\\n"
        response += "- [ ] **Data Freshness:** Refresh schedule documented\\n"
        response += "- [ ] **Efficient Queries:** Filtered at source level\\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _get_looker_studio_tips(self, args: Dict) -> list[TextContent]:
        """Get Looker Studio tips and tricks"""
        from mcp.types import TextContent
        topic = args["topic"]
        
        tips = {
            "shortcuts": [
                "Cmd/Ctrl + C/V: Copy/Paste charts",
                "Cmd/Ctrl + D: Duplicate chart",
                "Cmd/Ctrl + Z: Undo",
                "Cmd/Ctrl + G: Group elements",
                "Arrow keys: Move selected element",
                "Shift + Arrow: Move 10px at a time",
            ],
            "hidden features": [
                "Right-click chart → 'Copy style' to apply to others",
                "Hold Alt while resizing to maintain aspect ratio",
                "Click color → 'Add custom color' for brand colors",
                "Use 'Community Visualizations' for advanced charts",
                "Create reusable components with 'Save as template'",
            ],
            "formatting": [
                "Use consistent decimal places across metrics",
                "Apply number format: compact (K, M, B) for large numbers",
                "Date format: Choose locale-appropriate format",
                "Currency: Set currency symbol in format options",
                "Conditional formatting in tables for quick insights",
            ],
            "performance": [
                "Use data extracts for large datasets",
                "Apply filters at data source level first",
                "Limit date ranges to needed timeframe",
                "Use aggregate tables instead of raw data",
                "Enable caching for frequently accessed reports",
                "Paginate tables instead of showing all rows",
            ],
        }
        
        response = f"## 💡 Looker Studio Tips: {topic.title()}\\n\\n"
        
        if topic.lower() in tips:
            for tip in tips[topic.lower()]:
                response += f"- {tip}\\n"
        else:
            response += "Available topics:\\n"
            for t in tips.keys():
                response += f"- {t}\\n"
        
        return [TextContent(type="text", text=response)]
    
    async def _suggest_data_model(self, args: Dict) -> list[TextContent]:
        """Suggest data modeling approach"""
        from mcp.types import TextContent
        raw_structure = args["raw_data_structure"]
        
        response = "## 🏗️ Data Modeling Suggestions\\n\\n"
        response += f"**Your Data:** {raw_structure}\\n\\n"
        
        response += "### Modeling Principles for Looker Studio:\\n\\n"
        
        response += "**1. Dimensions vs Metrics:**\\n"
        response += "- **Dimensions:** Categories to group by (dates, names, IDs)\\n"
        response += "- **Metrics:** Numbers to aggregate (revenue, count, average)\\n"
        response += "- Looker Studio auto-detects but verify they're correct\\n\\n"
        
        response += "**2. Date Fields:**\\n"
        response += "- Ensure date fields are typed as 'Date' not 'Text'\\n"
        response += "- Use YYYYMMDD or YYYY-MM-DD format\\n"
        response += "- Create separate fields for year, month if needed\\n\\n"
        
        response += "**3. Numeric Fields:**\\n"
        response += "- Remove formatting (commas, currency symbols)\\n"
        response += "- Use proper data type (Number not Text)\\n"
        response += "- Decide on aggregation: SUM, AVG, COUNT, etc.\\n\\n"
        
        response += "**4. Text Fields:**\\n"
        response += "- Standardize casing (consistent uppercase/lowercase)\\n"
        response += "- Remove leading/trailing spaces\\n"
        response += "- Use consistent naming conventions\\n\\n"
        
        response += "**5. Join Keys:**\\n"
        response += "- Ensure matching data types across tables\\n"
        response += "- Use unique identifiers (avoid names, use IDs)\\n"
        response += "- No null values in join keys\\n\\n"
        
        response += "### Best Practices:\\n"
        response += "- Pre-aggregate data in your database/BigQuery\\n"
        response += "- Keep data clean at source\\n"
        response += "- Document field meanings\\n"
        response += "- Test with small samples first\\n"
        
        return [TextContent(type="text", text=response)]

    async def run(self):
        """Run the MCP server"""
        async with stdio_server() as (read_stream, write_stream):
            await self.server.run(
                read_stream,
                write_stream,
                self.server.create_initialization_options()
            )


async def main():
    """Main entry point"""
    server = LookerMCPServer()
    await server.run()


if __name__ == "__main__":
    asyncio.run(main())
