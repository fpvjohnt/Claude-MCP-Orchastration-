#!/usr/bin/env python3
"""
JiraPull MCP Server
Exposes Jira ticket management functionality through Model Context Protocol

Key Features:
- 100% data validation with checksums and reconciliation
- Exports to ~/Desktop/Jira Weekly Pull folder
- Cross-validation with Tableau-ready data verification
"""

import asyncio
import json
import sys
from pathlib import Path
from datetime import datetime, timedelta
from typing import Any, List, Dict, Optional
from collections import defaultdict, Counter
import re

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# Add parent directory to path for imports
sys.path.append(str(Path(__file__).parent))
from config import get_jira_settings, make_jira_client
from clean_store_numbers import extract_store_number
from validation_utils import (
    reconcile_jira_export,
    validate_csv_integrity,
    validate_for_tableau,
    create_validation_report,
    get_jira_export_path,
    calculate_checksum,
    calculate_data_quality_score,
    generate_weekly_summary,
    analyze_store,
    analyze_ticket_age,
    validate_sql_result,
    compare_jira_sql_counts,
    JIRA_WEEKLY_PULL_FOLDER
)

# Initialize MCP server
app = Server("jirapull")

def clean_text(text) -> str:
    """Clean text for output"""
    if text is None:
        return ""
    text = str(text).replace('\n', ' ').replace('\r', ' ')
    return ' '.join(text.split()).strip()

# ============================================================================
# PRIORITY 1: INTELLIGENT TICKET MANAGEMENT - HELPER FUNCTIONS
# ============================================================================

def calculate_text_similarity(text1: str, text2: str) -> float:
    """Calculate similarity between two texts using word overlap"""
    if not text1 or not text2:
        return 0.0
    
    words1 = set(text1.lower().split())
    words2 = set(text2.lower().split())
    
    if not words1 or not words2:
        return 0.0
    
    intersection = len(words1.intersection(words2))
    union = len(words1.union(words2))
    
    return intersection / union if union > 0 else 0.0

def find_similar_tickets(jira, target_summary: str, target_description: str, limit: int = 5) -> List[Dict]:
    """Find tickets similar to the given summary/description"""
    settings = get_jira_settings()
    
    # Search recent tickets
    jql = f'project={settings.project_key} AND created >= -180d ORDER BY created DESC'
    issues = jira.search_issues(jql, maxResults=200)
    
    similarities = []
    for issue in issues:
        summary = clean_text(issue.fields.summary)
        description = clean_text(issue.fields.description) if issue.fields.description else ""
        
        # Calculate similarity scores
        summary_sim = calculate_text_similarity(target_summary, summary)
        desc_sim = calculate_text_similarity(target_description, description)
        
        # Weighted average (summary more important)
        overall_sim = (summary_sim * 0.7) + (desc_sim * 0.3)
        
        if overall_sim > 0.3:  # Threshold for similarity
            similarities.append({
                'ticket_key': issue.key,
                'summary': summary,
                'status': issue.fields.status.name,
                'similarity_score': round(overall_sim, 3),
                'created': str(issue.fields.created)
            })
    
    # Sort by similarity and return top matches
    similarities.sort(key=lambda x: x['similarity_score'], reverse=True)
    return similarities[:limit]

def smart_detect_fields(summary: str, description: str = "") -> Dict:
    """Intelligently detect issue type, priority, and labels from text"""
    text = f"{summary} {description}".lower()
    
    # Detect issue type
    issue_type = "Task"
    if any(word in text for word in ['bug', 'error', 'broken', 'not working', 'issue', 'problem']):
        issue_type = "Bug"
    elif any(word in text for word in ['break', 'fix', 'repair', 'down', 'outage']):
        issue_type = "Bug"
    
    # Detect priority
    priority = "Medium"
    if any(word in text for word in ['urgent', 'critical', 'asap', 'emergency', 'down', 'outage']):
        priority = "High"
    elif any(word in text for word in ['low priority', 'when possible', 'minor']):
        priority = "Low"
    
    # Detect labels
    labels = []
    if any(word in text for word in ['camera', 'nvr', 'dvr', 'video']):
        labels.append('camera-system')
    if any(word in text for word in ['network', 'wifi', 'internet', 'connectivity']):
        labels.append('network')
    if any(word in text for word in ['pos', 'register', 'payment']):
        labels.append('pos-system')
    if any(word in text for word in ['dws', 'scale']):
        labels.append('dws')
    
    return {
        'issue_type': issue_type,
        'priority': priority,
        'labels': labels
    }

# ============================================================================
# PRIORITY 2: SPRINT & PROJECT INTELLIGENCE - HELPER FUNCTIONS
# ============================================================================

def extract_sprint_id(sprint_str: str) -> Optional[int]:
    """Extract sprint ID from sprint string"""
    if not sprint_str:
        return None
    match = re.search(r'id=(\d+)', sprint_str)
    return int(match.group(1)) if match else None

def calculate_sprint_velocity(completed_tickets: List) -> float:
    """Calculate story points or ticket count velocity"""
    return len(completed_tickets)  # Simple count-based velocity

def predict_completion_date(remaining_tickets: int, avg_velocity: float) -> Optional[str]:
    """Predict sprint completion date based on velocity"""
    if avg_velocity <= 0:
        return None
    
    days_needed = remaining_tickets / (avg_velocity / 7)  # Assuming weekly sprints
    completion_date = datetime.now() + timedelta(days=days_needed)
    return completion_date.strftime("%Y-%m-%d")

def analyze_sprint_health(tickets: List[Dict]) -> Dict:
    """Analyze sprint health metrics"""
    total = len(tickets)
    if total == 0:
        return {'health_score': 0, 'issues': ['No tickets in sprint']}
    
    status_counts = Counter([t['status'] for t in tickets])
    
    # Calculate completion percentage
    completed = status_counts.get('Done', 0) + status_counts.get('Closed', 0)
    in_progress = status_counts.get('In Progress', 0)
    blocked = sum(1 for t in tickets if t.get('blocked_status'))
    
    completion_pct = (completed / total) * 100
    
    # Health scoring
    health_score = 100
    issues = []
    
    if completion_pct < 50:
        health_score -= 30
        issues.append('Low completion rate')
    
    if blocked > total * 0.2:  # More than 20% blocked
        health_score -= 25
        issues.append('High blocker count')
    
    if in_progress > total * 0.6:  # More than 60% in progress
        health_score -= 15
        issues.append('Too many concurrent tasks')
    
    return {
        'health_score': max(0, health_score),
        'completion_percentage': round(completion_pct, 1),
        'blocked_count': blocked,
        'issues': issues if issues else ['Sprint on track']
    }

