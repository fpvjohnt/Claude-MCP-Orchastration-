#!/usr/bin/env python3
"""
Validation Utilities for MCP Data Integrity

Provides shared validation functions used across JiraPull, Tableau, and other MCPs
to ensure 100% data accuracy and prevent hallucinations.
"""

import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from collections import Counter


class DataValidationError(Exception):
    """Raised when data validation fails"""
    pass


def calculate_checksum(data: List[Dict]) -> str:
    """Calculate MD5 checksum of data for integrity verification"""
    if not data:
        return "empty"
    
    # Sort keys for consistent ordering
    sorted_data = json.dumps(data, sort_keys=True, default=str)
    return hashlib.md5(sorted_data.encode()).hexdigest()


def calculate_file_checksum(file_path: Path) -> str:
    """Calculate MD5 checksum of a file"""
    hash_md5 = hashlib.md5()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            hash_md5.update(chunk)
    return hash_md5.hexdigest()


def validate_row_count(expected: int, actual: int, tolerance: int = 0) -> Dict[str, Any]:
    """
    Validate that row counts match within tolerance.
    
    Args:
        expected: Expected number of rows
        actual: Actual number of rows
        tolerance: Allowed difference (default 0 for exact match)
        
    Returns:
        Validation result with success status and details
    """
    diff = abs(expected - actual)
    is_valid = diff <= tolerance
    
    return {
        "valid": is_valid,
        "expected_rows": expected,
        "actual_rows": actual,
        "difference": diff,
        "tolerance": tolerance,
        "message": "Row count matches" if is_valid else f"Row count mismatch: expected {expected}, got {actual}"
    }


def validate_csv_integrity(csv_path: Path) -> Dict[str, Any]:
    """
    Validate CSV file integrity - checks for encoding issues, malformed rows, etc.
    
    Args:
        csv_path: Path to CSV file
        
    Returns:
        Validation result with details about any issues found
    """
    issues = []
    row_count = 0
    column_count = None
    empty_cells = 0
    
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
                
                # Count empty cells
                empty_cells += sum(1 for cell in row if not cell.strip())
                
    except UnicodeDecodeError as e:
        return {
            "valid": False,
            "issues": [f"Encoding error: {str(e)}"],
            "row_count": row_count
        }
    except Exception as e:
        return {
            "valid": False,
            "issues": [f"Error reading CSV: {str(e)}"],
            "row_count": row_count
        }
    
    return {
        "valid": len(issues) == 0,
        "row_count": row_count,
        "column_count": column_count,
        "headers": headers,
        "empty_cells": empty_cells,
        "issues": issues if issues else ["No issues found"],
        "checksum": calculate_file_checksum(csv_path)
    }


def reconcile_jira_export(
    source_count: int,
    exported_data: List[Dict],
    csv_path: Path
) -> Dict[str, Any]:
    """
    Reconcile Jira export to ensure numbers match exactly.
    
    This is critical for validation - ensures no data is lost or hallucinated.
    
    Args:
        source_count: Number of tickets returned from Jira API
        exported_data: List of ticket dictionaries that were processed
        csv_path: Path to the exported CSV file
        
    Returns:
        Complete reconciliation report
    """
    result = {
        "timestamp": datetime.now().isoformat(),
        "reconciliation_passed": True,
        "source_count": source_count,
        "processed_count": len(exported_data),
        "issues": []
    }
    
    # Validate source to processed count
    if source_count != len(exported_data):
        result["reconciliation_passed"] = False
        result["issues"].append(
            f"Data loss detected: Source had {source_count} tickets, but only {len(exported_data)} were processed"
        )
    
    # Validate CSV if it exists
    if csv_path.exists():
        csv_validation = validate_csv_integrity(csv_path)
        result["csv_validation"] = csv_validation
        result["csv_row_count"] = csv_validation["row_count"]
        
        # Check CSV matches processed data
        if csv_validation["row_count"] != len(exported_data):
            result["reconciliation_passed"] = False
            result["issues"].append(
                f"CSV mismatch: Processed {len(exported_data)} tickets, but CSV has {csv_validation['row_count']} rows"
            )
        
        if not csv_validation["valid"]:
            result["reconciliation_passed"] = False
            result["issues"].extend(csv_validation["issues"])
    else:
        result["reconciliation_passed"] = False
        result["issues"].append(f"CSV file not found: {csv_path}")
    
    # Calculate data checksum
    result["data_checksum"] = calculate_checksum(exported_data)
    
    # Summary statistics for validation
    if exported_data:
        status_counts = Counter([t.get('status', 'Unknown') for t in exported_data])
        result["status_breakdown"] = dict(status_counts)
        result["total_with_store_numbers"] = sum(1 for t in exported_data if t.get('store_number'))
    
    if not result["issues"]:
        result["issues"] = ["All validations passed"]
    
    return result


def validate_numeric_field(
    field_name: str,
    data: List[Dict],
    expected_sum: Optional[float] = None
) -> Dict[str, Any]:
    """
    Validate numeric fields in data to prevent calculation errors.
    
    Args:
        field_name: Name of the numeric field to validate
        data: List of data dictionaries
        expected_sum: Optional expected sum for reconciliation
        
    Returns:
        Validation result with statistics
    """
    values = []
    non_numeric = 0
    null_count = 0
    
    for item in data:
        val = item.get(field_name)
        if val is None or val == '':
            null_count += 1
        else:
            try:
                values.append(float(val))
            except (ValueError, TypeError):
                non_numeric += 1
    
    result = {
        "field_name": field_name,
        "total_records": len(data),
        "numeric_values": len(values),
        "null_count": null_count,
        "non_numeric_count": non_numeric,
        "valid": non_numeric == 0
    }
    
    if values:
        result["sum"] = sum(values)
        result["min"] = min(values)
        result["max"] = max(values)
        result["avg"] = sum(values) / len(values)
        
        if expected_sum is not None:
            result["expected_sum"] = expected_sum
            result["sum_matches"] = abs(result["sum"] - expected_sum) < 0.01
            if not result["sum_matches"]:
                result["valid"] = False
                result["sum_difference"] = result["sum"] - expected_sum
    
    return result


