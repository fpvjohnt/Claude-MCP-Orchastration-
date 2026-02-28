#!/usr/bin/env python3
"""
Tableau Desktop MCP Server
Provides tools to interact with Tableau Desktop locally via AppleScript
"""

import asyncio
import subprocess
import os
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET
import base64
import re
from typing import Any, Dict, List
from datetime import datetime
import json

from mcp.server import Server
from mcp.types import Tool, TextContent, ImageContent

# Import our XML editor module
import sys
sys.path.insert(0, os.path.dirname(__file__))
from tableau_xml_editor import (
    TableauWorkbookEditor,
    analyze_datasource_duplicates,
    consolidate_datasources as consolidate_ds,
    optimize_workbook as optimize_wb
)

# Initialize MCP server
app = Server("tableau-desktop-mcp")


def run_applescript(script: str) -> tuple[str, str, int]:
    """Execute an AppleScript and return stdout, stderr, and exit code"""
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=30
        )
        return result.stdout.strip(), result.stderr.strip(), result.returncode
    except subprocess.TimeoutExpired:
        return "", "Script execution timed out", 1
    except Exception as e:
        return "", str(e), 1


def check_tableau_running() -> bool:
    """Check if Tableau Desktop is running"""
    script = '''
    tell application "System Events"
        return (name of processes) contains "Tableau"
    end tell
    '''
    stdout, _, returncode = run_applescript(script)
    return returncode == 0 and stdout.lower() == "true"


def get_tableau_version() -> str:
    """Get which Tableau Desktop version is currently running"""
    script = '''
    tell application "System Events"
        set tableauProcesses to (every process whose name contains "Tableau")
        if (count of tableauProcesses) > 0 then
            return name of item 1 of tableauProcesses
        else
            return "none"
        end if
    end tell
    '''
    stdout, _, returncode = run_applescript(script)
    if returncode == 0 and stdout != "none":
        return stdout
    return None


def get_active_workbook_info() -> dict:
    """Get information about the currently open workbook"""
    if not check_tableau_running():
        return {"running": False}
    
    # Get window title (usually contains workbook name)
    script = '''
    tell application "System Events"
        tell process "Tableau"
            try
                set windowTitle to name of front window
                return windowTitle
            on error
                return "No window"
            end try
        end tell
    end tell
    '''
    stdout, _, returncode = run_applescript(script)
    
    window_title = stdout if returncode == 0 else "Unknown"
    
    return {
        "running": True,
        "version": get_tableau_version(),
        "window_title": window_title,
        "has_workbook_open": window_title not in ["No window", "Tableau", ""]
    }


def take_tableau_screenshot(save_path: str = None) -> tuple[str, str]:
    """Take a screenshot of the Tableau Desktop window
    
    Returns:
        tuple: (screenshot_path, error_message)
    """
    if not check_tableau_running():
        return None, "Tableau Desktop is not running"
    
    # Generate filename if not provided
    if not save_path:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_path = os.path.join(tempfile.gettempdir(), f"tableau_screenshot_{timestamp}.png")
    
    # Bring Tableau to front first
    bring_to_front_script = '''
    tell application "System Events"
        tell process "Tableau"
            set frontmost to true
        end tell
    end tell
    '''
    run_applescript(bring_to_front_script)
    time.sleep(0.5)  # Give it time to come to front
    
    # Method 1: Use Python to get window ID via AppleScript
    get_window_script = '''
    tell application "System Events"
        tell process "Tableau"
            try
                return id of window 1
            on error errMsg
                return "error: " & errMsg
            end try
        end tell
    end tell
    '''
    
    stdout, stderr, returncode = run_applescript(get_window_script)
    
    # Try method 1: Capture specific window
    if returncode == 0 and stdout.strip() and not stdout.startswith("error:"):
        window_id = stdout.strip()
        try:
            result = subprocess.run(
                ["screencapture", "-o", "-l", window_id, save_path],
                capture_output=True,
                text=True,
                timeout=10
            )
            
            if result.returncode == 0 and os.path.exists(save_path):
                # Check if file has content (size > 0)
                if os.path.getsize(save_path) > 1000:
                    return save_path, None
        except Exception as e:
            pass  # Fall through to method 2
    
    # Method 2: Interactive window selection (more reliable)
    # This will capture just the Tableau window
    try:
        # Use -w flag for window-only capture (won't capture desktop)
        result = subprocess.run(
            ["screencapture", "-o", "-W", save_path],
            capture_output=True,
            text=True,
            timeout=10
        )
        
        if result.returncode == 0 and os.path.exists(save_path) and os.path.getsize(save_path) > 1000:
            return save_path, None
    except Exception:
        pass
    
    # Method 3: Full screen fallback
    try:
        result = subprocess.run(
            ["screencapture", "-x", save_path],
            capture_output=True,
            text=True,
            timeout=10
        )
        
        if result.returncode == 0 and os.path.exists(save_path):
            return save_path, None
        else:
            return None, f"All screenshot methods failed: {result.stderr}"
    
    except Exception as e:
        return None, f"Screenshot failed: {str(e)}"


def get_tableau_ui_elements() -> dict:
    """Get information about UI elements in Tableau (worksheets, data pane, etc.)"""
    if not check_tableau_running():
        return {"error": "Tableau not running"}
    
    # Get list of menu items and UI elements
    script = '''
    tell application "System Events"
        tell process "Tableau"
            set menuList to {}
            repeat with m in menu bars
                repeat with menuItem in menus of m
                    set end of menuList to name of menuItem
                end repeat
            end repeat
            return menuList as text
        end tell
    end tell
    '''
    
    stdout, _, returncode = run_applescript(script)
    
    return {
        "menus": stdout.split(", ") if returncode == 0 else [],
        "has_ui_access": returncode == 0
    }


def get_tableau_ui_details() -> dict:
    """Get detailed UI information including sheets, data pane elements, etc."""
    if not check_tableau_running():
        return {"error": "Tableau not running"}
    
    result = {
        "window_title": None,
        "sheets": [],
        "ui_elements": [],
        "buttons": [],
        "text_fields": []
    }
    
    # Get window title and sheet tabs
    script = '''
    tell application "System Events"
        tell process "Tableau"
            set frontmost to true
            try
                set winTitle to name of front window
                set uiInfo to {}
                
                -- Get all UI element names (sheets, buttons, etc.)
                try
                    set allElements to entire contents of front window
                    set elementList to {}
                    repeat with elem in allElements
                        try
                            set elemName to name of elem
                            set elemRole to role of elem
                            if elemName is not "" then
                                set end of elementList to elemRole & ": " & elemName
                            end if
                        end try
                    end repeat
                    return winTitle & "|" & (elementList as text)
                on error errMsg
                    return winTitle & "|error: " & errMsg
                end try
            on error errMsg
                return "error: " & errMsg
            end try
        end tell
    end tell
    '''
    
    stdout, stderr, returncode = run_applescript(script)
    
    if returncode == 0 and "|" in stdout:
        parts = stdout.split("|", 1)
        result["window_title"] = parts[0]
        
        if len(parts) > 1 and not parts[1].startswith("error:"):
            # Parse UI elements
            elements = parts[1].split(", ")
            for elem in elements[:50]:  # Limit to first 50 elements
                if ": " in elem:
                    role, name = elem.split(": ", 1)
                    result["ui_elements"].append({"role": role, "name": name})
                    
                    # Categorize by type
                    if "button" in role.lower():
                        result["buttons"].append(name)
                    elif "sheet" in name.lower() or "tab" in role.lower():
                        result["sheets"].append(name)
                    elif "text" in role.lower():
                        result["text_fields"].append(name)
    
    return result


def update_twb_connection(file_path: str, datasource_name: str, server: str = None, database: str = None) -> tuple[bool, str]:
    """Update data source connection in a TWB file"""
    if not os.path.exists(file_path):
        return False, f"File not found: {file_path}"
    
    if not file_path.endswith(".twb"):
        return False, "Only .twb files are supported for connection updates (not .twbx)"
    
    try:
        tree = ET.parse(file_path)
        root = tree.getroot()
        
        # Find the data source
        found = False
        for datasource in root.findall(".//datasource"):
            if datasource.get("name") == datasource_name:
                found = True
                # Update connection details
                for connection in datasource.findall(".//connection"):
                    if server:
                        connection.set("server", server)
                    if database:
                        connection.set("dbname", database)
                break
        
        if not found:
            return False, f"Data source '{datasource_name}' not found in workbook"
        
        # Save the updated file
        tree.write(file_path, encoding="utf-8", xml_declaration=True)
        return True, "Connection updated successfully"
    
    except Exception as e:
        return False, str(e)


def explain_calculation_error(error_description: str, calculation: str = None) -> str:
    """Analyze and explain a Tableau calculation error with fixes"""
    error_lower = error_description.lower()
    
    explanation = "## 🔍 Calculation Error Analysis\n\n"
    explanation += f"**Error:** {error_description}\n\n"
    
    if calculation:
        explanation += f"**Your Calculation:**\n```\n{calculation}\n```\n\n"
    
    # Common Tableau calculation errors
    if "cannot mix aggregate" in error_lower or "cannot combine" in error_lower:
        explanation += "### Problem: Mixing Aggregate and Non-Aggregate Functions\n\n"
        explanation += "This error occurs when you're trying to combine aggregated fields (SUM, AVG, COUNT) with non-aggregated dimensions in the same calculation.\n\n"
        explanation += "### Solutions:\n\n"
        explanation += "**Option 1: Wrap dimension in ATTR()** (when you expect one value)\n"
        explanation += "```\nATTR([Dimension]) + SUM([Measure])\n```\n\n"
        explanation += "**Option 2: Use a Level of Detail (LOD) expression**\n"
        explanation += "```\n{FIXED [Dimension] : SUM([Measure])}\n```\n\n"
        explanation += "**Option 3: Aggregate everything**\n"
        explanation += "```\nSUM([Field1]) / SUM([Field2])\n```\n"
    
    elif "divide by zero" in error_lower or "division by zero" in error_lower:
        explanation += "### Problem: Division by Zero\n\n"
        explanation += "Your calculation is trying to divide by zero or a null value.\n\n"
        explanation += "### Solution: Use ZN() or IIF()\n\n"
        explanation += "```\nSUM([Sales]) / ZN(SUM([Quantity]))\n```\n\nor\n```\nIIF(SUM([Quantity]) = 0, 0, SUM([Sales]) / SUM([Quantity]))\n```\n"
    
    elif "null" in error_lower or "ifnull" in error_lower:
        explanation += "### Problem: Null Values\n\n"
        explanation += "Your calculation is encountering null values.\n\n"
        explanation += "### Solutions:\n\n"
        explanation += "**Use ZN() to replace nulls with zero:**\n"
        explanation += "```\nZN([Field])\n```\n\n"
        explanation += "**Use IFNULL() to specify replacement:**\n"
        explanation += "```\nIFNULL([Field], 'Unknown')\n```\n"
    
    elif "syntax" in error_lower or "invalid" in error_lower:
        explanation += "### Problem: Syntax Error\n\n"
        explanation += "There's a syntax error in your calculation formula.\n\n"
        explanation += "### Common Issues:\n"
        explanation += "- Missing or mismatched brackets: `[Field Name]`\n"
        explanation += "- Missing parentheses in functions: `SUM([Sales])`\n"
        explanation += "- Incorrect function names\n"
        explanation += "- Missing quotes for strings: `'text'`\n\n"
        if calculation:
            # Check for common syntax issues
            if "[" in calculation and "]" not in calculation:
                explanation += "⚠️ **Found Issue:** Unmatched square brackets\n"
            if "(" in calculation and ")" not in calculation:
                explanation += "⚠️ **Found Issue:** Unmatched parentheses\n"
    
    elif "lod" in error_lower or "fixed" in error_lower or "include" in error_lower or "exclude" in error_lower:
        explanation += "### Problem: Level of Detail Expression Issue\n\n"
        explanation += "There's an issue with your LOD expression.\n\n"
        explanation += "### Common LOD Fixes:\n"
        explanation += "- Wrap LOD in AGG() if mixing with other aggregations\n"
        explanation += "- Check dimension exists in data source\n"
        explanation += "- Verify aggregation function is correct\n\n"
        explanation += "**Example:**\n"
        explanation += "```\nAVG({ FIXED [Category] : SUM([Sales]) })\n```\n"
    
    elif "table calc" in error_lower or "addressing" in error_lower:
        explanation += "### Problem: Table Calculation Issue\n\n"
        explanation += "Table calculations require proper addressing and partitioning.\n\n"
        explanation += "### Solutions:\n"
        explanation += "1. Right-click the field in view → Edit Table Calculation\n"
        explanation += "2. Verify 'Compute Using' is set correctly\n"
        explanation += "3. Check partition fields\n"
    
    else:
        explanation += "### General Troubleshooting:\n\n"
        explanation += "1. **Check field names** - Ensure all fields exist in data source\n"
        explanation += "2. **Verify data types** - Ensure operations match data types\n"
        explanation += "3. **Check for nulls** - Use ZN() or IFNULL()\n"
        explanation += "4. **Aggregation level** - Wrap in ATTR() or use LOD\n"
        explanation += "5. **Syntax** - Check brackets, parentheses, quotes\n"
    
    explanation += "\n### 💡 Pro Tips:\n"
    explanation += "- Use ATTR() when you expect exactly one value per partition\n"
    explanation += "- LOD expressions calculate before filters (except context filters)\n"
    explanation += "- Always test with sample data first\n"
    explanation += "- Check mark count - high counts can cause performance issues\n"
    
    return explanation


