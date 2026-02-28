# JiraPull Utilities

Python scripts for inspecting Jira fields and exporting tickets to CSV using Jira's REST API.

## Prerequisites

- Python 3.11+ (tested with 3.13)
- Jira personal access token with permission to read the target project
- Network access to your Jira instance

## Quick start

1. **Clone and enter the project**

   ```bash
   git clone <repo-url>
   cd JiraPull
   ```

2. **Create a virtual environment (recommended)**

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. **Install dependencies**

   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables**

   Copy the sample configuration and update it with your Jira details.

   ```bash
   cp .env.example .env
   ```

   | Variable | Required | Description |
   |----------|----------|-------------|
   | `JIRA_URL` | ✅ | Base URL of your Jira instance (e.g. `https://your-domain.atlassian.net`). |
   | `JIRA_TOKEN` | ✅ | Jira personal access token. |
   | `JIRA_PROJECT` | ✅ | Jira project key (e.g. `APT`). |
   | `JIRA_CREATED_SINCE` | ⛔️ | Optional date filter (`YYYY-MM-DD`). Defaults to `2025-05-01`. |
   | `JIRA_EXPORT_FILE` | ⛔️ | Destination path for the CSV export. Defaults to `apt_tickets.csv`. |
   | `JIRA_PAGE_SIZE` | ⛔️ | Batch size when paging through Jira issues. Defaults to `100`. |
   | `JIRA_REMAINING_FIELD_ID` | ⛔️ | Custom field id for remaining work. Defaults to `customfield_16202`. |
   | `JIRA_LAST_COMMENT_FIELD_ID` | ⛔️ | Custom field id for last comment. Defaults to `customfield_16714`. |

5. **Run a script**

   - Discover custom field names and values

     ```bash
     python find_fields.py
     ```

   - Export tickets to CSV

     ```bash
     python jira_pull.py
     ```

   The export script writes the CSV file to `JIRA_EXPORT_FILE` (defaults to `apt_tickets.csv`).

## Notes

- Both scripts load environment variables from `.env` automatically via `python-dotenv`.
- The exporter handles large projects by paging through Jira results in batches.
- Custom field IDs can vary between Jira instances. Use `find_fields.py` to discover the correct IDs and override the defaults via environment variables if needed.
- Credentials are never stored in the repository—keep your `.env` file out of version control.

## Troubleshooting

- **Missing environment variable**: ensure `.env` is present and contains all required keys.
- **Authentication errors**: confirm the token has REST API access and has not expired.
- **Missing custom fields in CSV**: the script prints a warning listing any custom field IDs that were not present on the issues returned by Jira.
