from __future__ import annotations

import csv
import os
import re
from pathlib import Path
from typing import Iterable, Set

from jira.exceptions import JIRAError

from config import ConfigError, get_jira_settings, make_jira_client
from clean_store_numbers import extract_store_number


DEFAULT_CREATED_SINCE = os.getenv("JIRA_CREATED_SINCE", "2025-05-01")
DEFAULT_OUTPUT_FILE = Path(os.getenv("JIRA_EXPORT_FILE", "apt_tickets.csv")).expanduser()
DEFAULT_PAGE_SIZE = int(os.getenv("JIRA_PAGE_SIZE", "100"))
DEFAULT_REMAINING_FIELD_ID = os.getenv("JIRA_REMAINING_FIELD_ID", "customfield_16202")
DEFAULT_LAST_COMMENT_FIELD_ID = os.getenv("JIRA_LAST_COMMENT_FIELD_ID", "customfield_16714")


def _stringify_field(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool)):
        return str(value)
    if isinstance(value, list):
        return ", ".join(filter(None, (_stringify_field(item) for item in value)))
    if isinstance(value, dict):
        for key in ("displayName", "name", "value", "key"):
            if value.get(key):
                return str(value[key])
        return str(value)
    for attr in ("displayName", "name", "value", "key"):
        if hasattr(value, attr):
            attr_value = getattr(value, attr)
            if attr_value:
                return str(attr_value)
    return str(value)


def clean_text(text) -> str:
    if text is None:
        return ""
    text = str(text).replace("\n", " ").replace("\r", " ")
    return " ".join(text.split()).strip()





def get_custom_field_text(issue, field_id: str, missing_fields: Set[str]) -> str:
    if not field_id:
        return ""
    fields = issue.raw.get("fields", {})
    if field_id not in fields:
        missing_fields.add(field_id)
        return ""
    return clean_text(_stringify_field(fields[field_id]))


def export_issues(issues: Iterable, output_path: Path, remaining_field_id: str, last_comment_field_id: str) -> int:
    missing_fields: Set[str] = set()
    processed = 0

    with output_path.open("w", newline="", encoding="utf-8") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow([
            "Summary",
            "Store Number",
            "Status",
            "Created",
            "Updated",
            "Description",
            "Remaining",
            "Last Comment",
        ])

        for issue in issues:
            processed += 1
            if processed % 50 == 0:
                print(f"  Processed {processed} issues so far...")

            summary = clean_text(getattr(issue.fields, "summary", ""))
            store_number = extract_store_number(summary)
            status = getattr(issue.fields, "status", None)
            status_name = clean_text(getattr(status, "name", status))

            writer.writerow([
                summary,
                store_number,
                status_name,
                str(getattr(issue.fields, "created", "")),
                str(getattr(issue.fields, "updated", "")),
                clean_text(getattr(issue.fields, "description", "")),
                get_custom_field_text(issue, remaining_field_id, missing_fields),
                get_custom_field_text(issue, last_comment_field_id, missing_fields),
            ])

    if missing_fields:
        joined = ", ".join(sorted(missing_fields))
        print(f"⚠️  The following custom fields were not present on at least one issue: {joined}")

    return processed


def fetch_issues(jira_client, jql: str, page_size: int) -> Iterable:
    start_at = 0
    total = None

    while True:
        batch = jira_client.search_issues(jql, startAt=start_at, maxResults=page_size)
        if total is None:
            total = getattr(batch, "total", None)
            if total is not None:
                print(f"✓ Found {total} tickets matching the JQL query")
        if not batch:
            break
        for issue in batch:
            yield issue
        start_at += len(batch)
        if total is not None and start_at >= total:
            break
        if len(batch) < page_size:
            break


def main() -> int:
    print("Connecting to Jira...")
    try:
        settings = get_jira_settings()
        jira_client = make_jira_client(settings)
        current_user = jira_client.current_user()
        print(f"✓ Successfully connected as: {current_user}")
    except ConfigError as exc:
        print(f"Configuration error: {exc}")
        return 1
    except JIRAError as exc:  # pragma: no cover - network errors
        print(f"✗ Failed to connect to Jira: {exc}")
        return 1

    created_since = os.getenv("JIRA_CREATED_SINCE", DEFAULT_CREATED_SINCE)
    jql_query = f'project={settings.project_key} AND created >= "{created_since}"'
    print(f"Fetching tickets from {settings.project_key} project (created >= {created_since})...")

    try:
        issues_iterator = fetch_issues(jira_client, jql_query, DEFAULT_PAGE_SIZE)
        output_path = DEFAULT_OUTPUT_FILE
        print(f"Writing data to CSV file at {output_path}...")
        remaining_field_id = DEFAULT_REMAINING_FIELD_ID
        last_comment_field_id = DEFAULT_LAST_COMMENT_FIELD_ID
        processed = export_issues(issues_iterator, output_path, remaining_field_id, last_comment_field_id)
    except JIRAError as exc:  # pragma: no cover - network errors
        print(f"✗ Failed to fetch tickets: {exc}")
        return 1

    print(f"\n✓ Successfully exported {processed} tickets to {output_path}")
    print("✓ Store numbers extracted from the Summary field")
    print(f"Date range: {created_since} to present")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())