def suggest_calculated_field(description: str, data_context: str = None) -> str:
    """Generate calculated field suggestions based on business requirements"""
    desc_lower = description.lower()
    
    suggestion = "## 💡 Calculated Field Suggestion\n\n"
    suggestion += f"**Requirement:** {description}\n\n"
    
    # Detect calculation type from description
    if any(word in desc_lower for word in ["profit", "margin", "markup"]):
        suggestion += "### Profit Margin Calculation\n\n"
        suggestion += "**Basic Profit Margin:**\n"
        suggestion += "```\n(SUM([Sales]) - SUM([Cost])) / SUM([Sales])\n```\n\n"
        suggestion += "**Formatted as Percentage:**\n"
        suggestion += "```\n(SUM([Sales]) - SUM([Cost])) / SUM([Sales])\n```\n"
        suggestion += "*Format: Percentage*\n\n"
        suggestion += "**With Zero Handling:**\n"
        suggestion += "```\nIIF(SUM([Sales]) = 0, 0, (SUM([Sales]) - SUM([Cost])) / SUM([Sales]))\n```\n"
    
    elif any(word in desc_lower for word in ["running", "cumulative", "ytd"]):
        suggestion += "### Running Total / Cumulative Calculation\n\n"
        suggestion += "**Option 1: Using Table Calculation**\n"
        suggestion += "```\nRUNNING_SUM(SUM([Sales]))\n```\n"
        suggestion += "*Note: Right-click field → Edit Table Calculation → Compute Using: Table (across)*\n\n"
        suggestion += "**Option 2: Using LOD (Year-to-Date)**\n"
        suggestion += "```\n{ FIXED [Year] : SUM(\n  IIF([Date] <= TODAY(), [Sales], 0)\n)}\n```\n"
    
    elif any(word in desc_lower for word in ["growth", "change", "% change", "variance"]):
        suggestion += "### Growth / Percent Change Calculation\n\n"
        suggestion += "**Year-over-Year Growth:**\n"
        suggestion += "```\n(SUM([This Year Sales]) - SUM([Last Year Sales])) / SUM([Last Year Sales])\n```\n\n"
        suggestion += "**Using Table Calculation:**\n"
        suggestion += "```\n(SUM([Sales]) - LOOKUP(SUM([Sales]), -1)) / LOOKUP(SUM([Sales]), -1)\n```\n"
        suggestion += "*Format: Percentage*\n"
    
    elif any(word in desc_lower for word in ["rank", "top", "bottom"]):
        suggestion += "### Ranking Calculation\n\n"
        suggestion += "**Basic Rank:**\n"
        suggestion += "```\nRANK(SUM([Sales]))\n```\n\n"
        suggestion += "**Dense Rank (no gaps):**\n"
        suggestion += "```\nRANK_DENSE(SUM([Sales]))\n```\n\n"
        suggestion += "**Top N with LOD:**\n"
        suggestion += "```\nRANK(SUM([Sales])) <= 10\n```\n"
        suggestion += "*This returns TRUE for top 10*\n"
    
    elif any(word in desc_lower for word in ["average", "mean", "avg"]):
        suggestion += "### Average Calculation\n\n"
        suggestion += "**Simple Average:**\n"
        suggestion += "```\nAVG([Sales])\n```\n\n"
        suggestion += "**Weighted Average:**\n"
        suggestion += "```\nSUM([Sales] * [Weight]) / SUM([Weight])\n```\n\n"
        suggestion += "**Moving Average:**\n"
        suggestion += "```\nWINDOW_AVG(SUM([Sales]), -2, 0)\n```\n"
        suggestion += "*This calculates 3-period moving average*\n"
    
    elif any(word in desc_lower for word in ["date", "days", "months", "years", "time"]):
        suggestion += "### Date Calculation\n\n"
        suggestion += "**Days Between Dates:**\n"
        suggestion += "```\nDATEDIFF('day', [Start Date], [End Date])\n```\n\n"
        suggestion += "**Current vs Historical:**\n"
        suggestion += "```\nIIF(YEAR([Order Date]) = YEAR(TODAY()), 'Current Year', 'Previous Years')\n```\n\n"
        suggestion += "**Month/Year Display:**\n"
        suggestion += "```\nSTR(MONTH([Date])) + '/' + STR(YEAR([Date]))\n```\n"
    
    elif any(word in desc_lower for word in ["ratio", "percentage", "percent of", "proportion"]):
        suggestion += "### Ratio / Percentage Calculation\n\n"
        suggestion += "**Percentage of Total:**\n"
        suggestion += "```\nSUM([Sales]) / TOTAL(SUM([Sales]))\n```\n\n"
        suggestion += "**Percentage of Subtotal:**\n"
        suggestion += "```\nSUM([Sales]) / SUM({ FIXED [Category] : SUM([Sales]) })\n```\n\n"
        suggestion += "**Safe Ratio (with zero handling):**\n"
        suggestion += "```\nZN(SUM([Numerator]) / SUM([Denominator]))\n```\n"
    
    elif any(word in desc_lower for word in ["concat", "combine", "join text", "merge"]):
        suggestion += "### Text Concatenation\n\n"
        suggestion += "**Simple Concatenation:**\n"
        suggestion += "```\n[First Name] + ' ' + [Last Name]\n```\n\n"
        suggestion += "**With Separator:**\n"
        suggestion += "```\n[City] + ', ' + [State] + ' ' + [Zip]\n```\n\n"
        suggestion += "**With Nulls Handled:**\n"
        suggestion += "```\nIFNULL([Field1], '') + ' ' + IFNULL([Field2], '')\n```\n"
    
    elif any(word in desc_lower for word in ["if", "case", "when", "condition"]):
        suggestion += "### Conditional Logic\n\n"
        suggestion += "**Simple IF:**\n"
        suggestion += "```\nIF [Sales] > 1000 THEN 'High'\nELSE 'Low'\nEND\n```\n\n"
        suggestion += "**Multiple Conditions (CASE):**\n"
        suggestion += "```\nCASE [Region]\n  WHEN 'East' THEN 'Eastern Region'\n  WHEN 'West' THEN 'Western Region'\n  ELSE 'Other'\nEND\n```\n\n"
        suggestion += "**IIF (shorter syntax):**\n"
        suggestion += "```\nIIF([Sales] > 1000, 'High', 'Low')\n```\n"
    
    else:
        # Generic suggestion
        suggestion += "### General Calculated Field Structure\n\n"
        suggestion += "**Basic Aggregation:**\n"
        suggestion += "```\nSUM([Field])\nAVG([Field])\nCOUNT([Field])\nCOUNTD([Field])  // Count distinct\n```\n\n"
        suggestion += "**With Filters:**\n"
        suggestion += "```\nSUM(IIF([Condition] = TRUE, [Value], 0))\n```\n\n"
        suggestion += "**LOD Expression:**\n"
        suggestion += "```\n{ FIXED [Dimension] : SUM([Measure]) }\n{ INCLUDE [Extra Dim] : AVG([Measure]) }\n{ EXCLUDE [Dim to Remove] : SUM([Measure]) }\n```\n"
    
    suggestion += "\n### 🎯 Next Steps:\n"
    suggestion += "1. Copy the calculation above\n"
    suggestion += "2. In Tableau: Analysis → Create Calculated Field\n"
    suggestion += "3. Paste and modify field names to match your data\n"
    suggestion += "4. Test with your data\n"
    suggestion += "5. Adjust formatting (number format, decimals, etc.)\n"
    
    if data_context:
        suggestion += f"\n### 📊 Your Data Context:\n{data_context}\n"
    
    return suggestion


def validate_sql_syntax(sql_query: str) -> dict:
    """Basic SQL syntax validation before execution"""
    result = {
        "valid": True,
        "errors": [],
        "warnings": [],
        "suggestions": []
    }
    
    sql_upper = sql_query.upper().strip()
    
    # Check if query is empty
    if not sql_query.strip():
        result["valid"] = False
        result["errors"].append("Query is empty")
        return result
    
    # Check for basic SQL keywords
    sql_keywords = ["SELECT", "FROM", "WHERE", "INSERT", "UPDATE", "DELETE", "CREATE", "DROP", "ALTER"]
    has_keyword = any(keyword in sql_upper for keyword in sql_keywords)
    
    if not has_keyword:
        result["warnings"].append("No SQL keywords detected - is this a valid SQL query?")
    
    # Check for dangerous operations
    dangerous_ops = ["DROP TABLE", "DROP DATABASE", "TRUNCATE", "DELETE FROM"]
    for op in dangerous_ops:
        if op in sql_upper:
            result["warnings"].append(f"⚠️ Dangerous operation detected: {op}")
    
    # Check for common syntax errors
    # Unmatched parentheses
    open_parens = sql_query.count("(")
    close_parens = sql_query.count(")")
    if open_parens != close_parens:
        result["valid"] = False
        result["errors"].append(f"Unmatched parentheses: {open_parens} open, {close_parens} close")
    
    # Unmatched quotes
    single_quotes = sql_query.count("'") - sql_query.count("\\'")  # Exclude escaped quotes
    double_quotes = sql_query.count('"') - sql_query.count('\\"')
    if single_quotes % 2 != 0:
        result["valid"] = False
        result["errors"].append("Unmatched single quotes detected")
    if double_quotes % 2 != 0:
        result["valid"] = False
        result["errors"].append("Unmatched double quotes detected")
    
    # Check for SELECT without FROM (usually an error unless it's a constant)
    if "SELECT" in sql_upper and "FROM" not in sql_upper and "DUAL" not in sql_upper:
        result["warnings"].append("SELECT without FROM - are you selecting constants?")
    
    # Check for SELECT *
    if "SELECT *" in sql_upper:
        result["suggestions"].append("Consider specifying column names instead of SELECT * for better performance")
    
    # Check for missing WHERE clause with UPDATE/DELETE
    if ("UPDATE" in sql_upper or ("DELETE FROM" in sql_upper)) and "WHERE" not in sql_upper:
        result["warnings"].append("⚠️ UPDATE/DELETE without WHERE clause will affect ALL rows!")
    
    # Check for JOIN without ON
    if "JOIN" in sql_upper and "ON" not in sql_upper and "USING" not in sql_upper:
        result["warnings"].append("JOIN clause detected without ON or USING condition")
    
    # Performance suggestions
    if sql_query.count("JOIN") > 5:
        result["suggestions"].append("Query has many JOINs - consider query performance")
    
    if "OR" in sql_upper and sql_upper.count("OR") > 3:
        result["suggestions"].append("Multiple OR conditions detected - consider using IN clause")
    
    # Check for common typos
    common_typos = {
        "SELCT": "SELECT",
        "FORM": "FROM",
        "WEHRE": "WHERE",
        "GROPU": "GROUP",
        "ORDR": "ORDER"
    }
    for typo, correct in common_typos.items():
        if typo in sql_upper:
            result["valid"] = False
            result["errors"].append(f"Possible typo: '{typo}' should be '{correct}'")
    
    return result


def validate_dashboard_design(workbook_path: str = None, performance_checks: bool = True) -> str:
    """Validate dashboard design against best practices"""
    
    validation_report = "## 📋 Dashboard Design Validation\n\n"
    
    issues = []
    warnings = []
    suggestions = []
    
    # If workbook path provided, analyze it
    if workbook_path:
        try:
            workbook_info = parse_twb_file(workbook_path)
            validation_report += f"**Workbook:** {workbook_path}\n"
            validation_report += f"**Dashboards:** {len(workbook_info.get('dashboards', []))}\n"
            validation_report += f"**Worksheets:** {len(workbook_info.get('worksheets', []))}\n\n"
        except:
            validation_report += "*Note: Could not parse workbook file for detailed analysis*\n\n"
    
    # Design Best Practices Checklist
    validation_report += "### ✅ Design Best Practices Checklist\n\n"
    
    best_practices = [
        ("Layout & Organization", [
            "Use consistent container structure (horizontal/vertical)",
            "Follow golden ratio for visual hierarchy (roughly 60-40 split)",
            "Group related visualizations together",
            "Use white space effectively - avoid cramming",
            "Align elements for clean appearance"
        ]),
        ("Visual Design", [
            "Use consistent color palette across dashboard",
            "Ensure color contrast meets accessibility standards (WCAG 4.5:1)",
            "Limit color palette to 5-7 colors maximum",
            "Use color purposefully (not just decoration)",
            "Choose appropriate chart types for data"
        ]),
        ("Typography", [
            "Use readable font sizes (minimum 10pt)",
            "Maintain consistent font family throughout",
            "Use font weight to establish hierarchy",
            "Ensure sufficient contrast between text and background"
        ]),
        ("Interactivity", [
            "Configure dashboard actions (filter, highlight, URL)",
            "Add informative tooltips to all visualizations",
            "Include clear instructions if interactions are complex",
            "Test all actions to ensure they work as expected"
        ]),
        ("Performance", [
            "Keep mark count under 10,000 per view",
            "Use extracts instead of live connections for large datasets",
            "Limit number of sheets on dashboard (5-10 max)",
            "Avoid complex calculations in views",
            "Use context filters for dimensional filtering"
        ]),
        ("Content", [
            "Include clear, descriptive title",
            "Add legend/key if needed",
            "Show data source and last refresh time",
            "Add explanatory text for complex metrics",
            "Remove unnecessary grid lines and borders"
        ])
    ]
    
    for category, practices in best_practices:
        validation_report += f"\n**{category}:**\n"
        for practice in practices:
            validation_report += f"- [ ] {practice}\n"
    
    # Common Issues to Check
    validation_report += "\n### ⚠️ Common Issues to Avoid\n\n"
    common_issues = [
        "**Too many colors** - Limit palette to essential colors only",
        "**Cluttered layout** - Use white space, don't cram content",
        "**Small text** - Ensure all text is readable (10pt minimum)",
        "**Missing context** - Add titles, labels, and explanations",
        "**Slow performance** - High mark counts or complex calcs",
        "**Poor mobile experience** - Test on different screen sizes",
        "**Inconsistent formatting** - Maintain visual consistency",
        "**Unclear actions** - Make interactivity obvious to users"
    ]
    
    for issue in common_issues:
        validation_report += f"- {issue}\n"
    
    # Accessibility Guidelines
    validation_report += "\n### ♿ Accessibility Guidelines\n\n"
    validation_report += "- **Color Contrast:** Minimum 4.5:1 ratio for text\n"
    validation_report += "- **Color Blindness:** Don't rely solely on color to convey information\n"
    validation_report += "- **Alternative Text:** Provide descriptions for screen readers\n"
    validation_report += "- **Keyboard Navigation:** Ensure dashboard is keyboard accessible\n"
    
    # Performance Metrics
    if performance_checks:
        validation_report += "\n### ⚡ Performance Considerations\n\n"
        validation_report += "**Recommended Targets:**\n"
        validation_report += "- Initial load time: < 5 seconds\n"
        validation_report += "- Marks per view: < 10,000\n"
        validation_report += "- Number of sheets: 5-10 maximum\n"
        validation_report += "- Dashboard size: Optimize for 1920x1080\n\n"
        validation_report += "*Use Tableau's Performance Recorder to identify bottlenecks*\n"
    
    validation_report += "\n### 🎯 Action Items\n\n"
    validation_report += "1. Review the checklist above\n"
    validation_report += "2. Address any unchecked items\n"
    validation_report += "3. Test dashboard on different devices\n"
    validation_report += "4. Get feedback from actual users\n"
    validation_report += "5. Iterate based on feedback\n"
    
    return validation_report


