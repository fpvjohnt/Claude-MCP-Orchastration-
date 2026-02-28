# Tableau Desktop MCP Server

A Model Context Protocol (MCP) server that controls **Tableau Desktop** locally on macOS using AppleScript.

## What This Does

This MCP server lets you automate Tableau Desktop through AI assistants like Warp. Unlike the Tableau Server MCP (which requires REST API access), this works entirely locally on your Mac.

## Features

### Basic Control
- **launch_tableau**: Launch Tableau Desktop
- **quit_tableau**: Quit Tableau Desktop
- **check_tableau_status**: Check if Tableau is running
- **get_workbook_info**: Get info about currently open workbook and which version is running
- **open_workbook**: Open a .twb or .twbx file

### Visual Intelligence
- **take_screenshot**: Capture what's currently visible in Tableau (AI can see it!)
- **inspect_ui**: Get list of available menus and UI elements
- **analyze_workbook**: Parse .twb/.twbx files to understand worksheets, data sources, and fields

### Actions
- **refresh_data**: Refresh all data sources in the current workbook
- **click_menu**: Click any menu item programmatically
- **export_workbook**: Trigger the export dialog

## Prerequisites

- macOS (required for AppleScript)
- Tableau Desktop installed (you have both 2023.1 and 2024.2 versions)
- Python 3.7+ with MCP library (already installed in venv)

## Setup

### 1. Enable Accessibility Permissions

Some features (like refresh_data) require accessibility permissions:

1. Open **System Settings** → **Privacy & Security** → **Accessibility**
2. Add **Terminal** or **Warp** to the allowed apps
3. Toggle it on

### 2. Add to Warp

1. Open Warp
2. Go to **Warp Drive** → **MCP Servers** → **+ Add**
3. Paste this configuration:

```json
{
  "TableauDesktop": {
    "command": "/Users/nrjs/mcp-servers/tableau/venv/bin/python",
    "args": ["/Users/nrjs/mcp-servers/tableau/tableau_desktop_mcp.py"],
    "env": {}
  }
}
```

4. Click **Add Server**
5. Click **Start**

## Usage Examples

Once configured, you can use natural language:

### Visual Understanding
```
"Take a screenshot of my Tableau workbook and tell me what you see"
"What worksheets are in my current workbook?"
"Show me the data sources and fields in /path/to/workbook.twbx"
"Inspect the Tableau UI and tell me what menus are available"
```

### Intelligent Actions
```
"Look at my Tableau window and tell me if the worksheet looks correct"
"Take a screenshot, then refresh the data if needed"
"Analyze my workbook structure before making changes"
"Click the Data menu and refresh all extracts"
```

### Basic Control
```
"Launch Tableau Desktop"
"Open /Users/nrjs/Documents/my_dashboard.twbx"
"Is Tableau running?"
"What version of Tableau do I have open?"
"Refresh all data in Tableau"
"Quit Tableau Desktop"
```

## Testing the Server

You can test it manually:

```bash
cd /Users/nrjs/mcp-servers/tableau
source venv/bin/activate

# Test the script runs without errors
python tableau_desktop_mcp.py --help
```

## Current Limitations

1. **UI Interaction Required**: Some operations (like save dialogs) can't be fully automated without advanced UI scripting
2. **AppleScript Brittleness**: Menu items and UI elements can change between Tableau versions
3. **No Tableau API**: Tableau Desktop doesn't have a programmatic API like Tableau Server
4. **Single Window**: Works with the frontmost Tableau window

## Extending This Server

This is a **basic** starting point. You can add more tools:

### Possible Enhancements

1. **Export to PDF/PNG**: Automate screenshot/export of specific dashboards
2. **Switch Sheets**: Navigate between worksheets/dashboards
3. **Run Calculations**: Modify calculated fields
4. **Data Source Management**: Connect to new data sources
5. **Python Integration**: Use Tableau Document API to read/modify .twb files programmatically

Want to add more? The code is in `tableau_desktop_mcp.py` - just add new tools to the `list_tools()` and `call_tool()` functions.

## File Structure

```
~/mcp-servers/tableau/
├── tableau_desktop_mcp.py       # Desktop MCP server (AppleScript-based)
├── tableau_mcp_server.py        # Server MCP (REST API-based)
├── README_DESKTOP.md            # This file
├── README.md                    # Server version docs
└── venv/                        # Python virtual environment
```

## Troubleshooting

### AppleScript Errors

If you see "System Events got an error":
1. Check Accessibility permissions (see Setup step 1)
2. Make sure Tableau Desktop is installed in `/Applications/`
3. Try running the AppleScript directly in **Script Editor** to debug

### Wrong Tableau Version

The script tries Apple Silicon 2024.2 first, then Intel 2023.1. If you have a different version:
1. Edit `tableau_desktop_mcp.py`
2. Update the application names in `launch_tableau` and `open_workbook` tools

### MCP Server Not Starting

Check the logs in Warp:
1. **Warp Drive** → **MCP Servers** → **TableauDesktop** → **View Logs**

## Next Steps

Once this basic version is working, let me know what specific Tableau Desktop tasks you want to automate, and I'll help extend it!
