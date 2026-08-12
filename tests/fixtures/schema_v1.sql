CREATE TABLE schema_meta (version INTEGER NOT NULL);
INSERT INTO schema_meta(version) VALUES (1);
CREATE TABLE assets (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, subtype TEXT, name TEXT NOT NULL,
    description TEXT NOT NULL, content TEXT NOT NULL, status TEXT NOT NULL,
    scope_json TEXT NOT NULL, scope_key TEXT NOT NULL, confidence REAL NOT NULL,
    sensitivity TEXT NOT NULL, evidence_json TEXT NOT NULL, metadata_json TEXT NOT NULL,
    version INTEGER NOT NULL, valid_from TEXT NOT NULL, valid_until TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX idx_assets_kind_status ON assets(kind, status);
CREATE INDEX idx_assets_scope ON assets(scope_key);
CREATE VIRTUAL TABLE assets_fts USING fts5(
    asset_id UNINDEXED, name, description, content, tokenize='unicode61'
);
CREATE TABLE evidence (
    id TEXT PRIMARY KEY, source_type TEXT NOT NULL, source_ref TEXT NOT NULL,
    excerpt TEXT NOT NULL, actor TEXT, metadata_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE feedback (
    id TEXT PRIMARY KEY, run_id TEXT NOT NULL, task_key TEXT NOT NULL,
    outcome TEXT NOT NULL, score REAL, notes TEXT NOT NULL, scope_json TEXT NOT NULL,
    scope_key TEXT NOT NULL, trace_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX idx_feedback_task_outcome ON feedback(task_key, outcome);
CREATE TABLE audit_log (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL, asset_id TEXT,
    actor TEXT NOT NULL, details_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT INTO assets VALUES (
    'asset_fixture_v1', 'memory', 'semantic', 'v1 fixture', 'legacy database fixture',
    'Schema v1 data survives migration.', 'active',
    '{"organization_id":null,"user_id":null,"project_id":"fixture","agent_id":null,"session_id":null}',
    'organization_id=*|user_id=*|project_id=fixture|agent_id=*|session_id=*',
    0.9, 'normal', '[]', '{}', 1,
    '2026-01-01T00:00:00+00:00', NULL,
    '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'
);
INSERT INTO assets_fts VALUES (
    'asset_fixture_v1', 'v1 fixture', 'legacy database fixture',
    'Schema v1 data survives migration.'
);