def generate_viz_template(template_type: str, field_names: dict) -> dict:
    """Generate visualization configuration from template"""
    
    templates = {
        "kpi": {
            "description": "Single number KPI card",
            "chart_type": "text_table",
            "config": {
                "rows": [],
                "columns": [],
                "text": [field_names.get("measure", "SUM([Sales])")],
                "formatting": {
                    "font_size": "24pt",
                    "alignment": "center",
                    "number_format": "#,##0"
                }
            }
        },
        "trend": {
            "description": "Line chart showing trend over time",
            "chart_type": "line",
            "config": {
                "rows": [field_names.get("measure", "SUM([Sales])")],
                "columns": [field_names.get("date", "YEAR([Order Date])")],
                "formatting": {
                    "show_trend_line": True,
                    "show_labels": False
                }
            }
        },
        "comparison": {
            "description": "Bar chart comparing categories",
            "chart_type": "bar",
            "config": {
                "rows": [field_names.get("dimension", "[Category]")],
                "columns": [field_names.get("measure", "SUM([Sales])")],
                "sorting": "descending",
                "formatting": {
                    "show_labels": True,
                    "color_by": field_names.get("dimension", "[Category]")
                }
            }
        },
        "distribution": {
            "description": "Histogram showing distribution",
            "chart_type": "histogram",
            "config": {
                "rows": ["COUNT()"],
                "columns": [f"BIN({field_names.get('measure', '[Sales]')})"],
                "formatting": {
                    "bin_size": "auto"
                }
            }
        },
        "heatmap": {
            "description": "Heatmap for two dimensions",
            "chart_type": "heatmap",
            "config": {
                "rows": [field_names.get("dimension1", "[Category]")],
                "columns": [field_names.get("dimension2", "[Region]")],
                "color": [field_names.get("measure", "SUM([Sales])")],
                "formatting": {
                    "color_palette": "sequential"
                }
            }
        },
        "map": {
            "description": "Geographic map visualization",
            "chart_type": "map",
            "config": {
                "rows": ["Latitude"],
                "columns": ["Longitude"],
                "detail": [field_names.get("location", "[State]")],
                "size": [field_names.get("measure", "SUM([Sales])")]
            }
        }
    }
    
    template = templates.get(template_type.lower())
    if not template:
        return {
            "error": f"Unknown template type: {template_type}",
            "available_templates": list(templates.keys())
        }
    
    return template


def auto_recommend_visualization(data_fields: List[str], data_types: List[str], analysis_goal: str = None) -> str:
    """Recommend appropriate visualization based on data structure and goal"""
    
    recommendation = "## 🎯 Visualization Recommendation\n\n"
    
    # Analyze field types
    dimensions = [f for f, t in zip(data_fields, data_types) if t.lower() in ['string', 'date', 'datetime', 'boolean']]
    measures = [f for f, t in zip(data_fields, data_types) if t.lower() in ['number', 'integer', 'float', 'decimal']]
    dates = [f for f, t in zip(data_fields, data_types) if 'date' in t.lower() or 'time' in t.lower()]
    
    recommendation += f"**Your Data:**\n"
    recommendation += f"- Dimensions: {len(dimensions)} ({', '.join(dimensions[:3])}{'...' if len(dimensions) > 3 else ''})\n"
    recommendation += f"- Measures: {len(measures)} ({', '.join(measures[:3])}{'...' if len(measures) > 3 else ''})\n"
    recommendation += f"- Date fields: {len(dates)}\n\n"
    
    if analysis_goal:
        recommendation += f"**Your Goal:** {analysis_goal}\n\n"
    
    # Recommendation logic
    recommendations = []
    
    # Time series
    if dates and measures:
        recommendations.append({
            'viz': 'Line Chart (Trend)',
            'why': 'You have date fields and measures - perfect for showing trends over time',
            'fields': f"Columns: {dates[0]}, Rows: SUM({measures[0]})",
            'best_for': 'Showing how metrics change over time'
        })
    
    # Comparison
    if len(dimensions) >= 1 and measures:
        recommendations.append({
            'viz': 'Bar Chart (Comparison)',
            'why': 'Compare values across categories',
            'fields': f"Rows: {dimensions[0]}, Columns: SUM({measures[0]})",
            'best_for': 'Comparing different categories or groups'
        })
    
    # Distribution
    if measures:
        recommendations.append({
            'viz': 'Histogram (Distribution)',
            'why': 'Understand the distribution of your numeric data',
            'fields': f"Columns: BIN({measures[0]}), Rows: COUNT()",
            'best_for': 'Seeing data distribution and patterns'
        })
    
    # Two-dimensional analysis
    if len(dimensions) >= 2 and measures:
        recommendations.append({
            'viz': 'Heatmap (2D Analysis)',
            'why': 'Analyze two dimensions with color intensity',
            'fields': f"Rows: {dimensions[0]}, Columns: {dimensions[1]}, Color: SUM({measures[0]})",
            'best_for': 'Finding patterns across two categories'
        })
    
    # KPI
    if measures and len(dimensions) == 0:
        recommendations.append({
            'viz': 'Text Table (KPI)',
            'why': 'Simple single number display',
            'fields': f"Text: SUM({measures[0]})",
            'best_for': 'Highlighting key metrics'
        })
    
    # Detailed table
    if len(dimensions) >= 2 or (dimensions and measures):
        recommendations.append({
            'viz': 'Crosstab/Table',
            'why': 'Show detailed data in tabular format',
            'fields': f"Rows: {', '.join(dimensions[:2])}, Columns: {', '.join(measures[:2])}",
            'best_for': 'Detailed data exploration'
        })
    
    recommendation += "### 🏆 Top Recommendations:\n\n"
    
    for i, rec in enumerate(recommendations[:3], 1):
        recommendation += f"**{i}. {rec['viz']}** ⭐\n"
        recommendation += f"   - **Why:** {rec['why']}\n"
        recommendation += f"   - **Setup:** {rec['fields']}\n"
        recommendation += f"   - **Best for:** {rec['best_for']}\n\n"
    
    if len(recommendations) > 3:
        recommendation += "### 💡 Also Consider:\n\n"
        for rec in recommendations[3:]:
            recommendation += f"- **{rec['viz']}** - {rec['best_for']}\n"
        recommendation += "\n"
    
    recommendation += "### 🎨 Selection Guide:\n\n"
    recommendation += "**Choose based on your question:**\n"
    recommendation += "- *How has X changed over time?* → Line Chart\n"
    recommendation += "- *Which category has the highest/lowest?* → Bar Chart\n"
    recommendation += "- *What's the distribution?* → Histogram\n"
    recommendation += "- *How do two dimensions relate?* → Heatmap\n"
    recommendation += "- *What's the single number?* → KPI Card\n"
    recommendation += "- *Need to see all the details?* → Table\n"
    
    return recommendation


def detect_data_quality_issues(data_summary: Dict) -> str:
    """Detect potential data quality issues"""
    
    report = "## 🔍 Data Quality Analysis\n\n"
    
    issues = []
    warnings = []
    good_practices = []
    
    # Check for nulls
    if data_summary.get('null_percentage', 0) > 10:
        issues.append({
            'severity': 'high',
            'issue': f"High null values ({data_summary.get('null_percentage')}%)",
            'impact': 'Missing data will affect aggregations and visualizations',
            'fix': 'Use IFNULL() or ZN() to handle nulls, or filter them out'
        })
    elif data_summary.get('null_percentage', 0) > 0:
        warnings.append(f"Some null values present ({data_summary.get('null_percentage')}%)")
    
    # Check for duplicates
    if data_summary.get('duplicate_percentage', 0) > 5:
        issues.append({
            'severity': 'high',
            'issue': f"Duplicate rows detected ({data_summary.get('duplicate_percentage')}%)",
            'impact': 'Duplicates will inflate counts and sums',
            'fix': 'Use COUNTD() for distinct counts, or clean data at source'
        })
    
    # Check row count
    row_count = data_summary.get('row_count', 0)
    if row_count > 1000000:
        warnings.append(f"Large dataset ({row_count:,} rows) - consider using extracts for performance")
    
    # Check for outliers
    if data_summary.get('has_outliers'):
        warnings.append("Outliers detected - may skew averages and visualizations")
    
    # Check data freshness
    if data_summary.get('days_since_update', 0) > 7:
        warnings.append(f"Data may be stale (last updated {data_summary.get('days_since_update')} days ago)")
    
    # Check field naming
    if data_summary.get('has_unclear_names'):
        warnings.append("Some field names are unclear - consider renaming for user clarity")
    
    # Report issues
    if issues:
        report += "### ❌ Critical Issues Found:\n\n"
        for issue in issues:
            report += f"**{issue['issue']}**\n"
            report += f"- **Severity:** {issue['severity'].upper()}\n"
            report += f"- **Impact:** {issue['impact']}\n"
            report += f"- **Fix:** {issue['fix']}\n\n"
    else:
        report += "### ✅ No Critical Issues Found\n\n"
    
    # Report warnings
    if warnings:
        report += "### ⚠️ Warnings:\n\n"
        for warning in warnings:
            report += f"- {warning}\n"
        report += "\n"
    
    # Best practices
    report += "### 💡 Data Quality Best Practices:\n\n"
    report += "1. **Check for nulls** - Handle or filter missing data\n"
    report += "2. **Remove duplicates** - Ensure data uniqueness\n"
    report += "3. **Validate ranges** - Check min/max values make sense\n"
    report += "4. **Verify relationships** - Ensure joins don't create fanout\n"
    report += "5. **Test calculations** - Validate aggregations with known totals\n"
    report += "6. **Document assumptions** - Note any data limitations\n"
    report += "7. **Monitor freshness** - Set up data refresh schedules\n"
    
    return report


def document_workbook_structure(workbook_info: Dict) -> str:
    """Generate comprehensive workbook documentation"""
    
    doc = "# 📚 Workbook Documentation\n\n"
    
    doc += f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
    
    # Overview
    doc += "## Overview\n\n"
    doc += f"- **Worksheets:** {len(workbook_info.get('worksheets', []))}\n"
    doc += f"- **Dashboards:** {len(workbook_info.get('dashboards', []))}\n"
    doc += f"- **Data Sources:** {len(workbook_info.get('datasources', []))}\n\n"
    
    # Worksheets
    if workbook_info.get('worksheets'):
        doc += "## Worksheets\n\n"
        for sheet in workbook_info['worksheets']:
            doc += f"### {sheet}\n"
            doc += f"- Type: Worksheet\n"
            doc += f"- Purpose: [Add description]\n\n"
    
    # Dashboards
    if workbook_info.get('dashboards'):
        doc += "## Dashboards\n\n"
        for dashboard in workbook_info['dashboards']:
            doc += f"### {dashboard}\n"
            doc += f"- Type: Dashboard\n"
            doc += f"- Purpose: [Add description]\n"
            doc += f"- Sheets included: [List sheets]\n\n"
    
    # Data Sources
    if workbook_info.get('datasources'):
        doc += "## Data Sources\n\n"
        for ds in workbook_info['datasources']:
            doc += f"### {ds.get('name')}\n"
            doc += f"- Fields: {len(ds.get('fields', []))}\n"
            if ds.get('fields'):
                doc += f"- Sample fields:\n"
                for field in ds['fields'][:5]:
                    doc += f"  - `{field['name']}` ({field.get('type', 'unknown')})\n"
            doc += "\n"
    
    # Calculations section
    doc += "## Calculated Fields\n\n"
    doc += "*Document all calculated fields here with formulas and explanations*\n\n"
    
    # Parameters section
    doc += "## Parameters\n\n"
    doc += "*Document all parameters and their purposes*\n\n"
    
    # Usage guide
    doc += "## Usage Guide\n\n"
    doc += "### Getting Started\n"
    doc += "1. Open the workbook\n"
    doc += "2. Select a dashboard from the tabs\n"
    doc += "3. Use filters to refine the view\n\n"
    
    doc += "### Key Insights\n"
    doc += "- [Describe main insights]\n"
    doc += "- [List key metrics]\n"
    doc += "- [Explain trends]\n\n"
    
    # Maintenance
    doc += "## Maintenance\n\n"
    doc += "- **Data Refresh:** [Frequency]\n"
    doc += "- **Owner:** [Name]\n"
    doc += "- **Last Updated:** [Date]\n"
    doc += "- **Review Schedule:** [Frequency]\n\n"
    
    # Change log
    doc += "## Change Log\n\n"
    doc += "| Date | Change | Author |\n"
    doc += "|------|--------|--------|\n"
    doc += "| YYYY-MM-DD | Initial creation | [Name] |\n"
    
    return doc


def profile_query_performance(query_info: Dict) -> str:
    """Profile query performance and suggest optimizations"""
    
    report = "## ⚡ Query Performance Profile\n\n"
    
    exec_time = query_info.get('execution_time_ms', 0)
    row_count = query_info.get('rows_returned', 0)
    query = query_info.get('query', '')
    
    report += f"**Execution Time:** {exec_time:,} ms ({exec_time/1000:.2f} seconds)\n"
    report += f"**Rows Returned:** {row_count:,}\n\n"
    
    # Performance assessment
    if exec_time < 1000:
        report += "### ✅ Excellent Performance\n"
        report += "Query executes quickly. No immediate optimization needed.\n\n"
    elif exec_time < 5000:
        report += "### ⚠️ Acceptable Performance\n"
        report += "Query is reasonably fast but could be optimized.\n\n"
    else:
        report += "### ❌ Slow Query\n"
        report += "Query takes too long. Optimization recommended.\n\n"
    
    # Analysis
    report += "### 🔍 Performance Analysis\n\n"
    
    issues = []
    
    if row_count > 100000:
        issues.append({
            'issue': f'Large result set ({row_count:,} rows)',
            'impact': 'High memory usage, slow rendering',
            'fix': 'Add filters to reduce rows, use aggregation, or implement pagination'
        })
    
    if 'SELECT *' in query.upper():
        issues.append({
            'issue': 'Using SELECT *',
            'impact': 'Fetching unnecessary columns',
            'fix': 'Specify only needed columns: SELECT col1, col2, col3'
        })
    
    if query.upper().count('JOIN') > 3:
        issues.append({
            'issue': f"Multiple JOINs ({query.upper().count('JOIN')})",
            'impact': 'Complex query execution',
            'fix': 'Consider pre-joining tables, use views, or optimize join order'
        })
    
    if 'GROUP BY' in query.upper() and row_count > 10000:
        issues.append({
            'issue': 'Large aggregation result',
            'impact': 'High cardinality in GROUP BY',
            'fix': 'Filter before grouping, use higher-level aggregation'
        })
    
    if not any(idx in query.upper() for idx in ['WHERE', 'LIMIT']):
        issues.append({
            'issue': 'No filtering or limits',
            'impact': 'Full table scan',
            'fix': 'Add WHERE clause to filter data, use LIMIT for testing'
        })
    
    if issues:
        for i, issue in enumerate(issues, 1):
            report += f"**{i}. {issue['issue']}**\n"
            report += f"   - **Impact:** {issue['impact']}\n"
            report += f"   - **Fix:** {issue['fix']}\n\n"
    else:
        report += "No major performance issues detected.\n\n"
    
    # Recommendations
    report += "### 💡 Optimization Recommendations\n\n"
    report += "1. **Use Extracts** - Convert to extract for faster queries\n"
    report += "2. **Add Indexes** - Index frequently filtered/joined columns\n"
    report += "3. **Aggregate at Source** - Pre-aggregate in database\n"
    report += "4. **Use Context Filters** - Apply filters before expensive operations\n"
    report += "5. **Limit Marks** - Keep visualizations under 10k marks\n"
    report += "6. **Optimize Calculations** - Move complex calcs to database\n\n"
    
    # Execution plan tips
    report += "### 🛠️ Next Steps\n\n"
    report += "1. Use Tableau Performance Recorder to capture details\n"
    report += "2. Check database query execution plan\n"
    report += "3. Monitor extract refresh times\n"
    report += "4. Test with smaller data sample first\n"
    
    return report