def calculate_workload_distribution(tickets: List[Dict]) -> Dict:
    """Analyze workload distribution across team members"""
    assignee_counts = Counter([t['assignee'] for t in tickets if t['assignee']])
    assignee_active = defaultdict(list)
    
    for ticket in tickets:
        if ticket['assignee'] and ticket['status'] not in ['Done', 'Closed']:
            assignee_active[ticket['assignee']].append(ticket)
    
    # Calculate statistics
    active_counts = {assignee: len(tasks) for assignee, tasks in assignee_active.items()}
    
    if not active_counts:
        return {'balanced': True, 'max_load': 0, 'min_load': 0, 'recommendations': []}
    
    max_load = max(active_counts.values())
    min_load = min(active_counts.values())
    avg_load = sum(active_counts.values()) / len(active_counts)
    
    # Identify overloaded/underloaded members
    overloaded = [name for name, count in active_counts.items() if count > avg_load * 1.5]
    underloaded = [name for name, count in active_counts.items() if count < avg_load * 0.5]
    
    recommendations = []
    if overloaded:
        recommendations.append(f"Consider redistributing work from: {', '.join(overloaded)}")
    if underloaded and overloaded:
        recommendations.append(f"Available capacity: {', '.join(underloaded)}")
    
    return {
        'balanced': max_load - min_load <= 3,
        'max_load': max_load,
        'min_load': min_load,
        'avg_load': round(avg_load, 1),
        'distribution': dict(active_counts),
        'overloaded': overloaded,
        'underloaded': underloaded,
        'recommendations': recommendations
    }

# ============================================================================
# EXISTING HELPER FUNCTIONS
# ============================================================================

def format_ticket_data(issue) -> dict:
    """Convert a Jira issue to a dictionary"""
    summary = clean_text(issue.fields.summary)
    store_number = extract_store_number(summary)

    # Get assignee name safely
    assignee_name = ""
    if issue.fields.assignee:
        assignee_name = issue.fields.assignee.displayName

    # Get reporter name safely
    reporter_name = ""
    if issue.fields.reporter:
        reporter_name = issue.fields.reporter.displayName

    # Get priority safely
    priority_name = ""
    if issue.fields.priority:
        priority_name = issue.fields.priority.name

    # Get resolution date
    resolution_date = ""
    if hasattr(issue.fields, 'resolutiondate') and issue.fields.resolutiondate:
        resolution_date = str(issue.fields.resolutiondate)

    # Get issue type
    issue_type = ""
    if hasattr(issue.fields, 'issuetype') and issue.fields.issuetype:
        issue_type = issue.fields.issuetype.name

    # Get labels
    labels = []
    if hasattr(issue.fields, 'labels') and issue.fields.labels:
        labels = issue.fields.labels

    # Get sprint info
    sprint_info = ""
    sprint_field = getattr(issue.fields, 'customfield_10400', None)
    if sprint_field:
        if isinstance(sprint_field, list) and len(sprint_field) > 0:
            sprint_info = str(sprint_field[-1])
        else:
            sprint_info = str(sprint_field)

    return {
        'ticket_key': issue.key,
        'summary': summary,
        'store_number': store_number or '',
        'status': clean_text(issue.fields.status.name),
        'priority': priority_name,
        'assignee': assignee_name,
        'reporter': reporter_name,
        'created': str(issue.fields.created),
        'updated': str(issue.fields.updated),
        'resolution_date': resolution_date,
        'issue_type': issue_type,
        'labels': ', '.join(labels) if labels else '',
        'description': clean_text(issue.fields.description),
        'epic_link': clean_text(getattr(issue.fields, 'customfield_11136', '')),
        'sprint': clean_text(sprint_info),
        'rank': clean_text(getattr(issue.fields, 'customfield_14800', '')),
        'sn_inc_number': clean_text(getattr(issue.fields, 'customfield_21101', '')),
        'sn_sys_id': clean_text(getattr(issue.fields, 'customfield_21100', '')),
        'last_comment': clean_text(getattr(issue.fields, 'customfield_16714', '')),
        'business_priority': clean_text(getattr(issue.fields, 'customfield_14715', '')),
        'blocked_status': clean_text(getattr(issue.fields, 'customfield_33206', '')),
        'request_status': clean_text(getattr(issue.fields, 'customfield_16042', ''))
    }

