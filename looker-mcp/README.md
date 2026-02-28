# Looker Web Control + Semantic Coach MCP

A multi-capability Model Context Protocol (MCP) server that provides browser automation, data modeling guidance, and visual feedback for working with Looker Pro.

## What is this?

This MCP combines four coordinated capabilities to make Claude Desktop your Looker assistant:

1. **Web Control MCP (Primary)** - Controls Looker Pro web UI
   - Navigates menus, resources, Explore, LookML, Admin
   - Takes screenshots/snapshots
   - Sends visual feedback to Claude Desktop

2. **Looker Modeling Coach MCP** - Data modeling guidance
   - Explains dimensions, measures, Explores
   - Helps design data the way you want
   - Guides LookML concepts step-by-step

3. **Data Ingestion MCP** - CSV to BigQuery pipeline
   - Guides CSV → SQL → BigQuery workflow
   - Explains schema decisions, datatypes, joins
   - Ensures Looker-friendly modeling

4. **Context Memory MCP** - Persistent preferences
   - Remembers your preferred naming conventions
   - Stores dimension layouts and metric definitions
   - Prevents re-explaining basics repeatedly

## What you can do

### 1️⃣ CSV → BigQuery (guided, visual)

```
You: "Help me upload this CSV to BigQuery"

Claude (via MCP):
1. Analyzes CSV structure and types
2. Suggests BigQuery schema with correct datatypes
3. Generates DDL and load commands
4. Validates after upload
5. Takes snapshot → explains what worked, what to adjust
```

### 2️⃣ Looker Setup (menu + resources)

```
You: "Show me where to configure connections"

Claude (via MCP):
1. Launches Looker in browser
2. Navigates to Admin → Connections
3. Takes snapshot
4. Explains what you're seeing, what to do next
```

### 3️⃣ Dimensions & Measures (your way)

```
You: "Why does this dimension behave wrong?"

Claude (via MCP):
1. Takes snapshot of your LookML or Explore view
2. Analyzes the issue
3. Explains the problem and how to fix it
4. Suggests correct LookML
```

### 4️⃣ Live "Look Over My Shoulder" Mode

```
You: "Watch while I build this explore"

Claude (via MCP):
1. Takes periodic snapshots as you work
2. Provides real-time guidance
3. Acts as instructor/reviewer/guardrail
4. Catches issues before they become problems
```

## Installation

### Prerequisites

- Python 3.8+
- pip
- Claude Desktop

### Setup

```bash
# Clone or download this repository
cd LookerMCP

# Run setup script
chmod +x setup.sh
./setup.sh
```

### Configure Claude Desktop

The setup script will generate a configuration. Add it to your Claude Desktop config:

**macOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
**Windows**: `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "looker-mcp": {
      "command": "python3",
      "args": ["/path/to/LookerMCP/looker_mcp_server.py"],
      "env": {}
    }
  }
}
```

Restart Claude Desktop.

## Usage Examples

### Example 1: Launching Looker and Taking a Snapshot

```
You: "Open my Looker instance and show me the Explore page"

Claude will:
1. Use launch_looker tool with your URL
2. Navigate to Explore section
3. Take snapshot
4. Display screenshot for analysis
```

### Example 2: Analyzing a CSV for BigQuery

```
You: "I have sales_data.csv - help me load it to BigQuery"

Claude will:
1. Use analyze_csv tool
2. Show column types and samples
3. Use suggest_bigquery_schema tool
4. Generate DDL and bq load command
5. Guide you through validation
```

### Example 3: LookML Dimension Help

```
You: "I need a dimension for order_date in my view"

Claude will:
1. Use suggest_dimension tool
2. Recommend dimension_group for dates
3. Show proper LookML syntax
4. Explain best practices
```

### Example 4: Remember Your Preferences

```
You: "I always want metrics to end with _total"

Claude will:
1. Use remember_preference tool
2. Store this naming convention
3. Apply it automatically in future suggestions
```

## Available Tools

### Web Control Tools

- `launch_looker` - Launch Looker in browser
- `navigate_looker` - Navigate to specific sections
- `take_snapshot` - Capture screenshot for analysis
- `click_element` - Click UI elements
- `type_text` - Type into input fields
- `close_browser` - Close browser session

### Modeling Coach Tools

- `explain_lookml` - Explain LookML code in plain language
- `suggest_dimension` - Get dimension modeling suggestions
- `suggest_measure` - Get measure modeling suggestions

### Data Ingestion Tools

- `analyze_csv` - Analyze CSV structure and types
- `suggest_bigquery_schema` - Generate BigQuery DDL

### Context Memory Tools

- `remember_preference` - Store user preferences
- `get_preferences` - Retrieve stored preferences

## Resources

The MCP provides several built-in resources:

- **User Preferences & Context** - Your learned patterns
- **LookML Basics Guide** - Fundamental concepts
- **Dimensions & Measures Guide** - Modeling best practices
- **Data Modeling for Looker** - Schema design principles
- **Recent Screenshots** - Last 5 snapshots automatically available

## Architecture

```
Looker Pro (Web)
      ↓
Web Control MCP
      ↓ (snapshots + context)
Claude Desktop
      ↓
Explanations, guidance, corrections
```

The MCP acts as a bridge between:
- Your Looker instance (via browser automation)
- Your data files (CSV, etc.)
- Claude Desktop (for AI-powered guidance)
- Your preferences (persistent memory)

## Configuration

User context and preferences are stored in:
- `~/.looker_mcp/user_context.json` - Preferences
- `~/.looker_mcp/screenshots/` - Captured snapshots

## Troubleshooting

### Browser won't launch
- Ensure Playwright browsers are installed: `playwright install chromium`
- Try running in headless mode: `launch_looker(url="...", headless=True)`

### Can't see MCP in Claude Desktop
- Check that `claude_desktop_config.json` has correct path
- Restart Claude Desktop completely
- Check Python path: `which python3`

### CSV analysis fails
- Ensure pandas is installed: `pip install pandas`
- Check CSV file path is correct
- Verify CSV is properly formatted

### Screenshots not saving
- Check directory permissions: `ls -la ~/.looker_mcp/`
- Ensure directory exists: `mkdir -p ~/.looker_mcp/screenshots`

## Development

### Project Structure

```
LookerMCP/
├── looker_mcp_server.py    # Main MCP server
├── requirements.txt         # Python dependencies
├── setup.sh                # Installation script
└── README.md               # This file
```

### Running in Development

```bash
# Install in development mode
pip install -e .

# Run server directly
python3 looker_mcp_server.py
```

### Adding New Tools

1. Add tool definition in `list_tools()` method
2. Add handler in `call_tool()` method
3. Implement tool method (e.g., `_my_new_tool()`)
4. Update README with usage example

## Contributing

Contributions welcome! Areas for improvement:

- Enhanced LookML parsing and validation
- More sophisticated dimension/measure suggestions
- Integration with Looker API for programmatic access
- Support for other databases beyond BigQuery
- Advanced context learning from user patterns

## License

MIT License - see LICENSE file for details

## Credits

Built with:
- [Model Context Protocol](https://github.com/anthropics/mcp) - MCP SDK
- [Playwright](https://playwright.dev/) - Browser automation
- [Pandas](https://pandas.pydata.org/) - CSV analysis

Inspired by the Tableau MCP pattern of combining browser control with semantic guidance.

---

**Need help?** Open an issue or start a discussion in Claude Desktop with "Help me with Looker MCP"
