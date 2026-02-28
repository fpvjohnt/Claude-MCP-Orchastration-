"""
Web Server for Spark MCP
Serves analytics results as interactive HTML dashboards
"""

import logging
import threading
from pathlib import Path
from typing import Dict, Any, Optional
from flask import Flask, render_template_string, jsonify, send_file
import json

logger = logging.getLogger(__name__)

# Global web server instance
_server_thread: Optional[threading.Thread] = None
_server_app: Optional[Flask] = None
_server_port = 8080
_server_running = False

# Storage for dashboard data
_dashboard_data = {}


def create_app() -> Flask:
    """Create Flask application"""
    app = Flask(__name__)
    
    @app.route('/')
    def index():
        """Dashboard listing page"""
        html = """
        <!DOCTYPE html>
        <html>
        <head>
            <title>Spark Analytics Dashboard</title>
            <style>
                body { 
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
                    max-width: 1200px; 
                    margin: 50px auto; 
                    padding: 20px;
                    background: #f5f5f5;
                }
                h1 { color: #e25822; }
                .dashboard-list { 
                    background: white; 
                    padding: 20px; 
                    border-radius: 8px;
                    box-shadow: 0 2px 4px rgba(0,0,0,0.1);
                }
                .dashboard-item {
                    padding: 15px;
                    margin: 10px 0;
                    background: #f9f9f9;
                    border-left: 4px solid #e25822;
                    border-radius: 4px;
                }
                .dashboard-item a {
                    color: #e25822;
                    text-decoration: none;
                    font-weight: bold;
                }
                .dashboard-item a:hover { text-decoration: underline; }
                .timestamp { color: #666; font-size: 0.9em; }
            </style>
        </head>
        <body>
            <h1>🔥 Spark Analytics Dashboards</h1>
            <div class="dashboard-list">
                {% if dashboards %}
                    {% for id, data in dashboards.items() %}
                    <div class="dashboard-item">
                        <a href="/dashboard/{{ id }}">{{ data.title }}</a>
                        <p>{{ data.description }}</p>
                        <span class="timestamp">{{ data.timestamp }}</span>
                    </div>
                    {% endfor %}
                {% else %}
                    <p>No dashboards yet. Run Spark analytics to generate dashboards!</p>
                {% endif %}
            </div>
        </body>
        </html>
        """
        return render_template_string(html, dashboards=_dashboard_data)
    
    @app.route('/dashboard/<dashboard_id>')
    def show_dashboard(dashboard_id):
        """Display specific dashboard"""
        if dashboard_id not in _dashboard_data:
            return "Dashboard not found", 404
        
        data = _dashboard_data[dashboard_id]
        return render_template_string(data['html'])
    
    @app.route('/api/dashboards')
    def list_dashboards():
        """API endpoint for dashboard list"""
        return jsonify({
            "dashboards": [
                {
                    "id": id,
                    "title": data["title"],
                    "description": data["description"],
                    "url": f"http://localhost:{_server_port}/dashboard/{id}"
                }
                for id, data in _dashboard_data.items()
            ]
        })
    
    @app.route('/health')
    def health():
        """Health check endpoint"""
        return jsonify({"status": "ok", "port": _server_port})
    
    return app


def start_server(port: int = 8080) -> Dict[str, Any]:
    """
    Start the web server in a background thread
    
    Args:
        port: Port to run server on (default: 8080)
    
    Returns:
        dict: Server status and URL
    """
    global _server_thread, _server_app, _server_port, _server_running
    
    if _server_running:
        return {
            "success": False,
            "error": "Server already running",
            "url": f"http://localhost:{_server_port}"
        }
    
    try:
        _server_port = port
        _server_app = create_app()
        
        def run_server():
            _server_app.run(host='0.0.0.0', port=_server_port, debug=False, use_reloader=False)
        
        _server_thread = threading.Thread(target=run_server, daemon=True)
        _server_thread.start()
        _server_running = True
        
        logger.info(f"Web server started on port {port}")
        
        return {
            "success": True,
            "url": f"http://localhost:{port}",
            "message": f"Dashboard server running at http://localhost:{port}"
        }
    
    except Exception as e:
        logger.error(f"Failed to start server: {e}")
        return {
            "success": False,
            "error": str(e)
        }


