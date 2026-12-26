"""Standalone local evaluation service, with no business database dependency."""
from contextlib import asynccontextmanager, contextmanager
import json
from pathlib import Path
import sqlite3

from fastapi import FastAPI, HTTPException

from .benchmark import BenchmarkRequest, evaluate
from .rsi import improvement_suggestion
from .comparison import ExperimentRequest, compare

SCHEMA = """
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
"""
DEFAULT_DB = Path(__file__).resolve().parents[1] / "evaluation.sqlite3"


@contextmanager
def session(database):
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def create_app(database=DEFAULT_DB):
    @asynccontextmanager
    async def lifespan(app):
        with session(database) as connection:
            connection.executescript(SCHEMA)
        yield

    app = FastAPI(title="TestPilot Evaluation", lifespan=lifespan)

    @app.post("/benchmarks/run")
    def run_benchmark(request: BenchmarkRequest):
        result = evaluate(request)
        with session(database) as connection:
            row = connection.execute(
                "INSERT INTO benchmark_runs(name,result_json) VALUES(?,?)",
                (request.name, json.dumps(result, ensure_ascii=False)),
            )
        return {"id": row.lastrowid, **result}

    @app.get("/benchmarks")
    def benchmark_history():
        with session(database) as connection:
            rows = connection.execute(
                "SELECT id,name,result_json,created_at FROM benchmark_runs ORDER BY id DESC"
            ).fetchall()
        return [
            {
                "id": row["id"],
                "name": row["name"],
                "created_at": row["created_at"],
                **json.loads(row["result_json"]),
            }
            for row in rows
        ]

    @app.get("/benchmarks/{benchmark_id}/improve")
    def benchmark_improve(benchmark_id: int):
        with session(database) as connection:
            row = connection.execute(
                "SELECT id,result_json FROM benchmark_runs WHERE id=?", (benchmark_id,)
            ).fetchone()
        if not row:
            raise HTTPException(404, "Benchmark 记录不存在")
        return improvement_suggestion(
            {"id": row["id"], **json.loads(row["result_json"])}
        )

    @app.post("/benchmarks/compare")
    def compare_benchmark(request: ExperimentRequest):
        result = compare(request)
        with session(database) as connection:
            row = connection.execute(
                "INSERT INTO benchmark_experiments(name,result_json) VALUES(?,?)",
                (request.name, json.dumps(result, ensure_ascii=False)),
            )
        return {"id": row.lastrowid, **result}

    @app.get("/benchmarks/experiments")
    def benchmark_experiments():
        with session(database) as connection:
            rows = connection.execute(
                "SELECT id,name,result_json,created_at FROM benchmark_experiments ORDER BY id DESC"
            ).fetchall()
        return [
            {
                "id": row["id"],
                "name": row["name"],
                "created_at": row["created_at"],
                **json.loads(row["result_json"]),
            }
            for row in rows
        ]

    return app


app = create_app()
