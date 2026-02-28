-- MCP Endpoint Advisor Database Schema
-- SQLite Database for tracking tool usage and recommendations

-- Tool Registry
CREATE TABLE IF NOT EXISTS tool_registry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_name TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    description TEXT,
    input_schema TEXT,
    category TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(server_name, tool_name)
);

-- Tool Usage Logs
CREATE TABLE IF NOT EXISTS tool_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_name TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    duration_ms REAL,
    success BOOLEAN,
    error_message TEXT,
    request_size INTEGER,
    response_size INTEGER,
    arguments TEXT,
    metadata TEXT
);

-- User Satisfaction Ratings
CREATE TABLE IF NOT EXISTS satisfaction_ratings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_name TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    rating INTEGER CHECK(rating >= 1 AND rating <= 5),
    feedback TEXT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Recommended Endpoints
CREATE TABLE IF NOT EXISTS recommendations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recommended_tool TEXT NOT NULL,
    server_name TEXT,
    description TEXT,
    rationale TEXT,
    roi_score REAL,
    priority TEXT,
    status TEXT DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_usage_timestamp ON tool_usage(timestamp);
CREATE INDEX IF NOT EXISTS idx_usage_tool ON tool_usage(server_name, tool_name);
CREATE INDEX IF NOT EXISTS idx_registry_server ON tool_registry(server_name);
CREATE INDEX IF NOT EXISTS idx_registry_category ON tool_registry(category);