def stop_server() -> Dict[str, Any]:
    """Stop the web server"""
    global _server_running
    
    if not _server_running:
        return {
            "success": False,
            "error": "Server not running"
        }
    
    _server_running = False
    
    return {
        "success": True,
        "message": "Server stopped"
    }


def publish_dashboard(
    dashboard_id: str,
    title: str,
    html_content: str,
    description: str = ""
) -> Dict[str, Any]:
    """
    Publish a dashboard to the web server
    
    Args:
        dashboard_id: Unique ID for the dashboard
        title: Dashboard title
        html_content: HTML content to display
        description: Brief description
    
    Returns:
        dict: Status and dashboard URL
    """
    from datetime import datetime
    
    _dashboard_data[dashboard_id] = {
        "title": title,
        "description": description,
        "html": html_content,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    
    logger.info(f"Published dashboard: {title}")
    
    return {
        "success": True,
        "dashboard_id": dashboard_id,
        "url": f"http://localhost:{_server_port}/dashboard/{dashboard_id}",
        "message": f"Dashboard published. View at: http://localhost:{_server_port}/dashboard/{dashboard_id}"
    }


def generate_html_report(
    title: str,
    data: list,
    chart_type: str = "table"
) -> str:
    """
    Generate HTML report from data
    
    Args:
        title: Report title
        data: List of dicts with data
        chart_type: table, bar, line
    
    Returns:
        str: HTML content
    """
    if not data:
        data = []
    
    # Convert data to JSON for JavaScript
    data_json = json.dumps(data)
    
    # Generate table HTML
    table_html = ""
    if data:
        columns = list(data[0].keys())
        table_html = f"""
        <table>
            <thead>
                <tr>{''.join(f'<th>{col}</th>' for col in columns)}</tr>
            </thead>
            <tbody>
                {''.join(
                    '<tr>' + ''.join(f'<td>{row.get(col, "")}</td>' for col in columns) + '</tr>'
                    for row in data[:100]  # Limit to 100 rows
                )}
            </tbody>
        </table>
        """
    
    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>{title}</title>
        <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
        <style>
            body {{ 
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
                max-width: 1400px; 
                margin: 30px auto; 
                padding: 20px;
                background: #f5f5f5;
            }}
            h1 {{ color: #e25822; }}
            .container {{
                background: white;
                padding: 30px;
                border-radius: 8px;
                box-shadow: 0 2px 8px rgba(0,0,0,0.1);
            }}
            table {{
                width: 100%;
                border-collapse: collapse;
                margin: 20px 0;
            }}
            th, td {{
                padding: 12px;
                text-align: left;
                border-bottom: 1px solid #ddd;
            }}
            th {{
                background: #e25822;
                color: white;
                font-weight: bold;
            }}
            tr:hover {{ background: #f5f5f5; }}
            .chart-container {{
                margin: 30px 0;
                height: 400px;
            }}
            .stats {{
                display: flex;
                gap: 20px;
                margin: 20px 0;
            }}
            .stat-card {{
                flex: 1;
                padding: 20px;
                background: #f9f9f9;
                border-radius: 4px;
                border-left: 4px solid #e25822;
            }}
            .stat-value {{
                font-size: 2em;
                font-weight: bold;
                color: #e25822;
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <h1>{title}</h1>
            
            <div class="stats">
                <div class="stat-card">
                    <div>Total Records</div>
                    <div class="stat-value">{len(data)}</div>
                </div>
                <div class="stat-card">
                    <div>Columns</div>
                    <div class="stat-value">{len(data[0].keys()) if data else 0}</div>
                </div>
            </div>
            
            {table_html}
            
            <p><a href="/">← Back to Dashboard List</a></p>
        </div>
        
        <script>
            const data = {data_json};
            console.log('Dashboard data loaded:', data.length, 'rows');
        </script>
    </body>
    </html>
    """
    
    return html


def get_server_status() -> Dict[str, Any]:
    """Get current server status"""
    return {
        "running": _server_running,
        "port": _server_port if _server_running else None,
        "url": f"http://localhost:{_server_port}" if _server_running else None,
        "dashboard_count": len(_dashboard_data)
    }
