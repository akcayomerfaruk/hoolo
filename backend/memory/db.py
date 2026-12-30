"""The SQLite connection of each thread, and the ordered steps that build the schema."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import closing
from pathlib import Path

from config.settings import Settings
from core.messages import text

_local = threading.local()
_db_path_override: Path | None = None
_init_lock = threading.Lock()
_initialized = False

MIGRATION_1 = """
CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL);
INSERT OR IGNORE INTO schema_version VALUES (0);

CREATE TABLE IF NOT EXISTS facts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    category    TEXT NOT NULL,
    key         TEXT NOT NULL,
    value       TEXT NOT NULL,
    priority    INTEGER DEFAULT 2 CHECK(priority BETWEEN 1 AND 5),
    last_access TIMESTAMP,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(category, key)
);

CREATE TABLE IF NOT EXISTS sessions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    ended_at      TIMESTAMP,
    summary       TEXT,
    message_count INTEGER DEFAULT 0,
    provider_used TEXT
);

CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER REFERENCES sessions(id) ON DELETE CASCADE,
    role        TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system')),
    content     TEXT,
    tool_calls  TEXT,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_facts_priority ON facts(priority DESC, last_access DESC);
CREATE INDEX IF NOT EXISTS idx_facts_category ON facts(category);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, created_at);
"""

MIGRATION_2 = """
CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(
    key, value, category,
    content=facts,
    content_rowid=id,
    tokenize='unicode61 remove_diacritics 2'
);

CREATE TRIGGER IF NOT EXISTS facts_ai AFTER INSERT ON facts BEGIN
    INSERT INTO facts_fts(rowid, key, value, category)
    VALUES (new.id, new.key, new.value, new.category);
END;

CREATE TRIGGER IF NOT EXISTS facts_ad AFTER DELETE ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, key, value, category)
    VALUES ('delete', old.id, old.key, old.value, old.category);
END;

CREATE TRIGGER IF NOT EXISTS facts_au AFTER UPDATE ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, key, value, category)
    VALUES ('delete', old.id, old.key, old.value, old.category);
    INSERT INTO facts_fts(rowid, key, value, category)
    VALUES (new.id, new.key, new.value, new.category);
END;
"""

MIGRATION_3 = """
CREATE TABLE IF NOT EXISTS tool_audit (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    execution_id        TEXT NOT NULL UNIQUE,
    approval_request_id TEXT,
    session_id          INTEGER REFERENCES sessions(id) ON DELETE SET NULL,
    tool_call_id        TEXT,
    tool_name           TEXT NOT NULL,
    risk                TEXT NOT NULL,
    outcome             TEXT NOT NULL,
    argument_keys       TEXT NOT NULL DEFAULT '[]',
    duration_ms         INTEGER NOT NULL DEFAULT 0,
    created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_tool_audit_session ON tool_audit(session_id, created_at);
CREATE INDEX IF NOT EXISTS idx_tool_audit_tool ON tool_audit(tool_name, created_at);
"""

MIGRATION_4 = """
ALTER TABLE sessions ADD COLUMN title TEXT NOT NULL DEFAULT '';
"""

MIGRATION_5 = """
CREATE TABLE IF NOT EXISTS scheduled_jobs (
    id            TEXT PRIMARY KEY,
    kind          TEXT NOT NULL,
    title         TEXT NOT NULL,
    payload_json  TEXT NOT NULL DEFAULT '{}',
    run_at_utc    TEXT NOT NULL,
    timezone      TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'scheduled'
                  CHECK(status IN ('scheduled', 'running', 'completed', 'failed', 'cancelled')),
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    claimed_at    TEXT,
    completed_at  TEXT,
    last_error    TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_scheduled_jobs_due
ON scheduled_jobs(status, run_at_utc);

CREATE TABLE IF NOT EXISTS job_runs (
    id                TEXT PRIMARY KEY,
    job_id            TEXT NOT NULL REFERENCES scheduled_jobs(id) ON DELETE CASCADE,
    scheduled_for_utc TEXT NOT NULL,
    started_at        TEXT NOT NULL,
    finished_at       TEXT,
    outcome           TEXT NOT NULL DEFAULT 'running'
                      CHECK(outcome IN ('running', 'completed', 'failed', 'cancelled', 'interrupted')),
    result_summary    TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_job_runs_job
ON job_runs(job_id, started_at);
"""

MIGRATION_6 = """
CREATE TABLE IF NOT EXISTS routines (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    trigger_kind TEXT NOT NULL CHECK(trigger_kind IN ('alarm_dismissed')),
    enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS routine_steps (
    id TEXT PRIMARY KEY,
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('greeting', 'time', 'weather', 'calendar')),
    title TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1)),
    failure_policy TEXT NOT NULL DEFAULT 'continue' CHECK(failure_policy IN ('continue', 'stop')),
    UNIQUE(routine_id, position)
);

CREATE TABLE IF NOT EXISTS routine_runs (
    id TEXT PRIMARY KEY,
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
    trigger_kind TEXT NOT NULL,
    trigger_job_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('running', 'completed', 'failed', 'cancelled', 'interrupted')),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    summary TEXT NOT NULL DEFAULT '',
    last_error TEXT NOT NULL DEFAULT '',
    UNIQUE(routine_id, trigger_job_id)
);