def predict_query_cost(query: str, data_size_mb: int) -> str:
    """Predict query cost and resource usage"""
    
    report = "## 💰 Query Cost Prediction\n\n"
    
    # Estimate complexity
    complexity = 0
    
    if 'SELECT *' in query.upper():
        complexity += 2
    
    join_count = query.upper().count('JOIN')
    complexity += join_count * 3
    
    if 'GROUP BY' in query.upper():
        complexity += 2
    
    if 'ORDER BY' in query.upper():
        complexity += 1
    
    if any(func in query.upper() for func in ['RANK(', 'ROW_NUMBER(', 'WINDOW']):
        complexity += 3
    
    # Cost estimation
    base_cost = data_size_mb * 0.005  # $5 per TB = $0.005 per GB
    complexity_multiplier = 1 + (complexity * 0.1)
    estimated_cost = base_cost * complexity_multiplier
    
    report += f"**Data Size:** {data_size_mb:,} MB ({data_size_mb/1024:.2f} GB)\n"
    report += f"**Query Complexity:** {complexity}/20 {'🟢' if complexity < 5 else '🟡' if complexity < 10 else '🔴'}\n"
    report += f"**Estimated Cost:** ${estimated_cost:.4f}\n\n"
    
    if estimated_cost < 0.01:
        report += "### ✅ Low Cost Query\n"
        report += "This query should be inexpensive to run.\n\n"
    elif estimated_cost < 0.10:
        report += "### ⚠️ Moderate Cost\n"
        report += "Acceptable cost but monitor for frequent usage.\n\n"
    else:
        report += "### 🔴 High Cost Query\n"
        report += "This query will be expensive. Optimization strongly recommended.\n\n"
    
    # Cost drivers
    report += "### 💸 Cost Drivers\n\n"
    if 'SELECT *' in query.upper():
        report += "- **SELECT *** - Scanning all columns increases cost\n"
    if join_count > 0:
        report += f"- **{join_count} JOINs** - Each join multiplies data processed\n"
    if 'GROUP BY' in query.upper():
        report += "- **GROUP BY** - Aggregation requires full scan\n"
    
    report += "\n### 💡 Cost Reduction Strategies\n\n"
    report += "1. **Select specific columns** instead of *\n"
    report += "2. **Filter early** with WHERE clause\n"
    report += "3. **Use partitioned tables** to scan less data\n"
    report += "4. **Cache results** for repeated queries\n"
    report += "5. **Use extracts** instead of live queries\n"
    report += "6. **Schedule during off-peak** if possible\n"
    
    return report


def detect_data_anomalies(data_stats: Dict) -> str:
    """Detect anomalies in data using statistical analysis"""
    
    report = "## 🔍 Anomaly Detection Report\n\n"
    
    mean = data_stats.get('mean', 0)
    std_dev = data_stats.get('std_dev', 0)
    min_val = data_stats.get('min', 0)
    max_val = data_stats.get('max', 0)
    recent_values = data_stats.get('recent_values', [])
    
    report += f"**Mean:** {mean:,.2f}\n"
    report += f"**Std Dev:** {std_dev:,.2f}\n"
    report += f"**Range:** {min_val:,.2f} to {max_val:,.2f}\n\n"
    
    anomalies = []
    
    # Check for outliers (> 3 standard deviations)
    upper_bound = mean + (3 * std_dev)
    lower_bound = mean - (3 * std_dev)
    
    for val in recent_values:
        if val > upper_bound:
            anomalies.append({
                'value': val,
                'type': 'High Outlier',
                'severity': 'high' if val > mean + (4 * std_dev) else 'medium'
            })
        elif val < lower_bound:
            anomalies.append({
                'value': val,
                'type': 'Low Outlier',
                'severity': 'high' if val < mean - (4 * std_dev) else 'medium'
            })
    
    # Check for sudden changes
    if len(recent_values) >= 2:
        recent_change = abs(recent_values[-1] - recent_values[-2])
        if recent_change > (2 * std_dev):
            anomalies.append({
                'value': recent_change,
                'type': 'Sudden Change',
                'severity': 'high'
            })
    
    if anomalies:
        report += "### ⚠️ Anomalies Detected\n\n"
        for i, anomaly in enumerate(anomalies, 1):
            severity_icon = '🔴' if anomaly['severity'] == 'high' else '🟡'
            report += f"{i}. {severity_icon} **{anomaly['type']}**\n"
            report += f"   - Value: {anomaly['value']:,.2f}\n"
            report += f"   - Severity: {anomaly['severity'].upper()}\n\n"
        
        report += "### 🎯 Recommended Actions\n\n"
        report += "1. **Investigate** - Review data for these periods\n"
        report += "2. **Validate** - Confirm values are correct\n"
        report += "3. **Document** - Note if legitimate (e.g., promotions)\n"
        report += "4. **Alert** - Set up alerts for future anomalies\n"
    else:
        report += "### ✅ No Anomalies Detected\n\n"
        report += "Data appears normal within expected ranges.\n"
    
    report += "\n### 📊 Statistical Context\n\n"
    report += f"- **Normal Range:** {lower_bound:,.2f} to {upper_bound:,.2f}\n"
    report += f"- **95% of data** should fall within ±2 standard deviations\n"
    report += f"- **99.7% of data** should fall within ±3 standard deviations\n"
    
    return report


def generate_forecast(historical_data: List[float], periods: int = 3) -> str:
    """Generate simple forecast for metrics"""
    
    report = "## 📈 Metric Forecast\n\n"
    
    if len(historical_data) < 3:
        report += "❌ Insufficient data for forecasting. Need at least 3 historical data points.\n"
        return report
    
    # Simple moving average forecast
    avg = sum(historical_data[-3:]) / 3
    
    # Calculate trend
    if len(historical_data) >= 2:
        trend = historical_data[-1] - historical_data[-2]
    else:
        trend = 0
    
    report += f"**Historical Average (Last 3):** {avg:,.2f}\n"
    report += f"**Recent Trend:** {'+' if trend >= 0 else ''}{trend:,.2f}\n\n"
    
    report += "### 🔮 Forecast\n\n"
    
    for i in range(1, periods + 1):
        forecast_value = avg + (trend * i)
        report += f"**Period +{i}:** {forecast_value:,.2f}\n"
    
    report += "\n### ⚠️ Important Notes\n\n"
    report += "- This is a simple linear forecast\n"
    report += "- Assumes trend continues unchanged\n"
    report += "- Does not account for seasonality\n"
    report += "- Use Tableau's built-in forecasting for production\n\n"
    
    report += "### 💡 For Better Forecasting\n\n"
    report += "1. Use Tableau's Analytics > Forecast feature\n"
    report += "2. Include seasonal adjustments\n"
    report += "3. Use more historical data (12+ months)\n"
    report += "4. Consider external factors\n"
    report += "5. Monitor forecast accuracy\n"
    
    return report


def analyze_tableau_screen(purpose: str = "general") -> str:
    """Take screenshot and analyze current Tableau state"""
    
    if not check_tableau_running():
        return "❌ Error: Tableau Desktop is not running. Please open Tableau first."
    
    # Take screenshot
    screenshot_path, error = take_tableau_screenshot()
    
    if error or not screenshot_path:
        return f"❌ Failed to capture Tableau screen: {error}"
    
    # Get UI details
    ui_details = get_tableau_ui_details()
    workbook_info = get_active_workbook_info()
    
    report = f"## 📸 Tableau Screen Analysis\n\n"
    report += f"**Purpose:** {purpose}\n\n"
    
    # Workbook info
    if workbook_info.get('running'):
        report += f"**Workbook:** {workbook_info.get('window_title', 'Unknown')}\n"
        report += f"**Version:** {workbook_info.get('version', 'Unknown')}\n\n"
    
    # Sheets available
    if ui_details.get('sheets'):
        report += f"**Available Sheets ({len(ui_details['sheets'])}):**\n"
        for sheet in ui_details['sheets'][:10]:
            report += f"- {sheet}\n"
        report += "\n"
    
    # Current state
    report += f"**Screenshot saved:** {screenshot_path}\n"
    report += f"**Analysis ready for:** {purpose}\n\n"
    
    report += "### 💡 What I Can See:\n"
    report += "I've captured the current Tableau Desktop window and can analyze:\n"
    report += "- Visible worksheets and dashboards\n"
    report += "- Data pane elements\n"
    report += "- Any error messages or warnings\n"
    report += "- Chart types and visualizations\n"
    report += "- Filters and parameters\n\n"
    
    report += "*Screenshot has been captured and is available for analysis.*\n"
    
    return report


def smart_troubleshoot_with_screen() -> str:
    """Intelligently troubleshoot by taking multiple screenshots"""
    
    if not check_tableau_running():
        return "❌ Error: Tableau Desktop is not running."
    
    report = "## 🔍 Smart Troubleshooting Session\n\n"
    
    screenshots = []
    
    # Capture 1: Current state
    report += "### Step 1: Capturing Current State\n"
    path1, _ = take_tableau_screenshot()
    if path1:
        screenshots.append(("Current State", path1))
        report += f"✅ Screenshot 1: {path1}\n\n"
    
    # Get UI details
    ui_info = get_tableau_ui_details()
    report += f"**Detected Elements:**\n"
    report += f"- Sheets: {len(ui_info.get('sheets', []))}\n"
    report += f"- Buttons: {len(ui_info.get('buttons', []))}\n"
    report += f"- UI Elements: {len(ui_info.get('ui_elements', []))}\n\n"
    
    # Capture 2: Data pane (if we can switch focus)
    report += "### Step 2: Analyzing Available Data\n"
    workbook_info = get_active_workbook_info()
    if workbook_info.get('has_workbook_open'):
        report += "✅ Workbook is open\n"
        report += f"Window: {workbook_info.get('window_title')}\n\n"
    else:
        report += "⚠️ No workbook currently open\n\n"
    
    report += "### 📊 Analysis Summary:\n\n"
    report += f"**Screenshots Captured:** {len(screenshots)}\n"
    for label, path in screenshots:
        report += f"- {label}: {path}\n"
    
    report += "\n### 💡 Next Steps:\n"
    report += "Based on the screenshots, I can help you:\n"
    report += "1. Identify any visible errors\n"
    report += "2. Analyze chart configurations\n"
    report += "3. Review data connections\n"
    report += "4. Check calculation syntax\n"
    report += "5. Validate dashboard layout\n"
    
    return report


def parse_twb_file(file_path: str) -> dict:
    """Parse a Tableau workbook file to extract structure (worksheets, data sources, fields)"""
    if not os.path.exists(file_path):
        return {"error": f"File not found: {file_path}"}
    
    try:
        # Handle .twbx (packaged workbook - it's a zip file)
        if file_path.endswith(".twbx"):
            with zipfile.ZipFile(file_path, 'r') as zip_ref:
                # Find the .twb file inside
                twb_files = [f for f in zip_ref.namelist() if f.endswith('.twb')]
                if not twb_files:
                    return {"error": "No .twb file found in .twbx package"}
                
                with zip_ref.open(twb_files[0]) as twb_file:
                    tree = ET.parse(twb_file)
        else:
            # Parse .twb directly (it's XML)
            tree = ET.parse(file_path)
        
        root = tree.getroot()
        
        # Extract worksheets
        worksheets = []
        for worksheet in root.findall(".//worksheet"):
            name = worksheet.get("name")
            if name:
                worksheets.append(name)
        
        # Extract dashboards
        dashboards = []
        for dashboard in root.findall(".//dashboard"):
            name = dashboard.get("name")
            if name:
                dashboards.append(name)
        
        # Extract data sources
        datasources = []
        for datasource in root.findall(".//datasource"):
            ds_name = datasource.get("name")
            if ds_name and ds_name != "Parameters":
                # Get columns/fields
                fields = []
                for column in datasource.findall(".//column"):
                    field_name = column.get("name")
                    datatype = column.get("datatype")
                    if field_name:
                        fields.append({"name": field_name, "type": datatype})
                
                datasources.append({
                    "name": ds_name,
                    "fields": fields[:20]  # Limit to first 20 fields
                })
        
        return {
            "worksheets": worksheets,
            "dashboards": dashboards,
            "datasources": datasources
        }
    
    except Exception as e:
        return {"error": str(e)}


