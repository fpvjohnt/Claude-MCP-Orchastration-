# Tableau MCP Server

A Model Context Protocol (MCP) server that provides tools to interact with Tableau Server via the REST API.

## Features

This MCP server provides the following tools:

- **list_workbooks**: List all Tableau workbooks on the server
- **get_workbook_details**: Get detailed information about a specific workbook including views/dashboards
- **publish_workbook**: Publish or update a Tableau workbook (.twb or .twbx file)
- **list_datasources**: List all data sources on the Tableau server
- **refresh_datasource**: Trigger a refresh of a specific data source
- **download_workbook**: Download a workbook file from Tableau Server

## Prerequisites

- Python 3.7+
- Access to Tableau Server (https://tableau.nordstrom.com)
- Personal Access Token from Tableau Server

## Setup Instructions

### 1. Get Your Tableau Personal Access Token

1. Go to https://tableau.nordstrom.com
2. Click your profile → **My Account Settings**
3. Find the **Personal Access Tokens** section
4. Click **Create new token**
5. Give it a name (e.g., "MCP Server")
6. **Copy both the token name and token value immediately** (you can't see it again!)
7. Also note your **site name** (the subpath in your Tableau URL after `/t/`)
   - Example: If your URL is `https://tableau.nordstrom.com/t/myteam`, your site name is `myteam`
   - If you use the default site (no `/t/` in URL), leave site name empty

### 2. Installation (Already Done!)

The virtual environment and dependencies are already installed in:
- Location: `~/mcp-servers/tableau/`
- Virtual environment: `~/mcp-servers/tableau/venv/`

### 3. Configure Warp to Use This MCP Server

You need to add this server to your Warp MCP configuration:

1. Open Warp
2. Go to **Warp Drive** → **MCP Servers** → **+ Add**
3. Paste the following configuration (replace the placeholder values with your actual credentials):

```json
{
  "Tableau": {
    "command": "/Users/nrjs/mcp-servers/tableau/venv/bin/python",
    "args": ["/Users/nrjs/mcp-servers/tableau/tableau_mcp_server.py"],
    "env": {
      "TABLEAU_SERVER": "https://tableau.nordstrom.com",
      "TABLEAU_SITE": "YOUR_SITE_NAME_HERE",
      "TABLEAU_TOKEN_NAME": "YOUR_TOKEN_NAME_HERE",
      "TABLEAU_TOKEN_VALUE": "YOUR_TOKEN_VALUE_HERE"
    }
  }
}
```

**Important:** Replace these values:
- `YOUR_SITE_NAME_HERE` - Your Tableau site name (or leave empty `""` for default site)
- `YOUR_TOKEN_NAME_HERE` - The name you gave your Personal Access Token
- `YOUR_TOKEN_VALUE_HERE` - The token value you copied

4. Click **Add Server**
5. Click **Start** to start the server

## Usage Examples

Once configured in Warp, you can use Claude to interact with Tableau:

### List Your Workbooks
```
"What workbooks do I have on Tableau?"
```

### Get Workbook Details
```
"Show me the details of my 'Weekly Dashboard' workbook"
```

### Publish/Update a Workbook
```
"Publish my Weekly_Dashboard.twbx file to the Analytics project"
```

### List Data Sources
```
"What data sources are available on Tableau?"
```

### Refresh a Data Source
```
"Refresh the ServiceNow_Data data source"
```

### Download a Workbook
```
"Download my Weekly Dashboard workbook"
```

## Troubleshooting

### Authentication Errors

If you see authentication errors:
1. Verify your token hasn't expired
2. Check that you copied the token name and value correctly
3. Verify your site name is correct (check your Tableau URL)

### Server Not Starting

View the logs in Warp:
1. Go to **Warp Drive** → **MCP Servers**
2. Find the Tableau server
3. Click **View Logs**

### Testing the Connection

You can test the server manually:
```bash
cd ~/mcp-servers/tableau
source venv/bin/activate

# Set environment variables
export TABLEAU_SERVER="https://tableau.nordstrom.com"
export TABLEAU_SITE="your_site_name"
export TABLEAU_TOKEN_NAME="your_token_name"
export TABLEAU_TOKEN_VALUE="your_token_value"

# Test the connection
python -c "import tableauserverclient as TSC; server = TSC.Server('$TABLEAU_SERVER'); auth = TSC.PersonalAccessTokenAuth('$TABLEAU_TOKEN_NAME', '$TABLEAU_TOKEN_VALUE', '$TABLEAU_SITE'); server.auth.sign_in(auth); print('✅ Connected successfully!'); server.auth.sign_out()"
```

## Integration with Your Workflow

This MCP server fits into your Phase 3 automation:

- **Phase 1**: Data Collection (ServiceNow SQL MCP)
- **Phase 2**: Data Processing (JIRA MCP, CSV processing)
- **Phase 3**: Tableau Publishing ← **This MCP Server!**
- **Phase 4**: Monitoring & Validation

You can now automate your Wednesday afternoon dashboard publishing process!

## Security Notes

- Keep your Personal Access Token secure - treat it like a password
- Never commit the token to version control
- The token is stored as an environment variable in Warp's configuration
- Tokens can be revoked at any time from Tableau's My Account Settings

## File Structure

```
~/mcp-servers/tableau/
├── tableau_mcp_server.py    # Main MCP server implementation
├── README.md                 # This file
└── venv/                     # Python virtual environment
    └── ...
```

## API Documentation

For more information about the Tableau Server Client library:
- [Official Documentation](https://tableau.github.io/server-client-python/docs/)
- [GitHub Repository](https://github.com/tableau/server-client-python)
