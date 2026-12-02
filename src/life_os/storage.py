import sqlite3
from pathlib import Path

from .contracts import ContractError

VERSION = 5


def connect(path: Path, *, create=False, readonly=False):
    if not create and not path.is_file():
        raise ContractError("NOT_FOUND", "Database does not exist; run db init")
    mode = "ro" if readonly else "rw"
    conn = sqlite3.connect(path if create else path.resolve().as_uri() + "?mode=" + mode, uri=not create, isolation_level=None, timeout=2)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def check_version(conn):
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > VERSION:
        raise ContractError("UNSUPPORTED_DATABASE", "Database version is newer than this application")
    if version != VERSION:
        raise ContractError("DATABASE_NOT_INITIALIZED", "Database is not initialized; run db init")


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path, create=True)
    try:
        initialize_connection(conn)
    finally:
        conn.close()


def initialize_connection(conn):
    """Apply trusted migrations, also usable by isolated snapshot validation."""
    try:
        # SQLite's documented table-rebuild procedure: disable before BEGIN,
        # verify every reference before COMMIT, then restore enforcement.
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN IMMEDIATE")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > VERSION:
            raise ContractError("UNSUPPORTED_DATABASE", "Database version is newer than this application")
        if version == 0:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone():
                raise ContractError("DATABASE_NOT_INITIALIZED", "Unrecognized database is not empty")
            conn.execute("CREATE TABLE modules (id TEXT PRIMARY KEY, parent_id TEXT REFERENCES modules(id), name TEXT NOT NULL CHECK(length(trim(name)) > 0 AND length(name) <= 120), state TEXT NOT NULL CHECK(state = 'active'), created_at TEXT NOT NULL)")
            conn.execute("CREATE INDEX modules_parent ON modules(parent_id)")
            conn.execute("CREATE TABLE receipts (command_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, response TEXT NOT NULL, recorded_at TEXT NOT NULL)")
            conn.execute("PRAGMA user_version = 1")
            version = 1
        if version == 1:
            conn.execute("CREATE TABLE modules_v2 (id TEXT PRIMARY KEY, parent_id TEXT REFERENCES modules(id), name TEXT NOT NULL CHECK(length(trim(name)) > 0 AND length(name) <= 120), state TEXT NOT NULL CHECK(state IN ('active', 'disabled', 'archived')), created_at TEXT NOT NULL)")
            conn.execute("INSERT INTO modules_v2 SELECT id, parent_id, name, state, created_at FROM modules")
            conn.execute("DROP TABLE modules")
            conn.execute("ALTER TABLE modules_v2 RENAME TO modules")
            conn.execute("CREATE INDEX modules_parent ON modules(parent_id)")
            conn.execute("CREATE TABLE module_config_revisions (module_id TEXT NOT NULL REFERENCES modules(id), revision INTEGER NOT NULL CHECK(revision > 0), config TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (module_id, revision))")
            conn.execute("PRAGMA user_version = 2")
            version = 2
        if version == 2:
            conn.execute("""CREATE TABLE activity_revisions (
                event_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision > 0),
                previous_revision INTEGER, module_id TEXT NOT NULL, definition_revision INTEGER NOT NULL,
                record TEXT NOT NULL, recorded_at TEXT NOT NULL,
                PRIMARY KEY(event_id, revision), UNIQUE(event_id, revision, module_id),
                FOREIGN KEY(module_id, definition_revision) REFERENCES module_config_revisions(module_id, revision),
                FOREIGN KEY(event_id, previous_revision) REFERENCES activity_revisions(event_id, revision),
                CHECK((revision = 1 AND previous_revision IS NULL) OR
                      (revision > 1 AND previous_revision IS NOT NULL AND previous_revision = revision - 1)))""")
            conn.execute("CREATE INDEX activities_module ON activity_revisions(module_id, recorded_at)")
            conn.execute("""CREATE TABLE metric_revisions (
                observation_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision > 0),
                previous_revision INTEGER, module_id TEXT NOT NULL, definition_revision INTEGER NOT NULL,
                event_id TEXT, event_revision INTEGER, record TEXT NOT NULL, recorded_at TEXT NOT NULL,
                PRIMARY KEY(observation_id, revision),
                FOREIGN KEY(module_id, definition_revision) REFERENCES module_config_revisions(module_id, revision),
                FOREIGN KEY(observation_id, previous_revision) REFERENCES metric_revisions(observation_id, revision),
                FOREIGN KEY(event_id, event_revision, module_id) REFERENCES activity_revisions(event_id, revision, module_id),
                CHECK((event_id IS NULL AND event_revision IS NULL) OR
                      (event_id IS NOT NULL AND event_revision IS NOT NULL)),
                CHECK((revision = 1 AND previous_revision IS NULL) OR
                      (revision > 1 AND previous_revision IS NOT NULL AND previous_revision = revision - 1)))""")
            conn.execute("CREATE INDEX metrics_module ON metric_revisions(module_id, recorded_at)")
            conn.execute("PRAGMA user_version = 3")
            version = 3
        if version == 3:
            conn.execute("""CREATE TABLE tasks (
                task_id TEXT PRIMARY KEY, module_id TEXT NOT NULL REFERENCES modules(id),
                UNIQUE(task_id, module_id))""")
            conn.execute("""CREATE TABLE task_revisions (
                task_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision > 0),
                previous_revision INTEGER, module_id TEXT NOT NULL,
                workflow_status TEXT NOT NULL CHECK(workflow_status IN ('todo', 'in_progress', 'done', 'cancelled')),
                completion_status TEXT NOT NULL CHECK(completion_status IN ('unknown', 'complete', 'incomplete')),
                defaults_revision INTEGER CHECK(defaults_revision > 0), record TEXT NOT NULL, recorded_at TEXT NOT NULL,
                PRIMARY KEY(task_id, revision), UNIQUE(task_id, revision, module_id),
                FOREIGN KEY(task_id, module_id) REFERENCES tasks(task_id, module_id),
                FOREIGN KEY(module_id, defaults_revision) REFERENCES module_config_revisions(module_id, revision),
                FOREIGN KEY(task_id, previous_revision, module_id) REFERENCES task_revisions(task_id, revision, module_id),
                CHECK((workflow_status = 'done' AND completion_status = 'complete') OR
                      (workflow_status <> 'done' AND completion_status IN ('unknown', 'incomplete'))),
                CHECK((revision = 1 AND previous_revision IS NULL) OR
                      (revision > 1 AND previous_revision IS NOT NULL AND previous_revision = revision - 1)))""")
            conn.execute("CREATE INDEX tasks_module ON task_revisions(module_id, recorded_at)")
            conn.execute("""CREATE TABLE milestone_revisions (
                milestone_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision > 0),
                previous_revision INTEGER, module_id TEXT NOT NULL REFERENCES modules(id),
                workflow_status TEXT NOT NULL CHECK(workflow_status IN ('todo', 'in_progress', 'done', 'cancelled')),
                completion_status TEXT NOT NULL CHECK(completion_status IN ('unknown', 'complete', 'incomplete')),
                record TEXT NOT NULL, recorded_at TEXT NOT NULL,
                PRIMARY KEY(milestone_id, revision), UNIQUE(milestone_id, revision, module_id),
                FOREIGN KEY(milestone_id, previous_revision, module_id) REFERENCES milestone_revisions(milestone_id, revision, module_id),
                CHECK((workflow_status = 'done' AND completion_status = 'complete') OR
                      (workflow_status <> 'done' AND completion_status IN ('unknown', 'incomplete'))),
                CHECK((revision = 1 AND previous_revision IS NULL) OR
                      (revision > 1 AND previous_revision IS NOT NULL AND previous_revision = revision - 1)))""")
            conn.execute("CREATE INDEX milestones_module ON milestone_revisions(module_id, recorded_at)")
            conn.execute("""CREATE TABLE milestone_task_links (
                milestone_id TEXT NOT NULL, revision INTEGER NOT NULL, module_id TEXT NOT NULL, task_id TEXT NOT NULL,
                PRIMARY KEY(milestone_id, revision, task_id),
                FOREIGN KEY(milestone_id, revision, module_id) REFERENCES milestone_revisions(milestone_id, revision, module_id),
                FOREIGN KEY(task_id, module_id) REFERENCES tasks(task_id, module_id))""")
            conn.execute("PRAGMA user_version = 4")
            version = 4
        if version == 4:
            conn.execute("""CREATE TABLE sessions (
                session_id TEXT PRIMARY KEY, module_id TEXT NOT NULL REFERENCES modules(id),
                workflow_status TEXT NOT NULL CHECK(workflow_status IN ('running', 'paused', 'ended', 'cancelled')),
                UNIQUE(session_id, module_id))""")
            conn.execute("CREATE UNIQUE INDEX one_running_session ON sessions((1)) WHERE workflow_status = 'running'")
            conn.execute("""CREATE TABLE session_revisions (
                session_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision > 0),
                previous_revision INTEGER, module_id TEXT NOT NULL, task_id TEXT,
                workflow_status TEXT NOT NULL CHECK(workflow_status IN ('running', 'paused', 'ended', 'cancelled')),
                record TEXT NOT NULL, recorded_at TEXT NOT NULL,
                PRIMARY KEY(session_id, revision), UNIQUE(session_id, revision, module_id),
                FOREIGN KEY(session_id, module_id) REFERENCES sessions(session_id, module_id),
                FOREIGN KEY(task_id, module_id) REFERENCES tasks(task_id, module_id),
                FOREIGN KEY(session_id, previous_revision, module_id) REFERENCES session_revisions(session_id, revision, module_id),
                CHECK((revision = 1 AND previous_revision IS NULL) OR
                      (revision > 1 AND previous_revision IS NOT NULL AND previous_revision = revision - 1)))""")
            conn.execute("CREATE INDEX sessions_module ON session_revisions(module_id, recorded_at)")
            conn.execute("""CREATE TABLE session_intervals (
                session_id TEXT NOT NULL, revision INTEGER NOT NULL, position INTEGER NOT NULL CHECK(position >= 0),
                start_at TEXT NOT NULL, end_at TEXT, record TEXT NOT NULL,
                PRIMARY KEY(session_id, revision, position),
                FOREIGN KEY(session_id, revision) REFERENCES session_revisions(session_id, revision))""")
            conn.execute("""CREATE TABLE outcome_revisions (
                outcome_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision > 0),
                previous_revision INTEGER, module_id TEXT NOT NULL REFERENCES modules(id),
                completion_status TEXT NOT NULL CHECK(completion_status IN ('unknown', 'complete', 'incomplete')),
                record TEXT NOT NULL, recorded_at TEXT NOT NULL,
                PRIMARY KEY(outcome_id, revision), UNIQUE(outcome_id, revision, module_id),
                FOREIGN KEY(outcome_id, previous_revision, module_id) REFERENCES outcome_revisions(outcome_id, revision, module_id),
                CHECK((revision = 1 AND previous_revision IS NULL) OR
                      (revision > 1 AND previous_revision IS NOT NULL AND previous_revision = revision - 1)))""")
            conn.execute("CREATE INDEX outcomes_module ON outcome_revisions(module_id, recorded_at)")
            conn.execute("""CREATE TABLE outcome_links (
                outcome_id TEXT NOT NULL, revision INTEGER NOT NULL, module_id TEXT NOT NULL,
                task_id TEXT, task_revision INTEGER, session_id TEXT, session_revision INTEGER,
                milestone_id TEXT, milestone_revision INTEGER,
                PRIMARY KEY(outcome_id, revision),
                FOREIGN KEY(outcome_id, revision, module_id) REFERENCES outcome_revisions(outcome_id, revision, module_id),
                FOREIGN KEY(task_id, task_revision, module_id) REFERENCES task_revisions(task_id, revision, module_id),
                FOREIGN KEY(session_id, session_revision, module_id) REFERENCES session_revisions(session_id, revision, module_id),
                FOREIGN KEY(milestone_id, milestone_revision, module_id) REFERENCES milestone_revisions(milestone_id, revision, module_id),
                CHECK((task_id IS NULL AND task_revision IS NULL) OR (task_id IS NOT NULL AND task_revision IS NOT NULL AND task_revision > 0)),
                CHECK((session_id IS NULL AND session_revision IS NULL) OR (session_id IS NOT NULL AND session_revision IS NOT NULL AND session_revision > 0)),
                CHECK((milestone_id IS NULL AND milestone_revision IS NULL) OR (milestone_id IS NOT NULL AND milestone_revision IS NOT NULL AND milestone_revision > 0)))""")
            conn.execute("PRAGMA user_version = 5")
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise ContractError("STORAGE_ERROR", "Database migration failed foreign key validation")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
