from .core.storage import data_root
from zipfile import BadZipFile
import re
import json
import os
from pathlib import Path
from typing import Annotated, Literal
from .agent_tools import AgentTools, allocate, inputs, confirm_preview
from .case_profile_service import analyze_and_save, latest_profile, save_profile
from .case_batch_service import analyze_batch
from .assessment_service import generate_and_save_assessment
from .assessment_grading import Submission
from .grading_service import grade_and_save, save_submission
from .feedback_service import recommend_exchange
from .v2_service import add_execution_evidence, profile_history, review_profile
from .profile_update import ProfileUpdateProposal, propose_update
from .v2_report import export_release, release_summary
from .benchmark import BenchmarkRequest, evaluate
from .rsi import improvement_suggestion
from .v3_experiment import ExperimentRequest, compare
from .runtime_config import model_status
from .jira_service import fetch_jira_cases
from .audit_service import list_logs
from .auth_service import ensure_dev_accounts
from fastapi.responses import FileResponse
import tempfile
import httpx
from datetime import date
from pydantic import Field
from .reassignment_service import reassign
from fastapi import FastAPI, HTTPException, UploadFile, File, Request
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .db import session, initialize_database
from .db_service import fetch_cases, save_assignments
from .execution_service import record_execution
from .release_service import get_or_create_release
from .report_service import find_release, release_report
from .excel_io import load_test_cases
from .db import import_cases

from .schemas.requests import (
    CaseProfileAnalyzeRequest,
    ChatRequest,
    AttendanceRequest,
    ReleaseRequest,
    Confirmation,
    ChangePreview,
    ReassignmentRequest,
    FeedbackRequest,
    ProfileReviewRequest,
    EvidenceRequest,
    FeedbackResolutionRequest,
    ExecutionRequest,
    JiraImportRequest,
)
from .routers import identity