@app.list_tools()
async def list_tools() -> list[Tool]:
    """List available Jira tools"""
    return [
        Tool(
            name="test_jira_connection",
            description="Test connection to Jira and verify credentials",
            inputSchema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        Tool(
            name="pull_jira_tickets",
            description="Pull APT Jira tickets from all epics: Break/Fix (APT-1132), NSO (APT-1462, APT-1871), NDC (APT-1113, APT-1684, APT-1685, APT-1336), Store IP Refreshes (APT-1677), CAMP (APT-1022, APT-1424), and NVR (APT-1488). Excludes Engineering (APT-1029). Automatically exports to ~/Desktop/Jira Weekly Pull folder. Returns summary and statistics.",
            inputSchema={
                "type": "object",
                "properties": {
                    "start_date": {
                        "type": "string",
                        "description": "Start date in YYYY-MM-DD format (default: 2025-05-01)"
                    },
                    "end_date": {
                        "type": "string",
                        "description": "End date in YYYY-MM-DD format (default: today)"
                    },
                    "epic_filter": {
                        "type": "boolean",
                        "description": "Filter by all APT epics except Engineering (default: true). If false, pulls all tickets regardless of epic."
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="export_tickets_csv",
            description="Export APT tickets from all epics (Break/Fix, NSO, NDC, Store IP Refreshes, CAMP, NVR) excluding Engineering (APT-1029) to a custom CSV file location. Use this to specify exact export path.",
            inputSchema={
                "type": "object",
                "properties": {
                    "start_date": {
                        "type": "string",
                        "description": "Start date in YYYY-MM-DD format"
                    },
                    "end_date": {
                        "type": "string",
                        "description": "End date in YYYY-MM-DD format"
                    },
                    "epic_filter": {
                        "type": "boolean",
                        "description": "Filter by all APT epics except Engineering (default: true)"
                    },
                    "output_file": {
                        "type": "string",
                        "description": "Output CSV file path (default: ~/Desktop/JiraExport/apt_tickets.csv)"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="get_ticket_by_key",
            description="Get details for a specific Jira ticket by key (e.g., APT-1234)",
            inputSchema={
                "type": "object",
                "properties": {
                    "ticket_key": {
                        "type": "string",
                        "description": "Jira ticket key (e.g., APT-1234)"
                    }
                },
                "required": ["ticket_key"]
            }
        ),
        Tool(
            name="clean_store_numbers",
            description="Extract store numbers from ticket summaries for tickets that don't have them",
            inputSchema={
                "type": "object",
                "properties": {
                    "csv_file": {
                        "type": "string",
                        "description": "Path to CSV file to clean (default: apt_tickets.csv)"
                    }
                },
                "required": []
            }
        ),
        # PRIORITY 1: INTELLIGENT TICKET MANAGEMENT
        Tool(
            name="create_ticket",
            description="Create a new Jira ticket with smart field detection (auto-detects issue type, priority, labels from text)",
            inputSchema={
                "type": "object",
                "properties": {
                    "summary": {
                        "type": "string",
                        "description": "Ticket summary/title"
                    },
                    "description": {
                        "type": "string",
                        "description": "Ticket description (optional)"
                    },
                    "issue_type": {
                        "type": "string",
                        "description": "Issue type: Bug, Task, Story (auto-detected if not provided)"
                    },
                    "priority": {
                        "type": "string",
                        "description": "Priority: High, Medium, Low (auto-detected if not provided)"
                    },
                    "assignee": {
                        "type": "string",
                        "description": "Assignee username (optional)"
                    },
                    "labels": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Labels to add (auto-detected if not provided)"
                    }
                },
                "required": ["summary"]
            }
        ),
        Tool(
            name="update_ticket",
            description="Update an existing Jira ticket (status, assignee, priority, labels, etc.)",
            inputSchema={
                "type": "object",
                "properties": {
                    "ticket_key": {
                        "type": "string",
                        "description": "Jira ticket key (e.g., APT-1234)"
                    },
                    "summary": {
                        "type": "string",
                        "description": "New summary (optional)"
                    },
                    "description": {
                        "type": "string",
                        "description": "New description (optional)"
                    },
                    "assignee": {
                        "type": "string",
                        "description": "New assignee username (optional)"
                    },
                    "priority": {
                        "type": "string",
                        "description": "New priority (optional)"
                    },
                    "labels": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Labels to add (optional)"
                    }
                },
                "required": ["ticket_key"]
            }
        ),
        Tool(
            name="bulk_transition_tickets",
            description="Move multiple tickets through workflow states (e.g., To Do -> In Progress -> Done)",
            inputSchema={
                "type": "object",
                "properties": {
                    "ticket_keys": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of ticket keys to transition"
                    },
                    "transition": {
                        "type": "string",
                        "description": "Transition name (e.g., 'Start Progress', 'Done', 'Close')"
                    }
                },
                "required": ["ticket_keys", "transition"]
            }
        ),
        Tool(
            name="add_comment",
            description="Add a comment to a Jira ticket with smart @mentions support",
            inputSchema={
                "type": "object",
                "properties": {
                    "ticket_key": {
                        "type": "string",
                        "description": "Jira ticket key (e.g., APT-1234)"
                    },
                    "comment": {
                        "type": "string",
                        "description": "Comment text"
                    }
                },
                "required": ["ticket_key", "comment"]
            }
        ),
        Tool(
            name="analyze_ticket_similarity",
            description="Find related or duplicate tickets based on text similarity",
            inputSchema={
                "type": "object",
                "properties": {
                    "ticket_key": {
                        "type": "string",
                        "description": "Ticket key to find similar tickets for (optional if providing summary)"
                    },
                    "summary": {
                        "type": "string",
                        "description": "Summary text to find similar tickets for (optional if providing ticket_key)"
                    },
                    "description": {
                        "type": "string",
                        "description": "Description text for similarity matching (optional)"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Number of similar tickets to return (default: 5)"
                    }
                },
                "required": []
            }
        ),
        # PRIORITY 2: SPRINT & PROJECT INTELLIGENCE
        Tool(
            name="get_sprint_analytics",
            description="Get comprehensive sprint analytics: velocity, burndown, completion rates, health score",
            inputSchema={
                "type": "object",
                "properties": {
                    "sprint_name": {
                        "type": "string",
                        "description": "Sprint name or ID (optional, defaults to active sprint)"
                    },
                    "include_history": {
                        "type": "boolean",
                        "description": "Include historical sprint comparison (default: false)"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="predict_sprint_completion",
            description="Predict sprint completion date based on velocity and remaining work",
            inputSchema={
                "type": "object",
                "properties": {
                    "sprint_name": {
                        "type": "string",
                        "description": "Sprint name or ID (optional, defaults to active sprint)"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="identify_blockers",
            description="Auto-detect and prioritize blocked tickets across the project",
            inputSchema={
                "type": "object",
                "properties": {
                    "sprint_only": {
                        "type": "boolean",
                        "description": "Only show blockers in active sprint (default: false)"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="workload_balancing",
            description="Analyze team workload distribution and suggest reassignments",
            inputSchema={
                "type": "object",
                "properties": {
                    "sprint_name": {
                        "type": "string",
                        "description": "Sprint name or ID (optional, defaults to active sprint)"
                    },
                    "include_suggestions": {
                        "type": "boolean",
                        "description": "Include specific ticket reassignment suggestions (default: true)"
                    }
                },
                "required": []
            }
        ),
        # DATA VALIDATION TOOLS
        Tool(
            name="validate_export",
            description="Validate an exported CSV file for data integrity, row counts, and Tableau readiness. Critical for ensuring 100% accurate data.",
            inputSchema={
                "type": "object",
                "properties": {
                    "csv_file": {
                        "type": "string",
                        "description": "Path to CSV file to validate (default: latest in Jira Weekly Pull folder)"
                    },
                    "expected_count": {
                        "type": "integer",
                        "description": "Expected number of rows for reconciliation (optional)"
                    },
                    "check_tableau_ready": {
                        "type": "boolean",
                        "description": "Check if data is ready for Tableau visualization (default: true)"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="get_validation_report",
            description="Generate a comprehensive validation report for the most recent Jira export including checksums, row counts, and data integrity checks",
            inputSchema={
                "type": "object",
                "properties": {
                    "include_detailed_breakdown": {
                        "type": "boolean",
                        "description": "Include detailed status and field breakdowns (default: true)"
                    }
                },
                "required": []
            }
        ),
        Tool(
            name="list_exports",
            description="List all Jira CSV exports in the Jira Weekly Pull folder with validation status",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of exports to list (default: 10)"
                    }
                },
                "required": []
            }
        ),
        # PRIORITY 1: ENHANCED DATA QUALITY VALIDATION
        Tool(
            name="validate_data_quality",
            description="Comprehensive data quality validation with scoring (0-100). Checks required fields, store numbers, timestamps, and duplicates. Returns detailed quality score and grade.",
            inputSchema={
                "type": "object",
                "properties": {
                    "csv_file": {
                        "type": "string",
                        "description": "Path to CSV file to validate (default: latest in Jira Weekly Pull folder)"
                    }
                },
                "required": []
            }
        ),
        # PRIORITY 2: STORE NUMBER VALIDATION
        Tool(
            name="validate_store_numbers",
            description="Validate store number format and range (1-9999). Identifies invalid formats and out-of-range store numbers.",
            inputSchema={
                "type": "object",
                "properties": {
                    "csv_file": {
                        "type": "string",
                        "description": "Path to CSV file to validate (default: latest in Jira Weekly Pull folder)"
                    }
                },
                "required": []
            }
        ),
        # PRIORITY 3: WEEKLY SUMMARY REPORT
        Tool(
            name="generate_weekly_summary",
            description="Generate comprehensive weekly summary report with key metrics, top stores, workload distribution, and action items. Returns markdown-formatted report.",
            inputSchema={
                "type": "object",
                "properties": {
                    "csv_file": {
                        "type": "string",
                        "description": "Path to CSV file to analyze (default: latest in Jira Weekly Pull folder)"
                    },
                    "save_report": {
                        "type": "boolean",
                        "description": "Save report as markdown file to Jira Weekly Pull folder (default: false)"
                    }
                },
                "required": []
            }
        ),
        # STORE-LEVEL ANALYSIS
        Tool(
            name="analyze_store",
            description="Deep-dive analysis of a specific store's ticket history. Shows total tickets, issue categories, recurring problems, resolution time vs company average, and recommendations.",
            inputSchema={
                "type": "object",
                "properties": {
                    "store_number": {
                        "type": "string",
                        "description": "Store number to analyze (e.g., '521', '642')"
                    },
                    "csv_file": {
                        "type": "string",
                        "description": "Path to CSV file to analyze (default: latest in Jira Weekly Pull folder)"
                    }
                },
                "required": ["store_number"]
            }
        ),
        # TICKET AGE TRACKING
        Tool(
            name="analyze_ticket_age",
            description="Analyze ticket age distribution and identify stale/aging tickets. Buckets tickets by age (0-7 days, 8-14 days, 15-30 days, 30+ days) and highlights high-priority aging tickets.",
            inputSchema={
                "type": "object",
                "properties": {
                    "csv_file": {
                        "type": "string",
                        "description": "Path to CSV file to analyze (default: latest in Jira Weekly Pull folder)"
                    }
                },
                "required": []
            }
        ),
        # CROSS-SYSTEM VALIDATION (JIRA ↔ SQL)
        Tool(
            name="validate_jira_servicenow_sync",
            description="Compare Jira export with ServiceNow database to ensure data consistency. Checks ticket counts, identifies missing tickets, detects status mismatches, and provides sync quality score.",
            inputSchema={
                "type": "object",
                "properties": {
                    "csv_file": {
                        "type": "string",
                        "description": "Path to Jira CSV file to validate (default: latest in Jira Weekly Pull folder)"
                    },
                    "sql_mcp_url": {
                        "type": "string",
                        "description": "SQL MCP server URL (default: http://10.16.15.179:8787)"
                    }
                },
                "required": []
            }
        )
    ]

@app.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    """Handle tool calls"""
    
    if name == "test_jira_connection":
        try:
            settings = get_jira_settings()
            jira = make_jira_client(settings)
            current_user = jira.current_user()
            result = {
                "success": True,
                "user": current_user,
                "url": settings.url,
                "project": settings.project_key
            }
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "pull_jira_tickets":
        try:
            import csv
            from pathlib import Path
            
            start_date = arguments.get("start_date", "2025-05-01")
            end_date = arguments.get("end_date", datetime.now().strftime("%Y-%m-%d"))
            epic_filter = arguments.get("epic_filter", True)
            
            settings = get_jira_settings()
            jira = make_jira_client(settings)
            
            # Build JQL query
            jql_parts = [
                f'project={settings.project_key}',
                f'updated >= "{start_date}"',
                f'updated <= "{end_date}"',
            ]
            
            if epic_filter:
                # Include all APT epics EXCEPT Engineering (APT-1029)
                jql_parts.append(
                    '"Epic Link" in (APT-1132, APT-1113, APT-1684, APT-1685, '
                    'APT-1336, APT-1677)'
                )
            else:
                # If epic_filter is False, just exclude Engineering
                jql_parts.append('"Epic Link" != APT-1029')
            
            jql_query = ' AND '.join(jql_parts)
            
            # Fetch issues
            issues = jira.search_issues(jql_query, maxResults=False)
            source_count = len(issues)  # Track original count for validation
            
            # Convert to formatted data
            tickets = [format_ticket_data(issue) for issue in issues]
            
            # Calculate statistics
            stats = {
                'total_tickets': len(tickets),
                'with_store_numbers': sum(1 for t in tickets if t['store_number']),
                'without_store_numbers': sum(1 for t in tickets if not t['store_number']),
                'by_status': {}
            }
            
            for ticket in tickets:
                status = ticket['status']
                stats['by_status'][status] = stats['by_status'].get(status, 0) + 1
            
            # Auto-export to Desktop/Jira Weekly Pull folder (UPDATED PATH)
            JIRA_WEEKLY_PULL_FOLDER.mkdir(exist_ok=True)
            csv_path = get_jira_export_path()
            
            # Write to CSV
            if tickets:
                fieldnames = list(tickets[0].keys())
                with open(csv_path, 'w', encoding='utf-8', newline='') as csvfile:
                    writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                    writer.writeheader()
                    writer.writerows(tickets)
            
            # VALIDATION: Reconcile export to ensure 100% accuracy
            validation_result = reconcile_jira_export(
                source_count=source_count,
                exported_data=tickets,
                csv_path=csv_path
            )
            
            # Return summary with validation
            result = {
                "success": True,
                "message": f"Exported {len(tickets)} tickets to {csv_path}",
                "stats": stats,
                "query": jql_query,
                "export_file": str(csv_path),
                "export_folder": str(JIRA_WEEKLY_PULL_FOLDER),
                "validation": {
                    "passed": validation_result["reconciliation_passed"],
                    "source_count": source_count,
                    "exported_count": len(tickets),
                    "checksum": validation_result["data_checksum"],
                    "issues": validation_result["issues"]
                },
                "sample_tickets": tickets[:3] if len(tickets) > 3 else tickets
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "export_tickets_csv":
        try:
            import csv
            
            start_date = arguments.get("start_date", "2025-05-01")
            end_date = arguments.get("end_date", datetime.now().strftime("%Y-%m-%d"))
            epic_filter = arguments.get("epic_filter", True)
            
            # Default to Desktop/Jira Weekly Pull folder (UPDATED PATH)
            default_path = JIRA_WEEKLY_PULL_FOLDER / "apt_tickets.csv"
            output_file = arguments.get("output_file", str(default_path))
            
            settings = get_jira_settings()
            jira = make_jira_client(settings)
            
            # Build JQL query
            jql_parts = [
                f'project={settings.project_key}',
                f'updated >= "{start_date}"',
                f'updated <= "{end_date}"',
            ]
            
            if epic_filter:
                # Include all APT epics EXCEPT Engineering (APT-1029)
                jql_parts.append(
                    '"Epic Link" in (APT-1132, APT-1113, APT-1684, APT-1685, '
                    'APT-1336, APT-1677)'
                )
            else:
                # If epic_filter is False, just exclude Engineering
                jql_parts.append('"Epic Link" != APT-1029')
            
            jql_query = ' AND '.join(jql_parts)
            
            # Fetch issues
            issues = jira.search_issues(jql_query, maxResults=False)
            source_count = len(issues)
            tickets = [format_ticket_data(issue) for issue in issues]
            
            # Write to CSV - ensure directory exists
            output_path = Path(output_file)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            
            with open(output_path, 'w', encoding='utf-8', newline='') as csvfile:
                if tickets:
                    fieldnames = list(tickets[0].keys())
                    writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                    writer.writeheader()
                    writer.writerows(tickets)
            
            # VALIDATION: Reconcile export
            validation_result = reconcile_jira_export(
                source_count=source_count,
                exported_data=tickets,
                csv_path=output_path
            )
            
            result = {
                "success": True,
                "tickets_exported": len(tickets),
                "output_file": str(output_path.absolute()),
                "output_folder": str(JIRA_WEEKLY_PULL_FOLDER),
                "query": jql_query,
                "validation": {
                    "passed": validation_result["reconciliation_passed"],
                    "source_count": source_count,
                    "exported_count": len(tickets),
                    "checksum": validation_result["data_checksum"],
                    "issues": validation_result["issues"]
                }
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "get_ticket_by_key":
        try:
            ticket_key = arguments.get("ticket_key")
            
            settings = get_jira_settings()
            jira = make_jira_client(settings)
            
            issue = jira.issue(ticket_key)
            ticket = format_ticket_data(issue)
            
            result = {
                "success": True,
                "ticket": ticket
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "clean_store_numbers":
        try:
            import csv
            from clean_store_numbers import clean_csv
            
            csv_file = arguments.get("csv_file", "apt_tickets.csv")
            
            # Run the cleaning
            stats, output_file = clean_csv(csv_file)
            
            result = {
                "success": True,
                "stats": {
                    "total_rows": stats['total_rows'],
                    "originally_empty": stats['originally_empty'],
                    "extracted": stats['extracted'],
                    "still_empty": stats['still_empty'],
                    "already_filled": stats['already_filled']
                },
                "output_file": str(output_file)
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    # PRIORITY 1: INTELLIGENT TICKET MANAGEMENT HANDLERS
    elif name == "create_ticket":
        try:
            settings = get_jira_settings()
            jira = make_jira_client(settings)
            
            summary = arguments.get("summary")
            description = arguments.get("description", "")
            
            # Smart field detection
            detected = smart_detect_fields(summary, description)
            
            issue_type = arguments.get("issue_type", detected['issue_type'])
            priority = arguments.get("priority", detected['priority'])
            labels = arguments.get("labels", detected['labels'])
            assignee = arguments.get("assignee")
            
            # Prepare issue fields
            issue_dict = {
                'project': {'key': settings.project_key},
                'summary': summary,
                'description': description,
                'issuetype': {'name': issue_type},
            }
            
            if priority:
                issue_dict['priority'] = {'name': priority}
            if assignee:
                issue_dict['assignee'] = {'name': assignee}
            if labels:
                issue_dict['labels'] = labels
            
            # Create the issue
            new_issue = jira.create_issue(fields=issue_dict)
            
            # Find similar tickets
            similar = find_similar_tickets(jira, summary, description, limit=3)
            
            result = {
                "success": True,
                "ticket_key": new_issue.key,
                "ticket_url": f"{settings.url}/browse/{new_issue.key}",
                "detected_fields": detected,
                "similar_tickets": similar if similar else "No similar tickets found"
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "update_ticket":
        try:
            settings = get_jira_settings()
            jira = make_jira_client(settings)
            
            ticket_key = arguments.get("ticket_key")
            issue = jira.issue(ticket_key)
            
            # Update fields if provided
            update_fields = {}
            
            if "summary" in arguments:
                update_fields['summary'] = arguments['summary']
            if "description" in arguments:
                update_fields['description'] = arguments['description']
            if "priority" in arguments:
                update_fields['priority'] = {'name': arguments['priority']}
            if "assignee" in arguments:
                update_fields['assignee'] = {'name': arguments['assignee']}
            
            if update_fields:
                issue.update(fields=update_fields)
            
            # Add labels if provided
            if "labels" in arguments:
                for label in arguments['labels']:
                    issue.fields.labels.append(label)
                issue.update(fields={'labels': issue.fields.labels})
            
            result = {
                "success": True,
                "ticket_key": ticket_key,
                "updated_fields": list(update_fields.keys()) + (['labels'] if 'labels' in arguments else [])
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "bulk_transition_tickets":
        try:
            settings = get_jira_settings()
            jira = make_jira_client(settings)
            
            ticket_keys = arguments.get("ticket_keys", [])
            transition_name = arguments.get("transition")
            
            results = {'success': [], 'failed': []}
            
            for ticket_key in ticket_keys:
                try:
                    issue = jira.issue(ticket_key)
                    transitions = jira.transitions(issue)
                    
                    # Find matching transition
                    transition_id = None
                    for t in transitions:
                        if transition_name.lower() in t['name'].lower():
                            transition_id = t['id']
                            break
                    
                    if transition_id:
                        jira.transition_issue(issue, transition_id)
                        results['success'].append(ticket_key)
                    else:
                        results['failed'].append({
                            'ticket': ticket_key,
                            'reason': f"Transition '{transition_name}' not available"
                        })
                except Exception as e:
                    results['failed'].append({
                        'ticket': ticket_key,
                        'reason': str(e)
                    })
            
            result = {
                "success": True,
                "transitioned": len(results['success']),
                "failed": len(results['failed']),
                "details": results
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "add_comment":
        try:
            settings = get_jira_settings()
            jira = make_jira_client(settings)
            
            ticket_key = arguments.get("ticket_key")
            comment_text = arguments.get("comment")
            
            issue = jira.issue(ticket_key)
            jira.add_comment(issue, comment_text)
            
            result = {
                "success": True,
                "ticket_key": ticket_key,
                "comment_added": True
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "analyze_ticket_similarity":
        try:
            settings = get_jira_settings()
            jira = make_jira_client(settings)
            
            ticket_key = arguments.get("ticket_key")
            summary = arguments.get("summary", "")
            description = arguments.get("description", "")
            limit = arguments.get("limit", 5)
            
            # If ticket_key provided, fetch its details
            if ticket_key:
                issue = jira.issue(ticket_key)
                summary = clean_text(issue.fields.summary)
                description = clean_text(issue.fields.description) if issue.fields.description else ""
            
            if not summary:
                return [TextContent(
                    type="text",
                    text=json.dumps({"success": False, "error": "Must provide either ticket_key or summary"}, indent=2)
                )]
            
            similar_tickets = find_similar_tickets(jira, summary, description, limit)
            
            result = {
                "success": True,
                "query_summary": summary[:100],
                "similar_tickets_found": len(similar_tickets),
                "similar_tickets": similar_tickets
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    # PRIORITY 2: SPRINT & PROJECT INTELLIGENCE HANDLERS
    elif name == "get_sprint_analytics":
        try:
            settings = get_jira_settings()
            jira = make_jira_client(settings)
            
            # Get active sprint tickets (simplified - gets recent tickets with sprint field)
            jql = f'project={settings.project_key} AND sprint is not EMPTY AND updated >= -30d'
            issues = jira.search_issues(jql, maxResults=False)
            
            tickets = [format_ticket_data(issue) for issue in issues]
            
            if not tickets:
                return [TextContent(
                    type="text",
                    text=json.dumps({"success": False, "error": "No sprint tickets found"}, indent=2)
                )]
            
            # Calculate sprint metrics
            status_breakdown = Counter([t['status'] for t in tickets])
            assignee_breakdown = Counter([t['assignee'] for t in tickets if t['assignee']])
            
            completed = status_breakdown.get('Done', 0) + status_breakdown.get('Closed', 0)
            in_progress = status_breakdown.get('In Progress', 0)
            todo = status_breakdown.get('To Do', 0) + status_breakdown.get('Open', 0)
            
            velocity = calculate_sprint_velocity([t for t in tickets if t['status'] in ['Done', 'Closed']])
            health = analyze_sprint_health(tickets)
            
            result = {
                "success": True,
                "total_tickets": len(tickets),
                "status_breakdown": dict(status_breakdown),
                "completed": completed,
                "in_progress": in_progress,
                "todo": todo,
                "velocity": velocity,
                "health_score": health['health_score'],
                "health_issues": health['issues'],
                "completion_percentage": health['completion_percentage'],
                "assignee_breakdown": dict(assignee_breakdown)
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "predict_sprint_completion":
        try:
            settings = get_jira_settings()
            jira = make_jira_client(settings)
            
            # Get active sprint tickets
            jql = f'project={settings.project_key} AND sprint is not EMPTY AND updated >= -30d'
            issues = jira.search_issues(jql, maxResults=False)
            
            tickets = [format_ticket_data(issue) for issue in issues]
            
            if not tickets:
                return [TextContent(
                    type="text",
                    text=json.dumps({"success": False, "error": "No sprint tickets found"}, indent=2)
                )]
            
            # Calculate metrics
            completed = [t for t in tickets if t['status'] in ['Done', 'Closed']]
            remaining = [t for t in tickets if t['status'] not in ['Done', 'Closed']]
            
            avg_velocity = len(completed) / 7  # Tickets per day
            predicted_date = predict_completion_date(len(remaining), avg_velocity * 7)
            
            result = {
                "success": True,
                "total_tickets": len(tickets),
                "completed_tickets": len(completed),
                "remaining_tickets": len(remaining),
                "avg_velocity_per_week": round(avg_velocity * 7, 1),
                "predicted_completion_date": predicted_date,
                "on_track": len(remaining) <= len(completed)
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "identify_blockers":
        try:
            settings = get_jira_settings()
            jira = make_jira_client(settings)
            
            sprint_only = arguments.get("sprint_only", False)
            
            # Build query
            jql_parts = [f'project={settings.project_key}', 'status != Done', 'status != Closed']
            if sprint_only:
                jql_parts.append('sprint is not EMPTY')
            
            jql = ' AND '.join(jql_parts)
            issues = jira.search_issues(jql, maxResults=False)
            
            tickets = [format_ticket_data(issue) for issue in issues]
            
            # Identify blockers
            blockers = [t for t in tickets if t.get('blocked_status') and t['blocked_status'].strip()]
            
            # Prioritize by priority and age
            for blocker in blockers:
                created_date = datetime.fromisoformat(blocker['created'].replace('Z', '+00:00'))
                age_days = (datetime.now(created_date.tzinfo) - created_date).days
                blocker['age_days'] = age_days
            
            blockers.sort(key=lambda x: (x['priority'] == 'High', x['age_days']), reverse=True)
            
            result = {
                "success": True,
                "total_active_tickets": len(tickets),
                "blocked_tickets": len(blockers),
                "blocker_percentage": round((len(blockers) / len(tickets) * 100), 1) if tickets else 0,
                "blockers": blockers[:20]  # Top 20 blockers
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "workload_balancing":
        try:
            settings = get_jira_settings()
            jira = make_jira_client(settings)
            
            # Get active tickets
            jql = f'project={settings.project_key} AND status not in (Done, Closed)'
            sprint_name = arguments.get("sprint_name")
            if sprint_name:
                jql += f' AND sprint = "{sprint_name}"'
            else:
                jql += ' AND sprint is not EMPTY'
            
            issues = jira.search_issues(jql, maxResults=False)
            tickets = [format_ticket_data(issue) for issue in issues]
            
            if not tickets:
                return [TextContent(
                    type="text",
                    text=json.dumps({"success": False, "error": "No active tickets found"}, indent=2)
                )]
            
            # Analyze workload
            workload = calculate_workload_distribution(tickets)
            
            # Generate suggestions if requested
            suggestions = []
            if arguments.get("include_suggestions", True) and workload['overloaded']:
                for assignee in workload['overloaded']:
                    assignee_tickets = [t for t in tickets if t['assignee'] == assignee and t['status'] == 'To Do']
                    if assignee_tickets:
                        suggestions.append({
                            'from': assignee,
                            'tickets_to_reassign': [t['ticket_key'] for t in assignee_tickets[:2]],
                            'suggested_to': workload['underloaded'][:2] if workload['underloaded'] else ['Unassigned']
                        })
            
            result = {
                "success": True,
                "total_active_tickets": len(tickets),
                "team_size": len(workload['distribution']),
                "workload_balanced": workload['balanced'],
                "workload_distribution": workload['distribution'],
                "max_load": workload['max_load'],
                "min_load": workload['min_load'],
                "avg_load": workload['avg_load'],
                "overloaded_members": workload['overloaded'],
                "underloaded_members": workload['underloaded'],
                "recommendations": workload['recommendations'],
                "reassignment_suggestions": suggestions
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    # DATA VALIDATION TOOL HANDLERS
    elif name == "validate_export":
        try:
            csv_file = arguments.get("csv_file")
            expected_count = arguments.get("expected_count")
            check_tableau_ready = arguments.get("check_tableau_ready", True)
            
            # Find the latest CSV if none specified
            if not csv_file:
                csv_files = sorted(JIRA_WEEKLY_PULL_FOLDER.glob("*.csv"), key=lambda x: x.stat().st_mtime, reverse=True)
                if not csv_files:
                    return [TextContent(
                        type="text",
                        text=json.dumps({"success": False, "error": f"No CSV files found in {JIRA_WEEKLY_PULL_FOLDER}"}, indent=2)
                    )]
                csv_path = csv_files[0]
            else:
                csv_path = Path(csv_file)
            
            # Validate CSV integrity
            csv_validation = validate_csv_integrity(csv_path)
            
            validations = [csv_validation]
            
            # Check expected count if provided
            if expected_count is not None:
                from validation_utils import validate_row_count
                row_validation = validate_row_count(expected_count, csv_validation.get("row_count", 0))
                validations.append(row_validation)
            
            # Check Tableau readiness
            if check_tableau_ready:
                tableau_columns = ["ticket_key", "summary", "status", "created", "updated"]
                tableau_validation = validate_for_tableau(csv_path, tableau_columns)
                validations.append(tableau_validation)
            
            # Create validation report
            report = create_validation_report("Jira", "export_validation", validations)
            
            result = {
                "success": True,
                "file_validated": str(csv_path),
                "validation_report": report
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "get_validation_report":
        try:
            include_detailed = arguments.get("include_detailed_breakdown", True)
            
            # Find the latest CSV
            csv_files = sorted(JIRA_WEEKLY_PULL_FOLDER.glob("*.csv"), key=lambda x: x.stat().st_mtime, reverse=True)
            if not csv_files:
                return [TextContent(
                    type="text",
                    text=json.dumps({"success": False, "error": f"No CSV files found in {JIRA_WEEKLY_PULL_FOLDER}"}, indent=2)
                )]
            
            csv_path = csv_files[0]
            
            # Load and analyze the CSV
            import csv as csv_module
            tickets = []
            with open(csv_path, 'r', encoding='utf-8', newline='') as f:
                reader = csv_module.DictReader(f)
                tickets = list(reader)
            
            # CSV integrity check
            csv_validation = validate_csv_integrity(csv_path)
            
            # Status breakdown
            status_counts = Counter([t.get('status', 'Unknown') for t in tickets])
            
            # Build comprehensive report
            report = {
                "timestamp": datetime.now().isoformat(),
                "file": str(csv_path),
                "file_modified": datetime.fromtimestamp(csv_path.stat().st_mtime).isoformat(),
                "overall_status": "PASSED" if csv_validation["valid"] else "FAILED",
                "total_records": len(tickets),
                "csv_integrity": csv_validation,
                "data_checksum": calculate_checksum(tickets)
            }
            
            if include_detailed:
                report["status_breakdown"] = dict(status_counts)
                report["store_numbers"] = {
                    "with_store": sum(1 for t in tickets if t.get('store_number')),
                    "without_store": sum(1 for t in tickets if not t.get('store_number'))
                }
                
                # Priority breakdown
                priority_counts = Counter([t.get('priority', 'Unknown') for t in tickets])
                report["priority_breakdown"] = dict(priority_counts)
                
                # Assignee breakdown
                assignee_counts = Counter([t.get('assignee', 'Unassigned') for t in tickets])
                report["assignee_breakdown"] = dict(assignee_counts)
            
            result = {
                "success": True,
                "validation_report": report
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "list_exports":
        try:
            limit = arguments.get("limit", 10)
            
            # Ensure folder exists
            JIRA_WEEKLY_PULL_FOLDER.mkdir(exist_ok=True)
            
            # List all CSV files
            csv_files = sorted(JIRA_WEEKLY_PULL_FOLDER.glob("*.csv"), key=lambda x: x.stat().st_mtime, reverse=True)
            
            exports = []
            for csv_file in csv_files[:limit]:
                stat = csv_file.stat()
                validation = validate_csv_integrity(csv_file)
                
                exports.append({
                    "filename": csv_file.name,
                    "full_path": str(csv_file),
                    "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                    "size_kb": round(stat.st_size / 1024, 2),
                    "row_count": validation.get("row_count", 0),
                    "valid": validation.get("valid", False),
                    "checksum": validation.get("checksum", "unknown")
                })
            
            result = {
                "success": True,
                "export_folder": str(JIRA_WEEKLY_PULL_FOLDER),
                "total_exports": len(csv_files),
                "showing": len(exports),
                "exports": exports
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "validate_data_quality":
        try:
            import csv as csv_module
            
            # Get CSV file path
            csv_file = arguments.get("csv_file")
            if csv_file:
                csv_path = Path(csv_file)
            else:
                # Find latest export
                csv_files = sorted(JIRA_WEEKLY_PULL_FOLDER.glob("*.csv"), key=lambda x: x.stat().st_mtime, reverse=True)
                if not csv_files:
                    return [TextContent(
                        type="text",
                        text=json.dumps({"success": False, "error": "No CSV files found in Jira Weekly Pull folder"}, indent=2)
                    )]
                csv_path = csv_files[0]
            
            if not csv_path.exists():
                return [TextContent(
                    type="text",
                    text=json.dumps({"success": False, "error": f"File not found: {csv_path}"}, indent=2)
                )]
            
            # Load tickets from CSV
            with open(csv_path, 'r', encoding='utf-8', newline='') as f:
                reader = csv_module.DictReader(f)
                tickets = list(reader)
            
            # Calculate data quality score
            quality_report = calculate_data_quality_score(tickets)
            
            result = {
                "success": True,
                "file": str(csv_path),
                "quality_report": quality_report
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "validate_store_numbers":
        try:
            import csv as csv_module
            from validation_utils import validate_store_numbers as validate_stores_func
            
            # Get CSV file path
            csv_file = arguments.get("csv_file")
            if csv_file:
                csv_path = Path(csv_file)
            else:
                # Find latest export
                csv_files = sorted(JIRA_WEEKLY_PULL_FOLDER.glob("*.csv"), key=lambda x: x.stat().st_mtime, reverse=True)
                if not csv_files:
                    return [TextContent(
                        type="text",
                        text=json.dumps({"success": False, "error": "No CSV files found in Jira Weekly Pull folder"}, indent=2)
                    )]
                csv_path = csv_files[0]
            
            if not csv_path.exists():
                return [TextContent(
                    type="text",
                    text=json.dumps({"success": False, "error": f"File not found: {csv_path}"}, indent=2)
                )]
            
            # Load tickets from CSV
            with open(csv_path, 'r', encoding='utf-8', newline='') as f:
                reader = csv_module.DictReader(f)
                tickets = list(reader)
            
            # Validate store numbers
            validation_result = validate_stores_func(tickets)
            
            result = {
                "success": True,
                "file": str(csv_path),
                "validation": validation_result
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "generate_weekly_summary":
        try:
            import csv as csv_module
            
            # Get CSV file path
            csv_file = arguments.get("csv_file")
            save_report = arguments.get("save_report", False)
            
            if csv_file:
                csv_path = Path(csv_file)
            else:
                # Find latest export
                csv_files = sorted(JIRA_WEEKLY_PULL_FOLDER.glob("*.csv"), key=lambda x: x.stat().st_mtime, reverse=True)
                if not csv_files:
                    return [TextContent(
                        type="text",
                        text=json.dumps({"success": False, "error": "No CSV files found in Jira Weekly Pull folder"}, indent=2)
                    )]
                csv_path = csv_files[0]
            
            if not csv_path.exists():
                return [TextContent(
                    type="text",
                    text=json.dumps({"success": False, "error": f"File not found: {csv_path}"}, indent=2)
                )]
            
            # Load tickets from CSV
            with open(csv_path, 'r', encoding='utf-8', newline='') as f:
                reader = csv_module.DictReader(f)
                tickets = list(reader)
            
            # Generate weekly summary
            summary_report = generate_weekly_summary(tickets)
            
            # Optionally save report to file
            report_file = None
            if save_report and summary_report.get("success"):
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                report_path = JIRA_WEEKLY_PULL_FOLDER / f'weekly_summary_{timestamp}.md'
                with open(report_path, 'w', encoding='utf-8') as f:
                    f.write(summary_report["markdown"])
                report_file = str(report_path)
            
            result = {
                "success": summary_report.get("success", False),
                "file_analyzed": str(csv_path),
                "report": summary_report.get("markdown", ""),
                "metrics": summary_report.get("metrics", {})
            }
            
            if report_file:
                result["saved_to"] = report_file
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "analyze_store":
        try:
            import csv as csv_module
            
            store_number = arguments.get("store_number")
            if not store_number:
                return [TextContent(
                    type="text",
                    text=json.dumps({"success": False, "error": "store_number is required"}, indent=2)
                )]
            
            # Get CSV file path
            csv_file = arguments.get("csv_file")
            if csv_file:
                csv_path = Path(csv_file)
            else:
                # Find latest export
                csv_files = sorted(JIRA_WEEKLY_PULL_FOLDER.glob("*.csv"), key=lambda x: x.stat().st_mtime, reverse=True)
                if not csv_files:
                    return [TextContent(
                        type="text",
                        text=json.dumps({"success": False, "error": "No CSV files found in Jira Weekly Pull folder"}, indent=2)
                    )]
                csv_path = csv_files[0]
            
            if not csv_path.exists():
                return [TextContent(
                    type="text",
                    text=json.dumps({"success": False, "error": f"File not found: {csv_path}"}, indent=2)
                )]
            
            # Load tickets from CSV
            with open(csv_path, 'r', encoding='utf-8', newline='') as f:
                reader = csv_module.DictReader(f)
                tickets = list(reader)
            
            # Analyze store
            store_analysis = analyze_store(tickets, store_number)
            
            result = {
                "success": store_analysis.get("success", False),
                "file_analyzed": str(csv_path),
                "analysis": store_analysis
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "analyze_ticket_age":
        try:
            import csv as csv_module
            
            # Get CSV file path
            csv_file = arguments.get("csv_file")
            if csv_file:
                csv_path = Path(csv_file)
            else:
                # Find latest export
                csv_files = sorted(JIRA_WEEKLY_PULL_FOLDER.glob("*.csv"), key=lambda x: x.stat().st_mtime, reverse=True)
                if not csv_files:
                    return [TextContent(
                        type="text",
                        text=json.dumps({"success": False, "error": "No CSV files found in Jira Weekly Pull folder"}, indent=2)
                    )]
                csv_path = csv_files[0]
            
            if not csv_path.exists():
                return [TextContent(
                    type="text",
                    text=json.dumps({"success": False, "error": f"File not found: {csv_path}"}, indent=2)
                )]
            
            # Load tickets from CSV
            with open(csv_path, 'r', encoding='utf-8', newline='') as f:
                reader = csv_module.DictReader(f)
                tickets = list(reader)
            
            # Analyze ticket age
            age_analysis = analyze_ticket_age(tickets)
            
            result = {
                "success": age_analysis.get("success", False),
                "file_analyzed": str(csv_path),
                "analysis": age_analysis
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    elif name == "validate_jira_servicenow_sync":
        try:
            import csv as csv_module
            
            # Get CSV file path
            csv_file = arguments.get("csv_file")
            sql_mcp_url = arguments.get("sql_mcp_url", "http://10.16.15.179:8787")
            
            if csv_file:
                csv_path = Path(csv_file)
            else:
                # Find latest export
                csv_files = sorted(JIRA_WEEKLY_PULL_FOLDER.glob("*.csv"), key=lambda x: x.stat().st_mtime, reverse=True)
                if not csv_files:
                    return [TextContent(
                        type="text",
                        text=json.dumps({"success": False, "error": "No CSV files found in Jira Weekly Pull folder"}, indent=2)
                    )]
                csv_path = csv_files[0]
            
            if not csv_path.exists():
                return [TextContent(
                    type="text",
                    text=json.dumps({"success": False, "error": f"File not found: {csv_path}"}, indent=2)
                )]
            
            # Load tickets from CSV
            with open(csv_path, 'r', encoding='utf-8', newline='') as f:
                reader = csv_module.DictReader(f)
                tickets = list(reader)
            
            # Compare with ServiceNow database
            sync_validation = compare_jira_sql_counts(tickets, sql_mcp_url)
            
            result = {
                "success": sync_validation.get("success", False),
                "jira_file": str(csv_path),
                "sql_mcp_url": sql_mcp_url,
                "validation": sync_validation
            }
            
            return [TextContent(
                type="text",
                text=json.dumps(result, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"success": False, "error": str(e)}, indent=2)
            )]
    
    else:
        return [TextContent(
            type="text",
            text=json.dumps({"error": f"Unknown tool: {name}"}, indent=2)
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
