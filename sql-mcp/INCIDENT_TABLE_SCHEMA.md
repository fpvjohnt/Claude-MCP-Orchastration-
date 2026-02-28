# Incident Table Schema Reference

**Database:** ServiceNow (sndm.nordstrom.net)  
**Table:** `incident`

## ⚠️ Common Column Name Issues

### ❌ **WRONG** → ✅ **CORRECT**

| Don't Use | Use Instead |
|-----------|-------------|
| `u_jira_key` | `u_jira_issue_key` |
| `u_consolidated_from` | ❌ Does not exist |
| `u_consolidated_to` | ❌ Does not exist |
| `u_consolidated` | ❌ Does not exist |
| `u_store_number` | ❌ Does not exist |
| `u_opened_by_group` | ❌ Does not exist (use `opened_by` + join `sys_user`) |
| `u_parent_incident` | ❌ Does not exist |
| `u_transferred_from` | ❌ Does not exist |
| `sys_audit` table | ❌ Table does not exist |

---

## 📋 Available Jira-Related Columns

```sql
-- Actual Jira columns that exist:
u_jira_issue_id
u_jira_issue_key    -- NOT u_jira_key!
u_jira_project
```

---

## 🔍 Sample Query Examples

### Get incidents with Jira links:
```sql
SELECT 
    number, 
    short_description, 
    u_jira_issue_key,     -- Correct column name
    u_jira_project,
    state, 
    priority
FROM incident
WHERE u_jira_issue_key IS NOT NULL
```

### Get recent incidents:
```sql
SELECT TOP 10 
    number,
    short_description,
    opened_at,
    state,
    priority,
    assignment_group
FROM incident
ORDER BY opened_at DESC
```

### Check table columns before querying:
```sql
SELECT column_name, data_type, is_nullable
FROM INFORMATION_SCHEMA.COLUMNS
WHERE table_name = 'incident'
AND column_name LIKE '%jira%'
```

---

## 📊 Key Incident Columns

### IDs and Numbers
- `sys_id` - Unique system ID (GUID)
- `number` - Incident number (e.g., INC0004463992)

### Dates
- `sys_created_on` - Creation timestamp
- `opened_at` - When incident was opened
- `closed_at` - When incident was closed
- `resolved_at` - When incident was resolved

### User Fields (GUIDs - need lookup in sys_user)
- `opened_by` - User who opened
- `assigned_to` - Assigned user
- `closed_by` - User who closed

### Descriptions
- `short_description` - Brief summary
- `description` - Full description
- `close_notes` - Closing notes

### State and Priority
- `state` - Current state (numeric)
- `dv_state` - Display value for state
- `priority` - Priority level
- `category` - Incident category

### Assignment
- `assignment_group` - Assigned group (GUID)
- `dv_assignment_group` - Display value for group

### Jira Integration
- `u_jira_issue_id` - Jira issue ID
- `u_jira_issue_key` - Jira issue key (e.g., "APT-1910")
- `u_jira_project` - Jira project

---

## 🚫 Columns That DON'T Exist

These columns will cause HTTP 500 errors:
- `u_consolidated_from`
- `u_consolidated_to`
- `u_consolidated`
- `u_store_number`
- `u_opened_by_group`
- `u_parent_incident`
- `u_transferred_from`
- `u_jira_key` (use `u_jira_issue_key` instead)

---

## 🚫 Tables That DON'T Exist

These tables will cause HTTP 500 errors:
- `sys_audit` (not available in this database)

---

## 💡 Best Practices

### 1. Always check columns first
```sql
SELECT column_name 
FROM INFORMATION_SCHEMA.COLUMNS 
WHERE table_name = 'incident'
```

### 2. Use display values (dv_*) for readable data
```sql
-- Instead of numeric state:
SELECT dv_state 
-- Instead of GUID for assignment group:
SELECT dv_assignment_group
```

### 3. Join with sys_user for user names
```sql
SELECT 
    i.number,
    u.name as opened_by_name,
    u.email as opened_by_email
FROM incident i
LEFT JOIN sys_user u ON i.opened_by = u.sys_id
```

### 4. Limit results for testing
```sql
SELECT TOP 10 * FROM incident  -- Always use TOP for initial queries
```

---

## 🔧 Troubleshooting

### Error: "Invalid column name 'u_jira_key'"
**Fix:** Use `u_jira_issue_key` instead

### Error: "Invalid column name 'u_consolidated_from'"
**Fix:** This column doesn't exist - remove it from your query

### Error: "Invalid object name 'sys_audit'"
**Fix:** This table doesn't exist - use list_tables to see available tables

### Error: Query timeout
**Fix:** 
- Add `TOP N` to limit results
- Simplify the query
- Add WHERE clause to filter data

---

## 📝 Example Queries That Work

### 1. Get incident with Jira info:
```sql
SELECT 
    number,
    short_description,
    u_jira_issue_key,
    dv_state,
    dv_assignment_group
FROM incident
WHERE number = 'INC0004463992'
```

### 2. Find incidents by Jira key:
```sql
SELECT 
    number,
    short_description,
    opened_at,
    dv_state
FROM incident
WHERE u_jira_issue_key = 'APT-1910'
```

### 3. Recent open incidents:
```sql
SELECT TOP 20
    number,
    short_description,
    priority,
    dv_state,
    opened_at
FROM incident
WHERE state NOT IN (6, 7)  -- Not closed or resolved
ORDER BY opened_at DESC
```

---

## 🎯 Quick Reference

**✅ DO:**
- Use `u_jira_issue_key` for Jira keys
- Check INFORMATION_SCHEMA first
- Use TOP N to limit results
- Use dv_* columns for readable values

**❌ DON'T:**
- Use `u_jira_key` (doesn't exist)
- Query `u_consolidated_from` (doesn't exist)
- Query `sys_audit` table (doesn't exist)
- Run unlimited SELECT * queries

---

**Last Updated:** 2026-02-01  
**Source:** ServiceNow SQL Database via FastAPI