@app.list_tools()
async def list_tools() -> list[Tool]:
    """List available Tableau Desktop tools"""
    return [
        Tool(
            name="launch_tableau",
            description="Launch Tableau Desktop application",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        Tool(
            name="quit_tableau",
            description="Quit Tableau Desktop application",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        Tool(
            name="check_tableau_status",
            description="Check if Tableau Desktop is currently running",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        Tool(
            name="get_workbook_info",
            description="Get information about the currently open Tableau workbook, including which version is running and the workbook name",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        Tool(
            name="open_workbook",
            description="Open a Tableau workbook (.twb or .twbx file) in Tableau Desktop",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Absolute path to the .twb or .twbx file to open",
                    }
                },
                "required": ["file_path"],
            },
        ),
        Tool(
            name="refresh_data",
            description="Refresh all data sources in the current Tableau workbook",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        Tool(
            name="export_workbook",
            description="Export the current workbook to a specified location",
            inputSchema={
                "type": "object",
                "properties": {
                    "output_path": {
                        "type": "string",
                        "description": "Directory path where the workbook should be saved",
                    }
                },
                "required": ["output_path"],
            },
        ),
        Tool(
            name="take_screenshot",
            description="Take a screenshot of the Tableau Desktop window to see what's currently visible, including worksheets, data sources, fields, and menus",
            inputSchema={
                "type": "object",
                "properties": {
                    "save_path": {
                        "type": "string",
                        "description": "Optional: Path where to save the screenshot (defaults to temp directory)",
                    }
                },
                "required": [],
            },
        ),
        Tool(
            name="inspect_ui",
            description="Inspect Tableau's UI elements including available menus, to understand the current environment before taking actions",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        Tool(
            name="read_ui_details",
            description="Read detailed UI information including sheet tabs, buttons, data pane elements, and text fields currently visible in Tableau",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        Tool(
            name="switch_to_sheet",
            description="Switch to a specific worksheet or dashboard tab by name",
            inputSchema={
                "type": "object",
                "properties": {
                    "sheet_name": {
                        "type": "string",
                        "description": "Name of the sheet/dashboard to switch to",
                    }
                },
                "required": ["sheet_name"],
            },
        ),
        Tool(
            name="click_menu",
            description="Click a menu item in Tableau Desktop (e.g., 'Data' > 'Refresh All Extracts')",
            inputSchema={
                "type": "object",
                "properties": {
                    "menu_name": {
                        "type": "string",
                        "description": "Name of the top-level menu (e.g., 'Data', 'Worksheet', 'Dashboard')",
                    },
                    "menu_item": {
                        "type": "string",
                        "description": "Name of the menu item to click (e.g., 'Refresh All Extracts', 'New Worksheet')",
                    }
                },
                "required": ["menu_name", "menu_item"],
            },
        ),
        Tool(
            name="analyze_workbook",
            description="Analyze a Tableau workbook file (.twb or .twbx) to understand its structure: worksheets, dashboards, data sources, and fields. This helps understand the workbook before taking actions.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the .twb or .twbx file to analyze",
                    }
                },
                "required": ["file_path"],
            },
        ),
        Tool(
            name="create_calculated_field",
            description="Create a calculated field in the current workbook",
            inputSchema={
                "type": "object",
                "properties": {
                    "field_name": {
                        "type": "string",
                        "description": "Name of the calculated field",
                    },
                    "calculation": {
                        "type": "string",
                        "description": "Calculation formula (e.g., 'SUM([Sales]) * 1.1')",
                    },
                },
                "required": ["field_name", "calculation"],
            },
        ),
        Tool(
            name="create_parameter",
            description="Create a parameter with specified data type and values",
            inputSchema={
                "type": "object",
                "properties": {
                    "parameter_name": {
                        "type": "string",
                        "description": "Name of the parameter",
                    },
                    "data_type": {
                        "type": "string",
                        "description": "Data type (String, Integer, Float, Boolean, Date, DateTime)",
                    },
                    "current_value": {
                        "type": "string",
                        "description": "Current/default value for the parameter",
                    },
                },
                "required": ["parameter_name", "data_type", "current_value"],
            },
        ),
        Tool(
            name="apply_filter",
            description="Apply a filter to a field in the current view",
            inputSchema={
                "type": "object",
                "properties": {
                    "field_name": {
                        "type": "string",
                        "description": "Name of the field to filter",
                    },
                    "filter_values": {
                        "type": "string",
                        "description": "Comma-separated values to filter by",
                    },
                },
                "required": ["field_name", "filter_values"],
            },
        ),
        Tool(
            name="create_set",
            description="Create a set based on field values or conditions",
            inputSchema={
                "type": "object",
                "properties": {
                    "set_name": {
                        "type": "string",
                        "description": "Name of the set",
                    },
                    "field_name": {
                        "type": "string",
                        "description": "Field to base the set on",
                    },
                    "values": {
                        "type": "string",
                        "description": "Comma-separated values to include in set",
                    },
                },
                "required": ["set_name", "field_name", "values"],
            },
        ),
        Tool(
            name="update_data_connection",
            description="Update data source connection details in a workbook file",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the .twb file to update",
                    },
                    "datasource_name": {
                        "type": "string",
                        "description": "Name of the data source to update",
                    },
                    "server": {
                        "type": "string",
                        "description": "New server address",
                    },
                    "database": {
                        "type": "string",
                        "description": "New database name",
                    },
                },
                "required": ["file_path", "datasource_name"],
            },
        ),
        Tool(
            name="manage_extract",
            description="Create, refresh, or optimize data extracts",
            inputSchema={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "Action to perform: create, refresh, or optimize",
                    },
                    "datasource_name": {
                        "type": "string",
                        "description": "Name of the data source (optional for refresh all)",
                    },
                },
                "required": ["action"],
            },
        ),
        Tool(
            name="execute_custom_sql",
            description="Execute custom SQL query in a data connection",
            inputSchema={
                "type": "object",
                "properties": {
                    "datasource_name": {
                        "type": "string",
                        "description": "Name of the data source",
                    },
                    "sql_query": {
                        "type": "string",
                        "description": "Custom SQL query to execute",
                    },
                },
                "required": ["datasource_name", "sql_query"],
            },
        ),
        Tool(
            name="manage_data_blend",
            description="Create or manage data blending relationships between data sources",
            inputSchema={
                "type": "object",
                "properties": {
                    "primary_datasource": {
                        "type": "string",
                        "description": "Primary data source name",
                    },
                    "secondary_datasource": {
                        "type": "string",
                        "description": "Secondary data source name",
                    },
                    "blend_field": {
                        "type": "string",
                        "description": "Field name to blend on",
                    },
                },
                "required": ["primary_datasource", "secondary_datasource", "blend_field"],
            },
        ),
        Tool(
            name="explain_calculation_error",
            description="Analyze and explain Tableau calculation errors with specific fixes and suggestions. Helps troubleshoot 'cannot mix aggregate', division by zero, null errors, LOD issues, and more.",
            inputSchema={
                "type": "object",
                "properties": {
                    "error_description": {
                        "type": "string",
                        "description": "Description of the error message or issue you're seeing",
                    },
                    "calculation": {
                        "type": "string",
                        "description": "Optional: The calculation formula that's causing the error",
                    },
                },
                "required": ["error_description"],
            },
        ),
        Tool(
            name="suggest_calculated_field",
            description="Generate calculated field suggestions based on business requirements. Supports profit margins, running totals, growth %, rankings, averages, date calculations, ratios, and more.",
            inputSchema={
                "type": "object",
                "properties": {
                    "description": {
                        "type": "string",
                        "description": "Describe what you want to calculate (e.g., 'profit margin', 'year over year growth', 'running total')",
                    },
                    "data_context": {
                        "type": "string",
                        "description": "Optional: Information about your data fields and structure",
                    },
                },
                "required": ["description"],
            },
        ),
        Tool(
            name="validate_sql_before_execution",
            description="Validate SQL syntax before executing custom SQL in Tableau. Checks for syntax errors, dangerous operations, performance issues, and common mistakes.",
            inputSchema={
                "type": "object",
                "properties": {
                    "sql_query": {
                        "type": "string",
                        "description": "The SQL query to validate",
                    },
                },
                "required": ["sql_query"],
            },
        ),
        Tool(
            name="create_visualization_from_template",
            description="Generate visualization instructions from predefined templates (KPI, trend, comparison, distribution, heatmap, map). Provides configuration for building the viz in Tableau.",
            inputSchema={
                "type": "object",
                "properties": {
                    "template_type": {
                        "type": "string",
                        "description": "Type of visualization template: kpi, trend, comparison, distribution, heatmap, map",
                    },
                    "measure_field": {
                        "type": "string",
                        "description": "The measure field to use (e.g., '[Sales]', '[Profit]')",
                    },
                    "dimension_field": {
                        "type": "string",
                        "description": "Optional: The dimension field to use (e.g., '[Category]', '[Region]')",
                    },
                    "date_field": {
                        "type": "string",
                        "description": "Optional: The date field for time-based visualizations (e.g., '[Order Date]')",
                    },
                },
                "required": ["template_type", "measure_field"],
            },
        ),
        Tool(
            name="validate_dashboard_design",
            description="Validate dashboard against Tableau design best practices. Checks layout, visual design, typography, interactivity, performance, and accessibility.",
            inputSchema={
                "type": "object",
                "properties": {
                    "workbook_path": {
                        "type": "string",
                        "description": "Optional: Path to workbook file for detailed analysis",
                    },
                    "include_performance_checks": {
                        "type": "boolean",
                        "description": "Include performance validation checks",
                    },
                },
                "required": [],
            },
        ),
        Tool(
            name="auto_recommend_viz",
            description="AI-powered visualization recommendations based on data structure and analysis goals. Suggests best chart types for your data.",
            inputSchema={
                "type": "object",
                "properties": {
                    "fields_csv": {
                        "type": "string",
                        "description": "Comma-separated list of field names",
                    },
                    "types_csv": {
                        "type": "string",
                        "description": "Comma-separated list of data types (string, number, date, etc.)",
                    },
                    "analysis_goal": {
                        "type": "string",
                        "description": "Optional: What you want to analyze (e.g., 'trends over time', 'category comparison')",
                    },
                },
                "required": ["fields_csv", "types_csv"],
            },
        ),
        Tool(
            name="detect_data_quality_issues",
            description="Analyze data for quality issues including nulls, duplicates, outliers, and freshness. Provides fixes and best practices.",
            inputSchema={
                "type": "object",
                "properties": {
                    "null_percentage": {
                        "type": "number",
                        "description": "Percentage of null values (0-100)",
                    },
                    "duplicate_percentage": {
                        "type": "number",
                        "description": "Percentage of duplicate rows (0-100)",
                    },
                    "row_count": {
                        "type": "integer",
                        "description": "Total number of rows",
                    },
                    "has_outliers": {
                        "type": "boolean",
                        "description": "Whether outliers were detected",
                    },
                    "days_since_update": {
                        "type": "integer",
                        "description": "Days since data was last updated",
                    },
                },
                "required": [],
            },
        ),
        Tool(
            name="document_workbook",
            description="Generate comprehensive documentation for a Tableau workbook including worksheets, dashboards, data sources, and usage guide.",
            inputSchema={
                "type": "object",
                "properties": {
                    "workbook_path": {
                        "type": "string",
                        "description": "Path to the .twb or .twbx file to document",
                    },
                },
                "required": ["workbook_path"],
            },
        ),
        Tool(
            name="profile_query_performance",
            description="Profile query performance with execution time and row count analysis. Identifies bottlenecks and suggests optimizations.",
            inputSchema={
                "type": "object",
                "properties": {
                    "execution_time_ms": {
                        "type": "integer",
                        "description": "Query execution time in milliseconds",
                    },
                    "rows_returned": {
                        "type": "integer",
                        "description": "Number of rows returned by query",
                    },
                    "query": {
                        "type": "string",
                        "description": "The SQL query to analyze",
                    },
                },
                "required": ["execution_time_ms", "rows_returned", "query"],
            },
        ),
        Tool(
            name="predict_query_cost",
            description="Predict query cost and resource usage based on data size and query complexity. Helps optimize expensive queries.",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "SQL query to analyze",
                    },
                    "data_size_mb": {
                        "type": "integer",
                        "description": "Estimated data size in megabytes",
                    },
                },
                "required": ["query", "data_size_mb"],
            },
        ),
        Tool(
            name="detect_anomalies",
            description="Detect statistical anomalies in metric data using standard deviation analysis. Identifies outliers and sudden changes.",
            inputSchema={
                "type": "object",
                "properties": {
                    "mean": {
                        "type": "number",
                        "description": "Mean/average of the data",
                    },
                    "std_dev": {
                        "type": "number",
                        "description": "Standard deviation",
                    },
                    "min": {
                        "type": "number",
                        "description": "Minimum value",
                    },
                    "max": {
                        "type": "number",
                        "description": "Maximum value",
                    },
                    "recent_values": {
                        "type": "string",
                        "description": "Comma-separated list of recent values to check for anomalies",
                    },
                },
                "required": ["mean", "std_dev", "recent_values"],
            },
        ),
        Tool(
            name="forecast_metrics",
            description="Generate simple forecast for metrics using moving average and trend analysis. Predicts future periods based on historical data.",
            inputSchema={
                "type": "object",
                "properties": {
                    "historical_data": {
                        "type": "string",
                        "description": "Comma-separated list of historical values (e.g., '100,110,105,115,120')",
                    },
                    "periods": {
                        "type": "integer",
                        "description": "Number of future periods to forecast (default: 3)",
                    },
                },
                "required": ["historical_data"],
            },
        ),
        Tool(
            name="analyze_screen",
            description="Automatically take a screenshot of Tableau Desktop and analyze what's currently visible. Perfect for troubleshooting, reviewing dashboards, or understanding current state.",
            inputSchema={
                "type": "object",
                "properties": {
                    "purpose": {
                        "type": "string",
                        "description": "What you want to analyze (e.g., 'error troubleshooting', 'dashboard review', 'data source check')",
                    },
                },
                "required": [],
            },
        ),
        Tool(
            name="smart_troubleshoot",
            description="Intelligent troubleshooting that takes multiple screenshots and analyzes Tableau state. Captures current view, checks for errors, and provides detailed analysis.",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": [],
            },
        ),
        Tool(
            name="detect_duplicate_datasources",
            description="Analyze a workbook to detect duplicate data sources. Identifies federated datasource duplicates and provides consolidation recommendations.",
            inputSchema={
                "type": "object",
                "properties": {
                    "workbook_path": {
                        "type": "string",
                        "description": "Path to the .twb or .twbx file to analyze",
                    },
                },
                "required": ["workbook_path"],
            },
        ),
        Tool(
            name="consolidate_datasources",
            description="Merge duplicate data sources into a single datasource. Updates all worksheet references and removes duplicates. Always creates a backup before making changes.",
            inputSchema={
                "type": "object",
                "properties": {
                    "workbook_path": {
                        "type": "string",
                        "description": "Path to the workbook file",
                    },
                    "datasource_group": {
                        "type": "string",
                        "description": "Comma-separated list of datasource names to merge",
                    },
                    "primary_datasource": {
                        "type": "string",
                        "description": "Optional: Name of datasource to keep (auto-selects most-used if not provided)",
                    },
                    "dry_run": {
                        "type": "boolean",
                        "description": "If true, preview changes without applying them (default: true)",
                    },
                },
                "required": ["workbook_path", "datasource_group"],
            },
        ),
        Tool(
            name="create_dashboard",
            description="Create a new dashboard in a workbook with specified layout and size.",
            inputSchema={
                "type": "object",
                "properties": {
                    "workbook_path": {
                        "type": "string",
                        "description": "Path to the workbook file",
                    },
                    "dashboard_name": {
                        "type": "string",
                        "description": "Name for the new dashboard",
                    },
                    "size": {
                        "type": "string",
                        "description": "Dashboard size: 'automatic', 'fixed' (1920x1080), 'tablet', or 'phone' (default: automatic)",
                    },
                },
                "required": ["workbook_path", "dashboard_name"],
            },
        ),
        Tool(
            name="add_worksheet_to_dashboard",
            description="Add a worksheet to an existing dashboard with layout positioning.",
            inputSchema={
                "type": "object",
                "properties": {
                    "workbook_path": {
                        "type": "string",
                        "description": "Path to the workbook file",
                    },
                    "dashboard_name": {
                        "type": "string",
                        "description": "Name of the dashboard",
                    },
                    "worksheet_name": {
                        "type": "string",
                        "description": "Name of the worksheet to add",
                    },
                    "width": {
                        "type": "integer",
                        "description": "Width in pixels (default: 1000)",
                    },
                    "height": {
                        "type": "integer",
                        "description": "Height in pixels (default: 500)",
                    },
                    "x": {
                        "type": "integer",
                        "description": "X position (default: 0)",
                    },
                    "y": {
                        "type": "integer",
                        "description": "Y position (default: 0)",
                    },
                },
                "required": ["workbook_path", "dashboard_name", "worksheet_name"],
            },
        ),
        Tool(
            name="rename_multiple_sheets",
            description="Batch rename worksheets or dashboards in a workbook.",
            inputSchema={
                "type": "object",
                "properties": {
                    "workbook_path": {
                        "type": "string",
                        "description": "Path to the workbook file",
                    },
                    "rename_map": {
                        "type": "string",
                        "description": "JSON string of rename mappings: {\"old_name\": \"new_name\", ...}",
                    },
                    "target_type": {
                        "type": "string",
                        "description": "What to rename: 'worksheets', 'dashboards', or 'both' (default: worksheets)",
                    },
                },
                "required": ["workbook_path", "rename_map"],
            },
        ),
        Tool(
            name="optimize_workbook",
            description="Comprehensive workbook optimization: consolidates duplicate datasources, removes unused datasources and worksheets. Creates backup automatically.",
            inputSchema={
                "type": "object",
                "properties": {
                    "workbook_path": {
                        "type": "string",
                        "description": "Path to the workbook file",
                    },
                    "optimization_level": {
                        "type": "string",
                        "description": "Level of optimization: 'conservative' (datasources only), 'moderate' (datasources + unused worksheets), 'aggressive' (everything including Sheet XX cleanup). Default: moderate",
                    },
                    "preview_only": {
                        "type": "boolean",
                        "description": "If true, preview changes without applying (default: true)",
                    },
                },
                "required": ["workbook_path"],
            },
        ),
    ]


