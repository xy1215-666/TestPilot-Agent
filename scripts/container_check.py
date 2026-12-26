"""Verify a disposable Compose deployment. No host project database is mounted."""

import os
import secrets
import socket
import subprocess
import time
import httpx

with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
project = "tp-smoke-" + secrets.token_hex(5)
env = dict(
    os.environ,
    TESTPILOT_BIND="127.0.0.1",
    TESTPILOT_PORT=str(port),
    TESTPILOT_PROVIDER="offline",
)


def compose(*args, data=None):
    subprocess.run(
        ["docker", "compose", "-p", project, *args],
        env=env,
        check=True,
        input=data,
        text=True,
        timeout=300,
    )


def wait(c):
    for _ in range(60):
        try:
            if c.get("/health").is_success:
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise AssertionError("Container not ready")


try:
    compose("up", "-d", "--build")
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as c:
        wait(c)
        assert c.get("/app/").status_code == 200
        assert c.get("/auth/students").status_code == 401
        password = secrets.token_urlsafe(24)
        compose(
            "exec",
            "-T",
            "testpilot",
            "python",
            "-c",
            "import os,sys; from testpilot.db import session; from testpilot.auth_service import create_mentor\nwith session(os.environ['TESTPILOT_DB']) as db: create_mentor(db,'admin',sys.stdin.read())",
            data=password,
        )
        auth = (
            c.post(
                "/auth/login",
                json=dict(role="mentor", username="admin", password=password),
            )
            .raise_for_status()
            .json()
        )
        c.headers["Authorization"]="Bearer " + auth["token"]
        assert not c.get("/auth/students").json()["items"]
        c.post(
            "/auth/student", json=dict(tester_id="S01", name="Student")
        ).raise_for_status()
        compose("exec", "-T", "testpilot", "python", "scripts/backup_database.py")
        compose(
            "exec",
            "-T",
            "testpilot",
            "python",
            "-c",
            "import sqlite3,glob; db=sqlite3.connect(glob.glob('data/backups/*.db')[0]); assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'; assert db.execute('SELECT COUNT(*) FROM student_accounts').fetchone()[0]==1",
        )
        compose("restart", "testpilot")
        wait(c)
        assert c.get("/auth/students").json()["items"][0]["tester_id"] == "S01"
        print("Container login, access control, backup and restart passed")
finally:
    compose("down", "-v", "--rmi", "local")