def create_app(database: str | None = None) -> FastAPI:
    database = database or os.getenv("TESTPILOT_DB", "data/testpilot_v02.db")
    initialize_database(database)
    if os.getenv("TESTPILOT_DEV_MODE", "1") == "1":
        with session(database) as connection:
            ensure_dev_accounts(connection)
    app = FastAPI(title="TestPilot API", version="0.3.0")
    from .routers import analysis, evaluation

    evaluation.register(app, database)
    analysis.register(app, database)
    from .offline import register

    register(app, database)
    from . import collaboration

    collaboration.register(app, database)
    from . import defects

    defects.register(app, database)
    frontend_dir = Path(__file__).resolve().parents[2] / "frontend"
    if frontend_dir.exists():
        app.mount(
            "/app", StaticFiles(directory=str(frontend_dir), html=True), name="frontend"
        )

    identity.register(app, database)
    tools = app.state.tools = AgentTools(database)

    from .routers import retrospective

    retrospective.register(app, database)
    from .routers import decisions

    decisions.register(app, database, tools)
    from . import workflow

    workflow.register(app, database, tools)
    app.state.agent_model = None
    app.state.case_profile_model = None
    app.state.case_profile_example = None
    app.state.assessment_model = None

    @app.get("/assessments")
    def list_assessments():
        with session(database) as connection:
            rows = connection.execute(
                "SELECT id,title,status,created_at FROM assessments ORDER BY id DESC"
            ).fetchall()
        return {"items": [dict(row) for row in rows]}

    @app.get("/assessments/{assessment_id}/submissions")
    def assessment_submissions(assessment_id: int):
        with session(database) as connection:
            rows = connection.execute(
                """SELECT s.id,s.tester_id,s.status,s.created_at,
                g.status grading_status FROM assessment_submissions s LEFT JOIN assessment_gradings g
                ON g.id=(SELECT MAX(id) FROM assessment_gradings WHERE assessment_id=s.assessment_id AND tester_id=s.tester_id)
                WHERE s.assessment_id=? ORDER BY s.created_at""",
                (assessment_id,),
            ).fetchall()
        return {"assessment_id": assessment_id, "items": [dict(row) for row in rows]}

    @app.post("/assessments/{assessment_id}/publish")
    def publish_assessment(assessment_id: int):
        with session(database) as connection:
            if not connection.execute(
                "SELECT 1 FROM assessments WHERE id=?", (assessment_id,)
            ).fetchone():
                raise HTTPException(404, "试卷不存在")
            connection.execute(
                "UPDATE assessments SET status='published' WHERE id=?", (assessment_id,)
            )
        return {"assessment_id": assessment_id, "status": "published"}

    @app.post("/assessments/{assessment_id}/assign-all")
    def assign_assessment_all(assessment_id: int):
        with session(database) as connection:
            if not connection.execute(
                "SELECT 1 FROM assessments WHERE id=?", (assessment_id,)
            ).fetchone():
                raise HTTPException(404, "试卷不存在")
            students = connection.execute(
                "SELECT tester_id FROM student_accounts"
            ).fetchall()
            connection.executemany(
                "INSERT OR REPLACE INTO student_assessments(tester_id,assessment_id,status) VALUES(?,?,?)",
                [(row["tester_id"], assessment_id, "assigned") for row in students],
            )
        return {"assessment_id": assessment_id, "assigned": len(students)}

    @app.post("/assessments/{assessment_id}/assign/{tester_id}")
    def assign_assessment(assessment_id: int, tester_id: str):
        with session(database) as connection:
            if not connection.execute(
                "SELECT 1 FROM assessments WHERE id=?", (assessment_id,)
            ).fetchone():
                raise HTTPException(404, "试卷不存在")
            if not connection.execute(
                "SELECT 1 FROM student_accounts WHERE tester_id=?", (tester_id,)
            ).fetchone():
                raise HTTPException(404, "学生不存在")
            connection.execute(
                "INSERT OR REPLACE INTO student_assessments(tester_id,assessment_id,status) VALUES(?,?,?)",
                (tester_id, assessment_id, "assigned"),
            )
        return {
            "tester_id": tester_id,
            "assessment_id": assessment_id,
            "status": "assigned",
        }

    @app.get("/students/{tester_id}/assessment")
    def student_current_assessment(tester_id: str, request: Request):
        with session(database) as connection:
            row = connection.execute(
                "SELECT assessment_id,status FROM student_assessments WHERE tester_id=? ORDER BY assessment_id DESC LIMIT 1",
                (tester_id,),
            ).fetchone()
            if getattr(request.state, "identity", {}).get("role") == "student":
                row = connection.execute(
                    """SELECT a.id assessment_id, a.title, CASE WHEN EXISTS(
                    SELECT 1 FROM assessment_submissions WHERE assessment_id=a.id AND tester_id=s.tester_id)
                    THEN 'submitted' ELSE 'assigned' END status FROM student_assessments s JOIN assessments a ON a.id=s.assessment_id
                    WHERE s.tester_id=? AND a.status='published' ORDER BY a.id DESC LIMIT 1""",
                    (tester_id,),
                ).fetchone()
            elif not row:
                row = connection.execute(
                    "SELECT id assessment_id,'available' status FROM assessments ORDER BY id DESC LIMIT 1"
                ).fetchone()
        if not row:
            raise HTTPException(404, "暂无试卷")
        return dict(row)

    @app.get("/system/model-status")
    def system_model_status():
        status = model_status()
        return {
            "provider": status.provider,
            "model": status.model,
            "configured": status.configured,
            "api_key_env": status.api_key_env,
        }

    @app.get("/system/audit-logs")
    def system_audit_logs(limit: int = 100):
        with session(database) as connection:
            return {"items": list_logs(connection, max(1, min(limit, 500)))}

    @app.post("/imports/cases")
    async def import_case_excel(file: UploadFile = File(...)):
        if not file.filename or not file.filename.lower().endswith((".xlsx", ".xlsm")):
            raise HTTPException(422, "请上传 xlsx 或 xlsm 文件")
        data = await file.read()
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as temp:
            temp.write(data)
            temp_path = temp.name
        try:
            cases = load_test_cases(temp_path)
            if not cases:
                raise ValueError("表格没有用例，已保留原导入批次")
            with session(database) as connection:
                count = import_cases(connection, cases)
            return {"imported": count, "filename": file.filename}
        except (ValueError, KeyError, BadZipFile) as error:
            raise HTTPException(422, str(error)) from error
        finally:
            Path(temp_path).unlink(missing_ok=True)

    @app.post("/imports/cases/preview")
    async def preview_case_excel(file: UploadFile = File(...)):
        if not file.filename or not file.filename.lower().endswith((".xlsx", ".xlsm")):
            raise HTTPException(422, "请上传 xlsx 或 xlsm 文件")
        data = await file.read()
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as temp:
            temp.write(data)
            temp_path = temp.name
        try:
            cases = load_test_cases(temp_path)
            if not cases:
                raise ValueError("表格没有用例，已保留原导入批次")
            duplicates = sorted(
                {
                    case.caswid
                    for case in cases
                    if sum(x.caswid == case.caswid for x in cases) > 1
                }
            )
            missing = [case.caswid for case in cases if not case.summary.strip()]
            return {
                "filename": file.filename,
                "count": len(cases),
                "duplicates": duplicates,
                "missing_summary": missing,
                "items": [case.__dict__ for case in cases[:20]],
            }
        except (ValueError, KeyError, BadZipFile) as error:
            raise HTTPException(422, str(error)) from error
        finally:
            Path(temp_path).unlink(missing_ok=True)

    @app.post("/integrations/jira/cases")
    def import_jira_cases(request: JiraImportRequest):
        try:
            cases = fetch_jira_cases(request.jql, request.limit)
            with session(database) as connection:
                count = import_cases(connection, cases)
            return {"imported": count, "source": "jira", "jql": request.jql}
        except (ValueError, httpx.HTTPError) as error:
            raise HTTPException(502, str(error)) from error

    @app.post("/assessments/{assessment_id}/submissions")
    def submit_assessment(assessment_id: int, submission: Submission):
        if submission.assessment_id != assessment_id:
            raise HTTPException(422, "路径中的试卷编号与答卷不一致")
        try:
            with session(database) as connection:
                connection.execute("BEGIN IMMEDIATE")
                if connection.execute(
                    "SELECT 1 FROM assessment_submissions WHERE assessment_id=? AND tester_id=?",
                    (assessment_id, submission.tester_id),
                ).fetchone():
                    raise ValueError("这份答卷已提交")
                return save_submission(connection, submission)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/assessments/{assessment_id}/grade/{tester_id}")
    def grade_assessment(assessment_id: int, tester_id: str):
        from .agent import configured_model

        model = app.state.assessment_model or configured_model(
            provider=os.getenv("TESTPILOT_PROVIDER", "offline")
        )
        if model is None:
            raise HTTPException(503, "当前模型未配置，请使用离线流程")
        try:
            with session(database) as connection:
                return grade_and_save(connection, model, assessment_id, tester_id)
        except (ValueError, ValidationError) as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/tester-profiles/{tester_id}")
    def get_tester_profile(tester_id: str, request: Request):
        with session(database) as connection:
            row = connection.execute(
                "SELECT id, tester_id, profile_json, source, status, created_at "
                "FROM tester_profiles WHERE tester_id=? AND (?=0 OR status='approved') ORDER BY id DESC LIMIT 1",
                (
                    tester_id,
                    getattr(request.state, "identity", {}).get("role") == "student",
                ),
            ).fetchone()
        if not row:
            raise HTTPException(404, "实习生画像不存在")
        result = dict(row)
        result["profile"] = json.loads(result.pop("profile_json"))
        return result

    @app.get("/assessments/{assessment_id}")
    def get_assessment(assessment_id: int, request: Request):
        with session(database) as connection:
            row = connection.execute(
                "SELECT id, title, assessment_json, source_case_ids, status, created_at "
                "FROM assessments WHERE id=?",
                (assessment_id,),
            ).fetchone()
        if not row:
            raise HTTPException(404, "试卷不存在")
        result = dict(row)
        result["assessment"] = json.loads(result.pop("assessment_json"))
        if getattr(request.state, "identity", {}).get("role") == "student":
            for q in result["assessment"]["questions"]:
                q.pop("expected_points", None)
                q.pop("rubric", None)
        result["source_case_ids"] = json.loads(result["source_case_ids"])
        return result

    @app.post("/assessments/generate")
    def generate_assessment():
        from .agent import configured_model

        model = app.state.assessment_model or configured_model(
            provider=os.getenv("TESTPILOT_PROVIDER", "offline")
        )
        if model is None:
            raise HTTPException(503, "当前模型未配置，请使用离线流程")
        try:
            with session(database) as connection:
                return generate_and_save_assessment(connection, model)
        except (ValueError, ValidationError) as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/case-profiles/{caswid}")
    def get_case_profile(caswid: str):
        with session(database) as connection:
            profile = latest_profile(connection, caswid)
        if not profile:
            raise HTTPException(404, "用例画像不存在")
        return profile

    @app.post("/case-profiles/batch-analyze")
    def batch_analyze(requests: list[CaseProfileAnalyzeRequest]):
        from .agent import configured_model

        if not 1 <= len(requests) <= 10:
            raise HTTPException(422, "一次只能分析1到10条用例")
        model = None
        if any(request.use_model for request in requests):
            model = app.state.case_profile_model or configured_model(
                provider=os.getenv("TESTPILOT_PROVIDER", "offline")
            )
            if model is None:
                raise HTTPException(503, "当前模型未配置，请使用离线流程")
        cases = [
            request.model_dump(exclude={"source", "use_model"}) for request in requests
        ]
        try:
            with session(database) as connection:
                return analyze_batch(
                    connection, model, cases, "ai" if model else "reference"
                )
        except (ValueError, ValidationError) as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/case-profiles/analyze")
    def analyze_case_profile(request: CaseProfileAnalyzeRequest):
        from .case_analysis import validate
        from .agent import configured_model

        case = request.model_dump(exclude={"source", "use_model"})
        try:
            if request.use_model:
                model = app.state.case_profile_model or configured_model(
                    provider=os.getenv("TESTPILOT_PROVIDER", "offline")
                )
                if model is None:
                    raise HTTPException(503, "当前模型未配置，请使用离线流程")
                with session(database) as connection:
                    return analyze_and_save(connection, model, case, "ai")
            if not app.state.case_profile_example:
                raise HTTPException(503, "未配置离线示例画像")
            profile = validate(case, app.state.case_profile_example)
            with session(database) as connection:
                return {
                    "id": save_profile(connection, profile, "reference"),
                    "profile": profile.model_dump(mode="json"),
                    "source": "reference",
                }
        except HTTPException:
            raise
        except (ValueError, ValidationError) as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/agent/chat")
    def agent_chat(request: ChatRequest):
        from .agent import chat, configured_model, AgentError, describe_error
        from openai import OpenAIError

        try:
            model = app.state.agent_model or configured_model(
                provider=os.getenv("TESTPILOT_PROVIDER", "offline")
            )
            if model is None:
                raise HTTPException(
                    503, "请为当前服务配置 OPENAI_API_KEY 或 OPENCODE_API_KEY"
                )
            return chat(model, tools, request.message)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except AgentError as exc:
            raise HTTPException(502, str(exc)) from exc
        except OpenAIError as exc:
            raise HTTPException(502, describe_error(exc)) from None

    @app.post("/releases/{release_id}/resume")
    def resume(release_id: int, body: Confirmation):
        from .repositories.previews import restore, saved_plan
        from .agent_tools import ability_state
        from dataclasses import asdict

        try:
            with session(database) as db:
                db.execute("BEGIN")
                state, saved, _ = restore(
                    db, release_id, body.preview_id, inputs, ability_state
                )
                if len(state) != 7 or not saved:
                    raise ValueError("仅支持恢复能力分配预览")
                plan = saved_plan(db, body.preview_id)
                plan.update(asdict(saved), preview_id=body.preview_id)
                return plan
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/releases/{release_id}/preview")
    def preview(
        release_id: int,
        strategy: Literal["baseline", "optimized", "ability"] = "optimized",
    ):
        try:
            return tools.preview_allocation(release_id, strategy)
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @app.post("/tester-profiles/{tester_id}/approve")
    def approve_profile(tester_id: str, http: Request):
        try:
            with session(database) as connection:
                connection.execute("BEGIN IMMEDIATE")
                reviewed = review_profile(
                    connection,
                    tester_id,
                    getattr(http.state, "identity", {}).get("identity", "mentor"),
                    "approved",
                )
                return dict(
                    profile_id=reviewed["profile_id"],
                    tester_id=tester_id,
                    status="approved",
                )
        except ValueError as error:
            raise HTTPException(404, str(error)) from error

    @app.post("/tester-profiles/{tester_id}/review")
    def review_tester_profile(
        tester_id: str, request: ProfileReviewRequest, http: Request
    ):
        try:
            with session(database) as connection:
                connection.execute("BEGIN IMMEDIATE")
                if (
                    request.profile_id
                    and connection.execute(
                        "SELECT MAX(id) FROM tester_profiles WHERE tester_id=?",
                        (tester_id,),
                    ).fetchone()[0]
                    != request.profile_id
                ):
                    raise HTTPException(409, "画像已更新，请刷新")
                return review_profile(
                    connection,
                    tester_id,
                    getattr(http.state, "identity", {}).get(
                        "identity", request.reviewer
                    ),
                    request.decision,
                    request.comment,
                )
        except ValueError as error:
            raise HTTPException(404, str(error)) from error

    @app.get("/tester-profiles/{tester_id}/history")
    def tester_profile_history(tester_id: str):
        with session(database) as connection:
            return {
                "tester_id": tester_id,
                "items": profile_history(connection, tester_id),
            }

    @app.get("/tester-profiles/{tester_id}/evidence")
    def tester_evidence(tester_id: str):
        with session(database) as connection:
            rows = connection.execute(
                """SELECT ee.* FROM execution_evidence ee JOIN assignments a ON a.id=ee.assignment_id
                JOIN testers t ON t.id=a.tester_id WHERE ee.created_by=? ORDER BY ee.id DESC""",
                (tester_id,),
            ).fetchall()
        return {"tester_id": tester_id, "items": [dict(row) for row in rows]}

    @app.post("/tester-profiles/{tester_id}/propose-update")
    def propose_profile_update(tester_id: str):
        from .agent import configured_model

        model = app.state.assessment_model or configured_model(
            provider=os.getenv("TESTPILOT_PROVIDER", "offline")
        )
        if model is None:
            raise HTTPException(503, "当前模型未配置，请使用离线流程")
        with session(database) as connection:
            row = connection.execute(
                "SELECT profile_json FROM tester_profiles WHERE tester_id=? ORDER BY id DESC LIMIT 1",
                (tester_id,),
            ).fetchone()
            evidence = [
                dict(item)
                for item in connection.execute(
                    """SELECT ee.evidence_type,ee.content,ee.created_by,ee.created_at
                FROM execution_evidence ee JOIN assignments a ON a.id=ee.assignment_id JOIN testers t ON t.id=a.tester_id
                WHERE ee.created_by=? ORDER BY ee.id DESC""",
                    (tester_id,),
                )
            ]
        if not row:
            raise HTTPException(404, "实习生画像不存在")
        if not evidence:
            raise HTTPException(422, "没有执行证据，无法提出画像更新")
        try:
            return propose_update(
                model, tester_id, json.loads(row["profile_json"]), evidence
            ).model_dump(mode="json")
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/tester-profiles/{tester_id}/apply-update")
    def apply_profile_update(tester_id: str, proposal: ProfileUpdateProposal):
        if proposal.tester_id != tester_id:
            raise HTTPException(422, "画像更新对象不一致")
        with session(database) as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT profile_json FROM tester_profiles WHERE tester_id=? ORDER BY id DESC LIMIT 1",
                (tester_id,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "实习生画像不存在")
            profile = json.loads(row["profile_json"])
            dimensions = {
                item["dimension"]: item for item in profile.get("dimensions", [])
            }
            for change in proposal.changes:
                item = dimensions.setdefault(
                    change.dimension,
                    {"dimension": change.dimension, "score": 0, "evidence": []},
                )
                if change.before != item.get("level"):
                    raise HTTPException(409, "画像已更新，请重新生成建议")
                item["level"] = change.after
                item["evidence"] = list(
                    dict.fromkeys(item.get("evidence", []) + change.evidence)
                )
            profile["dimensions"] = list(dimensions.values())
            profile["status"] = "pending_review"
            connection.execute(
                "INSERT INTO tester_profiles(tester_id,profile_json,source,status) VALUES(?,?,?,?)",
                (
                    tester_id,
                    json.dumps(profile, ensure_ascii=False),
                    "evidence_update",
                    "pending_review",
                ),
            )
        return {"tester_id": tester_id, "status": "pending_review", "profile": profile}

    @app.post("/releases/{release_id}/assignments/{caswid}/feedback")
    def assignment_feedback(
        release_id: int, caswid: str, request: FeedbackRequest, http: Request
    ):
        try:
            with session(database) as connection:
                collaboration.lock_task(connection, http, release_id, caswid)
                response = recommend_exchange(
                    connection, release_id, caswid, request.reason
                )
                return (
                    {"message": response["message"], "caswid": caswid}
                    if getattr(http.state, "identity", {}).get("role") == "student"
                    else response
                )
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/feedback")
    def feedback_list(status: str = "open"):
        with session(database) as connection:
            rows = connection.execute(
                "SELECT * FROM task_feedback WHERE status=? ORDER BY id DESC", (status,)
            ).fetchall()
        return {"items": [dict(row) for row in rows]}

    @app.post("/feedback/{feedback_id}/resolve")
    def resolve_feedback(feedback_id: int, request: FeedbackResolutionRequest):
        with session(database) as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT id,status FROM task_feedback WHERE id=?", (feedback_id,)
            ).fetchone()
            if row and row["status"] in {"resolved", "rejected"}:
                raise HTTPException(409, "该反馈已处理，请刷新")
            if not row:
                raise HTTPException(404, "反馈不存在")
            connection.execute(
                "UPDATE task_feedback SET status=?,response=? WHERE id=?",
                (request.status, request.response, feedback_id),
            )
        return {
            "id": feedback_id,
            "status": request.status,
            "response": request.response,
        }

    @app.get("/students/{tester_id}/feedback")
    def student_feedback(tester_id: str):
        with session(database) as connection:
            rows = connection.execute(
                "SELECT * FROM task_feedback WHERE tester_id=? ORDER BY id DESC",
                (tester_id,),
            ).fetchall()
        return {"tester_id": tester_id, "items": [dict(row) for row in rows]}

    @app.get("/releases/{release_id}/summary")
    def release_summary_api(release_id: int):
        with session(database) as connection:
            return release_summary(connection, release_id)

    @app.get("/releases/{release_id}/export")
    def export_release_api(release_id: int):
        from io import BytesIO
        from fastapi import Response

        with session(database) as connection:
            connection.execute("BEGIN")
            output = BytesIO()
            export_release(connection, release_id, output)
        return Response(
            output.getvalue(),
            headers={
                "Content-Disposition": f'attachment; filename="testpilot-release-{release_id}.xlsx"'
            },
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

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

    @app.post("/releases/{release_id}/assignments/{caswid}/evidence")
    def execution_evidence(release_id: int, caswid: str, request: EvidenceRequest):
        try:
            with session(database) as connection:
                return add_execution_evidence(
                    connection,
                    release_id,
                    caswid,
                    request.evidence_type,
                    request.content,
                    request.created_by,
                )
        except ValueError as error:
            raise HTTPException(404, str(error)) from error

    @app.post("/releases/{release_id}/assignments/{caswid}/evidence-file")
    async def execution_evidence_file(
        release_id: int,
        caswid: str,
        http: Request,
        file: UploadFile = File(...),
        created_by: str = "student",
    ):
        if not file.filename:
            raise HTTPException(422, "文件名不能为空")
        data = await file.read()
        if len(data) > 20 * 1024 * 1024:
            raise HTTPException(413, "单个证据文件不能超过20MB")
        if (
            not re.fullmatch(r"[\w.-]+", caswid)
            or caswid in {".", ".."}
            or ":" in file.filename
        ):
            raise HTTPException(422, "文件名或用例编号无效")
        root = data_root(database) / "evidence" / str(release_id) / caswid
        root.mkdir(parents=True, exist_ok=True)
        from uuid import uuid4

        safe_name = uuid4().hex + "-" + Path(file.filename).name
        target = root / safe_name
        target.write_bytes(data)
        try:
            with session(database) as connection:
                task = collaboration.lock_task(connection, http, release_id, caswid)
                return add_execution_evidence(
                    connection,
                    release_id,
                    caswid,
                    "file",
                    str(target),
                    task["tester_id"],
                )
        except HTTPException:
            target.unlink(missing_ok=True)
            raise
        except ValueError as error:
            target.unlink(missing_ok=True)
            raise HTTPException(404, str(error)) from error

    @app.get("/evidence/{evidence_id}/download")
    def download_evidence(evidence_id: int):
        with session(database) as connection:
            row = connection.execute(
                """SELECT ee.content,a.release_id,c.caswid FROM execution_evidence ee
                JOIN assignments a ON a.id=ee.assignment_id JOIN assignment_cases c ON c.assignment_id=a.id
                WHERE ee.id=? AND ee.evidence_type='file'""",
                (evidence_id,),
            ).fetchone()
        path = defects.evidence_path(database, row) if row else None
        if not path:
            raise HTTPException(404, "证据文件不存在")
        return FileResponse(
            path, filename=path.name, media_type="application/octet-stream"
        )

    @app.post("/releases/{release_id}/assignments/{caswid}/preview")
    def preview_change(release_id: int, caswid: str, request: ChangePreview):
        try:
            return tools.preview_reassignment(
                release_id, caswid, request.new_tester_id, request.reason
            )
        except ValueError as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/releases/{release_id}/confirm")
    def confirm(release_id: int, request: Confirmation, http: Request):
        try:
            return confirm_preview(
                tools,
                release_id,
                request.preview_id,
                request.overrides,
                request.reason,
                request.feedback_id,
                request.notes,
                getattr(http.state, "identity", {}).get("identity", "mentor"),
            )
        except ValueError as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/health")
    def health():
        with session(database) as db:
            db.execute("SELECT 1 FROM releases LIMIT 1")
        return {"status": "ok"}

    @app.get("/testers/{tester_id}/attendance/{day}")
    def attendance(tester_id: str, day: date):
        with session(database) as connection:
            row = connection.execute(
                """
                SELECT COALESCE(a.available_hours, 8) AS available_hours
                FROM testers t LEFT JOIN attendance a
                  ON a.tester_id=t.tester_id AND a.work_date=?
                WHERE t.tester_id=?
            """,
                (day.isoformat(), tester_id),
            ).fetchone()
            if not row:
                raise HTTPException(404, "测试人员不存在")
            return {"tester_id": tester_id, "date": day, **dict(row)}

    @app.put("/testers/{tester_id}/attendance/{day}")
    def set_attendance(tester_id: str, day: date, request: AttendanceRequest):
        with session(database) as connection:
            if not connection.execute(
                "SELECT 1 FROM testers WHERE tester_id=?", (tester_id,)
            ).fetchone():
                raise HTTPException(404, "测试人员不存在")
            connection.execute(
                """
                INSERT INTO attendance(tester_id, work_date, available_hours) VALUES(?,?,?)
                ON CONFLICT(tester_id, work_date) DO UPDATE SET available_hours=excluded.available_hours
            """,
                (tester_id, day.isoformat(), request.available_hours),
            )
        return {
            "tester_id": tester_id,
            "date": day,
            "available_hours": request.available_hours,
        }

    @app.put("/testers/{tester_id}/skills")
    def set_skills(
        tester_id: str,
        scores: dict[str, Annotated[int, Field(strict=True, ge=0, le=100)]],
    ):
        with session(database) as connection:
            if not connection.execute(
                "SELECT 1 FROM testers WHERE tester_id=?", (tester_id,)
            ).fetchone():
                raise HTTPException(404, "测试人员不存在")
            connection.executemany(
                """
                INSERT INTO module_skills VALUES(?,?,?)
                ON CONFLICT(tester_id,module) DO UPDATE SET score=excluded.score
            """,
                [(tester_id, module, score) for module, score in scores.items()],
            )
        return scores

    @app.get("/testers")
    def testers():
        with session(database) as connection:
            rows = connection.execute(
                "SELECT tester_id,name,fixed_device FROM testers ORDER BY tester_id"
            ).fetchall()
        return {"items": [dict(row) for row in rows]}

    @app.get("/testers/{tester_id}/history")
    def tester_history(tester_id: str):
        with session(database) as connection:
            rows = connection.execute(
                """SELECT r.version,r.release_name,c.caswid,c.summary,c.module,a.status,a.difficulty,a.execution_device,e.result,e.bug_id
                FROM assignments a JOIN testers t ON t.id=a.tester_id JOIN assignment_cases c ON c.assignment_id=a.id
                LEFT JOIN releases r ON r.id=a.release_id LEFT JOIN execution_results e ON e.assignment_id=a.id
                WHERE t.tester_id=? ORDER BY a.created_at DESC""",
                (tester_id,),
            ).fetchall()
        return {"tester_id": tester_id, "items": [dict(row) for row in rows]}

    @app.get("/students/{tester_id}/assignments")
    def student_assignments(tester_id: str, release_id: int | None = None):
        with session(database) as connection:
            rows = connection.execute(
                """SELECT r.id release_id,r.version,r.release_name,c.caswid,c.summary,c.module,
                json_extract(s.payload,'$.precondition') precondition,json_extract(s.payload,'$.steps') steps,
                json_extract(s.payload,'$.expected_result') expected_result,
                a.status,a.execution_device,COALESCE(e.execution_date,c.execution_date) execution_date,e.result,e.comment,e.bug_id
                FROM assignments a JOIN testers t ON t.id=a.tester_id JOIN assignment_cases c ON c.assignment_id=a.id
                LEFT JOIN releases r ON r.id=a.release_id LEFT JOIN execution_results e ON e.id=(SELECT MAX(er.id) FROM execution_results er LEFT JOIN execution_owners o ON o.result_id=er.id WHERE er.assignment_id=a.id AND (o.tester_id=t.tester_id OR o.tester_id IS NULL))
                LEFT JOIN release_cases s ON s.release_id=a.release_id AND s.case_id=a.case_id
                WHERE t.tester_id=? AND (CAST(? AS TEXT) IS NULL OR r.id=?) ORDER BY a.id DESC""",
                (tester_id, release_id, release_id),
            ).fetchall()
        return {"tester_id": tester_id, "items": [dict(row) for row in rows]}

    @app.get("/test_cases")
    def test_cases(module: str | None = None):
        with session(database) as connection:
            rows = connection.execute(
                """
                SELECT c.caswid,c.summary,c.module,c.priority,c.difficulty,c.execution_version,c.target_device
                FROM current_cases i JOIN test_cases c ON i.case_id=c.id
                WHERE (CAST(? AS TEXT) IS NULL OR c.module=?) ORDER BY c.caswid
            """,
                (module, module),
            )
            return {"items": [dict(row) for row in rows]}

    @app.get("/resources")
    def resources():
        with session(database) as connection:
            rows = connection.execute(
                "SELECT resource_id,name,quantity,shared,allocation_mode FROM resources ORDER BY resource_id"
            ).fetchall()
        return {"items": [dict(row) for row in rows]}

    @app.get("/releases/{release_id}/blocked")
    def blocked_tasks(release_id: int):
        with session(database) as connection:
            rows = connection.execute(
                """SELECT c.caswid,c.summary,t.name,e.execution_date,e.comment
                FROM execution_results e JOIN assignments a ON a.id=e.assignment_id
                JOIN assignment_cases c ON c.assignment_id=a.id JOIN testers t ON t.id=a.tester_id
                WHERE a.release_id=? AND e.result='Blocked' ORDER BY e.execution_date""",
                (release_id,),
            ).fetchall()
        return {"items": [dict(row) for row in rows]}

    @app.get("/releases/{release_id}/bugs")
    def release_bugs(release_id: int):
        with session(database) as connection:
            rows = connection.execute(
                """SELECT e.id result_id,c.caswid,c.summary,COALESCE(u.name,t.name) name,e.bug_id,e.result,e.comment,e.execution_date
                FROM execution_results e JOIN assignments a ON a.id=e.assignment_id
                JOIN assignment_cases c ON c.assignment_id=a.id JOIN testers t ON t.id=a.tester_id
                LEFT JOIN execution_owners o ON o.result_id=e.id LEFT JOIN testers u ON u.tester_id=o.tester_id
                WHERE a.release_id=? AND e.bug_id IS NOT NULL AND e.bug_id<>'' ORDER BY e.bug_id""",
                (release_id,),
            ).fetchall()
        return {"items": [dict(row) for row in rows]}

    @app.get("/releases/{release_id}/incomplete")
    def incomplete_tasks(release_id: int):
        with session(database) as connection:
            rows = connection.execute(
                """SELECT c.caswid,c.summary,c.module,t.name,a.status,a.difficulty
                FROM assignments a JOIN assignment_cases c ON c.assignment_id=a.id JOIN testers t ON t.id=a.tester_id
                WHERE a.release_id=? AND a.status<>'completed' ORDER BY c.caswid""",
                (release_id,),
            ).fetchall()
        return {"items": [dict(row) for row in rows]}

    @app.get("/releases")
    def list_releases():
        with session(database) as connection:
            rows = connection.execute("SELECT * FROM releases ORDER BY id DESC")
            return {"items": [dict(r) for r in rows]}

    @app.get("/releases/{release_id}/cases")
    def release_cases(release_id: int):
        with session(database) as connection:
            if not connection.execute(
                "SELECT 1 FROM releases WHERE id=?", (release_id,)
            ).fetchone():
                raise HTTPException(404, "版本不存在")
            return {"items": fetch_cases(connection, release_id)}

    @app.get("/releases/{release_id}/assignments")
    def list_assignments(release_id: int):
        with session(database) as connection:
            if not connection.execute(
                "SELECT 1 FROM releases WHERE id=?", (release_id,)
            ).fetchone():
                raise HTTPException(404, "版本不存在")
            rows = connection.execute(
                """
                SELECT a.id,c.caswid,c.summary,c.module,t.tester_id,t.name,a.status,
                       a.difficulty,a.execution_device,a.environment_status,a.reason
                FROM assignments a JOIN assignment_cases c ON c.assignment_id=a.id
                JOIN testers t ON t.id=a.tester_id
                WHERE a.release_id=? ORDER BY a.id
            """,
                (release_id,),
            )
            return {"items": [dict(r) for r in rows]}

    @app.post("/releases")
    def create_release(request: ReleaseRequest):
        with session(database) as connection:
            release_id = get_or_create_release(
                connection,
                request.version,
                request.release_name,
                request.execution_date,
            )
        return {
            "id": release_id,
            "version": request.version,
            "release_name": request.release_name,
        }

    @app.post("/releases/{release_id}/allocate")
    def allocate_release(
        release_id: int, strategy: Literal["baseline", "optimized"] = "baseline"
    ):
        with session(database) as connection:
            connection.execute("BEGIN IMMEDIATE")
            exists = connection.execute(
                "SELECT id FROM releases WHERE id=?", (release_id,)
            ).fetchone()
            if not exists:
                raise HTTPException(404, "版本不存在")
            existing = connection.execute(
                "SELECT COUNT(*) FROM assignments WHERE release_id=?", (release_id,)
            ).fetchone()[0]
            if existing:
                raise HTTPException(409, "该版本已经存在分配记录")
            result = allocate(inputs(connection, release_id), strategy)
            saved = save_assignments(connection, result, release_id)
        return {
            "strategy": strategy,
            "saved": saved,
            "unassigned": len(result.unassigned),
            "warnings": result.warnings,
        }

    @app.get("/releases/{release_id}/report")
    def report(release_id: int):
        with session(database) as connection:
            row = connection.execute(
                "SELECT id,version,release_name FROM releases WHERE id=?", (release_id,)
            ).fetchone()
            if not row:
                raise HTTPException(404, "版本不存在")
            return {
                "release": dict(row),
                "report": release_report(connection, release_id),
            }

    @app.post("/releases/{release_id}/assignments/{caswid}/reassign")
    def reassign_assignment(
        release_id: int, caswid: str, request: ReassignmentRequest, http: Request
    ):
        with session(database) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                assignment_id = reassign(
                    connection,
                    release_id,
                    caswid,
                    request.new_tester_id,
                    request.reason,
                    request.new_device,
                )
                from .audit_service import record

                record(
                    connection,
                    "manual_transfer",
                    getattr(http.state, "identity", {}).get("identity", "mentor"),
                    str(release_id),
                    dict(
                        caswid=caswid, owner=request.new_tester_id, note=request.reason
                    ),
                )
            except ValueError as error:
                raise HTTPException(400, str(error))
        return {
            "assignment_id": assignment_id,
            "caswid": caswid,
            "new_tester_id": request.new_tester_id,
        }

    @app.post("/releases/{release_id}/assignments/{caswid}/execution")
    def execution(
        release_id: int, caswid: str, request: ExecutionRequest, http: Request
    ):
        with session(database) as connection:
            try:
                task = collaboration.lock_task(connection, http, release_id, caswid)
                if task["status"] == "completed":
                    raise HTTPException(409, "任务已经完成，请刷新")
                assignment_id = record_execution(
                    connection,
                    release_id,
                    caswid,
                    request.execution_date,
                    request.result,
                    request.comment,
                    request.bug_id,
                    request.completed,
                )
                connection.execute(
                    """INSERT INTO execution_context(result_id,device,config,image_version,image_file,image_path,log_text)
                    SELECT last_insert_rowid(),execution_device,?,?,?,?,? FROM assignments WHERE id=?""",
                    (
                        request.config,
                        request.image_version,
                        request.image_file,
                        request.image_path,
                        request.log_text,
                        assignment_id,
                    ),
                )
            except ValueError as error:
                raise HTTPException(404, str(error))
        return {
            "assignment_id": assignment_id,
            "caswid": caswid,
            "result": request.result,
        }

    return app


app = create_app()
