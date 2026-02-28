#!/usr/bin/env python3
"""
SQL Server REST API Bridge
==========================
Provides a REST API interface to SQL Server for the APTech Store Risk Model.

Endpoints:
    POST /query - Execute a SQL query and return JSON results

Usage:
    python sql_rest_bridge.py

Configuration:
    Set environment variables or edit the config below for your SQL Server connection.
"""

import os
import json
from datetime import datetime, date
from decimal import Decimal
from flask import Flask, request, jsonify
import pyodbc

# =============================================================================
# CONFIGURATION
# =============================================================================

# SQL Server connection settings - update these for your environment
SQL_SERVER = os.getenv("SQL_SERVER", "YOUR_SQL_SERVER_HOST")
SQL_DATABASE = os.getenv("SQL_DATABASE", "YOUR_DATABASE_NAME")
SQL_USERNAME = os.getenv("SQL_USERNAME", "")  # Leave empty for Windows Auth
SQL_PASSWORD = os.getenv("SQL_PASSWORD", "")  # Leave empty for Windows Auth
SQL_DRIVER = os.getenv("SQL_DRIVER", "ODBC Driver 17 for SQL Server")

# Bridge server settings
BRIDGE_HOST = os.getenv("BRIDGE_HOST", "0.0.0.0")
BRIDGE_PORT = int(os.getenv("BRIDGE_PORT", "8787"))

# =============================================================================
# FLASK APP
# =============================================================================

app = Flask(__name__)


def get_connection_string():
    """Build the ODBC connection string"""
    if SQL_USERNAME and SQL_PASSWORD:
        # SQL Server Authentication
        return (
            f"DRIVER={{{SQL_DRIVER}}};"
            f"SERVER={SQL_SERVER};"
            f"DATABASE={SQL_DATABASE};"
            f"UID={SQL_USERNAME};"
            f"PWD={SQL_PASSWORD};"
            f"TrustServerCertificate=yes;"
        )
    else:
        # Windows Authentication
        return (
            f"DRIVER={{{SQL_DRIVER}}};"
            f"SERVER={SQL_SERVER};"
            f"DATABASE={SQL_DATABASE};"
            f"Trusted_Connection=yes;"
            f"TrustServerCertificate=yes;"
        )


def serialize_value(value):
    """Convert SQL values to JSON-serializable types"""
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bytes):
        return value.hex()
    return value


def execute_query(query):
    """Execute a SQL query and return results as a list of dictionaries"""
    conn = None
    cursor = None
    try:
        conn = pyodbc.connect(get_connection_string(), timeout=30)
        cursor = conn.cursor()
        cursor.execute(query)
        
        # Get column names
        columns = [column[0] for column in cursor.description]
        
        # Fetch all rows and convert to dictionaries
        rows = []
        for row in cursor.fetchall():
            row_dict = {}
            for i, value in enumerate(row):
                row_dict[columns[i]] = serialize_value(value)
            rows.append(row_dict)
        
        return {
            "success": True,
            "data": rows,
            "row_count": len(rows),
            "columns": columns
        }
        
    except pyodbc.Error as e:
        error_msg = str(e)
        return {
            "success": False,
            "error": error_msg,
            "error_type": "database_error"
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "error_type": "general_error"
        }
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


# =============================================================================
# API ENDPOINTS
# =============================================================================

@app.route('/query', methods=['POST'])
def query_endpoint():
    """Execute a SQL query
    
    Request body:
        {"query": "SELECT * FROM table"}
    
    Response:
        {"success": true, "data": [...], "row_count": N, "columns": [...]}
    """
    try:
        data = request.get_json()
        
        if not data or 'query' not in data:
            return jsonify({
                "success": False,
                "error": "Missing 'query' in request body",
                "error_type": "bad_request"
            }), 400
        
        query = data['query']
        
        # Basic SQL injection protection - block dangerous statements
        dangerous_keywords = ['DROP', 'DELETE', 'TRUNCATE', 'ALTER', 'CREATE', 'INSERT', 'UPDATE', 'EXEC', 'EXECUTE']
        query_upper = query.upper()
        for keyword in dangerous_keywords:
            if keyword in query_upper and 'SELECT' not in query_upper[:10]:
                return jsonify({
                    "success": False,
                    "error": f"Query type not allowed for safety: {keyword}",
                    "error_type": "forbidden"
                }), 403
        
        result = execute_query(query)
        
        if result["success"]:
            return jsonify(result), 200
        else:
            return jsonify(result), 500
            
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e),
            "error_type": "server_error"
        }), 500


@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    try:
        # Test database connection
        result = execute_query("SELECT 1 AS test")
        if result["success"]:
            return jsonify({
                "status": "healthy",
                "database": "connected",
                "timestamp": datetime.now().isoformat()
            }), 200
        else:
            return jsonify({
                "status": "unhealthy",
                "database": "disconnected",
                "error": result.get("error"),
                "timestamp": datetime.now().isoformat()
            }), 503
    except Exception as e:
        return jsonify({
            "status": "unhealthy",
            "database": "error",
            "error": str(e),
            "timestamp": datetime.now().isoformat()
        }), 503


@app.route('/', methods=['GET'])
def root():
    """Root endpoint with API info"""
    return jsonify({
        "name": "SQL Server REST API Bridge",
        "version": "1.0.0",
        "endpoints": {
            "POST /query": "Execute a SQL query",
            "GET /health": "Health check",
            "GET /": "API info"
        },
        "usage": {
            "query": {
                "method": "POST",
                "body": {"query": "SELECT * FROM your_table"},
                "response": {"success": True, "data": [], "row_count": 0, "columns": []}
            }
        }
    }), 200


# =============================================================================
# MAIN
# =============================================================================

if __name__ == '__main__':
    print("=" * 60)
    print("SQL Server REST API Bridge")
    print("=" * 60)
    print(f"Server:   {SQL_SERVER}")
    print(f"Database: {SQL_DATABASE}")
    print(f"Auth:     {'SQL Server' if SQL_USERNAME else 'Windows'}")
    print(f"Driver:   {SQL_DRIVER}")
    print("=" * 60)
    print(f"Starting bridge on http://{BRIDGE_HOST}:{BRIDGE_PORT}")
    print("=" * 60)
    
    app.run(host=BRIDGE_HOST, port=BRIDGE_PORT, debug=False)
