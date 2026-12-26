import hashlib
import secrets
from datetime import datetime, timedelta, timezone


def _hash(value: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(value.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt:{salt.hex()}:{digest.hex()}"


def _verify(value, stored):
    if not stored.startswith("scrypt:"):
        return secrets.compare_digest(
            hashlib.sha256(value.encode()).hexdigest(), stored
        )
    _, salt, digest = stored.split(":")
    return secrets.compare_digest(
        hashlib.scrypt(value.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1),
        bytes.fromhex(digest),
    )


def create_mentor(connection, username: str, password: str) -> dict:
    if not username.strip() or len(password) < 6:
        raise ValueError("用户名不能为空，密码至少6位")
    try:
        connection.execute(
            "INSERT INTO mentor_accounts(username,password_hash) VALUES(?,?)",
            (username.strip(), _hash(password)),
        )
    except Exception as error:
        if "UNIQUE" in str(error).upper():
            raise ValueError("用户名已存在") from error
        raise
    return {"username": username.strip()}


def login(connection, role: str, username: str, password: str) -> dict:
    if role == "mentor":
        row = connection.execute(
            "SELECT username,password_hash FROM mentor_accounts WHERE username=?",
            (username,),
        ).fetchone()
        valid = row and _verify(password, row["password_hash"])
        identity = username
    else:
        row = connection.execute(
            "SELECT tester_id,name,invite_hash FROM student_accounts WHERE tester_id=?",
            (username,),
        ).fetchone()
        valid = row and _verify(password, row["invite_hash"])
        identity = username
    if not valid:
        raise ValueError("账号或邀请码错误")
    if role == "mentor" and not row["password_hash"].startswith("scrypt:"):
        connection.execute(
            "UPDATE mentor_accounts SET password_hash=? WHERE username=? AND password_hash=?",
            (_hash(password), username, row["password_hash"]),
        )
    if role == "student" and not row["invite_hash"].startswith("scrypt:"):
        connection.execute(
            "UPDATE student_accounts SET invite_hash=? WHERE tester_id=? AND invite_hash=?",
            (_hash(password), username, row["invite_hash"]),
        )
    token = secrets.token_urlsafe(24)
    expires = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()
    connection.execute(
        "INSERT INTO sessions(token,role,identity,expires_at) VALUES(?,?,?,?)",
        (token, role, identity, expires),
    )
    return {"token": token, "role": role, "identity": identity, "expires_at": expires}


def create_student(connection, tester_id: str, name: str) -> dict:
    invite = secrets.token_urlsafe(8)
    connection.execute(
        "INSERT INTO student_accounts(tester_id,name,invite_hash) VALUES(?,?,?)",
        (tester_id.strip(), name.strip(), _hash(invite)),
    )
    return {"tester_id": tester_id, "name": name, "invite_code": invite}


def ensure_dev_accounts(connection) -> None:
    """本地开发模式补齐演示账号，生产环境不调用。"""
    if not connection.execute(
        "SELECT 1 FROM mentor_accounts WHERE username='mentor'"
    ).fetchone():
        connection.execute(
            "INSERT INTO mentor_accounts(username,password_hash) VALUES(?,?)",
            ("mentor", _hash("TestPilot2026!")),
        )
    defaults = [
        ("T01", "学生1", "T01-2026-ABCD"),
        ("T02", "学生2", "T02-2026-EFGH"),
        ("T03", "学生3", "T03-2026-IJKL"),
        ("T04", "学生4", "T04-2026-MNOP"),
        ("T05", "学生5", "T05-2026-QRST"),
    ]
    for tester_id, name, invite in defaults:
        if not connection.execute(
            "SELECT 1 FROM student_accounts WHERE tester_id=?", (tester_id,)
        ).fetchone():
            connection.execute(
                "INSERT INTO student_accounts(tester_id,name,invite_hash) VALUES(?,?,?)",
                (tester_id, name, _hash(invite)),
            )


def session_identity(connection, token: str | None) -> dict | None:
    if not token:
        return None
    row = connection.execute(
        "SELECT role,identity,expires_at FROM sessions WHERE token=?", (token,)
    ).fetchone()
    if not row:
        return None
    from datetime import datetime, timezone

    if datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
        return None
    return dict(row)


def change_mentor_password(
    connection, username: str, old_password: str, new_password: str
) -> None:
    if len(new_password) < 6:
        raise ValueError("新密码至少6位")
    row = connection.execute(
        "SELECT password_hash FROM mentor_accounts WHERE username=?", (username,)
    ).fetchone()
    if not row or not _verify(old_password, row["password_hash"]):
        raise ValueError("旧密码错误")
    connection.execute(
        "UPDATE mentor_accounts SET password_hash=? WHERE username=?",
        (_hash(new_password), username),
    )
    connection.execute(
        "DELETE FROM sessions WHERE role='mentor' AND identity=?", (username,)
    )
