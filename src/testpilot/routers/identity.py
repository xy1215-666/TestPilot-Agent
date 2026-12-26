import re, os
from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from ..db import session
from ..auth_service import (
    create_mentor,
    create_student,
    login,
    session_identity,
    change_mentor_password,
)
from ..schemas.requests import (
    LoginRequest,
    MentorCreateRequest,
    StudentCreateRequest,
    PasswordChangeRequest,
)


def register(app, database):
    @app.middleware("http")
    async def access_control(request: Request, call_next):
        path = request.url.path
        public = path.startswith(
            ("/app/", "/health", "/docs", "/openapi.json")
        ) or path in {"/app", "/auth/login"}
        token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if (token or os.getenv("TESTPILOT_AUTH_REQUIRED", "0") == "1") and not public:
            with session(database) as db:
                identity = session_identity(db, token)
                if not identity:
                    return JSONResponse({"detail": "请先登录"}, status_code=401)
                request.state.identity = identity
                if identity["role"] == "student":
                    tid = identity["identity"]
                    allowed = path in {
                        "/inbox",
                        "/inbox/read",
                        "/auth/me",
                        "/auth/logout",
                        "/system/model-status",
                        f"/students/{tid}/feedback",
                        f"/students/{tid}/assignments",
                        f"/students/{tid}/assessment",
                        f"/tester-profiles/{tid}",
                        f"/tester-profiles/{tid}/experience",
                    }
                    exam = re.fullmatch(r"/assessments/([0-9]+)(/submissions)?", path)
                    if exam and (
                        (request.method == "GET" and not exam[2])
                        or (request.method == "POST" and exam[2])
                    ):
                        allowed = bool(
                            db.execute(
                                """SELECT 1 FROM student_assessments s JOIN assessments a
                            ON a.id=s.assessment_id WHERE s.tester_id=? AND a.id=? AND a.status='published'""",
                                (tid, exam[1]),
                            ).fetchone()
                        )
                        if allowed and exam[2]:
                            try:
                                allowed = (await request.json()).get("tester_id") == tid
                            except (ValueError, AttributeError):
                                allowed = False
                    task = re.fullmatch(
                        r"/releases/([0-9]+)/assignments/([^/]+)/(feedback|execution|evidence-file)",
                        path,
                    )
                    if task and request.method == "POST":
                        allowed = bool(
                            db.execute(
                                """SELECT 1 FROM assignments a JOIN testers t ON t.id=a.tester_id
                            JOIN assignment_cases c ON c.assignment_id=a.id WHERE a.release_id=? AND c.caswid=? AND t.tester_id=?""",
                                (task[1], task[2], tid),
                            ).fetchone()
                        )
                    if not allowed:
                        return JSONResponse(
                            {"detail": "学生无权执行此操作"}, status_code=403
                        )
        return await call_next(request)

    @app.post("/auth/mentor")
    def register_mentor(request: MentorCreateRequest):
        try:
            with session(database) as connection:
                return create_mentor(connection, request.username, request.password)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/auth/student")
    def register_student(request: StudentCreateRequest):
        try:
            with session(database) as connection:
                if (
                    not re.fullmatch(r"[\w-]+", request.tester_id)
                    or not request.name.strip()
                ):
                    raise ValueError("学生账号或姓名无效")
                if connection.execute(
                    "SELECT 1 FROM student_accounts WHERE tester_id=?",
                    (request.tester_id,),
                ).fetchone():
                    raise ValueError("学生账号已存在")
                return create_student(connection, request.tester_id, request.name)
        except Exception as error:
            raise HTTPException(422, "学生已存在或信息无效") from error

    @app.post("/auth/login")
    def auth_login(request: LoginRequest):
        try:
            with session(database) as connection:
                return login(
                    connection, request.role, request.username, request.password
                )
        except ValueError as error:
            raise HTTPException(401, str(error)) from error

    @app.get("/auth/me")
    def auth_me(request: Request):
        token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        with session(database) as connection:
            identity = session_identity(connection, token)
        if not identity:
            raise HTTPException(401, "登录已失效")
        return identity

    @app.post("/auth/logout")
    def auth_logout(request: Request):
        token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        with session(database) as connection:
            connection.execute("DELETE FROM sessions WHERE token=?", (token,))
        return {"status": "logged_out"}

    @app.post("/auth/mentor/password")
    def mentor_password(request: PasswordChangeRequest):
        try:
            with session(database) as connection:
                change_mentor_password(
                    connection,
                    request.username,
                    request.old_password,
                    request.new_password,
                )
            return {"username": request.username, "status": "changed"}
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/auth/students")
    def auth_students():
        with session(database) as connection:
            rows = connection.execute(
                "SELECT tester_id,name,created_at FROM student_accounts ORDER BY tester_id"
            ).fetchall()
        return {"items": [dict(row) for row in rows]}