def create_validation_report(
    source_name: str,
    operation: str,
    validations: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Create a comprehensive validation report for audit trail.
    
    Args:
        source_name: Name of the data source (e.g., "Jira", "Tableau")
        operation: Type of operation performed
        validations: List of individual validation results
        
    Returns:
        Complete validation report
    """
    all_passed = all(v.get("valid", v.get("reconciliation_passed", True)) for v in validations)
    
    return {
        "report_id": hashlib.md5(f"{source_name}{operation}{datetime.now().isoformat()}".encode()).hexdigest()[:12],
        "timestamp": datetime.now().isoformat(),
        "source": source_name,
        "operation": operation,
        "overall_status": "PASSED" if all_passed else "FAILED",
        "validations_run": len(validations),
        "validations_passed": sum(1 for v in validations if v.get("valid", v.get("reconciliation_passed", True))),
        "details": validations
    }


def validate_sql_result_count(
    sql_query: str,
    expected_count: int,
    actual_count: int,
    source_description: str
) -> Dict[str, Any]:
    """
    Validate SQL query results match expected count from source.
    
    Critical for preventing hallucinated data in Tableau visualizations.
    
    Args:
        sql_query: The SQL query executed
        expected_count: Expected number of rows based on source
        actual_count: Actual rows returned
        source_description: Description of the data source
        
    Returns:
        Validation result
    """
    is_valid = expected_count == actual_count
    
    return {
        "valid": is_valid,
        "source": source_description,
        "expected_count": expected_count,
        "actual_count": actual_count,
        "query_preview": sql_query[:200] + "..." if len(sql_query) > 200 else sql_query,
        "timestamp": datetime.now().isoformat(),
        "message": "SQL result count matches source" if is_valid else f"MISMATCH: Expected {expected_count} rows, SQL returned {actual_count}"
    }


# Constants for default paths
JIRA_WEEKLY_PULL_FOLDER = Path.home() / "Desktop" / "Jira Weekly Pull"


def get_jira_export_path(filename: Optional[str] = None) -> Path:
    """
    Get the standard Jira export path, creating directory if needed.
    
    Args:
        filename: Optional specific filename, otherwise generates timestamped name
        
    Returns:
        Full path for the export file
    """
    JIRA_WEEKLY_PULL_FOLDER.mkdir(exist_ok=True)
    
    if filename:
        return JIRA_WEEKLY_PULL_FOLDER / filename
    
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    return JIRA_WEEKLY_PULL_FOLDER / f'jira_tickets_{timestamp}.csv'


def validate_for_tableau(
    csv_path: Path,
    required_columns: List[str]
) -> Dict[str, Any]:
    """
    Validate CSV data is ready for Tableau consumption.
    
    Args:
        csv_path: Path to CSV file
        required_columns: List of column names required for visualization
        
    Returns:
        Validation result for Tableau readiness
    """
    result = {
        "valid": True,
        "issues": [],
        "file_path": str(csv_path),
        "tableau_ready": True
    }
    
    if not csv_path.exists():
        result["valid"] = False
        result["tableau_ready"] = False
        result["issues"].append(f"File not found: {csv_path}")
        return result
    
    csv_validation = validate_csv_integrity(csv_path)
    result["csv_validation"] = csv_validation
    
    if not csv_validation["valid"]:
        result["valid"] = False
        result["tableau_ready"] = False
        result["issues"].extend(csv_validation["issues"])
        return result
    
    # Check for required columns
    headers = csv_validation.get("headers", [])
    missing_columns = [col for col in required_columns if col not in headers]
    
    if missing_columns:
        result["valid"] = False
        result["tableau_ready"] = False
        result["issues"].append(f"Missing required columns: {missing_columns}")
    
    result["row_count"] = csv_validation["row_count"]
    result["available_columns"] = headers
    
    return result


# ============================================================================
# ENHANCED VALIDATION FUNCTIONS
# ============================================================================

def validate_required_fields(tickets: List[Dict]) -> Dict[str, Any]:
    """
    Ensure critical fields are not empty.
    
    Args:
        tickets: List of ticket dictionaries
        
    Returns:
        Validation result with issues found
    """
    issues = []
    
    for ticket in tickets:
        ticket_key = ticket.get('ticket_key', 'UNKNOWN')
        
        # Status is always required
        if not ticket.get('status'):
            issues.append(f"{ticket_key}: Missing status")
        
        # Active tickets should have assignees
        status = ticket.get('status', '')
        if status in ['In Progress', 'In Review', 'Ready'] and not ticket.get('assignee'):
            issues.append(f"{ticket_key}: Active ticket ({status}) without assignee")
        
        # Summary should not be empty
        if not ticket.get('summary'):
            issues.append(f"{ticket_key}: Missing summary")
    
    return {
        "valid": len(issues) == 0,
        "total_tickets": len(tickets),
        "issues_found": len(issues),
        "issues": issues[:20] if issues else ["All required fields present"],  # Limit to first 20
        "validation_type": "required_fields"
    }


def validate_store_numbers(tickets: List[Dict]) -> Dict[str, Any]:
    """
    Validate store number format and range.
    
    Args:
        tickets: List of ticket dictionaries
        
    Returns:
        Validation result with invalid store numbers
    """
    invalid = []
    valid_count = 0
    empty_count = 0
    
    for ticket in tickets:
        ticket_key = ticket.get('ticket_key', 'UNKNOWN')
        store = ticket.get('store_number', '').strip()
        
        if not store:
            empty_count += 1
            continue
        
        try:
            num = int(store)
            if not (1 <= num <= 9999):
                invalid.append(f"{ticket_key}: Store {store} out of range (1-9999)")
            else:
                valid_count += 1
        except ValueError:
            invalid.append(f"{ticket_key}: Invalid store format '{store}'")
    
    return {
        "valid": len(invalid) == 0,
        "total_tickets": len(tickets),
        "valid_stores": valid_count,
        "empty_stores": empty_count,
        "invalid_stores": len(invalid),
        "issues": invalid[:20] if invalid else ["All store numbers valid"],
        "validation_type": "store_numbers"
    }


def validate_timestamps(tickets: List[Dict]) -> Dict[str, Any]:
    """
    Ensure dates are valid and logical.
    
    Args:
        tickets: List of ticket dictionaries
        
    Returns:
        Validation result with date issues
    """
    issues = []
    
    for ticket in tickets:
        ticket_key = ticket.get('ticket_key', 'UNKNOWN')
        
        try:
            created_str = ticket.get('created', '')
            updated_str = ticket.get('updated', '')
            
            if not created_str or not updated_str:
                continue
            
            # Parse timestamps
            created = datetime.fromisoformat(created_str.replace('Z', '+00:00').replace('+0000', '+00:00'))
            updated = datetime.fromisoformat(updated_str.replace('Z', '+00:00').replace('+0000', '+00:00'))
            
            # Updated should be >= created
            if updated < created:
                issues.append(f"{ticket_key}: Updated ({updated_str}) before created ({created_str})")
            
            # Check resolution date if present
            if ticket.get('resolution_date'):
                resolved_str = ticket['resolution_date']
                resolved = datetime.fromisoformat(resolved_str.replace('Z', '+00:00').replace('+0000', '+00:00'))
                
                if resolved < created:
                    issues.append(f"{ticket_key}: Resolved before created")
                    
        except (ValueError, AttributeError) as e:
            issues.append(f"{ticket_key}: Invalid date format - {str(e)}")
    
    return {
        "valid": len(issues) == 0,
        "total_tickets": len(tickets),
        "issues_found": len(issues),
        "issues": issues[:20] if issues else ["All timestamps valid"],
        "validation_type": "timestamps"
    }


def detect_duplicates(tickets: List[Dict]) -> Dict[str, Any]:
    """
    Find duplicate ticket keys.
    
    Args:
        tickets: List of ticket dictionaries
        
    Returns:
        Validation result with duplicates found
    """
    keys = [t.get('ticket_key', '') for t in tickets if t.get('ticket_key')]
    key_counts = Counter(keys)
    duplicates = [k for k, count in key_counts.items() if count > 1]
    
    return {
        "valid": len(duplicates) == 0,
        "total_tickets": len(tickets),
        "unique_keys": len(key_counts),
        "duplicate_keys": duplicates,
        "duplicate_count": len(duplicates),
        "message": f"Found {len(duplicates)} duplicate keys" if duplicates else "No duplicates found",
        "validation_type": "duplicates"
    }


def calculate_data_quality_score(tickets: List[Dict]) -> Dict[str, Any]:
    """
    Calculate overall data quality score (0-100) based on multiple validations.
    
    Args:
        tickets: List of ticket dictionaries
        
    Returns:
        Comprehensive data quality report with score
    """
    if not tickets:
        return {
            "score": 0,
            "grade": "F",
            "message": "No tickets to validate"
        }
    
    # Run all validations
    validations = {
        "required_fields": validate_required_fields(tickets),
        "store_numbers": validate_store_numbers(tickets),
        "timestamps": validate_timestamps(tickets),
        "duplicates": detect_duplicates(tickets)
    }
    
    # Calculate score (each validation worth 25 points)
    score = 0
    
    # Required fields (25 points)
    req_fields = validations["required_fields"]
    if req_fields["issues_found"] == 0:
        score += 25
    else:
        # Partial credit
        error_rate = req_fields["issues_found"] / req_fields["total_tickets"]
        score += max(0, 25 * (1 - error_rate))
    
    # Store numbers (25 points)
    stores = validations["store_numbers"]
    if stores["invalid_stores"] == 0:
        score += 25
    else:
        # Partial credit
        if stores["valid_stores"] + stores["invalid_stores"] > 0:
            valid_rate = stores["valid_stores"] / (stores["valid_stores"] + stores["invalid_stores"])
            score += 25 * valid_rate
    
    # Timestamps (25 points)
    timestamps = validations["timestamps"]
    if timestamps["issues_found"] == 0:
        score += 25
    else:
        error_rate = timestamps["issues_found"] / timestamps["total_tickets"]
        score += max(0, 25 * (1 - error_rate))
    
    # Duplicates (25 points)
    if validations["duplicates"]["valid"]:
        score += 25
    
    # Determine grade
    if score >= 95:
        grade = "A+"
    elif score >= 90:
        grade = "A"
    elif score >= 85:
        grade = "B+"
    elif score >= 80:
        grade = "B"
    elif score >= 75:
        grade = "C+"
    elif score >= 70:
        grade = "C"
    elif score >= 60:
        grade = "D"
    else:
        grade = "F"
    
    # Summary
    total_issues = sum([
        req_fields["issues_found"],
        stores["invalid_stores"],
        timestamps["issues_found"],
        validations["duplicates"]["duplicate_count"]
    ])
    
    return {
        "score": round(score, 1),
        "grade": grade,
        "total_tickets": len(tickets),
        "total_issues": total_issues,
        "validations": validations,
        "summary": {
            "required_fields": "✅ PASS" if req_fields["valid"] else f"❌ FAIL ({req_fields['issues_found']} issues)",
            "store_numbers": "✅ PASS" if stores["valid"] else f"❌ FAIL ({stores['invalid_stores']} invalid)",
            "timestamps": "✅ PASS" if timestamps["valid"] else f"❌ FAIL ({timestamps['issues_found']} issues)",
            "duplicates": "✅ PASS" if validations["duplicates"]["valid"] else f"❌ FAIL ({validations['duplicates']['duplicate_count']} duplicates)"
        },
        "message": f"Data quality score: {round(score, 1)}/100 ({grade})"
    }


def generate_weekly_summary(tickets: List[Dict]) -> Dict[str, Any]:
    """
    Generate comprehensive weekly summary report with key metrics and insights.
    
    Args:
        tickets: List of ticket dictionaries
        
    Returns:
        Weekly summary report with markdown content
    """
    if not tickets:
        return {
            "success": False,
            "message": "No tickets to summarize"
        }
    
    # Status breakdown
    status_counts = Counter([t.get('status', 'Unknown') for t in tickets])
    
    # Store analysis
    store_counts = Counter([t.get('store_number') for t in tickets if t.get('store_number')])
    top_stores = store_counts.most_common(10)
    
    # Assignee workload
    assignee_counts = Counter([t.get('assignee', 'Unassigned') for t in tickets if t.get('assignee')])
    
    # Priority breakdown
    priority_counts = Counter([t.get('priority', 'None') for t in tickets])
    
    # Date analysis
    now = datetime.now()
    week_ago = now - timedelta(days=7)
    
    new_this_week = []
    updated_this_week = []
    
    for ticket in tickets:
        try:
            created = datetime.fromisoformat(ticket['created'].replace('Z', '+00:00').replace('+0000', '+00:00'))
            if created >= week_ago:
                new_this_week.append(ticket)
            
            updated = datetime.fromisoformat(ticket['updated'].replace('Z', '+00:00').replace('+0000', '+00:00'))
            if updated >= week_ago:
                updated_this_week.append(ticket)
        except:
            pass
    
    # Tickets without store numbers
    no_store = [t for t in tickets if not t.get('store_number')]
    
    # Blocked tickets
    blocked = [t for t in tickets if t.get('blocked_status')]
    
    # Generate markdown report
    report_lines = [
        "# 📊 Jira Weekly Summary Report",
        f"**Generated:** {now.strftime('%Y-%m-%d %H:%M:%S')}",
        f"**Total Tickets:** {len(tickets)}",
        "",
        "---",
        "",
        "## 📈 Key Metrics",
        "",
        f"- **New This Week:** {len(new_this_week)} tickets",
        f"- **Updated This Week:** {len(updated_this_week)} tickets",
        f"- **Blocked:** {len(blocked)} tickets",
        f"- **Missing Store Numbers:** {len(no_store)} tickets ({len(no_store)/len(tickets)*100:.1f}%)",
        "",
        "---",
        "",
        "## 📊 Status Breakdown",
        ""
    ]
    
    for status, count in sorted(status_counts.items(), key=lambda x: x[1], reverse=True):
        percentage = (count / len(tickets)) * 100
        report_lines.append(f"- **{status}:** {count} ({percentage:.1f}%)")
    
    report_lines.extend([
        "",
        "---",
        "",
        "## 🏪 Top 10 Stores by Ticket Volume",
        ""
    ])
    
    if top_stores:
        for i, (store, count) in enumerate(top_stores, 1):
            report_lines.append(f"{i}. **Store {store}:** {count} tickets")
    else:
        report_lines.append("No store data available")
    
    report_lines.extend([
        "",
        "---",
        "",
        "## 👥 Workload Distribution",
        ""
    ])
    
    top_assignees = assignee_counts.most_common(5)
    for assignee, count in top_assignees:
        report_lines.append(f"- **{assignee}:** {count} tickets")
    
    if assignee_counts:
        unassigned = sum(1 for t in tickets if not t.get('assignee'))
        if unassigned > 0:
            report_lines.append(f"- **Unassigned:** {unassigned} tickets")
    
    report_lines.extend([
        "",
        "---",
        "",
        "## ⚡ Priority Distribution",
        ""
    ])
    
    for priority, count in sorted(priority_counts.items(), key=lambda x: x[1], reverse=True):
        report_lines.append(f"- **{priority}:** {count} tickets")
    
    # Action items
    report_lines.extend([
        "",
        "---",
        "",
        "## 🎯 Action Items",
        ""
    ])
    
    action_items = []
    
    if len(blocked) > 0:
        action_items.append(f"❗ **{len(blocked)} blocked tickets** need attention")
    
    if len(no_store) > 10:
        action_items.append(f"⚠️  **{len(no_store)} tickets missing store numbers** - run store number extraction")
    
    # Check for unassigned active tickets
    unassigned_active = [t for t in tickets if not t.get('assignee') and t.get('status') in ['In Progress', 'Ready', 'In Review']]
    if unassigned_active:
        action_items.append(f"⚠️  **{len(unassigned_active)} active tickets without assignees**")
    
    # Check for high priority tickets
    high_priority = [t for t in tickets if t.get('priority') == 'High' and t.get('status') not in ['Closed', 'Done']]
    if high_priority:
        action_items.append(f"🔴 **{len(high_priority)} high-priority tickets** still open")
    
    if action_items:
        for item in action_items:
            report_lines.append(f"- {item}")
    else:
        report_lines.append("- ✅ No critical action items")
    
    report_lines.extend([
        "",
        "---",
        "",
        "## 📝 Summary",
        "",
        f"This week saw **{len(new_this_week)} new tickets** created and **{len(updated_this_week)} tickets** updated.",
        f"The team is tracking **{len(tickets)} total tickets** across **{len(store_counts)} stores**.",
        ""
    ])
    
    markdown_content = "\n".join(report_lines)
    
    return {
        "success": True,
        "markdown": markdown_content,
        "metrics": {
            "total_tickets": len(tickets),
            "new_this_week": len(new_this_week),
            "updated_this_week": len(updated_this_week),
            "blocked": len(blocked),
            "missing_store_numbers": len(no_store),
            "status_breakdown": dict(status_counts),
            "top_10_stores": dict(top_stores),
            "priority_breakdown": dict(priority_counts)
        }
    }


def analyze_store(tickets: List[Dict], store_number: str) -> Dict[str, Any]:
    """
    Deep-dive analysis of a specific store's ticket history.
    
    Args:
        tickets: List of ticket dictionaries
        store_number: Store number to analyze
        
    Returns:
        Comprehensive store analysis report
    """
    # Filter tickets for this store
    store_tickets = [t for t in tickets if t.get('store_number') == store_number]
    
    if not store_tickets:
        return {
            "success": False,
            "message": f"No tickets found for Store {store_number}"
        }
    
    # Status breakdown
    status_counts = Counter([t.get('status', 'Unknown') for t in store_tickets])
    
    # Priority breakdown
    priority_counts = Counter([t.get('priority', 'None') for t in store_tickets])
    
    # Issue type analysis (from summary keywords)
    issue_types = defaultdict(int)
    keywords = {
        'camera': ['camera', 'nvr', 'dvr', 'video', 'cctv'],
        'network': ['network', 'wifi', 'internet', 'connectivity', 'offline'],
        'pos': ['pos', 'register', 'payment', 'checkout'],
        'dws': ['dws', 'scale', 'weight'],
        'hardware': ['printer', 'scanner', 'device', 'equipment'],
        'software': ['software', 'app', 'application', 'system']
    }
    
    for ticket in store_tickets:
        summary = ticket.get('summary', '').lower()
        categorized = False
        for category, terms in keywords.items():
            if any(term in summary for term in terms):
                issue_types[category] += 1
                categorized = True
                break
        if not categorized:
            issue_types['other'] += 1
    
    # Calculate average age of tickets
    now = datetime.now()
    ages = []
    for ticket in store_tickets:
        try:
            created = datetime.fromisoformat(ticket['created'].replace('Z', '+00:00').replace('+0000', '+00:00'))
            age_days = (now - created).days
            ages.append(age_days)
        except:
            pass
    
    avg_age = sum(ages) / len(ages) if ages else 0
    oldest_age = max(ages) if ages else 0
    
    # Open tickets count
    open_statuses = ['Open', 'In Progress', 'Ready', 'In Review', 'Backlog']
    open_tickets = [t for t in store_tickets if t.get('status') in open_statuses]
    
    # Blocked tickets
    blocked_tickets = [t for t in store_tickets if t.get('blocked_status')]
    
    # Recent activity (last 30 days)
    thirty_days_ago = now - timedelta(days=30)
    recent_tickets = []
    for ticket in store_tickets:
        try:
            updated = datetime.fromisoformat(ticket['updated'].replace('Z', '+00:00').replace('+0000', '+00:00'))
            if updated >= thirty_days_ago:
                recent_tickets.append(ticket)
        except:
            pass
    
    # Find recurring issues (similar summaries)
    summary_counts = Counter([t.get('summary', '')[:50] for t in store_tickets])  # First 50 chars
    recurring = [(summary, count) for summary, count in summary_counts.most_common(10) if count > 1]
    
    # Calculate resolution time for closed tickets
    resolution_times = []
    closed_statuses = ['Closed', 'Done', 'Resolved']
    for ticket in store_tickets:
        if ticket.get('status') in closed_statuses and ticket.get('resolution_date'):
            try:
                created = datetime.fromisoformat(ticket['created'].replace('Z', '+00:00').replace('+0000', '+00:00'))
                resolved = datetime.fromisoformat(ticket['resolution_date'].replace('Z', '+00:00').replace('+0000', '+00:00'))
                resolution_days = (resolved - created).days
                resolution_times.append(resolution_days)
            except:
                pass
    
    avg_resolution_time = sum(resolution_times) / len(resolution_times) if resolution_times else None
    
    # Calculate overall store average for comparison
    all_stores_resolution = []
    for ticket in tickets:
        if ticket.get('status') in closed_statuses and ticket.get('resolution_date'):
            try:
                created = datetime.fromisoformat(ticket['created'].replace('Z', '+00:00').replace('+0000', '+00:00'))
                resolved = datetime.fromisoformat(ticket['resolution_date'].replace('Z', '+00:00').replace('+0000', '+00:00'))
                days = (resolved - created).days
                all_stores_resolution.append(days)
            except:
                pass
    
    company_avg_resolution = sum(all_stores_resolution) / len(all_stores_resolution) if all_stores_resolution else None
    
    # Recommendations
    recommendations = []
    if len(open_tickets) > 10:
        recommendations.append(f"⚠️  {len(open_tickets)} open tickets - high volume for single store")
    if len(blocked_tickets) > 0:
        recommendations.append(f"🔴 {len(blocked_tickets)} blocked tickets need immediate attention")
    if avg_age > 30:
        recommendations.append(f"⏰ Average ticket age is {avg_age:.1f} days - tickets are aging")
    if recurring:
        recommendations.append(f"🔄 Recurring issues detected - may indicate systemic problem")
    if avg_resolution_time and company_avg_resolution and avg_resolution_time > company_avg_resolution * 1.5:
        recommendations.append(f"📊 Resolution time {avg_resolution_time:.1f} days vs company average {company_avg_resolution:.1f} days")
    
    if not recommendations:
        recommendations.append("✅ Store metrics look healthy")
    
    return {
        "success": True,
        "store_number": store_number,
        "summary": {
            "total_tickets": len(store_tickets),
            "open_tickets": len(open_tickets),
            "closed_tickets": sum(1 for t in store_tickets if t.get('status') in closed_statuses),
            "blocked_tickets": len(blocked_tickets),
            "recent_activity_30d": len(recent_tickets)
        },
        "status_breakdown": dict(status_counts),
        "priority_breakdown": dict(priority_counts),
        "issue_categories": dict(issue_types),
        "metrics": {
            "average_ticket_age_days": round(avg_age, 1),
            "oldest_ticket_age_days": oldest_age,
            "average_resolution_time_days": round(avg_resolution_time, 1) if avg_resolution_time else None,
            "company_average_resolution_days": round(company_avg_resolution, 1) if company_avg_resolution else None
        },
        "recurring_issues": [
            {"summary_pattern": summary, "occurrences": count}
            for summary, count in recurring[:5]
        ],
        "recommendations": recommendations,
        "recent_tickets": [
            {
                "ticket_key": t.get('ticket_key'),
                "summary": t.get('summary')[:80],
                "status": t.get('status'),
                "updated": t.get('updated')
            }
            for t in sorted(recent_tickets, key=lambda x: x.get('updated', ''), reverse=True)[:10]
        ]
    }


def analyze_ticket_age(tickets: List[Dict]) -> Dict[str, Any]:
    """
    Analyze ticket age and identify stale/aging tickets.
    
    Args:
        tickets: List of ticket dictionaries
        
    Returns:
        Age analysis with bucketed tickets and alerts
    """
    if not tickets:
        return {
            "success": False,
            "message": "No tickets to analyze"
        }
    
    now = datetime.now()
    
    # Age buckets
    buckets = {
        "fresh_0_7_days": [],
        "aging_8_14_days": [],
        "stale_15_30_days": [],
        "critical_30_plus_days": []
    }
    
    # Only consider open tickets for aging analysis
    open_statuses = ['Open', 'In Progress', 'Ready', 'In Review', 'Backlog', 'To Do']
    open_tickets = [t for t in tickets if t.get('status') in open_statuses]
    
    for ticket in open_tickets:
        try:
            created = datetime.fromisoformat(ticket['created'].replace('Z', '+00:00').replace('+0000', '+00:00'))
            age_days = (now - created).days
            
            ticket_info = {
                "ticket_key": ticket.get('ticket_key'),
                "summary": ticket.get('summary')[:80],
                "status": ticket.get('status'),
                "priority": ticket.get('priority'),
                "assignee": ticket.get('assignee', 'Unassigned'),
                "store_number": ticket.get('store_number'),
                "age_days": age_days,
                "created": ticket.get('created')
            }
            
            if age_days <= 7:
                buckets["fresh_0_7_days"].append(ticket_info)
            elif age_days <= 14:
                buckets["aging_8_14_days"].append(ticket_info)
            elif age_days <= 30:
                buckets["stale_15_30_days"].append(ticket_info)
            else:
                buckets["critical_30_plus_days"].append(ticket_info)
        except:
            pass
    
    # Sort each bucket by age (oldest first)
    for bucket in buckets.values():
        bucket.sort(key=lambda x: x['age_days'], reverse=True)
    
    # Tickets without recent updates
    fourteen_days_ago = now - timedelta(days=14)
    stale_updates = []
    for ticket in open_tickets:
        try:
            updated = datetime.fromisoformat(ticket['updated'].replace('Z', '+00:00').replace('+0000', '+00:00'))
            if updated < fourteen_days_ago:
                days_since_update = (now - updated).days
                stale_updates.append({
                    "ticket_key": ticket.get('ticket_key'),
                    "summary": ticket.get('summary')[:80],
                    "status": ticket.get('status'),
                    "days_since_update": days_since_update,
                    "last_updated": ticket.get('updated')
                })
        except:
            pass
    
    stale_updates.sort(key=lambda x: x['days_since_update'], reverse=True)
    
    # High priority aging tickets
    high_priority_aging = [
        t for t in buckets["stale_15_30_days"] + buckets["critical_30_plus_days"]
        if t.get('priority') in ['High', 'Highest', 'Critical']
    ]
    
    # Alerts
    alerts = []
    if len(buckets["critical_30_plus_days"]) > 0:
        alerts.append(f"🔴 CRITICAL: {len(buckets['critical_30_plus_days'])} tickets are 30+ days old")
    if len(buckets["stale_15_30_days"]) > 10:
        alerts.append(f"🟠 WARNING: {len(buckets['stale_15_30_days'])} tickets aging (15-30 days)")
    if len(high_priority_aging) > 0:
        alerts.append(f"⚠️  ALERT: {len(high_priority_aging)} high-priority tickets aging")
    if len(stale_updates) > 20:
        alerts.append(f"📅 {len(stale_updates)} tickets without updates in 14+ days")
    
    if not alerts:
        alerts.append("✅ No critical age-related issues")
    
    # Calculate average age by status
    status_age = {}
    for ticket in open_tickets:
        try:
            created = datetime.fromisoformat(ticket['created'].replace('Z', '+00:00').replace('+0000', '+00:00'))
            age = (now - created).days
            status = ticket.get('status', 'Unknown')
            if status not in status_age:
                status_age[status] = []
            status_age[status].append(age)
        except:
            pass
    
    avg_age_by_status = {
        status: round(sum(ages) / len(ages), 1)
        for status, ages in status_age.items()
    }
    
    return {
        "success": True,
        "total_open_tickets": len(open_tickets),
        "age_distribution": {
            "fresh_0_7_days": {
                "count": len(buckets["fresh_0_7_days"]),
                "percentage": round(len(buckets["fresh_0_7_days"]) / len(open_tickets) * 100, 1) if open_tickets else 0,
                "status": "🟢",
                "tickets": buckets["fresh_0_7_days"][:10]  # Top 10
            },
            "aging_8_14_days": {
                "count": len(buckets["aging_8_14_days"]),
                "percentage": round(len(buckets["aging_8_14_days"]) / len(open_tickets) * 100, 1) if open_tickets else 0,
                "status": "🟡",
                "tickets": buckets["aging_8_14_days"][:10]
            },
            "stale_15_30_days": {
                "count": len(buckets["stale_15_30_days"]),
                "percentage": round(len(buckets["stale_15_30_days"]) / len(open_tickets) * 100, 1) if open_tickets else 0,
                "status": "🟠",
                "tickets": buckets["stale_15_30_days"][:10]
            },
            "critical_30_plus_days": {
                "count": len(buckets["critical_30_plus_days"]),
                "percentage": round(len(buckets["critical_30_plus_days"]) / len(open_tickets) * 100, 1) if open_tickets else 0,
                "status": "🔴",
                "tickets": buckets["critical_30_plus_days"][:10]
            }
        },
        "oldest_tickets": buckets["critical_30_plus_days"][:10] if buckets["critical_30_plus_days"] else [],
        "no_recent_updates": stale_updates[:10],
        "high_priority_aging": high_priority_aging[:10],
        "average_age_by_status": avg_age_by_status,
        "alerts": alerts
    }


# ============================================================================
# SQL RESULT VALIDATION & CROSS-SYSTEM VALIDATION
# ============================================================================

def validate_sql_result(
    query: str,
    result: List[Dict],
    expected_columns: Optional[List[str]] = None,
    min_rows: Optional[int] = None,
    max_rows: Optional[int] = None
) -> Dict[str, Any]:
    """
    Validate SQL query results for quality and completeness.
    
    Args:
        query: The SQL query that was executed
        result: Query results as list of dictionaries
        expected_columns: Optional list of expected column names
        min_rows: Minimum expected row count
        max_rows: Maximum expected row count
        
    Returns:
        Validation report with quality metrics
    """
    if not result:
        return {
            "valid": min_rows is None or min_rows == 0,
            "row_count": 0,
            "empty_result": True,
            "message": "Query returned no results" if min_rows and min_rows > 0 else "Empty result (expected)",
            "warnings": ["Empty result set"] if min_rows and min_rows > 0 else []
        }
    
    issues = []
    warnings = []
    
    # Row count validation
    row_count = len(result)
    row_count_valid = True
    
    if min_rows is not None and row_count < min_rows:
        row_count_valid = False
        issues.append(f"Row count {row_count} below minimum {min_rows}")
    
    if max_rows is not None and row_count > max_rows:
        row_count_valid = False
        issues.append(f"Row count {row_count} exceeds maximum {max_rows}")
    
    # Column validation
    actual_columns = list(result[0].keys()) if result else []
    missing_columns = []
    
    if expected_columns:
        missing_columns = [col for col in expected_columns if col not in actual_columns]
        if missing_columns:
            issues.append(f"Missing expected columns: {missing_columns}")
    
    # Null analysis per column
    null_analysis = {}
    for col in actual_columns:
        null_count = sum(1 for row in result if row.get(col) is None or str(row.get(col)).strip() == '')
        null_pct = (null_count / row_count) * 100
        null_analysis[col] = {
            "null_count": null_count,
            "null_percentage": round(null_pct, 1)
        }
        
        if null_pct > 50:
            warnings.append(f"Column '{col}' has {null_pct:.1f}% null values")
    
    # Duplicate detection (if result has obvious key column)
    duplicate_check = None
    if 'number' in actual_columns or 'ticket_key' in actual_columns or 'id' in actual_columns:
        key_col = 'number' if 'number' in actual_columns else ('ticket_key' if 'ticket_key' in actual_columns else 'id')
        key_values = [row.get(key_col) for row in result if row.get(key_col)]
        duplicate_count = len(key_values) - len(set(key_values))
        
        duplicate_check = {
            "key_column": key_col,
            "total_values": len(key_values),
            "unique_values": len(set(key_values)),
            "duplicate_count": duplicate_count
        }
        
        if duplicate_count > 0:
            warnings.append(f"Found {duplicate_count} duplicate values in '{key_col}'")
    
    # Data type consistency check
    type_analysis = {}
    for col in actual_columns:
        types = set(type(row.get(col)).__name__ for row in result if row.get(col) is not None)
        if len(types) > 1:
            warnings.append(f"Column '{col}' has mixed data types: {types}")
        type_analysis[col] = list(types)
    
    # Overall quality score
    score = 100
    if not row_count_valid:
        score -= 30
    if missing_columns:
        score -= 20
    if len(warnings) > 0:
        score -= min(len(warnings) * 5, 30)  # -5 per warning, max -30
    if len(issues) > 0:
        score -= min(len(issues) * 10, 20)  # -10 per issue, max -20
    
    return {
        "valid": len(issues) == 0,
        "quality_score": max(0, score),
        "row_count": row_count,
        "row_count_valid": row_count_valid,
        "empty_result": False,
        "columns": {
            "actual": actual_columns,
            "expected": expected_columns or [],
            "missing": missing_columns
        },
        "null_analysis": null_analysis,
        "duplicate_check": duplicate_check,
        "type_analysis": type_analysis,
        "issues": issues if issues else ["No critical issues"],
        "warnings": warnings if warnings else ["No warnings"],
        "query": query[:200] + "..." if len(query) > 200 else query
    }


def compare_jira_sql_counts(
    jira_tickets: List[Dict],
    sql_mcp_url: str = "http://10.16.15.179:8787"
) -> Dict[str, Any]:
    """
    Compare Jira export counts with ServiceNow database to ensure data consistency.
    
    Args:
        jira_tickets: List of Jira ticket dictionaries from export
        sql_mcp_url: URL of SQL MCP FastAPI server
        
    Returns:
        Comparison report with discrepancies
    """
    try:
        import requests
    except ImportError:
        return {
            "success": False,
            "error": "requests library not available - cannot connect to SQL MCP"
        }
    
    # Count Jira tickets
    jira_count = len(jira_tickets)
    jira_keys = [t.get('ticket_key') for t in jira_tickets if t.get('ticket_key')]
    
    try:
        # Query SQL MCP for incident count
        # Get all incidents with Jira keys
        query = """
            SELECT 
                number as incident_number,
                u_jira_issue_key,
                state,
                dv_state,
                short_description,
                sys_created_on
            FROM incident 
            WHERE u_jira_issue_key IS NOT NULL
        """
        
        response = requests.post(
            f"{sql_mcp_url}/query",
            json={"query": query},
            timeout=30
        )
        
        if response.status_code != 200:
            return {
                "success": False,
                "error": f"SQL MCP returned status {response.status_code}"
            }
        
        sql_result = response.json()
        
        if not sql_result.get('success'):
            return {
                "success": False,
                "error": f"SQL query failed: {sql_result.get('error', 'Unknown error')}"
            }
        
        sql_data = sql_result.get('data', [])
        sql_count = len(sql_data)
        sql_jira_keys = [row.get('u_jira_issue_key') for row in sql_data if row.get('u_jira_issue_key')]
        
        # Compare counts
        count_diff = abs(jira_count - sql_count)
        count_match = count_diff <= 5  # Allow 5 ticket tolerance
        
        # Find missing tickets
        jira_set = set(jira_keys)
        sql_set = set(sql_jira_keys)
        
        missing_in_sql = list(jira_set - sql_set)
        missing_in_jira = list(sql_set - jira_set)
        
        # Status comparison for matching tickets
        status_mismatches = []
        
        # Create lookup dictionaries
        jira_lookup = {t.get('ticket_key'): t for t in jira_tickets if t.get('ticket_key')}
        sql_lookup = {row.get('u_jira_issue_key'): row for row in sql_data if row.get('u_jira_issue_key')}
        
        # Check status consistency for tickets in both systems
        common_keys = jira_set & sql_set
        for key in list(common_keys)[:100]:  # Limit to first 100 for performance
            jira_ticket = jira_lookup.get(key)
            sql_record = sql_lookup.get(key)
            
            if jira_ticket and sql_record:
                jira_status = jira_ticket.get('status', '')
                sql_status = sql_record.get('dv_state', '')
                
                # Map common status mismatches
                if jira_status != sql_status:
                    status_mismatches.append({
                        "jira_key": key,
                        "jira_status": jira_status,
                        "servicenow_status": sql_status
                    })
        
        # Calculate sync quality score
        sync_score = 100
        if not count_match:
            sync_score -= 20
        if len(missing_in_sql) > 0:
            sync_score -= min(len(missing_in_sql) * 2, 30)
        if len(missing_in_jira) > 0:
            sync_score -= min(len(missing_in_jira) * 2, 30)
        if len(status_mismatches) > 0:
            sync_score -= min(len(status_mismatches), 20)
        
        # Alerts
        alerts = []
        if not count_match:
            alerts.append(f"⚠️  Count mismatch: {count_diff} ticket difference")
        if len(missing_in_sql) > 10:
            alerts.append(f"🔴 {len(missing_in_sql)} Jira tickets missing in ServiceNow")
        if len(missing_in_jira) > 10:
            alerts.append(f"🔴 {len(missing_in_jira)} ServiceNow incidents missing in Jira")
        if len(status_mismatches) > 20:
            alerts.append(f"⚠️  {len(status_mismatches)} status mismatches detected")
        
        if not alerts:
            alerts.append("✅ Jira and ServiceNow are in sync")
        
        return {
            "success": True,
            "sync_quality_score": max(0, sync_score),
            "counts": {
                "jira": jira_count,
                "servicenow": sql_count,
                "difference": count_diff,
                "match": count_match
            },
            "missing_tickets": {
                "in_servicenow": missing_in_sql[:50],  # Limit to first 50
                "in_jira": missing_in_jira[:50],
                "total_missing_in_servicenow": len(missing_in_sql),
                "total_missing_in_jira": len(missing_in_jira)
            },
            "status_mismatches": {
                "count": len(status_mismatches),
                "examples": status_mismatches[:20]  # First 20 examples
            },
            "alerts": alerts
        }
        
    except requests.RequestException as e:
        return {
            "success": False,
            "error": f"Failed to connect to SQL MCP: {str(e)}"
        }
    except Exception as e:
        return {
            "success": False,
            "error": f"Validation error: {str(e)}"
        }
