#!/usr/bin/env python3
"""
Data Validation MCP Server
===========================

A comprehensive validation and data quality MCP that ensures 100% data integrity
for Tableau, Looker, and other BI tools. Works alongside existing MCPs to validate
data quality, prevent hallucinations, and ensure consistency across systems.

Key Features:
- Data quality scoring (0-100) with detailed metrics
- CSV/Excel file validation for BI readiness
- Cross-system validation (Jira ↔ ServiceNow, etc.)
- Schema validation and column type checking
- Duplicate detection and data consistency checks
- Comprehensive audit trail and reporting
- Integration with Tableau and Looker workflows
"""

import asyncio
import csv
import hashlib
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from collections import Counter, defaultdict

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# Initialize MCP server
app = Server("data-validation")

# Configuration
VALIDATION_REPORTS_DIR = Path.home() / "Desktop" / "Validation Reports"
VALIDATION_REPORTS_DIR.mkdir(exist_ok=True)


# ============================================================================
# CORE VALIDATION UTILITIES
# ============================================================================

def calculate_checksum(data: List[Dict]) -> str:
    """Calculate MD5 checksum of data for integrity verification"""
    if not data:
        return "empty"
    sorted_data = json.dumps(data, sort_keys=True, default=str)
    return hashlib.md5(sorted_data.encode()).hexdigest()


def calculate_file_checksum(file_path: Path) -> str:
    """Calculate MD5 checksum of a file"""
    hash_md5 = hashlib.md5()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            hash_md5.update(chunk)
    return hash_md5.hexdigest()


# ============================================================================
# DATA QUALITY VALIDATION
# ============================================================================

def validate_csv_structure(csv_path: Path) -> Dict[str, Any]:
    """
    Comprehensive CSV validation including:
    - File accessibility
    - Encoding issues
    - Row/column consistency
    - Empty cells analysis
    - Malformed rows
    """
    issues = []
    row_count = 0
    column_count = None
    empty_cells = 0
    malformed_rows = []
    
    try:
        with open(csv_path, 'r', encoding='utf-8', newline='') as f:
            reader = csv.reader(f)
            headers = next(reader, None)
            
            if not headers:
                return {
                    "valid": False,
                    "issues": ["CSV file is empty or has no headers"],
                    "row_count": 0
                }
            
            column_count = len(headers)
            
            for row_num, row in enumerate(reader, start=2):
                row_count += 1
                
                # Check for inconsistent column count
                if len(row) != column_count:
                    issues.append(f"Row {row_num}: Expected {column_count} columns, found {len(row)}")
                    malformed_rows.append(row_num)
                
                # Count empty cells
                empty_cells += sum(1 for cell in row if not cell.strip())
                
    except UnicodeDecodeError as e:
        return {
            "valid": False,
            "issues": [f"Encoding error: {str(e)}. Try UTF-8 or Latin-1 encoding."],
            "row_count": row_count
        }
    except Exception as e:
        return {
            "valid": False,
            "issues": [f"Error reading CSV: {str(e)}"],
            "row_count": row_count
        }
    
    # Calculate quality metrics
    empty_cell_percentage = (empty_cells / (row_count * column_count) * 100) if row_count > 0 else 0
    
    return {
        "valid": len(issues) == 0,
        "row_count": row_count,
        "column_count": column_count,
        "headers": headers,
        "empty_cells": empty_cells,
        "empty_cell_percentage": round(empty_cell_percentage, 2),
        "malformed_rows": malformed_rows,
        "malformed_row_count": len(malformed_rows),
        "issues": issues if issues else ["No structural issues found"],
        "checksum": calculate_file_checksum(csv_path)
    }


