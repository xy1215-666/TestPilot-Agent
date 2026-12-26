from contextlib import closing, contextmanager
from . import snapshots
import sqlite3
from .core.storage import postgres, Postgres, upgrade
from pathlib import Path
SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS assessments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    assessment_json TEXT NOT NULL,
    source_case_ids TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS assessment_submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_id INTEGER NOT NULL REFERENCES assessments(id),
    tester_id TEXT NOT NULL,
    submission_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'submitted',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS assessment_gradings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_id INTEGER NOT NULL REFERENCES assessments(id),
    tester_id TEXT NOT NULL,
    grading_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending_review',
    source TEXT NOT NULL DEFAULT 'ai',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS tester_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tester_id TEXT NOT NULL,
    profile_json TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'ai',
    status TEXT NOT NULL DEFAULT 'pending_review',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS profile_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tester_profile_id INTEGER NOT NULL REFERENCES tester_profiles(id),
    reviewer TEXT NOT NULL,
    decision TEXT NOT NULL CHECK(decision IN ('approved','rejected','needs_update')),
    comment TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS execution_context (
 result_id INTEGER PRIMARY KEY REFERENCES execution_results(id),
 device TEXT, config TEXT, image_file TEXT, image_version TEXT, image_path TEXT, log_text TEXT
);
CREATE TABLE IF NOT EXISTS execution_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assignment_id INTEGER NOT NULL REFERENCES assignments(id),
    evidence_type TEXT NOT NULL,
    content TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS benchmark_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS benchmark_experiments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    actor TEXT NOT NULL,
    target TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS mentor_accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS student_accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tester_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    invite_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS student_assessments (
    tester_id TEXT NOT NULL,
    assessment_id INTEGER NOT NULL REFERENCES assessments(id),
    status TEXT NOT NULL DEFAULT 'assigned',
    PRIMARY KEY(tester_id, assessment_id)
);
CREATE TABLE IF NOT EXISTS release_requirements(release_id INTEGER PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS task_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    release_id INTEGER NOT NULL,
    caswid TEXT NOT NULL,
    tester_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    response TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    role TEXT NOT NULL CHECK(role IN ('mentor','student')),
    identity TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS case_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    caswid TEXT NOT NULL,
    profile_json TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'ai',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS module_skills (
    tester_id TEXT NOT NULL REFERENCES testers(tester_id),
    module TEXT NOT NULL,
    score INTEGER NOT NULL CHECK(score BETWEEN 0 AND 100),
    PRIMARY KEY(tester_id, module)
);
CREATE TABLE IF NOT EXISTS attendance (
    tester_id TEXT NOT NULL REFERENCES testers(tester_id),
    work_date TEXT NOT NULL,
    available_hours REAL NOT NULL CHECK(available_hours BETWEEN 0 AND 8),
    PRIMARY KEY(tester_id, work_date)
);
CREATE TABLE IF NOT EXISTS releases (id INTEGER PRIMARY KEY AUTOINCREMENT, version TEXT NOT NULL, release_name TEXT NOT NULL, execution_date TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(version, release_name));
CREATE TABLE IF NOT EXISTS testers (id INTEGER PRIMARY KEY AUTOINCREMENT, tester_id TEXT NOT NULL UNIQUE, name TEXT NOT NULL, fixed_device TEXT);
CREATE TABLE IF NOT EXISTS test_cases (id INTEGER PRIMARY KEY AUTOINCREMENT, caswid TEXT NOT NULL UNIQUE, summary TEXT NOT NULL, module TEXT, priority TEXT, steps TEXT, precondition TEXT, expected_result TEXT, difficulty INTEGER NOT NULL DEFAULT 2, network_type TEXT NOT NULL DEFAULT 'wired_server', installation_media TEXT, flash_required INTEGER NOT NULL DEFAULT 0, task_type TEXT NOT NULL DEFAULT 'functional', target_device TEXT, execution_version TEXT, execution_date TEXT);
CREATE TABLE IF NOT EXISTS case_dependencies (case_id INTEGER NOT NULL, dependency_case_id INTEGER NOT NULL, PRIMARY KEY(case_id, dependency_case_id), FOREIGN KEY(case_id) REFERENCES test_cases(id), FOREIGN KEY(dependency_case_id) REFERENCES test_cases(id));
CREATE TABLE IF NOT EXISTS resources (id INTEGER PRIMARY KEY AUTOINCREMENT, resource_id TEXT NOT NULL UNIQUE, name TEXT NOT NULL, quantity INTEGER NOT NULL DEFAULT 1, shared INTEGER NOT NULL DEFAULT 1, allocation_mode TEXT NOT NULL DEFAULT 'parallel');
CREATE TABLE IF NOT EXISTS assignments (id INTEGER PRIMARY KEY AUTOINCREMENT, release_id INTEGER, case_id INTEGER NOT NULL, tester_id INTEGER NOT NULL, execution_device TEXT, environment_status TEXT, reason TEXT, difficulty INTEGER NOT NULL DEFAULT 2, status TEXT NOT NULL DEFAULT 'assigned', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(case_id) REFERENCES test_cases(id), FOREIGN KEY(tester_id) REFERENCES testers(id));
CREATE TABLE IF NOT EXISTS assignment_history (id INTEGER PRIMARY KEY AUTOINCREMENT, assignment_id INTEGER NOT NULL, old_tester_id INTEGER, new_tester_id INTEGER, old_device TEXT, new_device TEXT, reason TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(assignment_id) REFERENCES assignments(id), FOREIGN KEY(old_tester_id) REFERENCES testers(id), FOREIGN KEY(new_tester_id) REFERENCES testers(id));\nCREATE TABLE IF NOT EXISTS execution_results (id INTEGER PRIMARY KEY AUTOINCREMENT, assignment_id INTEGER NOT NULL, execution_date TEXT, result TEXT, comment TEXT, bug_id TEXT, completed INTEGER NOT NULL DEFAULT 0, FOREIGN KEY(assignment_id) REFERENCES assignments(id));
"""
def connect(path: str | Path) -> sqlite3.Connection:
    if postgres(path): return Postgres(path)
    connection = sqlite3.connect(path, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys = ON')
    return connection
@contextmanager
def session(path):
    with closing(connect(path)) as db, db:
        yield db

def initialize_database(path: str | Path) -> None:
    from .collaboration import SCHEMA as collaboration_schema
    schema=SCHEMA+snapshots.SCHEMA+collaboration_schema
    if postgres(path):
        upgrade(path,schema)
        with session(path) as connection:
            snapshots.migrate(connection)
        return
    with session(path) as connection:
        connection.executescript(SCHEMA + snapshots.SCHEMA + collaboration_schema)
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(case_profiles)")}
        if "input_hash" not in columns:
            connection.execute("ALTER TABLE case_profiles ADD COLUMN input_hash TEXT")
        snapshots.migrate(connection)
    upgrade(path,schema)

def upsert_tester(connection, tester_id, name, fixed_device):
    connection.execute('INSERT INTO testers(tester_id,name,fixed_device) VALUES(?,?,?) ON CONFLICT(tester_id) DO UPDATE SET name=excluded.name,fixed_device=excluded.fixed_device', (tester_id,name,fixed_device))
    return connection.execute('SELECT id FROM testers WHERE tester_id=?',(tester_id,)).fetchone()['id']
def upsert_case(connection, case):
    connection.execute('INSERT INTO test_cases(caswid,summary,module,priority,steps,precondition,expected_result,difficulty,network_type,installation_media,flash_required,task_type,target_device,execution_version,execution_date) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(caswid) DO UPDATE SET summary=excluded.summary,module=excluded.module,priority=excluded.priority,steps=excluded.steps,precondition=excluded.precondition,expected_result=excluded.expected_result,difficulty=excluded.difficulty,network_type=excluded.network_type,installation_media=excluded.installation_media,flash_required=excluded.flash_required,task_type=excluded.task_type,target_device=excluded.target_device,execution_version=excluded.execution_version,execution_date=excluded.execution_date', (case.caswid,case.summary,case.module,case.priority,case.steps,case.precondition,case.expected_result,case.difficulty,case.network_type,case.installation_media,int(case.flash_required),case.task_type,case.target_device,case.execution_version,case.execution_date))
    return connection.execute('SELECT id FROM test_cases WHERE caswid=?',(case.caswid,)).fetchone()['id']
def import_cases(connection, cases):
    cases = list(cases)
    if len({case.caswid for case in cases}) != len(cases):
        raise ValueError("同一批次存在重复 caswid")
    ids={case.caswid:upsert_case(connection,case) for case in cases}
    snapshots.stage(connection, cases, ids)
    connection.executemany("DELETE FROM case_dependencies WHERE case_id=?", [(i,) for i in ids.values()])
    for case in cases:
        for dependency in case.dependency_ids:
            if dependency in ids: connection.execute('INSERT OR IGNORE INTO case_dependencies(case_id,dependency_case_id) VALUES(?,?)',(ids[case.caswid],ids[dependency]))
    return len(ids)

def upsert_resource(connection, resource) -> int:
    connection.execute('INSERT INTO resources(resource_id,name,quantity,shared,allocation_mode) VALUES(?,?,?,?,?) ON CONFLICT(resource_id) DO UPDATE SET name=excluded.name,quantity=excluded.quantity,shared=excluded.shared,allocation_mode=excluded.allocation_mode', (resource.resource_id,resource.name,resource.quantity,int(resource.shared),resource.allocation_mode))
    return connection.execute('SELECT id FROM resources WHERE resource_id=?',(resource.resource_id,)).fetchone()['id']

def import_resources(connection, resources) -> int:
    for resource in resources: upsert_resource(connection, resource)
    return len(resources)