CREATE TABLE IF NOT EXISTS routine_step_runs (
    id TEXT PRIMARY KEY,
    routine_run_id TEXT NOT NULL REFERENCES routine_runs(id) ON DELETE CASCADE,
    step_id TEXT NOT NULL REFERENCES routine_steps(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK(status IN ('completed', 'failed', 'skipped')),
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    UNIQUE(routine_run_id, step_id)
);

CREATE INDEX IF NOT EXISTS idx_routine_runs_recent ON routine_runs(routine_id, started_at DESC);

INSERT OR IGNORE INTO routines(id, title, trigger_kind, enabled, created_at, updated_at)
VALUES ('morning-routine', 'Sabah rutini', 'alarm_dismissed', 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP);

INSERT OR IGNORE INTO routine_steps(id, routine_id, position, kind, title, enabled, failure_policy) VALUES
    ('morning-greeting', 'morning-routine', 1, 'greeting', 'Günaydın mesajı', 1, 'continue'),
    ('morning-time', 'morning-routine', 2, 'time', 'Saat ve tarih', 1, 'continue'),
    ('morning-weather', 'morning-routine', 3, 'weather', 'Hava durumu', 1, 'continue'),
    ('morning-calendar', 'morning-routine', 4, 'calendar', 'Bugünkü takvim', 0, 'continue');
"""

MIGRATION_7 = """
CREATE TABLE IF NOT EXISTS research_sources (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    feed_url TEXT NOT NULL UNIQUE,
    domain TEXT NOT NULL,
    category TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS research_items (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES research_sources(id) ON DELETE CASCADE,
    normalized_url TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    title_key TEXT NOT NULL,
    published_at TEXT,
    event_at TEXT,
    fetched_at TEXT NOT NULL,
    UNIQUE(source_id, normalized_url)
);

CREATE INDEX IF NOT EXISTS idx_research_items_recent ON research_items(published_at DESC, fetched_at DESC);

CREATE TABLE IF NOT EXISTS research_briefings (
    id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('completed', 'partial', 'failed')),
    created_at TEXT NOT NULL,
    item_ids_json TEXT NOT NULL DEFAULT '[]',
    errors_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS research_preferences (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    interests_json TEXT NOT NULL DEFAULT '["technology"]',
    excluded_topics_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

INSERT OR IGNORE INTO research_sources(id, title, feed_url, domain, category, enabled, created_at, updated_at) VALUES
    ('openai-news', 'OpenAI News', 'https://openai.com/news/rss.xml', 'openai.com', 'technology', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('google-ai', 'Google AI Blog', 'https://blog.google/technology/ai/rss/', 'blog.google', 'technology', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('hacker-news', 'Hacker News', 'https://hnrss.org/frontpage', 'news.ycombinator.com', 'technology', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP);

INSERT OR IGNORE INTO research_preferences(id, updated_at) VALUES (1, CURRENT_TIMESTAMP);
"""

MIGRATION_8 = """
PRAGMA foreign_keys=OFF;
BEGIN;
CREATE TABLE routine_steps_new (
    id TEXT PRIMARY KEY,
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('greeting', 'time', 'weather', 'calendar', 'gmail')),
    title TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1)),
    failure_policy TEXT NOT NULL DEFAULT 'continue' CHECK(failure_policy IN ('continue', 'stop')),
    UNIQUE(routine_id, position)
);
INSERT INTO routine_steps_new SELECT * FROM routine_steps;
CREATE TABLE routine_step_runs_new (
    id TEXT PRIMARY KEY,
    routine_run_id TEXT NOT NULL REFERENCES routine_runs(id) ON DELETE CASCADE,
    step_id TEXT NOT NULL REFERENCES routine_steps_new(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK(status IN ('completed', 'failed', 'skipped')),
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    UNIQUE(routine_run_id, step_id)
);
INSERT INTO routine_step_runs_new SELECT * FROM routine_step_runs;
DROP TABLE routine_step_runs;
DROP TABLE routine_steps;
ALTER TABLE routine_steps_new RENAME TO routine_steps;
ALTER TABLE routine_step_runs_new RENAME TO routine_step_runs;
INSERT OR IGNORE INTO routine_steps(id, routine_id, position, kind, title, enabled, failure_policy)
VALUES ('morning-gmail', 'morning-routine', 5, 'gmail', 'Sabah e-posta özeti', 0, 'continue');
COMMIT;
PRAGMA foreign_keys=ON;
"""

MIGRATION_9 = """
CREATE TABLE IF NOT EXISTS long_running_jobs (
    id                   TEXT PRIMARY KEY,
    kind                 TEXT NOT NULL,
    title                TEXT NOT NULL,
    objective            TEXT NOT NULL,
    scope_json           TEXT NOT NULL DEFAULT '{}',
    permissions_json     TEXT NOT NULL DEFAULT '[]',
    working_directory    TEXT NOT NULL DEFAULT '',
    resource_budget_json TEXT NOT NULL DEFAULT '{}',
    status               TEXT NOT NULL DEFAULT 'queued'
                         CHECK(status IN ('queued', 'running', 'waiting_for_user', 'paused', 'completed', 'failed', 'cancelled')),
    worker_id            TEXT,
    heartbeat_at         TEXT,
    cancel_requested     INTEGER NOT NULL DEFAULT 0 CHECK(cancel_requested IN (0, 1)),
    pending_question_id  TEXT,
    pending_question     TEXT NOT NULL DEFAULT '',
    output_summary       TEXT NOT NULL DEFAULT '',
    last_error           TEXT NOT NULL DEFAULT '',
    created_at           TEXT NOT NULL,
    updated_at           TEXT NOT NULL,
    started_at           TEXT,
    finished_at          TEXT
);

CREATE INDEX IF NOT EXISTS idx_long_running_jobs_queue
ON long_running_jobs(status, created_at);

CREATE INDEX IF NOT EXISTS idx_long_running_jobs_heartbeat
ON long_running_jobs(status, heartbeat_at);

CREATE TABLE IF NOT EXISTS long_job_steps (
    id          TEXT PRIMARY KEY,
    job_id      TEXT NOT NULL REFERENCES long_running_jobs(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    title       TEXT NOT NULL,
    measurable  INTEGER NOT NULL DEFAULT 1 CHECK(measurable IN (0, 1)),
    status      TEXT NOT NULL DEFAULT 'queued'
                CHECK(status IN ('queued', 'running', 'completed', 'failed', 'cancelled', 'skipped')),
    summary     TEXT NOT NULL DEFAULT '',
    started_at  TEXT,
    finished_at TEXT,
    UNIQUE(job_id, position)
);

CREATE INDEX IF NOT EXISTS idx_long_job_steps_job
ON long_job_steps(job_id, position);

CREATE TABLE IF NOT EXISTS long_job_events (
    id         TEXT PRIMARY KEY,
    job_id     TEXT NOT NULL REFERENCES long_running_jobs(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    message    TEXT NOT NULL,
    data_json  TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_long_job_events_job
ON long_job_events(job_id, created_at, id);
"""

MIGRATION_10 = """
PRAGMA foreign_keys=OFF;
BEGIN;
DROP TRIGGER IF EXISTS facts_ai;
DROP TRIGGER IF EXISTS facts_ad;
DROP TRIGGER IF EXISTS facts_au;
DROP TABLE IF EXISTS facts_fts;
CREATE TABLE facts_new (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    category          TEXT NOT NULL CHECK(category IN ('identity', 'preference', 'project', 'note')),
    key               TEXT NOT NULL,
    value             TEXT NOT NULL,
    priority          INTEGER NOT NULL DEFAULT 2 CHECK(priority BETWEEN 1 AND 5),
    last_access       TIMESTAMP,
    created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    source            TEXT NOT NULL DEFAULT 'legacy',
    source_session_id INTEGER,
    sensitivity       TEXT NOT NULL DEFAULT 'normal' CHECK(sensitivity IN ('normal', 'sensitive')),
    updated_at        TEXT NOT NULL,
    use_count         INTEGER NOT NULL DEFAULT 0 CHECK(use_count >= 0),
    UNIQUE(category, key)
);
INSERT INTO facts_new(
    id, category, key, value, priority, last_access, created_at,
    source, source_session_id, sensitivity, updated_at, use_count
)
SELECT
    id,
    CASE WHEN category IN ('identity', 'preference', 'project', 'note') THEN category ELSE 'note' END,
    key, value, priority, last_access, created_at,
    'legacy', NULL, 'normal', COALESCE(created_at, CURRENT_TIMESTAMP), 0
FROM facts;
DROP TABLE facts;
ALTER TABLE facts_new RENAME TO facts;
CREATE INDEX IF NOT EXISTS idx_facts_priority ON facts(priority DESC, last_access DESC);
CREATE INDEX IF NOT EXISTS idx_facts_category ON facts(category);
CREATE INDEX IF NOT EXISTS idx_facts_updated ON facts(updated_at DESC);

CREATE VIRTUAL TABLE facts_fts USING fts5(
    key, value, category,
    content=facts,
    content_rowid=id,
    tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER facts_ai AFTER INSERT ON facts BEGIN
    INSERT INTO facts_fts(rowid, key, value, category)
    VALUES (new.id, new.key, new.value, new.category);
END;
CREATE TRIGGER facts_ad AFTER DELETE ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, key, value, category)
    VALUES ('delete', old.id, old.key, old.value, old.category);
END;
CREATE TRIGGER facts_au AFTER UPDATE ON facts BEGIN
    INSERT INTO facts_fts(facts_fts, rowid, key, value, category)
    VALUES ('delete', old.id, old.key, old.value, old.category);
    INSERT INTO facts_fts(rowid, key, value, category)
    VALUES (new.id, new.key, new.value, new.category);
END;
INSERT INTO facts_fts(facts_fts) VALUES ('rebuild');

CREATE TABLE IF NOT EXISTS personalization_settings (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    automatic_memory_enabled INTEGER NOT NULL DEFAULT 0 CHECK(automatic_memory_enabled IN (0, 1)),
    proactive_enabled INTEGER NOT NULL DEFAULT 0 CHECK(proactive_enabled IN (0, 1)),
    quiet_start TEXT NOT NULL DEFAULT '22:00',
    quiet_end TEXT NOT NULL DEFAULT '08:00',
    proactive_frequency TEXT NOT NULL DEFAULT 'daily'
                        CHECK(proactive_frequency IN ('low', 'daily', 'high')),
    proactive_topics_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

INSERT OR IGNORE INTO personalization_settings(id, updated_at)
VALUES (1, CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS proactive_suggestion_history (
    fingerprint TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    suggested_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_proactive_suggestions_topic
ON proactive_suggestion_history(topic, suggested_at DESC);
COMMIT;
PRAGMA foreign_keys=ON;
"""

# Automations replace the fixed morning routine; its settings and history move along.
MIGRATION_11 = """
CREATE TABLE automations (
    id           TEXT PRIMARY KEY,
    title        TEXT NOT NULL,
    enabled      INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1)),
    trigger_json TEXT NOT NULL,
    steps_json   TEXT NOT NULL,
    next_run_at  TEXT,
    last_run_at  TEXT,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
CREATE INDEX idx_automations_due ON automations(enabled, next_run_at);

CREATE TABLE automation_runs (
    id            TEXT PRIMARY KEY,
    automation_id TEXT NOT NULL REFERENCES automations(id) ON DELETE CASCADE,
    reason        TEXT NOT NULL,
    status        TEXT NOT NULL
                  CHECK(status IN ('running', 'completed', 'failed', 'cancelled', 'interrupted', 'missed')),
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    results_json  TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX idx_automation_runs_recent ON automation_runs(started_at DESC);

INSERT INTO automations(id, title, enabled, trigger_json, steps_json, created_at, updated_at)
SELECT r.id, r.title, r.enabled, '{"kind": "alarm"}',
       json_array(json_object('kind', 'briefing', 'items', json(COALESCE(
           (SELECT NULLIF(json_group_array(kind), '[]')
            FROM (SELECT kind FROM routine_steps WHERE routine_id = r.id AND enabled = 1 ORDER BY position)),
           '["greeting"]')))),
       r.created_at, r.updated_at
FROM routines r;
INSERT INTO automation_runs(id, automation_id, reason, status, started_at, finished_at, results_json)
SELECT id, routine_id, 'alarm', status, started_at, finished_at,
       json_array(json_object('step', '', 'ok', json(CASE status WHEN 'completed' THEN 'true' ELSE 'false' END),
                              'message', CASE last_error WHEN '' THEN summary ELSE last_error END))
FROM routine_runs;
DROP TABLE routine_step_runs;
DROP TABLE routine_runs;
DROP TABLE routine_steps;
DROP TABLE routines;

CREATE TABLE notes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT NOT NULL CHECK(kind IN ('note', 'todo')),
    title      TEXT NOT NULL,
    content    TEXT NOT NULL DEFAULT '',
    done       INTEGER NOT NULL DEFAULT 0 CHECK(done IN (0, 1)),
    pinned     INTEGER NOT NULL DEFAULT 0 CHECK(pinned IN (0, 1)),
    due_on     TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE window_layouts (
    name         TEXT PRIMARY KEY COLLATE NOCASE,
    windows_json TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

CREATE TABLE file_operations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT NOT NULL,
    title      TEXT NOT NULL,
    created_at TEXT NOT NULL,
    undone_at  TEXT
);
CREATE TABLE file_moves (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    operation_id INTEGER NOT NULL REFERENCES file_operations(id) ON DELETE CASCADE,
    source       TEXT NOT NULL,
    target       TEXT NOT NULL
);
CREATE INDEX idx_file_moves_operation ON file_moves(operation_id);

CREATE VIRTUAL TABLE messages_fts USING fts5(
    content, content=messages, content_rowid=id, tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER messages_ai AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts(rowid, content) VALUES (new.id, new.content);
END;
CREATE TRIGGER messages_ad AFTER DELETE ON messages BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, content) VALUES ('delete', old.id, old.content);
END;
CREATE TRIGGER messages_au AFTER UPDATE OF content ON messages BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, content) VALUES ('delete', old.id, old.content);
    INSERT INTO messages_fts(rowid, content) VALUES (new.id, new.content);
END;
INSERT INTO messages_fts(messages_fts) VALUES ('rebuild');
"""

MIGRATION_12 = """
CREATE TABLE words (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    term           TEXT NOT NULL,
    term_key       TEXT NOT NULL,
    language       TEXT NOT NULL DEFAULT '',
    meaning        TEXT NOT NULL DEFAULT '',
    part_of_speech TEXT NOT NULL DEFAULT '',
    phonetic       TEXT NOT NULL DEFAULT '',
    sentence       TEXT NOT NULL DEFAULT '',
    translation    TEXT NOT NULL DEFAULT '',
    source         TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    UNIQUE(term_key, language)
);
"""

# When a word is asked again. No day means that it is known for good.
MIGRATION_13 = """
ALTER TABLE words ADD COLUMN stage INTEGER NOT NULL DEFAULT 0;
ALTER TABLE words ADD COLUMN due_on TEXT;
UPDATE words SET due_on = date('now', 'localtime');
"""

MIGRATIONS = (
    MIGRATION_1,
    MIGRATION_2,
    MIGRATION_3,
    MIGRATION_4,
    MIGRATION_5,
    MIGRATION_6,
    MIGRATION_7,
    MIGRATION_8,
    MIGRATION_9,
    MIGRATION_10,
    MIGRATION_11,
    MIGRATION_12,
    MIGRATION_13,
)
# These two rebuild referenced tables and manage their own transaction.
SELF_MANAGED = {8, 10}


def _get_target_path(db_path: Path | None = None) -> Path:
    """Veritabanı dosya yolunu belirler."""
    if db_path is not None:
        return db_path
    global _db_path_override
    if _db_path_override is not None:
        return _db_path_override
    return Settings.load().db_path


def _apply_migrations(conn: sqlite3.Connection) -> None:
    """Bring the schema up to date; a failed step leaves the previous version intact."""
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
    row = conn.execute("SELECT version FROM schema_version LIMIT 1").fetchone()
    if row is None:
        conn.execute("INSERT INTO schema_version VALUES (0)")
    conn.commit()
    current = row[0] if row else 0
    if current > len(MIGRATIONS):
        raise RuntimeError(
            text(
                "Veriler daha yeni bir Hoolo sürümüyle oluşturulmuş. Hoolo'yu güncelle.",
                "This data was made by a newer Hoolo. Please update Hoolo.",
            )
        )
    for version, script in enumerate(MIGRATIONS[current:], start=current + 1):
        done = f"UPDATE schema_version SET version = {version};"  # noqa: S608 - a counted number
        try:
            if version in SELF_MANAGED:
                conn.executescript(script)
                conn.executescript(done)
            else:
                conn.executescript(f"BEGIN;{script}{done}COMMIT;")
        except sqlite3.Error:
            if conn.in_transaction:
                conn.rollback()
            raise


def needs_migration(path: Path) -> bool:
    """Whether opening this database is going to change its schema."""
    if not path.exists():
        return False
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        try:
            row = connection.execute("SELECT version FROM schema_version LIMIT 1").fetchone()
        except sqlite3.OperationalError:  # From before the versions were counted.
            row = None
    return row is None or row[0] < len(MIGRATIONS)


def init_db(db_path: Path | None = None) -> None:
    """Veritabanını ve migrasyonları başlatır."""
    global _db_path_override, _initialized
    target_path = _get_target_path(db_path)
    if db_path is not None:
        _db_path_override = db_path

    target_path.parent.mkdir(parents=True, exist_ok=True)

    with _init_lock:
        conn = sqlite3.connect(target_path)
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            _apply_migrations(conn)
        finally:
            conn.close()
        _initialized = True


def get_db() -> sqlite3.Connection:
    """Thread-local SQLite bağlantısı döner."""
    if not _initialized:
        init_db()

    conn = getattr(_local, "conn", None)
    if conn is None:
        target_path = _get_target_path()
        target_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(target_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        # Safe with WAL: a power cut may cost the last moments, never the database.
        conn.execute("PRAGMA synchronous=NORMAL;")
        _local.conn = conn
    return conn