def validate_data_types(data: List[Dict], expected_schema: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Validate data types for each column
    
    Args:
        data: List of dictionaries
        expected_schema: Optional dict mapping column names to expected types
                        e.g., {"id": "integer", "amount": "float", "name": "string"}
    """
    if not data:
        return {"valid": False, "message": "No data to validate"}
    
    # Infer types from data
    column_types = defaultdict(lambda: defaultdict(int))
    
    for row in data:
        for col, value in row.items():
            if value is None or str(value).strip() == "":
                column_types[col]["null"] += 1
            elif isinstance(value, bool):
                column_types[col]["boolean"] += 1
            elif isinstance(value, int):
                column_types[col]["integer"] += 1
            elif isinstance(value, float):
                column_types[col]["float"] += 1
            else:
                # Try to infer type from string
                val_str = str(value).strip()
                if val_str.isdigit():
                    column_types[col]["integer"] += 1
                elif val_str.replace(".", "", 1).replace("-", "", 1).isdigit():
                    column_types[col]["float"] += 1
                elif val_str.lower() in ["true", "false", "yes", "no"]:
                    column_types[col]["boolean"] += 1
                else:
                    column_types[col]["string"] += 1
    
    # Analyze type consistency
    issues = []
    column_analysis = {}
    
    for col, types in column_types.items():
        dominant_type = max(types.items(), key=lambda x: x[1])[0]
        total_values = sum(types.values())
        type_consistency = (types[dominant_type] / total_values) * 100
        
        column_analysis[col] = {
            "dominant_type": dominant_type,
            "type_consistency_pct": round(type_consistency, 1),
            "type_distribution": dict(types),
            "mixed_types": len(types) > 2  # More than dominant + null
        }
        
        # Check against expected schema if provided
        if expected_schema and col in expected_schema:
            expected = expected_schema[col].lower()
            if expected not in dominant_type.lower():
                issues.append(f"Column '{col}': Expected {expected}, found mostly {dominant_type}")
        
        # Warn about mixed types
        if len(types) > 2:
            issues.append(f"Column '{col}': Mixed data types detected - {dict(types)}")
    
    return {
        "valid": len(issues) == 0,
        "column_analysis": column_analysis,
        "issues": issues if issues else ["All columns have consistent types"],
        "total_columns": len(column_types)
    }


def validate_required_fields(data: List[Dict], required_fields: List[str]) -> Dict[str, Any]:
    """Validate that required fields are present and not empty"""
    if not data:
        return {"valid": False, "message": "No data to validate"}
    
    issues = []
    missing_field_counts = defaultdict(int)
    
    for i, row in enumerate(data, 1):
        for field in required_fields:
            if field not in row or row[field] is None or str(row[field]).strip() == "":
                missing_field_counts[field] += 1
                if missing_field_counts[field] <= 10:  # Limit examples
                    issues.append(f"Row {i}: Missing or empty required field '{field}'")
    
    return {
        "valid": len(issues) == 0,
        "total_rows": len(data),
        "required_fields": required_fields,
        "missing_field_summary": dict(missing_field_counts),
        "issues": issues if issues else ["All required fields are present and valid"]
    }


def detect_duplicates(data: List[Dict], key_columns: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Detect duplicate rows based on key columns or all columns
    
    Args:
        data: List of dictionaries
        key_columns: Optional list of column names to use as unique key
    """
    if not data:
        return {"valid": True, "message": "No data to check"}
    
    if key_columns:
        # Check duplicates on specific columns
        keys = []
        for row in data:
            key = tuple(row.get(col, "") for col in key_columns)
            keys.append(key)
        
        key_counts = Counter(keys)
        duplicates = [(k, count) for k, count in key_counts.items() if count > 1]
        
        return {
            "valid": len(duplicates) == 0,
            "total_rows": len(data),
            "unique_keys": len(key_counts),
            "duplicate_keys": len(duplicates),
            "key_columns": key_columns,
            "duplicate_examples": [
                {
                    "key": dict(zip(key_columns, k)),
                    "count": count
                } for k, count in duplicates[:10]
            ],
            "message": f"Found {len(duplicates)} duplicate key combinations" if duplicates else "No duplicates found"
        }
    else:
        # Check complete row duplicates
        row_hashes = []
        for row in data:
            row_str = json.dumps(row, sort_keys=True, default=str)
            row_hashes.append(hashlib.md5(row_str.encode()).hexdigest())
        
        hash_counts = Counter(row_hashes)
        duplicate_count = sum(1 for count in hash_counts.values() if count > 1)
        
        return {
            "valid": duplicate_count == 0,
            "total_rows": len(data),
            "unique_rows": len(hash_counts),
            "duplicate_rows": duplicate_count,
            "message": f"Found {duplicate_count} duplicate rows" if duplicate_count > 0 else "No duplicate rows found"
        }


def calculate_data_quality_score(data: List[Dict], validation_rules: Optional[Dict] = None) -> Dict[str, Any]:
    """
    Calculate comprehensive data quality score (0-100)
    
    Args:
        data: List of dictionaries to validate
        validation_rules: Optional rules including:
            - required_fields: List[str]
            - expected_schema: Dict[str, str]
            - unique_keys: List[str]
    """
    if not data:
        return {
            "score": 0,
            "grade": "F",
            "message": "No data to validate"
        }
    
    validation_rules = validation_rules or {}
    
    # Initialize score components
    completeness_score = 100
    consistency_score = 100
    uniqueness_score = 100
    validity_score = 100
    
    issues = []
    
    # 1. Completeness (25 points): Check for missing values
    total_cells = 0
    empty_cells = 0
    
    for row in data:
        for value in row.values():
            total_cells += 1
            if value is None or str(value).strip() == "":
                empty_cells += 1
    
    if total_cells > 0:
        empty_percentage = (empty_cells / total_cells) * 100
        completeness_score = max(0, 100 - empty_percentage)
        if empty_percentage > 10:
            issues.append(f"High missing data rate: {empty_percentage:.1f}% empty cells")
    
    # 2. Consistency (25 points): Check data types
    type_validation = validate_data_types(data, validation_rules.get("expected_schema"))
    if not type_validation["valid"]:
        consistency_score = 70  # Deduct for type inconsistencies
        issues.extend(type_validation["issues"])
    
    # 3. Uniqueness (25 points): Check for duplicates
    unique_keys = validation_rules.get("unique_keys")
    duplicate_check = detect_duplicates(data, unique_keys)
    if not duplicate_check["valid"]:
        dup_percentage = (duplicate_check.get("duplicate_keys", 0) / len(data)) * 100
        uniqueness_score = max(0, 100 - dup_percentage * 10)
        issues.append(duplicate_check["message"])
    
    # 4. Validity (25 points): Check required fields
    required_fields = validation_rules.get("required_fields", [])
    if required_fields:
        required_validation = validate_required_fields(data, required_fields)
        if not required_validation["valid"]:
            missing_pct = sum(required_validation["missing_field_summary"].values()) / (len(data) * len(required_fields)) * 100
            validity_score = max(0, 100 - missing_pct * 5)
            issues.append(f"Required fields missing in {missing_pct:.1f}% of rows")
    
    # Calculate overall score (weighted average)
    overall_score = (
        completeness_score * 0.25 +
        consistency_score * 0.25 +
        uniqueness_score * 0.25 +
        validity_score * 0.25
    )
    
    # Determine grade
    if overall_score >= 95:
        grade = "A+"
    elif overall_score >= 90:
        grade = "A"
    elif overall_score >= 85:
        grade = "B+"
    elif overall_score >= 80:
        grade = "B"
    elif overall_score >= 75:
        grade = "C+"
    elif overall_score >= 70:
        grade = "C"
    elif overall_score >= 60:
        grade = "D"
    else:
        grade = "F"
    
    return {
        "score": round(overall_score, 1),
        "grade": grade,
        "total_rows": len(data),
        "total_columns": len(data[0].keys()) if data else 0,
        "component_scores": {
            "completeness": round(completeness_score, 1),
            "consistency": round(consistency_score, 1),
            "uniqueness": round(uniqueness_score, 1),
            "validity": round(validity_score, 1)
        },
        "issues": issues if issues else ["No quality issues detected"],
        "timestamp": datetime.now().isoformat()
    }


# ============================================================================
# BI PLATFORM VALIDATION
# ============================================================================

def validate_for_tableau(csv_path: Path, required_columns: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Validate CSV is ready for Tableau consumption
    Checks:
    - File exists and is readable
    - Column headers are present
    - Required columns exist
    - No special characters in headers that break Tableau
    - Date formats are Tableau-compatible
    """
    if not csv_path.exists():
        return {
            "valid": False,
            "tableau_ready": False,
            "issues": [f"File not found: {csv_path}"]
        }
    
    # Validate structure
    structure = validate_csv_structure(csv_path)
    
    if not structure["valid"]:
        return {
            "valid": False,
            "tableau_ready": False,
            "issues": structure["issues"],
            "structure_validation": structure
        }
    
    issues = []
    warnings = []
    
    # Check headers for Tableau compatibility
    headers = structure["headers"]
    
    for header in headers:
        # Check for problematic characters
        if any(char in header for char in ["#", "%", "*", "=", "+"]):
            warnings.append(f"Header '{header}' contains special characters that may cause issues in Tableau")
        
        # Check for spaces vs underscores
        if " " in header:
            warnings.append(f"Header '{header}' contains spaces - consider using underscores for better compatibility")
    
    # Check required columns
    if required_columns:
        missing = [col for col in required_columns if col not in headers]
        if missing:
            issues.append(f"Missing required columns: {missing}")
    
    # Load data for deeper validation
    data = []
    try:
        with open(csv_path, 'r', encoding='utf-8', newline='') as f:
            reader = csv.DictReader(f)
            data = list(reader)
    except Exception as e:
        issues.append(f"Error loading CSV data: {str(e)}")
    
    # Check for date columns and validate format
    if data:
        for col in headers:
            sample_values = [row.get(col, "") for row in data[:100] if row.get(col)]
            
            # Check if column looks like dates
            if any(keyword in col.lower() for keyword in ["date", "time", "created", "updated"]):
                # Validate date format
                valid_dates = 0
                for val in sample_values[:10]:
                    try:
                        # Try common date formats
                        for fmt in ["%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%m/%d/%Y", "%d/%m/%Y"]:
                            try:
                                datetime.strptime(val[:10] if len(val) > 10 else val, fmt)
                                valid_dates += 1
                                break
                            except:
                                continue
                    except:
                        pass
                
                if valid_dates < len(sample_values) * 0.5:
                    warnings.append(f"Column '{col}' may have inconsistent date formats")
    
    tableau_ready = len(issues) == 0
    
    return {
        "valid": structure["valid"],
        "tableau_ready": tableau_ready,
        "file_path": str(csv_path),
        "row_count": structure["row_count"],
        "column_count": structure["column_count"],
        "headers": headers,
        "required_columns_present": not bool(required_columns) or all(col in headers for col in required_columns or []),
        "issues": issues if issues else ["No critical issues"],
        "warnings": warnings if warnings else ["No warnings"],
        "recommendations": [
            "✅ File is ready for Tableau" if tableau_ready else "❌ Fix issues before importing to Tableau",
            "Consider using .hyper format for large datasets (>1M rows)" if structure["row_count"] > 1000000 else None,
            "Ensure data source refresh schedule is configured" if tableau_ready else None
        ]
    }


def validate_for_looker(csv_path: Path) -> Dict[str, Any]:
    """
    Validate CSV is ready for Looker/BigQuery
    Checks:
    - BigQuery-compatible column names
    - No reserved keywords as column names
    - Proper data types for BigQuery
    """
    if not csv_path.exists():
        return {
            "valid": False,
            "looker_ready": False,
            "issues": [f"File not found: {csv_path}"]
        }
    
    structure = validate_csv_structure(csv_path)
    
    if not structure["valid"]:
        return {
            "valid": False,
            "looker_ready": False,
            "issues": structure["issues"]
        }
    
    issues = []
    warnings = []
    
    # BigQuery reserved keywords
    RESERVED_KEYWORDS = [
        "ALL", "AND", "ANY", "ARRAY", "AS", "ASC", "ASSERT_ROWS_MODIFIED",
        "AT", "BETWEEN", "BY", "CASE", "CAST", "COLLATE", "CONTAINS",
        "CREATE", "CROSS", "CUBE", "CURRENT", "DEFAULT", "DEFINE", "DESC",
        "DISTINCT", "ELSE", "END", "ENUM", "ESCAPE", "EXCEPT", "EXCLUDE",
        "EXISTS", "EXTRACT", "FALSE", "FETCH", "FOLLOWING", "FOR", "FROM",
        "FULL", "GROUP", "GROUPING", "GROUPS", "HASH", "HAVING", "IF",
        "IGNORE", "IN", "INNER", "INTERSECT", "INTERVAL", "INTO", "IS",
        "JOIN", "LATERAL", "LEFT", "LIKE", "LIMIT", "LOOKUP", "MERGE",
        "NATURAL", "NEW", "NO", "NOT", "NULL", "NULLS", "OF", "ON", "OR",
        "ORDER", "OUTER", "OVER", "PARTITION", "PRECEDING", "PROTO", "RANGE",
        "RECURSIVE", "RESPECT", "RIGHT", "ROLLUP", "ROWS", "SELECT", "SET",
        "SOME", "STRUCT", "TABLESAMPLE", "THEN", "TO", "TREAT", "TRUE",
        "UNBOUNDED", "UNION", "UNNEST", "USING", "WHEN", "WHERE", "WINDOW", "WITH"
    ]
    
    headers = structure["headers"]
    
    for header in headers:
        # Check for reserved keywords
        if header.upper() in RESERVED_KEYWORDS:
            issues.append(f"Column '{header}' is a BigQuery reserved keyword - wrap in backticks or rename")
        
        # Check BigQuery naming rules
        if not header[0].isalpha() and header[0] != "_":
            issues.append(f"Column '{header}' must start with a letter or underscore for BigQuery")
        
        if not all(c.isalnum() or c == "_" for c in header):
            warnings.append(f"Column '{header}' contains non-alphanumeric characters - may need escaping in BigQuery")
        
        # Check column length (BigQuery limit is 300 chars)
        if len(header) > 300:
            issues.append(f"Column '{header}' exceeds BigQuery column name limit (300 characters)")
    
    looker_ready = len(issues) == 0
    
    return {
        "valid": structure["valid"],
        "looker_ready": looker_ready,
        "bigquery_compatible": looker_ready,
        "file_path": str(csv_path),
        "row_count": structure["row_count"],
        "column_count": structure["column_count"],
        "headers": headers,
        "issues": issues if issues else ["No critical issues"],
        "warnings": warnings if warnings else ["No warnings"],
        "recommendations": [
            "✅ File is ready for Looker/BigQuery" if looker_ready else "❌ Fix issues before importing",
            "Use BigQuery load job for large files (>10GB)",
            "Configure partitioning for date/timestamp columns in BigQuery",
            "Set up LookML model after data is loaded to BigQuery"
        ]
    }


# ============================================================================
# CROSS-SYSTEM VALIDATION
# ============================================================================

def compare_datasets(
    dataset1: List[Dict],
    dataset2: List[Dict],
    key_column: str,
    dataset1_name: str = "Dataset 1",
    dataset2_name: str = "Dataset 2"
) -> Dict[str, Any]:
    """
    Compare two datasets to find discrepancies
    Useful for validating data sync between systems (e.g., Jira ↔ ServiceNow)
    """
    if not dataset1 or not dataset2:
        return {
            "valid": False,
            "message": "One or both datasets are empty"
        }
    
    # Extract keys
    keys1 = set(row.get(key_column) for row in dataset1 if row.get(key_column))
    keys2 = set(row.get(key_column) for row in dataset2 if row.get(key_column))
    
    # Find differences
    missing_in_dataset2 = keys1 - keys2
    missing_in_dataset1 = keys2 - keys1
    common_keys = keys1 & keys2
    
    # Calculate sync percentage
    total_unique = len(keys1 | keys2)
    sync_percentage = (len(common_keys) / total_unique * 100) if total_unique > 0 else 0
    
    # Build lookups for common keys
    lookup1 = {row[key_column]: row for row in dataset1 if row.get(key_column) in common_keys}
    lookup2 = {row[key_column]: row for row in dataset2 if row.get(key_column) in common_keys}
    
    # Compare values for common keys
    value_mismatches = []
    for key in list(common_keys)[:100]:  # Limit to first 100 for performance
        row1 = lookup1.get(key)
        row2 = lookup2.get(key)
        
        if row1 and row2:
            # Compare common columns
            common_cols = set(row1.keys()) & set(row2.keys())
            for col in common_cols:
                if col != key_column:
                    val1 = str(row1.get(col, "")).strip()
                    val2 = str(row2.get(col, "")).strip()
                    if val1 != val2:
                        value_mismatches.append({
                            "key": key,
                            "column": col,
                            f"{dataset1_name}_value": val1,
                            f"{dataset2_name}_value": val2
                        })
    
    # Determine sync status
    is_synced = sync_percentage >= 95 and len(value_mismatches) < 10
    
    return {
        "valid": is_synced,
        "sync_percentage": round(sync_percentage, 1),
        "total_records": {
            dataset1_name: len(dataset1),
            dataset2_name: len(dataset2),
            "unique_total": total_unique,
            "common": len(common_keys)
        },
        "missing_records": {
            f"in_{dataset2_name}": list(missing_in_dataset2)[:50],
            f"in_{dataset1_name}": list(missing_in_dataset1)[:50],
            f"total_missing_in_{dataset2_name}": len(missing_in_dataset2),
            f"total_missing_in_{dataset1_name}": len(missing_in_dataset1)
        },
        "value_mismatches": {
            "count": len(value_mismatches),
            "examples": value_mismatches[:20]
        },
        "sync_status": "✅ Systems in sync" if is_synced else f"⚠️  Sync issues detected ({100-sync_percentage:.1f}% discrepancy)",
        "key_column": key_column
    }


# ============================================================================
# REPORTING
# ============================================================================

def generate_validation_report(validations: Dict[str, Any], output_format: str = "markdown") -> str:
    """Generate a comprehensive validation report"""
    
    if output_format == "markdown":
        report_lines = [
            "# 📋 Data Validation Report",
            f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "",
            "---",
            ""
        ]
        
        # Overall summary
        if "data_quality_score" in validations:
            dq = validations["data_quality_score"]
            report_lines.extend([
                "## 📊 Overall Data Quality",
                "",
                f"**Score:** {dq['score']}/100 ({dq['grade']})",
                f"**Total Rows:** {dq['total_rows']:,}",
                f"**Total Columns:** {dq['total_columns']}",
                "",
                "### Component Scores",
                f"- **Completeness:** {dq['component_scores']['completeness']}/100",
                f"- **Consistency:** {dq['component_scores']['consistency']}/100",
                f"- **Uniqueness:** {dq['component_scores']['uniqueness']}/100",
                f"- **Validity:** {dq['component_scores']['validity']}/100",
                "",
                "---",
                ""
            ])
        
        # CSV Structure
        if "csv_structure" in validations:
            csv = validations["csv_structure"]
            report_lines.extend([
                "## 📄 File Structure",
                "",
                f"**Status:** {'✅ Valid' if csv['valid'] else '❌ Invalid'}",
                f"**Rows:** {csv['row_count']:,}",
                f"**Columns:** {csv['column_count']}",
                f"**Empty Cells:** {csv['empty_cells']:,} ({csv['empty_cell_percentage']}%)",
                f"**Checksum:** `{csv['checksum']}`",
                "",
                "**Issues:**"
            ])
            for issue in csv["issues"]:
                report_lines.append(f"- {issue}")
            report_lines.extend(["", "---", ""])
        
        # Platform Readiness
        if "tableau_validation" in validations:
            tb = validations["tableau_validation"]
            report_lines.extend([
                "## 📊 Tableau Readiness",
                "",
                f"**Status:** {'✅ Ready' if tb['tableau_ready'] else '❌ Not Ready'}",
                "",
                "**Issues:**"
            ])
            for issue in tb["issues"]:
                report_lines.append(f"- {issue}")
            
            if tb.get("warnings"):
                report_lines.append("")
                report_lines.append("**Warnings:**")
                for warning in tb["warnings"]:
                    report_lines.append(f"- ⚠️  {warning}")
            
            report_lines.extend(["", "---", ""])
        
        if "looker_validation" in validations:
            lk = validations["looker_validation"]
            report_lines.extend([
                "## 🔍 Looker/BigQuery Readiness",
                "",
                f"**Status:** {'✅ Ready' if lk['looker_ready'] else '❌ Not Ready'}",
                "",
                "**Issues:**"
            ])
            for issue in lk["issues"]:
                report_lines.append(f"- {issue}")
            
            report_lines.extend(["", "---", ""])
        
        # Recommendations
        report_lines.extend([
            "## 💡 Recommendations",
            ""
        ])
        
        all_recommendations = []
        for key, val in validations.items():
            if isinstance(val, dict) and "recommendations" in val:
                all_recommendations.extend([r for r in val["recommendations"] if r])
        
        for rec in set(all_recommendations):
            report_lines.append(f"- {rec}")
        
        return "\n".join(report_lines)
    
    else:  # JSON format
        return json.dumps(validations, indent=2, default=str)


# ============================================================================
# MCP TOOL HANDLERS
# ============================================================================

@app.list_tools()
async def list_tools() -> list[Tool]:
    """List available validation tools"""
    return [
        Tool(
            name="validate_csv_file",
            description="Comprehensive CSV file validation including structure, data types, completeness, and quality scoring. Returns detailed validation report with 0-100 quality score.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Absolute path to CSV file to validate"
                    },
                    "required_fields": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of required field names (optional)"
                    },
                    "unique_key_columns": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Column names that should form a unique key (optional)"
                    }
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="validate_tableau_readiness",
            description="Validate CSV file is ready for Tableau import. Checks column headers, data formats, required columns, and Tableau compatibility.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Absolute path to CSV file"
                    },
                    "required_columns": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of required column names for your Tableau dashboard (optional)"
                    }
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="validate_looker_readiness",
            description="Validate CSV file is ready for Looker/BigQuery import. Checks BigQuery column naming rules, reserved keywords, and format compatibility.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Absolute path to CSV file"
                    }
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="compare_two_datasets",
            description="Compare two CSV files or datasets to find discrepancies. Useful for validating data sync between systems (e.g., Jira ↔ ServiceNow). Returns missing records and value mismatches.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path_1": {
                        "type": "string",
                        "description": "Path to first CSV file"
                    },
                    "file_path_2": {
                        "type": "string",
                        "description": "Path to second CSV file"
                    },
                    "key_column": {
                        "type": "string",
                        "description": "Column name to use as unique key for comparison (e.g., 'ticket_key', 'id')"
                    },
                    "dataset1_name": {
                        "type": "string",
                        "description": "Friendly name for first dataset (default: 'Dataset 1')"
                    },
                    "dataset2_name": {
                        "type": "string",
                        "description": "Friendly name for second dataset (default: 'Dataset 2')"
                    }
                },
                "required": ["file_path_1", "file_path_2", "key_column"]
            }
        ),
        Tool(
            name="generate_full_validation_report",
            description="Generate comprehensive validation report for a CSV file including all checks: data quality, Tableau readiness, Looker readiness, and detailed analysis. Saves report to ~/Desktop/Validation Reports.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to CSV file to validate"
                    },
                    "required_fields": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Required field names (optional)"
                    },
                    "tableau_required_columns": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Required columns for Tableau (optional)"
                    },
                    "save_report": {
                        "type": "boolean",
                        "description": "Save report to file (default: true)"
                    }
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="check_data_freshness",
            description="Check if a CSV file has been recently updated and validate it's not stale. Useful for ensuring data refreshes are working.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to CSV file"
                    },
                    "max_age_hours": {
                        "type": "integer",
                        "description": "Maximum age in hours before file is considered stale (default: 24)"
                    }
                },
                "required": ["file_path"]
            }
        )
    ]


@app.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    """Handle tool calls"""
    
    try:
        if name == "validate_csv_file":
            file_path = Path(arguments["file_path"])
            required_fields = arguments.get("required_fields", [])
            unique_key_columns = arguments.get("unique_key_columns")
            
            if not file_path.exists():
                return [TextContent(
                    type="text",
                    text=json.dumps({"error": f"File not found: {file_path}"}, indent=2)
                )]
            
            # Run validations
            structure = validate_csv_structure(file_path)
            
            # Load data
            data = []
            with open(file_path, 'r', encoding='utf-8', newline='') as f:
                reader = csv.DictReader(f)
                data = list(reader)
            
            # Build validation rules
            validation_rules = {}
            if required_fields:
                validation_rules["required_fields"] = required_fields
            if unique_key_columns:
                validation_rules["unique_keys"] = unique_key_columns
            
            # Calculate quality score
            quality_score = calculate_data_quality_score(data, validation_rules)
            
            # Check duplicates
            duplicate_check = detect_duplicates(data, unique_key_columns)
            
            result = {
                "success": True,
                "file": str(file_path),
                "file_size_kb": round(file_path.stat().st_size / 1024, 2),
                "structure_validation": structure,
                "data_quality_score": quality_score,
                "duplicate_check": duplicate_check,
                "timestamp": datetime.now().isoformat()
            }
            
            return [TextContent(type="text", text=json.dumps(result, indent=2))]
        
        elif name == "validate_tableau_readiness":
            file_path = Path(arguments["file_path"])
            required_columns = arguments.get("required_columns")
            
            validation = validate_for_tableau(file_path, required_columns)
            
            return [TextContent(type="text", text=json.dumps(validation, indent=2))]
        
        elif name == "validate_looker_readiness":
            file_path = Path(arguments["file_path"])
            
            validation = validate_for_looker(file_path)
            
            return [TextContent(type="text", text=json.dumps(validation, indent=2))]
        
        elif name == "compare_two_datasets":
            file1 = Path(arguments["file_path_1"])
            file2 = Path(arguments["file_path_2"])
            key_column = arguments["key_column"]
            dataset1_name = arguments.get("dataset1_name", "Dataset 1")
            dataset2_name = arguments.get("dataset2_name", "Dataset 2")
            
            # Load both datasets
            data1 = []
            with open(file1, 'r', encoding='utf-8', newline='') as f:
                reader = csv.DictReader(f)
                data1 = list(reader)
            
            data2 = []
            with open(file2, 'r', encoding='utf-8', newline='') as f:
                reader = csv.DictReader(f)
                data2 = list(reader)
            
            comparison = compare_datasets(data1, data2, key_column, dataset1_name, dataset2_name)
            
            return [TextContent(type="text", text=json.dumps(comparison, indent=2))]
        
        elif name == "generate_full_validation_report":
            file_path = Path(arguments["file_path"])
            required_fields = arguments.get("required_fields", [])
            tableau_columns = arguments.get("tableau_required_columns")
            save_report = arguments.get("save_report", True)
            
            if not file_path.exists():
                return [TextContent(
                    type="text",
                    text=json.dumps({"error": f"File not found: {file_path}"}, indent=2)
                )]
            
            # Run all validations
            validations = {}
            
            # CSV Structure
            validations["csv_structure"] = validate_csv_structure(file_path)
            
            # Load data
            data = []
            with open(file_path, 'r', encoding='utf-8', newline='') as f:
                reader = csv.DictReader(f)
                data = list(reader)
            
            # Data Quality Score
            validation_rules = {}
            if required_fields:
                validation_rules["required_fields"] = required_fields
            
            validations["data_quality_score"] = calculate_data_quality_score(data, validation_rules)
            
            # Platform Validations
            validations["tableau_validation"] = validate_for_tableau(file_path, tableau_columns)
            validations["looker_validation"] = validate_for_looker(file_path)
            
            # Generate report
            report_md = generate_validation_report(validations, "markdown")
            
            # Save report if requested
            report_file = None
            if save_report:
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                filename = file_path.stem
                report_file = VALIDATION_REPORTS_DIR / f"{filename}_validation_{timestamp}.md"
                
                with open(report_file, 'w', encoding='utf-8') as f:
                    f.write(report_md)
            
            result = {
                "success": True,
                "file_validated": str(file_path),
                "validation_summary": validations,
                "report_markdown": report_md,
                "report_saved_to": str(report_file) if report_file else None
            }
            
            return [TextContent(type="text", text=json.dumps(result, indent=2))]
        
        elif name == "check_data_freshness":
            file_path = Path(arguments["file_path"])
            max_age_hours = arguments.get("max_age_hours", 24)
            
            if not file_path.exists():
                return [TextContent(
                    type="text",
                    text=json.dumps({"error": f"File not found: {file_path}"}, indent=2)
                )]
            
            # Get file modification time
            mod_time = datetime.fromtimestamp(file_path.stat().st_mtime)
            age = datetime.now() - mod_time
            age_hours = age.total_seconds() / 3600
            
            is_fresh = age_hours <= max_age_hours
            
            result = {
                "success": True,
                "file": str(file_path),
                "last_modified": mod_time.isoformat(),
                "age_hours": round(age_hours, 1),
                "max_age_hours": max_age_hours,
                "is_fresh": is_fresh,
                "status": "✅ File is fresh" if is_fresh else f"⚠️  File is stale ({age_hours:.1f} hours old)",
                "recommendation": "File is up to date" if is_fresh else "Consider refreshing the data source"
            }
            
            return [TextContent(type="text", text=json.dumps(result, indent=2))]
        
        else:
            return [TextContent(
                type="text",
                text=json.dumps({"error": f"Unknown tool: {name}"}, indent=2)
            )]
    
    except Exception as e:
        return [TextContent(
            type="text",
            text=json.dumps({"success": False, "error": str(e)}, indent=2)
        )]


async def main():
    """Run the MCP server"""
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"Server error: {e}", file=sys.stderr)
        sys.exit(1)
