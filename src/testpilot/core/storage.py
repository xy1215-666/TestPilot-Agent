"""Connection factory and migration runner for SQLite and PostgreSQL."""

from functools import lru_cache
from pathlib import Path
import re
import sqlite3
import sqlalchemy as sa
from alembic import command
from alembic.config import Config


def postgres(path):
    return str(path).startswith(("postgresql://", "postgresql+psycopg://"))


@lru_cache(maxsize=16)
def engine(path):
    if postgres(path):
        return sa.create_engine(
            str(path).replace("postgresql://", "postgresql+psycopg://"),
            pool_pre_ping=True,
            connect_args={"options": "-c timezone=UTC"},
        )
    return sa.create_engine(
        sa.URL.create("sqlite", database=str(path)),
        poolclass=sa.pool.NullPool,
        connect_args={"timeout": 15},
    )


def upgrade(path, schema):
    with engine(path).begin() as con:
        if postgres(path):
            con.exec_driver_sql("SELECT pg_advisory_xact_lock(763018)")
            bootstrap(con, schema)
        cfg = Config()
        cfg.set_main_option(
            "script_location", str(Path(__file__).resolve().parents[1] / "migrations")
        )
        cfg.attributes["connection"] = con
        command.upgrade(cfg, "head")


def bootstrap(con, schema):
    # Reflect the legacy tables once, preserving FK order and check constraints.
    if sa.inspect(con).has_table("alembic_version"):
        return
    temp = sa.create_engine("sqlite://")
    with temp.begin() as local:
        local.connection.driver_connection.executescript(schema)
        local.exec_driver_sql("ALTER TABLE case_profiles ADD COLUMN input_hash TEXT")
        meta = sa.MetaData()
        meta.reflect(local)
    temp.dispose()
    for table in meta.tables.values():
        if "created_at" in table.c:
            table.c.created_at.server_default = sa.DefaultClause(
                sa.text("to_char(now(),'YYYY-MM-DD HH24:MI:SS')")
            )
    meta.create_all(con)
    con.exec_driver_sql("""CREATE OR REPLACE FUNCTION json_extract(doc text, k text) RETURNS text
    LANGUAGE sql IMMUTABLE AS $$ SELECT doc::jsonb ->> substr(k,3) $$""")
    view = schema.split("CREATE VIEW IF NOT EXISTS ")[1].split(";")[0]
    con.exec_driver_sql("CREATE OR REPLACE VIEW " + view)
    for part in schema.split("CREATE TRIGGER IF NOT EXISTS ")[1:]:
        head, body = part.split(" BEGIN", 1)
        name, event = head.split(" ", 1)
        event, _, condition = event.partition(" WHEN ")
        when = f"WHEN ({condition})" if condition else ""
        con.exec_driver_sql(f"""CREATE OR REPLACE FUNCTION fn_{name}() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN {body.split("END;")[0]} RETURN NEW; END; $$""")
        con.exec_driver_sql(
            f"CREATE OR REPLACE TRIGGER {name} {event} FOR EACH ROW {when} EXECUTE FUNCTION fn_{name}()"
        )


class Row(tuple):
    def __new__(cls, values, keys):
        row = super().__new__(cls, values)
        row.names = keys
        return row

    def keys(self):
        return self.names

    def __getitem__(self, key):
        return super().__getitem__(
            self.names.index(key) if isinstance(key, str) else key
        )


def row_factory(cursor):
    keys = [col.name for col in cursor.description or ()]
    return lambda values: Row(values, keys)


class Postgres:
    """DB-API bridge for legacy positional SQL. New DDL uses SQLAlchemy."""

    def __init__(self, path):
        self.pool = engine(path).raw_connection()
        self.db = self.pool.driver_connection
        self.last_id = None

    def __enter__(self):
        return self

    def __exit__(self, kind, *args):
        self.db.rollback() if kind else self.db.commit()

    def commit(self):
        self.db.commit()

    def rollback(self):
        self.db.rollback()

    def close(self):
        self.pool.close()

    def executemany(self, sql, rows):
        for args in rows:
            self.execute(sql, args)

    def execute(self, sql, args=()):
        sql = sql.strip()
        if sql == "BEGIN IMMEDIATE":
            sql = "SELECT pg_advisory_xact_lock(763019)"
        elif sql.startswith("INSERT OR IGNORE"):
            sql = (
                sql.replace("INSERT OR IGNORE", "INSERT", 1) + " ON CONFLICT DO NOTHING"
            )
        elif sql.startswith("INSERT OR REPLACE"):
            sql = sql.replace("INSERT OR REPLACE", "INSERT", 1)
            sql += (
                " ON CONFLICT(release_id) DO UPDATE SET payload=excluded.payload"
                if "release_requirements" in sql
                else " ON CONFLICT(tester_id,assessment_id) DO UPDATE SET status=excluded.status"
            )
        sql = sql.replace('"completed"', "'completed'").replace(
            "last_insert_rowid()", str(self.last_id or "NULL")
        )
        returning = re.match(
            r"INSERT INTO (assessments|assessment_submissions|assessment_gradings|releases|execution_results|case_profiles|execution_evidence|benchmark_runs|benchmark_experiments|analysis_history)\b",
            sql,
            re.I,
        )
        if returning:
            sql += " RETURNING id"
        cur = self.db.cursor(row_factory=row_factory)
        try:
            cur.execute(
                sql.replace("%", "%%").replace("?", "%s"),
                tuple(int(v) if isinstance(v, bool) else v for v in args),
            )
        except Exception as e:
            from psycopg import IntegrityError

            if isinstance(e, IntegrityError):
                raise sqlite3.IntegrityError("数据冲突") from e
            raise
        if returning:
            self.last_id = cur.fetchone()[0]
            from types import SimpleNamespace

            return SimpleNamespace(lastrowid=self.last_id, rowcount=cur.rowcount)
        return cur


def data_root(database):
    import os

    return (
        Path(os.getenv("TESTPILOT_DATA", "data"))
        if postgres(database)
        else Path(database).parent
    )