@app.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    """Handle tool calls"""
    
    try:
        if name == "launch_tableau":
            # Check if already running
            if check_tableau_running():
                version = get_tableau_version()
                return [TextContent(type="text", text=f"✅ Tableau Desktop is already running ({version})")]
            
            # Try the Apple Silicon version first, then fall back to Intel version
            script = '''
            tell application "Tableau Desktop (Apple silicon) 2024.2"
                activate
            end tell
            '''
            stdout, stderr, returncode = run_applescript(script)
            
            if returncode != 0:
                # Try the Intel version
                script = '''
                tell application "Tableau Desktop 2023.1"
                    activate
                end tell
                '''
                stdout, stderr, returncode = run_applescript(script)
            
            if returncode == 0:
                return [TextContent(type="text", text="✅ Tableau Desktop launched successfully")]
            else:
                return [TextContent(type="text", text=f"❌ Failed to launch Tableau Desktop: {stderr}")]
        
        elif name == "quit_tableau":
            script = '''
            tell application "System Events"
                set tableauProcess to (first process whose name contains "Tableau")
                tell tableauProcess to quit
            end tell
            '''
            stdout, stderr, returncode = run_applescript(script)
            
            if returncode == 0:
                return [TextContent(type="text", text="✅ Tableau Desktop closed successfully")]
            else:
                return [TextContent(type="text", text=f"❌ Failed to quit Tableau Desktop: {stderr}")]
        
        elif name == "check_tableau_status":
            is_running = check_tableau_running()
            
            if is_running:
                return [TextContent(type="text", text="✅ Tableau Desktop is currently running")]
            else:
                return [TextContent(type="text", text="❌ Tableau Desktop is not running")]
        
        elif name == "get_workbook_info":
            info = get_active_workbook_info()
            
            if not info["running"]:
                return [TextContent(type="text", text="❌ Tableau Desktop is not running")]
            
            result = "📊 Tableau Desktop Status:\n\n"
            result += f"Version: {info.get('version', 'Unknown')}\n"
            result += f"Window: {info.get('window_title', 'Unknown')}\n"
            
            if info.get('has_workbook_open'):
                result += "\n✅ A workbook is currently open"
            else:
                result += "\n❌ No workbook is currently open"
            
            return [TextContent(type="text", text=result)]
        
        elif name == "open_workbook":
            file_path = arguments.get("file_path")
            
            if not file_path:
                return [TextContent(type="text", text="❌ Error: file_path is required")]
            
            if not os.path.exists(file_path):
                return [TextContent(type="text", text=f"❌ Error: File not found at {file_path}")]
            
            if not (file_path.endswith(".twb") or file_path.endswith(".twbx")):
                return [TextContent(type="text", text="❌ Error: File must be a .twb or .twbx file")]
            
            # Check if Tableau is already running and use that version
            version = get_tableau_version()
            if version:
                # Use the running version
                script = f'''
                tell application "System Events"
                    tell process "Tableau"
                        set frontmost to true
                    end tell
                end tell
                do shell script "open -a '{version}' '{file_path}'"
                '''
                stdout, stderr, returncode = run_applescript(script)
            else:
                # Launch Tableau and open the file
                script = f'''
                tell application "Tableau Desktop (Apple silicon) 2024.2"
                    activate
                    open POSIX file "{file_path}"
                end tell
                '''
                stdout, stderr, returncode = run_applescript(script)
                
                if returncode != 0:
                    # Try Intel version
                    script = f'''
                    tell application "Tableau Desktop 2023.1"
                        activate
                        open POSIX file "{file_path}"
                    end tell
                    '''
                    stdout, stderr, returncode = run_applescript(script)
            
            if returncode == 0:
                return [TextContent(type="text", text=f"✅ Opened workbook: {file_path}")]
            else:
                return [TextContent(type="text", text=f"❌ Failed to open workbook: {stderr}")]
        
        elif name == "refresh_data":
            if not check_tableau_running():
                return [TextContent(type="text", text="❌ Tableau Desktop is not running. Please launch it first.")]
            
            # Use System Events to trigger menu command
            script = '''
            tell application "System Events"
                tell process "Tableau"
                    click menu item "Refresh All Extracts" of menu "Data" of menu bar 1
                end tell
            end tell
            '''
            stdout, stderr, returncode = run_applescript(script)
            
            if returncode == 0:
                return [TextContent(type="text", text="✅ Data refresh initiated")]
            else:
                return [TextContent(type="text", text=f"❌ Failed to refresh data: {stderr}. Note: This requires a workbook to be open with data sources.")]
        
        elif name == "export_workbook":
            output_path = arguments.get("output_path")
            
            if not check_tableau_running():
                return [TextContent(type="text", text="❌ Tableau Desktop is not running. Please open a workbook first.")]
            
            if not os.path.exists(output_path):
                return [TextContent(type="text", text=f"❌ Error: Directory not found at {output_path}")]
            
            # Use System Events to trigger Save As
            script = f'''
            tell application "System Events"
                tell process "Tableau"
                    keystroke "s" using {{command down, shift down}}
                end tell
            end tell
            '''
            stdout, stderr, returncode = run_applescript(script)
            
            if returncode == 0:
                return [TextContent(type="text", text=f"✅ Export dialog opened. Please specify the filename and save location manually.\n\nNote: Full automation of the save dialog requires UI scripting permissions. Navigate to: {output_path}")]
            else:
                return [TextContent(type="text", text=f"❌ Failed to open export dialog: {stderr}")]
        
        elif name == "take_screenshot":
            save_path = arguments.get("save_path")
            
            screenshot_path, error = take_tableau_screenshot(save_path)
            
            if not screenshot_path:
                return [TextContent(type="text", text=f"❌ Failed to take screenshot: {error}")]
            
            # Read the image file
            try:
                with open(screenshot_path, "rb") as f:
                    image_bytes = f.read()
                
                # Encode image as base64 string
                image_data = base64.b64encode(image_bytes).decode('utf-8')
                
                # Get file size for info
                file_size = os.path.getsize(screenshot_path)
                size_kb = file_size / 1024
                
                result_text = f"📸 Screenshot captured successfully\n"
                result_text += f"Path: {screenshot_path}\n"
                result_text += f"Size: {size_kb:.1f} KB"
                
                if error:
                    result_text += f"\n\n⚠️ Note: {error}"
                
                # Return both text and image
                return [
                    TextContent(type="text", text=result_text),
                    ImageContent(type="image", data=image_data, mimeType="image/png")
                ]
            
            except Exception as e:
                return [TextContent(type="text", text=f"❌ Failed to read screenshot file: {str(e)}")]
        
        elif name == "inspect_ui":
            ui_info = get_tableau_ui_elements()
            
            if "error" in ui_info:
                return [TextContent(type="text", text=f"❌ {ui_info['error']}")]
            
            result = "🔍 Tableau UI Inspection:\n\n"
            result += "Available Menus:\n"
            for menu in ui_info.get("menus", []):
                result += f"  • {menu}\n"
            
            if not ui_info.get("has_ui_access"):
                result += "\n⚠️ Limited UI access. Grant Accessibility permissions for full control.\n"
            
            return [TextContent(type="text", text=result)]
        
        elif name == "read_ui_details":
            ui_details = get_tableau_ui_details()
            
            if "error" in ui_details:
                return [TextContent(type="text", text=f"❌ {ui_details['error']}")]
            
            result = "📝 Detailed UI Information:\n\n"
            result += f"Window: {ui_details.get('window_title', 'Unknown')}\n\n"
            
            if ui_details.get('sheets'):
                result += f"Sheet Tabs ({len(ui_details['sheets'])}):\n"
                for sheet in ui_details['sheets']:
                    result += f"  📄 {sheet}\n"
                result += "\n"
            
            if ui_details.get('buttons'):
                result += f"Buttons ({len(ui_details['buttons'])}):\n"
                for btn in ui_details['buttons'][:10]:
                    result += f"  🔘 {btn}\n"
                result += "\n"
            
            if ui_details.get('ui_elements'):
                result += f"\nTotal UI Elements Found: {len(ui_details['ui_elements'])}\n"
                result += "\nℹ️ Use 'switch_to_sheet' to navigate between sheets\n"
            
            return [TextContent(type="text", text=result)]
        
        elif name == "switch_to_sheet":
            sheet_name = arguments.get("sheet_name")
            
            if not sheet_name:
                return [TextContent(type="text", text="❌ Error: sheet_name is required")]
            
            if not check_tableau_running():
                return [TextContent(type="text", text="❌ Tableau Desktop is not running")]
            
            # Try to click the sheet tab
            script = f'''
            tell application "System Events"
                tell process "Tableau"
                    try
                        set frontmost to true
                        delay 0.2
                        
                        -- Try to find and click the sheet tab button
                        set found to false
                        repeat with elem in (buttons of front window)
                            try
                                if name of elem contains "{sheet_name}" then
                                    click elem
                                    set found to true
                                    exit repeat
                                end if
                            end try
                        end repeat
                        
                        if found then
                            return "success"
                        else
                            return "error: Sheet tab not found"
                        end if
                    on error errMsg
                        return "error: " & errMsg
                    end try
                end tell
            end tell
            '''
            
            stdout, stderr, returncode = run_applescript(script)
            
            if returncode == 0 and "success" in stdout:
                return [TextContent(type="text", text=f"✅ Switched to sheet: {sheet_name}")]
            else:
                error_msg = stdout if "error:" in stdout else stderr
                return [TextContent(type="text", text=f"❌ Failed to switch sheets: {error_msg}\n\nTip: Use 'read_ui_details' to see available sheet names")]
        
        elif name == "click_menu":
            menu_name = arguments.get("menu_name")
            menu_item = arguments.get("menu_item")
            
            if not check_tableau_running():
                return [TextContent(type="text", text="❌ Tableau Desktop is not running")]
            
            script = f'''
            tell application "System Events"
                tell process "Tableau"
                    try
                        click menu item "{menu_item}" of menu "{menu_name}" of menu bar 1
                        return "success"
                    on error errMsg
                        return "error: " & errMsg
                    end try
                end tell
            end tell
            '''
            
            stdout, stderr, returncode = run_applescript(script)
            
            if returncode == 0 and "success" in stdout:
                return [TextContent(type="text", text=f"✅ Clicked '{menu_name}' → '{menu_item}'")]
            else:
                error_msg = stdout if "error:" in stdout else stderr
                return [TextContent(type="text", text=f"❌ Failed to click menu: {error_msg}")]
        
        elif name == "analyze_workbook":
            file_path = arguments.get("file_path")
            
            if not file_path:
                return [TextContent(type="text", text="❌ Error: file_path is required")]
            
            analysis = parse_twb_file(file_path)
            
            if "error" in analysis:
                return [TextContent(type="text", text=f"❌ {analysis['error']}")]
            
            result = f"📊 Workbook Analysis: {os.path.basename(file_path)}\n\n"
            
            # Worksheets
            if analysis.get("worksheets"):
                result += f"Worksheets ({len(analysis['worksheets'])}):\n"
                for sheet in analysis['worksheets']:
                    result += f"  • {sheet}\n"
                result += "\n"
            
            # Dashboards
            if analysis.get("dashboards"):
                result += f"Dashboards ({len(analysis['dashboards'])}):\n"
                for dashboard in analysis['dashboards']:
                    result += f"  • {dashboard}\n"
                result += "\n"
            
            # Data Sources
            if analysis.get("datasources"):
                result += f"Data Sources ({len(analysis['datasources'])}):\n"
                for ds in analysis['datasources']:
                    result += f"  📁 {ds['name']}\n"
                    if ds.get('fields'):
                        result += f"    Fields ({len(ds['fields'])} shown):\n"
                        for field in ds['fields'][:10]:  # Show first 10 fields
                            field_type = field.get('type', 'unknown')
                            result += f"      - {field['name']} ({field_type})\n"
                    result += "\n"
            
            return [TextContent(type="text", text=result)]
        
        elif name == "create_calculated_field":
            field_name = arguments.get("field_name")
            calculation = arguments.get("calculation")
            
            if not check_tableau_running():
                return [TextContent(type="text", text="❌ Tableau Desktop is not running")]
            
            # Use Analysis menu to create calculated field
            script = f'''
            tell application "System Events"
                tell process "Tableau"
                    try
                        set frontmost to true
                        delay 0.3
                        
                        -- Open Analysis > Create Calculated Field menu
                        click menu item "Create Calculated Field..." of menu "Analysis" of menu bar 1
                        delay 0.5
                        
                        -- Type the field name
                        keystroke "{field_name}"
                        delay 0.2
                        
                        -- Tab to calculation area
                        keystroke tab
                        delay 0.2
                        
                        -- Clear and enter calculation
                        keystroke "a" using command down
                        keystroke "{calculation}"
                        delay 0.3
                        
                        -- Click OK button
                        keystroke return
                        
                        return "success"
                    on error errMsg
                        return "error: " & errMsg
                    end try
                end tell
            end tell
            '''
            
            stdout, stderr, returncode = run_applescript(script)
            
            if returncode == 0 and "success" in stdout:
                return [TextContent(type="text", text=f"✅ Created calculated field: {field_name}")]
            else:
                error_msg = stdout if "error:" in stdout else stderr
                return [TextContent(type="text", text=f"❌ Failed to create calculated field: {error_msg}")]
        
        elif name == "create_parameter":
            parameter_name = arguments.get("parameter_name")
            data_type = arguments.get("data_type")
            current_value = arguments.get("current_value")
            
            if not check_tableau_running():
                return [TextContent(type="text", text="❌ Tableau Desktop is not running")]
            
            script = f'''
            tell application "System Events"
                tell process "Tableau"
                    try
                        set frontmost to true
                        delay 0.3
                        
                        -- Open Analysis > Create Parameter menu
                        click menu item "Create Parameter..." of menu "Analysis" of menu bar 1
                        delay 0.5
                        
                        -- Type parameter name
                        keystroke "{parameter_name}"
                        delay 0.2
                        
                        -- Tab to data type
                        keystroke tab
                        delay 0.2
                        keystroke "{data_type}"
                        delay 0.2
                        
                        -- Tab to current value
                        keystroke tab
                        keystroke tab
                        delay 0.2
                        keystroke "{current_value}"
                        delay 0.3
                        
                        -- Click OK
                        keystroke return
                        
                        return "success"
                    on error errMsg
                        return "error: " & errMsg
                    end try
                end tell
            end tell
            '''
            
            stdout, stderr, returncode = run_applescript(script)
            
            if returncode == 0 and "success" in stdout:
                return [TextContent(type="text", text=f"✅ Created parameter: {parameter_name}")]
            else:
                error_msg = stdout if "error:" in stdout else stderr
                return [TextContent(type="text", text=f"❌ Failed to create parameter: {error_msg}")]
        
        elif name == "apply_filter":
            field_name = arguments.get("field_name")
            filter_values = arguments.get("filter_values")
            
            if not check_tableau_running():
                return [TextContent(type="text", text="❌ Tableau Desktop is not running")]
            
            return [TextContent(type="text", text=f"⚠️ Filter application requires UI element identification. Use 'read_ui_details' to find the field '{field_name}' in the Data pane, then manually drag it to the Filters shelf.\n\nFilter values: {filter_values}\n\nNote: Automated drag-and-drop is complex and may require additional UI scripting permissions.")]
        
        elif name == "create_set":
            set_name = arguments.get("set_name")
            field_name = arguments.get("field_name")
            values = arguments.get("values")
            
            if not check_tableau_running():
                return [TextContent(type="text", text="❌ Tableau Desktop is not running")]
            
            return [TextContent(type="text", text=f"⚠️ Set creation requires right-clicking on field '{field_name}' in the Data pane.\n\nTo create manually:\n1. Find '{field_name}' in Data pane\n2. Right-click → Create → Set\n3. Name it '{set_name}'\n4. Select values: {values}\n\nNote: This operation requires complex UI navigation that varies by Tableau version.")]
        
        elif name == "update_data_connection":
            file_path = arguments.get("file_path")
            datasource_name = arguments.get("datasource_name")
            server = arguments.get("server")
            database = arguments.get("database")
            
            success, message = update_twb_connection(file_path, datasource_name, server, database)
            
            if success:
                return [TextContent(type="text", text=f"✅ {message}\n\nFile: {file_path}\nData source: {datasource_name}")]
            else:
                return [TextContent(type="text", text=f"❌ Failed to update connection: {message}")]
        
        elif name == "manage_extract":
            action = arguments.get("action", "").lower()
            datasource_name = arguments.get("datasource_name")
            
            if not check_tableau_running():
                return [TextContent(type="text", text="❌ Tableau Desktop is not running")]
            
            menu_item_map = {
                "create": "Extract Data...",
                "refresh": "Refresh All Extracts",
                "optimize": "Optimize Extracts"
            }
            
            menu_item = menu_item_map.get(action)
            if not menu_item:
                return [TextContent(type="text", text=f"❌ Invalid action: {action}. Use 'create', 'refresh', or 'optimize'")]
            
            script = f'''
            tell application "System Events"
                tell process "Tableau"
                    try
                        set frontmost to true
                        delay 0.3
                        click menu item "{menu_item}" of menu "Data" of menu bar 1
                        return "success"
                    on error errMsg
                        return "error: " & errMsg
                    end try
                end tell
            end tell
            '''
            
            stdout, stderr, returncode = run_applescript(script)
            
            if returncode == 0 and "success" in stdout:
                return [TextContent(type="text", text=f"✅ Extract {action} initiated")]
            else:
                error_msg = stdout if "error:" in stdout else stderr
                return [TextContent(type="text", text=f"❌ Failed to {action} extract: {error_msg}")]
        
        elif name == "execute_custom_sql":
            datasource_name = arguments.get("datasource_name")
            sql_query = arguments.get("sql_query")
            
            if not check_tableau_running():
                return [TextContent(type="text", text="❌ Tableau Desktop is not running")]
            
            return [TextContent(type="text", text=f"⚠️ Custom SQL execution requires editing the data connection.\n\nTo execute manually:\n1. Go to Data menu\n2. Select '{datasource_name}' → Edit Connection\n3. Switch to 'Custom SQL Query' tab\n4. Paste query:\n\n{sql_query}\n\nNote: Automated SQL input requires identifying specific UI elements which vary by database type.")]
        
        elif name == "manage_data_blend":
            primary_datasource = arguments.get("primary_datasource")
            secondary_datasource = arguments.get("secondary_datasource")
            blend_field = arguments.get("blend_field")
            
            if not check_tableau_running():
                return [TextContent(type="text", text="❌ Tableau Desktop is not running")]
            
            script = '''
            tell application "System Events"
                tell process "Tableau"
                    try
                        set frontmost to true
                        delay 0.3
                        click menu item "Edit Relationships..." of menu "Data" of menu bar 1
                        return "success"
                    on error errMsg
                        return "error: " & errMsg
                    end try
                end tell
            end tell
            '''
            
            stdout, stderr, returncode = run_applescript(script)
            
            if returncode == 0 and "success" in stdout:
                return [TextContent(type="text", text=f"✅ Opened Edit Relationships dialog\n\nTo complete the blend:\n1. Select '{primary_datasource}' as primary\n2. Select '{secondary_datasource}' as secondary\n3. Link on field: {blend_field}\n4. Click OK\n\nNote: Tableau will automatically blend on matching field names.")]
            else:
                error_msg = stdout if "error:" in stdout else stderr
                return [TextContent(type="text", text=f"❌ Failed to open relationships dialog: {error_msg}")]
        
        elif name == "explain_calculation_error":
            error_description = arguments.get("error_description")
            calculation = arguments.get("calculation")
            
            explanation = explain_calculation_error(error_description, calculation)
            return [TextContent(type="text", text=explanation)]
        
        elif name == "suggest_calculated_field":
            description = arguments.get("description")
            data_context = arguments.get("data_context")
            
            suggestion = suggest_calculated_field(description, data_context)
            return [TextContent(type="text", text=suggestion)]
        
        elif name == "validate_sql_before_execution":
            sql_query = arguments.get("sql_query")
            
            validation_result = validate_sql_syntax(sql_query)
            
            result_text = "## 🔍 SQL Validation Results\n\n"
            
            # Overall status
            if validation_result["valid"]:
                result_text += "✅ **Status:** Valid (no critical errors)\n\n"
            else:
                result_text += "❌ **Status:** Invalid (critical errors found)\n\n"
            
            # Show the query
            result_text += "**Your SQL Query:**\n```sql\n" + sql_query + "\n```\n\n"
            
            # Errors
            if validation_result["errors"]:
                result_text += "### ❌ Errors (Must Fix):\n"
                for error in validation_result["errors"]:
                    result_text += f"- {error}\n"
                result_text += "\n"
            
            # Warnings
            if validation_result["warnings"]:
                result_text += "### ⚠️ Warnings:\n"
                for warning in validation_result["warnings"]:
                    result_text += f"- {warning}\n"
                result_text += "\n"
            
            # Suggestions
            if validation_result["suggestions"]:
                result_text += "### 💡 Suggestions:\n"
                for suggestion in validation_result["suggestions"]:
                    result_text += f"- {suggestion}\n"
                result_text += "\n"
            
            # Summary
            if validation_result["valid"] and not validation_result["warnings"]:
                result_text += "### ✅ Ready to Execute\n"
                result_text += "This query passed validation and can be executed safely.\n"
            elif validation_result["valid"] and validation_result["warnings"]:
                result_text += "### ⚠️ Proceed with Caution\n"
                result_text += "Query is syntactically valid but has warnings. Review warnings before executing.\n"
            else:
                result_text += "### ❌ Do Not Execute\n"
                result_text += "Fix the errors listed above before running this query.\n"
            
            return [TextContent(type="text", text=result_text)]
        
        elif name == "create_visualization_from_template":
            template_type = arguments.get("template_type")
            measure_field = arguments.get("measure_field")
            dimension_field = arguments.get("dimension_field")
            date_field = arguments.get("date_field")
            
            field_names = {
                "measure": measure_field,
                "dimension": dimension_field,
                "dimension1": dimension_field,
                "dimension2": arguments.get("dimension2_field"),
                "date": date_field,
                "location": dimension_field
            }
            
            template = generate_viz_template(template_type, field_names)
            
            if "error" in template:
                result_text = f"❌ {template['error']}\n\n"
                result_text += "**Available Templates:**\n"
                for t in template['available_templates']:
                    result_text += f"- {t}\n"
                return [TextContent(type="text", text=result_text)]
            
            result_text = f"## ✨ {template['description']}\n\n"
            result_text += f"**Template:** {template_type}\n"
            result_text += f"**Chart Type:** {template['chart_type']}\n\n"
            
            result_text += "### 🎯 Build Instructions\n\n"
            result_text += "**In Tableau Desktop:**\n\n"
            result_text += "1. Create a new worksheet\n"
            
            config = template['config']
            
            # Rows
            if config.get('rows'):
                result_text += f"2. Drag to **Rows shelf:**\n"
                for field in config['rows']:
                    result_text += f"   - {field}\n"
            
            # Columns
            if config.get('columns'):
                result_text += f"3. Drag to **Columns shelf:**\n"
                for field in config['columns']:
                    result_text += f"   - {field}\n"
            
            # Color
            if config.get('color'):
                result_text += f"4. Drag to **Color:**\n"
                for field in config['color']:
                    result_text += f"   - {field}\n"
            
            # Text
            if config.get('text'):
                result_text += f"4. Drag to **Text:**\n"
                for field in config['text']:
                    result_text += f"   - {field}\n"
            
            # Formatting
            if config.get('formatting'):
                result_text += f"\n5. **Apply Formatting:**\n"
                for key, value in config['formatting'].items():
                    result_text += f"   - {key.replace('_', ' ').title()}: {value}\n"
            
            result_text += "\n### 🎨 Customization Tips\n"
            result_text += f"- Adjust colors in the Marks card\n"
            result_text += f"- Add labels for clarity\n"
            result_text += f"- Include tooltips with relevant information\n"
            result_text += f"- Format numbers appropriately\n"
            result_text += f"- Add a descriptive title\n"
            
            return [TextContent(type="text", text=result_text)]
        
        elif name == "validate_dashboard_design":
            workbook_path = arguments.get("workbook_path")
            include_performance = arguments.get("include_performance_checks", True)
            
            validation_report = validate_dashboard_design(workbook_path, include_performance)
            
            return [TextContent(type="text", text=validation_report)]
        
        elif name == "auto_recommend_viz":
            fields_csv = arguments.get("fields_csv")
            types_csv = arguments.get("types_csv")
            analysis_goal = arguments.get("analysis_goal")
            
            fields = [f.strip() for f in fields_csv.split(",")]
            types = [t.strip() for t in types_csv.split(",")]
            
            if len(fields) != len(types):
                return [TextContent(type="text", text="❌ Error: Number of fields must match number of types")]
            
            recommendation = auto_recommend_visualization(fields, types, analysis_goal)
            
            return [TextContent(type="text", text=recommendation)]
        
        elif name == "detect_data_quality_issues":
            data_summary = {
                'null_percentage': arguments.get('null_percentage', 0),
                'duplicate_percentage': arguments.get('duplicate_percentage', 0),
                'row_count': arguments.get('row_count', 0),
                'has_outliers': arguments.get('has_outliers', False),
                'days_since_update': arguments.get('days_since_update', 0),
                'has_unclear_names': arguments.get('has_unclear_names', False)
            }
            
            report = detect_data_quality_issues(data_summary)
            
            return [TextContent(type="text", text=report)]
        
        elif name == "document_workbook":
            workbook_path = arguments.get("workbook_path")
            
            if not os.path.exists(workbook_path):
                return [TextContent(type="text", text=f"❌ Error: File not found at {workbook_path}")]
            
            # Parse workbook
            workbook_info = parse_twb_file(workbook_path)
            
            if "error" in workbook_info:
                return [TextContent(type="text", text=f"❌ {workbook_info['error']}")]
            
            # Generate documentation
            documentation = document_workbook_structure(workbook_info)
            
            return [TextContent(type="text", text=documentation)]
        
        elif name == "profile_query_performance":
            query_info = {
                'execution_time_ms': arguments.get('execution_time_ms'),
                'rows_returned': arguments.get('rows_returned'),
                'query': arguments.get('query', '')
            }
            
            report = profile_query_performance(query_info)
            return [TextContent(type="text", text=report)]
        
        elif name == "predict_query_cost":
            query = arguments.get('query')
            data_size_mb = arguments.get('data_size_mb')
            
            report = predict_query_cost(query, data_size_mb)
            return [TextContent(type="text", text=report)]
        
        elif name == "detect_anomalies":
            recent_values_str = arguments.get('recent_values', '')
            recent_values = [float(v.strip()) for v in recent_values_str.split(',') if v.strip()]
            
            data_stats = {
                'mean': arguments.get('mean', 0),
                'std_dev': arguments.get('std_dev', 0),
                'min': arguments.get('min', 0),
                'max': arguments.get('max', 0),
                'recent_values': recent_values
            }
            
            report = detect_data_anomalies(data_stats)
            return [TextContent(type="text", text=report)]
        
        elif name == "forecast_metrics":
            historical_str = arguments.get('historical_data', '')
            historical_data = [float(v.strip()) for v in historical_str.split(',') if v.strip()]
            periods = arguments.get('periods', 3)
            
            report = generate_forecast(historical_data, periods)
            return [TextContent(type="text", text=report)]
        
        elif name == "analyze_screen":
            purpose = arguments.get('purpose', 'general analysis')
            
            report = analyze_tableau_screen(purpose)
            return [TextContent(type="text", text=report)]
        
        elif name == "smart_troubleshoot":
            report = smart_troubleshoot_with_screen()
            return [TextContent(type="text", text=report)]
        
        elif name == "detect_duplicate_datasources":
            workbook_path = arguments.get("workbook_path")
            
            if not os.path.exists(workbook_path):
                return [TextContent(type="text", text=f"❌ Error: File not found at {workbook_path}")]
            
            try:
                report = analyze_datasource_duplicates(workbook_path)
                
                result = "## 🔍 Duplicate Data Source Analysis\n\n"
                result += f"**File:** {os.path.basename(workbook_path)}\n"
                result += f"**Total Data Sources:** {report['total_datasources']}\n\n"
                
                if not report['duplicate_groups']:
                    result += "✅ No duplicate data sources found!\n"
                else:
                    result += f"**Duplicate Groups Found:** {len(report['duplicate_groups'])}\n\n"
                    
                    for base_name, info in report['duplicate_groups'].items():
                        result += f"### {base_name}\n"
                        result += f"- **Duplicates:** {info['count']} data sources\n"
                        result += f"- **Names:** {', '.join(info['datasources'][:3])}{'...' if len(info['datasources']) > 3 else ''}\n"
                        result += "\n**Usage:**\n"
                        for ds_name, usage in info['usage'].items():
                            result += f"  - `{ds_name}`: {usage['usage_count']} worksheet(s)\n"
                        result += "\n"
                    
                    result += "\n### 💡 Recommendations\n\n"
                    for rec in report['recommendations']:
                        result += f"**{rec['group']}:**\n"
                        result += f"- Keep: `{rec['keep']}`\n"
                        result += f"- Remove: {len(rec['remove'])} duplicates\n\n"
                
                return [TextContent(type="text", text=result)]
                
            except Exception as e:
                return [TextContent(type="text", text=f"❌ Error analyzing workbook: {str(e)}")]
        
        elif name == "consolidate_datasources":
            workbook_path = arguments.get("workbook_path")
            datasource_group_str = arguments.get("datasource_group")
            primary_datasource = arguments.get("primary_datasource")
            dry_run = arguments.get("dry_run", True)
            
            if not os.path.exists(workbook_path):
                return [TextContent(type="text", text=f"❌ Error: File not found at {workbook_path}")]
            
            # Parse datasource group
            datasource_group = [ds.strip() for ds in datasource_group_str.split(',')]
            
            if len(datasource_group) < 2:
                return [TextContent(type="text", text="❌ Error: At least 2 datasources required to consolidate")]
            
            try:
                report = consolidate_ds(workbook_path, datasource_group, primary_datasource, dry_run)
                
                result = "## 🔄 Data Source Consolidation\n\n"
                result += f"**File:** {os.path.basename(workbook_path)}\n"
                result += f"**Mode:** {'DRY RUN (Preview Only)' if dry_run else 'LIVE (Changes Applied)'}\n\n"
                
                result += f"**Primary Data Source:** `{report['primary_datasource']}`\n"
                result += f"**Duplicates to Remove:** {len(report['datasources_to_remove'])}\n"
                
                if report['datasources_to_remove']:
                    result += "\n**Removing:**\n"
                    for ds in report['datasources_to_remove']:
                        result += f"  - `{ds}`\n"
                
                result += f"\n**References Updated:** {report['references_updated']}\n"
                
                if report['worksheets_affected']:
                    unique_sheets = list(set(report['worksheets_affected']))
                    result += f"**Worksheets Affected:** {len(unique_sheets)}\n"
                    for sheet in unique_sheets[:10]:
                        result += f"  - {sheet}\n"
                    if len(unique_sheets) > 10:
                        result += f"  - ... and {len(unique_sheets) - 10} more\n"
                
                result += f"\n**Status:** {report.get('message', 'Unknown')}\n"
                
                if report.get('backup_path'):
                    result += f"**Backup:** `{report['backup_path']}`\n"
                
                if dry_run:
                    result += "\n⚠️  To apply these changes, set `dry_run=false`\n"
                elif report.get('success'):
                    result += "\n✅ Consolidation completed successfully!\n"
                
                return [TextContent(type="text", text=result)]
                
            except Exception as e:
                return [TextContent(type="text", text=f"❌ Error consolidating datasources: {str(e)}")]
        
        elif name == "create_dashboard":
            workbook_path = arguments.get("workbook_path")
            dashboard_name = arguments.get("dashboard_name")
            size = arguments.get("size", "automatic")
            
            if not os.path.exists(workbook_path):
                return [TextContent(type="text", text=f"❌ Error: File not found at {workbook_path}")]
            
            try:
                with TableauWorkbookEditor(workbook_path) as editor:
                    # Check if dashboard already exists
                    if editor.get_dashboard_by_name(dashboard_name):
                        return [TextContent(type="text", text=f"❌ Error: Dashboard '{dashboard_name}' already exists")]
                    
                    # Create the dashboard
                    editor.create_dashboard(dashboard_name, size)
                    
                    # Save the workbook
                    success, message = editor.save(create_backup=True)
                    
                    if success:
                        result = f"✅ Dashboard '{dashboard_name}' created successfully!\n"
                        result += f"Size: {size}\n"
                        result += f"{message}"
                        return [TextContent(type="text", text=result)]
                    else:
                        return [TextContent(type="text", text=f"❌ Error saving: {message}")]
                        
            except Exception as e:
                return [TextContent(type="text", text=f"❌ Error creating dashboard: {str(e)}")]
        
        elif name == "add_worksheet_to_dashboard":
            workbook_path = arguments.get("workbook_path")
            dashboard_name = arguments.get("dashboard_name")
            worksheet_name = arguments.get("worksheet_name")
            width = arguments.get("width", 1000)
            height = arguments.get("height", 500)
            x = arguments.get("x", 0)
            y = arguments.get("y", 0)
            
            if not os.path.exists(workbook_path):
                return [TextContent(type="text", text=f"❌ Error: File not found at {workbook_path}")]
            
            try:
                with TableauWorkbookEditor(workbook_path) as editor:
                    # Check if dashboard exists
                    if not editor.get_dashboard_by_name(dashboard_name):
                        return [TextContent(type="text", text=f"❌ Error: Dashboard '{dashboard_name}' not found")]
                    
                    # Check if worksheet exists
                    if not editor.get_worksheet_by_name(worksheet_name):
                        return [TextContent(type="text", text=f"❌ Error: Worksheet '{worksheet_name}' not found")]
                    
                    # Add worksheet to dashboard
                    success = editor.add_worksheet_to_dashboard(
                        dashboard_name, worksheet_name, 
                        width=width, height=height, x=x, y=y
                    )
                    
                    if not success:
                        return [TextContent(type="text", text=f"❌ Error adding worksheet to dashboard")]
                    
                    # Save the workbook
                    save_success, message = editor.save(create_backup=True)
                    
                    if save_success:
                        result = f"✅ Added '{worksheet_name}' to dashboard '{dashboard_name}'\n"
                        result += f"Position: ({x}, {y}), Size: {width}x{height}\n"
                        result += f"{message}"
                        return [TextContent(type="text", text=result)]
                    else:
                        return [TextContent(type="text", text=f"❌ Error saving: {message}")]
                        
            except Exception as e:
                return [TextContent(type="text", text=f"❌ Error adding worksheet: {str(e)}")]
        
        elif name == "rename_multiple_sheets":
            workbook_path = arguments.get("workbook_path")
            rename_map_str = arguments.get("rename_map")
            target_type = arguments.get("target_type", "worksheets")
            
            if not os.path.exists(workbook_path):
                return [TextContent(type="text", text=f"❌ Error: File not found at {workbook_path}")]
            
            try:
                # Parse rename map
                rename_map = json.loads(rename_map_str)
                
                with TableauWorkbookEditor(workbook_path) as editor:
                    renamed = []
                    failed = []
                    
                    for old_name, new_name in rename_map.items():
                        if target_type in ["worksheets", "both"]:
                            if editor.rename_worksheet(old_name, new_name):
                                renamed.append(f"Worksheet: {old_name} → {new_name}")
                            else:
                                failed.append(f"Worksheet '{old_name}' not found")
                        
                        if target_type in ["dashboards", "both"]:
                            if editor.rename_dashboard(old_name, new_name):
                                renamed.append(f"Dashboard: {old_name} → {new_name}")
                            else:
                                if target_type == "dashboards":
                                    failed.append(f"Dashboard '{old_name}' not found")
                    
                    if renamed:
                        # Save the workbook
                        success, message = editor.save(create_backup=True)
                        
                        result = f"## ✅ Batch Rename Complete\n\n"
                        result += f"**Renamed:** {len(renamed)} items\n\n"
                        for item in renamed:
                            result += f"- {item}\n"
                        
                        if failed:
                            result += f"\n**Failed:** {len(failed)}\n"
                            for fail in failed:
                                result += f"- {fail}\n"
                        
                        result += f"\n{message}"
                        return [TextContent(type="text", text=result)]
                    else:
                        result = "❌ No items were renamed\n\n"
                        if failed:
                            result += "**Issues:**\n"
                            for fail in failed:
                                result += f"- {fail}\n"
                        return [TextContent(type="text", text=result)]
                        
            except json.JSONDecodeError:
                return [TextContent(type="text", text="❌ Error: Invalid JSON in rename_map")]
            except Exception as e:
                return [TextContent(type="text", text=f"❌ Error renaming sheets: {str(e)}")]
        
        elif name == "optimize_workbook":
            workbook_path = arguments.get("workbook_path")
            optimization_level = arguments.get("optimization_level", "moderate")
            preview_only = arguments.get("preview_only", True)
            
            if not os.path.exists(workbook_path):
                return [TextContent(type="text", text=f"❌ Error: File not found at {workbook_path}")]
            
            try:
                report = optimize_wb(workbook_path, optimization_level, preview_only)
                
                result = f"## 🚀 Workbook Optimization {'(Preview)' if preview_only else ''}\n\n"
                result += f"**File:** {os.path.basename(workbook_path)}\n"
                result += f"**Level:** {optimization_level}\n\n"
                
                result += f"### 📊 Before → After\n"
                result += f"- **Data Sources:** {report['datasources_before']} → {report['datasources_after']} "
                result += f"({report['datasources_before'] - report['datasources_after']} removed)\n"
                result += f"- **Worksheets:** {report['worksheets_before']} → {report['worksheets_after']} "
                result += f"({report['worksheets_before'] - report['worksheets_after']} removed)\n\n"
                
                if report['actions']:
                    result += f"### ✅ Actions Performed\n\n"
                    for action in report['actions']:
                        if action['type'] == 'consolidate_datasources':
                            result += f"- **Consolidated datasources** in group `{action['group']}`\n"
                            result += f"  - Kept: `{action['kept']}`\n"
                            result += f"  - Removed: {action['removed']} duplicates\n"
                        elif action['type'] == 'remove_unused_datasources':
                            result += f"- **Removed {action['count']} unused datasources**\n"
                            if action['count'] <= 5:
                                for ds in action['datasources']:
                                    result += f"  - {ds}\n"
                        elif action['type'] == 'remove_unused_worksheets':
                            result += f"- **Removed {action['count']} unused worksheets**\n"
                            if action['count'] <= 10:
                                for ws in action['worksheets']:
                                    result += f"  - {ws}\n"
                        result += "\n"
                else:
                    result += "✅ No optimizations needed - workbook is already optimal!\n"
                
                if report.get('backup_path'):
                    result += f"\n**Backup:** `{report['backup_path']}`\n"
                
                result += f"\n**Status:** {report.get('message', 'Unknown')}\n"
                
                if preview_only and report['actions']:
                    result += "\n⚠️  To apply these changes, set `preview_only=false`\n"
                elif not preview_only and report.get('success'):
                    result += "\n🎉 Optimization completed successfully!\n"
                
                return [TextContent(type="text", text=result)]
                
            except Exception as e:
                return [TextContent(type="text", text=f"❌ Error optimizing workbook: {str(e)}")]
        
        else:
            return [TextContent(type="text", text=f"❌ Unknown tool: {name}")]
    
    except Exception as e:
        return [TextContent(type="text", text=f"❌ Error: {str(e)}")]


async def main():
    """Run the MCP server"""
    from mcp.server.stdio import stdio_server
    
    async with stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options()
        )


if __name__ == "__main__":
    asyncio.run(main())
