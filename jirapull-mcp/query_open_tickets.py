from config import get_jira_settings, make_jira_client

def main():
    settings = get_jira_settings()
    jira = make_jira_client(settings)

    # Query for APT Break Fix (Epic Link = APT-1132) tickets that are NOT closed/done
    jql_query = f'project={settings.project_key} AND "Epic Link" = APT-1132 AND status NOT IN (Done, Closed, Resolved, Cancelled)'

    print(f"Querying Jira with JQL: {jql_query}")
    print("-" * 80)

    # Fetch all matching issues
    issues = jira.search_issues(jql_query, maxResults=False)

    print(f"\nTotal OPEN tickets for APT Break Fix: {len(issues)}")
    print("-" * 80)

    # Group by status
    status_counts = {}
    for issue in issues:
        status = issue.fields.status.name
        status_counts[status] = status_counts.get(status, 0) + 1

    if status_counts:
        print("\nBreakdown by status:")
        for status, count in sorted(status_counts.items(), key=lambda x: x[1], reverse=True):
            print(f"  {status}: {count}")

    # Show some sample tickets
    if issues:
        print(f"\nSample tickets (first 5):")
        for issue in issues[:5]:
            print(f"  {issue.key}: {issue.fields.summary[:80]}... (Status: {issue.fields.status.name})")

if __name__ == "__main__":
    main()
