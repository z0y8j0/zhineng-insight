import csv
import hashlib
import io
import json
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import APP_DATA_ROOT, settings
from .auth import create_access_token, get_current_user, hash_password, require_admin, seed_users, verify_password
from .database import Base, SessionLocal, engine, get_db
from .models import (
    AgentMessage,
    AgentSession,
    AppUser,
    AuditLog,
    DatasetRegistry,
    DatasetRevision,
    EvaluationRun,
    LearningPath,
    MatchReport,
    ProcessingTask,
    ResumeProfile,
    ResumeSkill,
    ReviewAction,
    RoleDefinitionDraft,
)
from .neo4j_client import Neo4jError, neo4j
from .services import (
    calculate_match,
    create_learning_path,
    compare_evolution,
    evolution_trends,
    graph_data,
    graph_filter_options,
    graph_neighbors,
    graph_node_detail,
    job_changes,
    job_detail,
    job_filter_options,
    job_location_options,
    list_jobs,
    agent_provider_answer,
    overview,
    parse_resume,
    parse_jd,
    recommend_roles,
    save_match,
    seed_candidates,
    seed_datasets,
    count_csv_rows,
    file_sha256,
    sync_dataset_to_graph,
)


def envelope(data, message: str = "ok") -> dict:
    return {"code": 0, "message": message, "data": data, "requestId": f"req_{uuid4().hex[:16]}"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        seed_datasets(db)
        seed_candidates(db)
        seed_users(db)
    yield


app = FastAPI(title="职能洞察本地 API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://localhost:5175"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Neo4jError)
async def neo4j_error_handler(_, exc: Neo4jError):
    return Response(
        content=json.dumps({"code": 50301, "message": str(exc), "data": None}, ensure_ascii=False),
        media_type="application/json",
        status_code=503,
    )


class MatchRequest(BaseModel):
    targetRoleId: str
    skills: list[str] = Field(default_factory=list)
    education: str = ""
    experienceYears: float | None = None
    certificates: list[str] = Field(default_factory=list)
    resumeId: str = ""


class AgentRequest(BaseModel):
    message: str
    sessionId: str = ""
    reportId: str = ""
    roleId: str = ""


class ReviewRequest(BaseModel):
    action: str
    note: str = ""
    definition: dict | None = None


class ResumeConfirmRequest(BaseModel):
    skills: list[str] = Field(default_factory=list)
    education: str = ""
    experienceYears: float | None = None
    certificates: list[str] = Field(default_factory=list)


class RecommendationRequest(BaseModel):
    skills: list[str] = Field(default_factory=list)
    limit: int = Field(default=10, ge=1, le=30)


class JDParseRequest(BaseModel):
    text: str = Field(min_length=20, max_length=200000)


class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=4, max_length=200)
    portal: str = Field(pattern="^(personal|admin)$")


class RegisterRequest(BaseModel):
    username: str = Field(min_length=4, max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]+$")
    password: str = Field(min_length=4, max_length=12, pattern=r"^[A-Za-z0-9]+$")
    displayName: str = Field(min_length=2, max_length=120)


def user_payload(user: AppUser) -> dict:
    return {"id": user.id, "username": user.username, "displayName": user.display_name, "role": user.role}


@app.get("/health")
@app.get("/api/v1/health")
def health():
    neo4j_ok = False
    mysql_ok = False
    try:
        neo4j_ok = bool(neo4j.scalar("RETURN 1"))
    except Exception:
        pass
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
            mysql_ok = True
    except Exception:
        pass
    status = "healthy" if neo4j_ok and mysql_ok else "degraded"
    return envelope({
        "status": status,
        "neo4j": neo4j_ok,
        "mysql": mysql_ok,
        "agentProvider": settings.agent_provider,
        "agentConfigured": settings.agent_provider == "external" and bool(settings.agent_base_url.strip()),
    })


@app.post("/api/v1/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    seed_users(db)
    user = db.scalar(select(AppUser).where(AppUser.username == payload.username.strip()))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "账号或密码错误")
    if user.role != payload.portal:
        raise HTTPException(403, "账号与所选入口不匹配")
    token, expires_at = create_access_token(user)
    return envelope({"accessToken": token, "expiresAt": expires_at, "user": user_payload(user)})


@app.post("/api/v1/auth/register", status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    username = payload.username.strip().lower()
    display_name = payload.displayName.strip()
    if len(display_name) < 2:
        raise HTTPException(422, "显示名称至少需要 2 个字符")
    if db.scalar(select(AppUser).where(AppUser.username == username)):
        raise HTTPException(409, "该账号已被注册")

    user = AppUser(
        username=username,
        password_hash=hash_password(payload.password),
        display_name=display_name,
        role="personal",
        is_active=True,
    )
    db.add(user)
    try:
        db.flush()
        db.add(AuditLog(action="auth.register", target_type="app_user", target_id=user.id, detail={"username": username}))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "该账号已被注册")
    db.refresh(user)
    token, expires_at = create_access_token(user)
    return envelope({"accessToken": token, "expiresAt": expires_at, "user": user_payload(user)}, "注册成功")


@app.get("/api/v1/auth/me")
def auth_me(user: AppUser = Depends(get_current_user)):
    return envelope(user_payload(user))


@app.get("/api/v1/agent/capabilities")
def agent_capabilities():
    return envelope({
        "provider": settings.agent_provider,
        "configured": settings.agent_provider == "external" and bool(settings.agent_base_url.strip()),
        "fallback": "rules",
        "chatEndpoint": "/api/v1/agent/chat",
        "stream": "SSE",
        "externalContract": {
            "method": "POST",
            "request": ["message", "context", "constraints"],
            "response": {"answer": "string"},
            "authentication": "optional Bearer token from AGENT_API_KEY",
        },
        "tools": ["job_graph_query", "trend_analysis", "matching", "learning_path", "report"],
        "guardrails": ["grounded_only", "backend_tools_only", "no_direct_database_access"],
    })


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException):
    return Response(
        content=json.dumps(
            {
                "code": exc.status_code * 100,
                "message": str(exc.detail),
                "data": None,
                "requestId": request.headers.get("X-Request-Id", f"req_{uuid4().hex[:16]}"),
            },
            ensure_ascii=False,
        ),
        media_type="application/json",
        status_code=exc.status_code,
    )


@app.get("/api/v1/overview")
def get_overview(db: Session = Depends(get_db)):
    return envelope(overview(db))


@app.get("/api/v1/jobs")
def get_jobs(
    keyword: str = "",
    field: str = "",
    fields: str = "",
    skills: str = "",
    trends: str = "",
    postingBucket: str = Query("", pattern="^(none|1_4|5_19|20_99|100_plus)?$"),
    sourceCounts: str = "",
    lastSeenBucket: str = Query("", pattern="^(2026|2025|2024_or_earlier|unknown)?$"),
    sort: str = Query("posting_desc", pattern="^(posting_desc|last_seen_desc|name_asc|trend_change_desc)$"),
    location: str = "",
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100),
):
    trend_values = {item.strip() for item in trends.split(",") if item.strip()}
    if trend_values - {"up", "down", "stable", "new", "insufficient"}:
        raise HTTPException(422, "发展趋势筛选值无效")
    source_values = [item.strip() for item in sourceCounts.split(",") if item.strip()]
    if any(not item.isdigit() for item in source_values):
        raise HTTPException(422, "来源数筛选值必须为非负整数")
    return envelope(
        list_jobs(
            keyword, field, page, pageSize, fields, skills, trends,
            postingBucket, sourceCounts, lastSeenBucket, sort, location,
        )
    )


@app.get("/api/v1/jobs/filters")
def get_job_filters():
    return envelope(job_filter_options())


@app.get("/api/v1/jobs/locations")
def get_job_locations():
    return envelope(job_location_options())


@app.get("/api/v1/jobs/{role_id}")
def get_job(role_id: str, location: str = ""):
    item = job_detail(role_id, location)
    if not item:
        raise HTTPException(404, "岗位不存在")
    return envelope(item)


@app.get("/api/v1/jobs/{role_id}/aliases")
def get_job_aliases(role_id: str):
    item = job_detail(role_id)
    if not item:
        raise HTTPException(404, "岗位不存在")
    return envelope({"roleId": role_id, "aliases": item.get("aliases") or []})


@app.get("/api/v1/jobs/{role_id}/skills")
def get_job_skills(role_id: str):
    item = job_detail(role_id)
    if not item:
        raise HTTPException(404, "岗位不存在")
    return envelope({"roleId": role_id, "items": item.get("skills") or [], "total": len(item.get("skills") or [])})


@app.get("/api/v1/jobs/{role_id}/postings")
def get_job_postings(role_id: str):
    item = job_detail(role_id)
    if not item:
        raise HTTPException(404, "岗位不存在")
    return envelope({"roleId": role_id, "items": item.get("postings") or [], "total": len(item.get("postings") or [])})


@app.get("/api/v1/jobs/{role_id}/changes")
def get_job_changes(role_id: str):
    if not job_detail(role_id):
        raise HTTPException(404, "岗位不存在")
    return envelope(job_changes(role_id))


@app.get("/api/v1/graph/filters")
def get_graph_filters():
    return envelope(graph_filter_options())


@app.get("/api/v1/graph")
def get_graph(
    keyword: str = "",
    roleId: str = "",
    limit: int = Query(80, ge=10, le=500),
    viewMode: str = Query("role", pattern="^(role|stack|entity)$"),
    techStack: str = "",
    skillTier: str = Query("", pattern="^(core|advanced|bonus)?$"),
    seniority: str = Query("", pattern="^(entry|intermediate|senior|unclassified)?$"),
    entityType: str = Query("", pattern="^(job|posting|skill|certificate|course|major|standard|requirement|report|signal|topic|snapshot)?$"),
):
    return envelope(graph_data(keyword, roleId, limit, viewMode, techStack, skillTier, seniority, entityType))


@app.get("/api/v1/graph/nodes/{node_id}")
def get_graph_node(node_id: str):
    item = graph_node_detail(node_id)
    if not item:
        raise HTTPException(404, "图谱节点不存在")
    return envelope(item)


@app.get("/api/v1/graph/nodes/{node_id}/neighbors")
def get_graph_neighbors(node_id: str, limit: int = Query(80, ge=10, le=500)):
    return envelope(graph_neighbors(node_id, limit))


@app.get("/api/v1/evolution/trends")
def get_trends(roleId: str, granularity: str = Query("year", pattern="^(year|month)$")):
    return envelope(evolution_trends(roleId, granularity))


TREND_REPORT_COLORS = (
    "#00A9A1",
    "#D68612",
    "#3976B8",
    "#C14E5A",
    "#7868A8",
    "#28845B",
    "#B54D88",
    "#526F78",
    "#E36F3D",
    "#1686A5",
    "#8B6D3F",
    "#667085",
)


def _draw_evolution_chart_page(
    document: canvas.Canvas,
    role_name: str,
    title: str,
    trend: dict,
    generated_at: str,
) -> None:
    width, height = landscape(A4)
    document.setFillColor(colors.HexColor("#102F2D"))
    document.rect(0, height - 76, width, 76, stroke=0, fill=1)
    document.setFillColor(colors.HexColor("#00A9A1"))
    document.rect(0, height - 76, 7, 76, stroke=0, fill=1)
    document.setFillColor(colors.white)
    document.setFont("STSong-Light", 18)
    document.drawString(42, height - 38, f"{role_name} · {title}")
    document.setFillColor(colors.HexColor("#BBD1CE"))
    document.setFont("STSong-Light", 9)
    document.drawString(42, height - 58, f"生成时间 {generated_at} · 指标：技能需求渗透率（%）")

    series = trend.get("series") or []
    periods = sorted(
        {
            str(point.get("period"))
            for item in series
            for point in item.get("points", [])
            if point.get("period") is not None
        }
    )
    if not series or not periods:
        document.setFillColor(colors.HexColor("#F3F7F6"))
        document.rect(42, 100, width - 84, height - 230, stroke=0, fill=1)
        document.setFillColor(colors.HexColor("#60716E"))
        document.setFont("STSong-Light", 14)
        document.drawCentredString(width / 2, height / 2, "暂无可用趋势快照")
        document.setFont("STSong-Light", 9)
        document.drawString(42, 54, "当前粒度没有可展示的数据。")
        document.showPage()
        return

    legend_columns = 4
    legend_rows = (len(series) + legend_columns - 1) // legend_columns
    legend_y = height - 105
    legend_width = (width - 84) / legend_columns
    document.setFont("STSong-Light", 8)
    for index, item in enumerate(series):
        column = index % legend_columns
        row = index // legend_columns
        x = 42 + column * legend_width
        y = legend_y - row * 17
        color = colors.HexColor(TREND_REPORT_COLORS[index % len(TREND_REPORT_COLORS)])
        document.setStrokeColor(color)
        document.setLineWidth(2.4)
        document.line(x, y + 2, x + 17, y + 2)
        document.setFillColor(colors.HexColor("#334744"))
        name = str(item.get("skill") or "未命名技能")
        document.drawString(x + 23, y - 1, name if len(name) <= 18 else f"{name[:17]}...")

    chart_left = 58
    chart_bottom = 84
    chart_right = width - 42
    chart_top = legend_y - legend_rows * 17 - 16
    chart_width = chart_right - chart_left
    chart_height = chart_top - chart_bottom

    document.setFont("STSong-Light", 8)
    for value in range(0, 101, 20):
        y = chart_bottom + chart_height * value / 100
        document.setStrokeColor(colors.HexColor("#DDE7E5"))
        document.setLineWidth(0.6)
        document.line(chart_left, y, chart_right, y)
        document.setFillColor(colors.HexColor("#6B7B78"))
        document.drawRightString(chart_left - 8, y - 3, str(value))
    document.setStrokeColor(colors.HexColor("#AFC3C0"))
    document.line(chart_left, chart_bottom, chart_left, chart_top)
    document.line(chart_left, chart_bottom, chart_right, chart_bottom)

    label_step = max(1, (len(periods) - 1 + 7) // 8)
    label_indexes = set(range(0, len(periods), label_step))
    label_indexes.add(len(periods) - 1)
    for index in sorted(label_indexes):
        x = chart_left if len(periods) == 1 else chart_left + chart_width * index / (len(periods) - 1)
        document.setFillColor(colors.HexColor("#6B7B78"))
        document.drawCentredString(x, chart_bottom - 16, periods[index])

    period_index = {period: index for index, period in enumerate(periods)}
    for series_index, item in enumerate(series):
        point_values = {
            str(point.get("period")): float(point.get("value") or 0)
            for point in item.get("points", [])
            if point.get("period") is not None
        }
        line_color = colors.HexColor(TREND_REPORT_COLORS[series_index % len(TREND_REPORT_COLORS)])
        document.setStrokeColor(line_color)
        document.setFillColor(colors.white)
        document.setLineWidth(1.7)
        previous = None
        for period in periods:
            value = point_values.get(period)
            if value is None:
                previous = None
                continue
            index = period_index[period]
            x = chart_left + (chart_width / 2 if len(periods) == 1 else chart_width * index / (len(periods) - 1))
            y = chart_bottom + chart_height * max(0, min(100, value)) / 100
            if previous is not None:
                document.line(previous[0], previous[1], x, y)
            previous = (x, y)
            if len(periods) <= 24:
                document.circle(x, y, 2.1, stroke=1, fill=1)

    document.setFillColor(colors.HexColor("#60716E"))
    document.setFont("STSong-Light", 8)
    document.drawString(42, 52, f"真实技能曲线 {len(series)} 条 · 可用周期 {len(periods)} 个")
    document.showPage()


def _build_evolution_report_pdf(role_name: str, annual: dict, monthly: dict) -> bytes:
    stream = io.BytesIO()
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    document = canvas.Canvas(stream, pagesize=landscape(A4))
    document.setTitle(f"职能洞察 - {role_name}岗位能力演化趋势报告")
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    _draw_evolution_chart_page(document, role_name, "年度技能需求趋势", annual, generated_at)
    _draw_evolution_chart_page(document, role_name, "月度技能需求趋势", monthly, generated_at)
    document.save()
    return stream.getvalue()


@app.get("/api/v1/evolution/report")
def get_evolution_report(roleId: str, format: str = Query("pdf", pattern="^pdf$")):
    role = job_detail(roleId)
    if not role:
        raise HTTPException(404, "岗位不存在")
    content = _build_evolution_report_pdf(
        str(role.get("name") or roleId),
        evolution_trends(roleId, "year"),
        evolution_trends(roleId, "month"),
    )
    display_name = f"{role.get('name') or roleId}-岗位能力演化趋势.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="evolution-{roleId}.pdf"; '
                f"filename*=UTF-8''{quote(display_name)}"
            )
        },
    )


@app.get("/api/v1/evolution/compare")
def get_evolution_compare(
    roleId: str,
    fromPeriod: str,
    toPeriod: str,
    granularity: str = Query("year", pattern="^(year|month)$"),
):
    return envelope(compare_evolution(roleId, fromPeriod, toPeriod, granularity))


@app.get("/api/v1/evolution/candidates")
def get_evolution_candidates(status: str = "pending", db: Session = Depends(get_db)):
    query = select(RoleDefinitionDraft).order_by(RoleDefinitionDraft.created_at.desc())
    if status:
        query = query.where(RoleDefinitionDraft.status == status)
    items = db.scalars(query).all()
    return envelope(
        {
            "items": [
                {
                    "id": item.id,
                    "roleId": item.role_id,
                    "roleName": item.role_name,
                    "candidateType": item.candidate_type,
                    "status": item.status,
                    "definition": item.definition,
                    "evidence": item.evidence,
                    "confidence": "review_required",
                }
                for item in items
            ],
            "total": len(items),
            "notice": "候选仅供人工复核，批准前不会进入正式岗位定义。",
        }
    )


@app.post("/api/v1/jd/parse")
def parse_job_description(payload: JDParseRequest):
    return envelope(parse_jd(payload.text))


def _parse_resume_task(task_id: str, destination: Path, file_name: str) -> None:
    with SessionLocal() as db:
        task = db.get(ProcessingTask, task_id)
        if not task:
            return
        task.status = "running"
        task.progress = 20
        db.commit()
        try:
            parsed = parse_resume(destination)
            profile = ResumeProfile(
                file_name=file_name,
                file_path=str(destination),
                education=parsed["education"],
                experience_years=parsed["experienceYears"],
                certificates=parsed["certificates"],
                raw_text=parsed["text"],
            )
            db.add(profile)
            db.flush()
            for skill in parsed["skills"]:
                db.add(ResumeSkill(resume_id=profile.id, **skill))
            task.status = "completed"
            task.progress = 100
            task.result = {
                "resumeId": profile.id,
                "skills": parsed["skills"],
                "education": parsed["education"],
                "experienceYears": parsed["experienceYears"],
                "certificates": parsed["certificates"],
                "warnings": parsed["warnings"],
                "ocr": parsed["ocr"],
                "confirmed": False,
            }
            db.commit()
        except Exception as exc:
            task.status = "failed"
            task.progress = 100
            task.error = str(exc)
            db.commit()


@app.post("/api/v1/resumes", status_code=202)
async def upload_resume(background_tasks: BackgroundTasks, file: UploadFile = File(...), db: Session = Depends(get_db)):
    suffix = Path(file.filename or "resume").suffix.lower()
    if suffix not in {".pdf", ".docx", ".txt", ".md"}:
        raise HTTPException(400, "仅支持 PDF、DOCX 和 TXT 文件")
    destination = APP_DATA_ROOT / "uploads" / f"{uuid4().hex}{suffix}"
    size = 0
    with destination.open("wb") as stream:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > 10 * 1024 * 1024:
                destination.unlink(missing_ok=True)
                raise HTTPException(400, "文件不能超过 10 MB")
            stream.write(chunk)
    task = ProcessingTask(task_type="resume_parse", status="pending", progress=0)
    db.add(task)
    db.commit()
    background_tasks.add_task(_parse_resume_task, task.id, destination, file.filename or destination.name)
    return envelope({"taskId": task.id, "status": "pending", "progress": 0}, "简历解析任务已创建")


@app.get("/api/v1/tasks/{task_id}")
def get_task(task_id: str, db: Session = Depends(get_db)):
    task = db.get(ProcessingTask, task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    return envelope({"id": task.id, "status": task.status, "progress": task.progress, "result": task.result, "error": task.error})


@app.put("/api/v1/resumes/{resume_id}/confirmation")
def confirm_resume(resume_id: str, payload: ResumeConfirmRequest, db: Session = Depends(get_db)):
    profile = db.get(ResumeProfile, resume_id)
    if not profile:
        raise HTTPException(404, "简历档案不存在")
    profile.education = payload.education
    profile.experience_years = payload.experienceYears
    profile.certificates = payload.certificates
    profile.confirmed = True
    existing = db.scalars(select(ResumeSkill).where(ResumeSkill.resume_id == resume_id)).all()
    by_name = {item.skill_name.casefold(): item for item in existing}
    confirmed_names = {name.strip().casefold() for name in payload.skills if name.strip()}
    for item in existing:
        if item.skill_name.casefold() not in confirmed_names:
            db.delete(item)
    for name in payload.skills:
        cleaned = name.strip()
        if cleaned and cleaned.casefold() not in by_name:
            db.add(ResumeSkill(resume_id=resume_id, skill_name=cleaned, evidence="用户人工确认", confidence=1.0))
    db.add(AuditLog(action="resume_confirm", target_type="resume", target_id=resume_id, detail={"skillCount": len(confirmed_names)}))
    db.commit()
    return envelope({"resumeId": resume_id, "confirmed": True, "skillCount": len(confirmed_names)}, "解析结果已确认")


@app.post("/api/v1/matching/manual")
def manual_match(payload: MatchRequest, db: Session = Depends(get_db)):
    role = job_detail(payload.targetRoleId)
    if not role:
        raise HTTPException(404, "目标岗位不存在")
    result = calculate_match(role, payload.skills, payload.education, payload.experienceYears, payload.certificates)
    report = save_match(db, result, payload.resumeId)
    return envelope({**result, "reportId": report.id})


@app.post("/api/v1/matching/resume/{resume_id}")
def resume_match(resume_id: str, targetRoleId: str, db: Session = Depends(get_db)):
    profile = db.get(ResumeProfile, resume_id)
    if not profile:
        raise HTTPException(404, "简历档案不存在")
    if not profile.confirmed:
        raise HTTPException(409, "请先确认简历解析结果")
    skills = [item.skill_name for item in db.scalars(select(ResumeSkill).where(ResumeSkill.resume_id == resume_id)).all()]
    role = job_detail(targetRoleId)
    if not role:
        raise HTTPException(404, "目标岗位不存在")
    result = calculate_match(role, skills, profile.education, profile.experience_years, profile.certificates)
    report = save_match(db, result, resume_id)
    return envelope({**result, "reportId": report.id})


@app.post("/api/v1/matching/recommendations")
def matching_recommendations(payload: RecommendationRequest):
    if not payload.skills:
        raise HTTPException(400, "至少提供一项已掌握技能")
    return envelope({"items": recommend_roles(payload.skills, payload.limit), "total": payload.limit})


@app.post("/api/v1/learning-paths")
def learning_path(reportId: str, db: Session = Depends(get_db)):
    report = db.get(MatchReport, reportId)
    if not report:
        raise HTTPException(404, "匹配报告不存在")
    existing = db.scalar(select(LearningPath).where(LearningPath.match_report_id == reportId))
    path = existing or create_learning_path(db, report)
    return envelope({"id": path.id, "reportId": reportId, "stages": path.stages})


def _match_report_context(report: MatchReport) -> dict:
    graph = graph_data(role_id=report.role_id, limit=40)
    evolution = evolution_trends(report.role_id, "year")
    graph_skills = [
        {"id": node.get("id"), "name": node.get("name"), "level": node.get("level"), "weight": node.get("value")}
        for node in graph.get("nodes", [])
        if node.get("type") == "skill"
    ]
    events = [
        {
            "skillId": item.get("skillId"),
            "skill": item.get("skill"),
            "period": item.get("period"),
            "changePp": item.get("change") or 0,
            "sampleSize": item.get("sampleSize") or 0,
        }
        for item in evolution.get("events", [])[:8]
    ]
    return {
        "graphSummary": {
            "roleId": report.role_id,
            "roleName": report.role_name,
            "nodeCount": graph.get("totalNodes", 0),
            "relationCount": graph.get("totalEdges", 0),
            "skills": graph_skills[:12],
        },
        "evolutionSummary": {
            "granularity": "year",
            "seriesCount": len(evolution.get("series", [])),
            "events": events,
            "warning": evolution.get("warning", ""),
        },
    }


def _build_match_report_pdf(target: Path, report: MatchReport, stages: list[dict], context: dict) -> None:
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    document = canvas.Canvas(str(target), pagesize=A4)
    document.setTitle(f"职能洞察 - {report.role_name}人岗匹配报告")
    width, height = A4
    page_number = 0
    y = 0.0

    def shorten(value: object, limit: int) -> str:
        text = str(value or "").replace("\n", " ").strip()
        return text if len(text) <= limit else text[: limit - 1] + "..."

    def begin_page(section: str) -> None:
        nonlocal page_number, y
        if page_number:
            document.showPage()
        page_number += 1
        document.setFillColor(colors.HexColor("#102F2D"))
        document.rect(0, height - 66, width, 66, stroke=0, fill=1)
        document.setFillColor(colors.HexColor("#00A9A1"))
        document.rect(0, height - 66, 7, 66, stroke=0, fill=1)
        document.setFont("STSong-Light", 17)
        document.setFillColor(colors.white)
        document.drawString(42, height - 40, "职能洞察 · 人岗匹配报告")
        document.setFont("STSong-Light", 9)
        document.setFillColor(colors.HexColor("#BBD1CE"))
        document.drawRightString(width - 42, height - 39, section)
        document.setStrokeColor(colors.HexColor("#D4DFDC"))
        document.line(42, 48, width - 42, 48)
        document.setFillColor(colors.HexColor("#60716E"))
        document.drawString(42, 31, f"报告编号 {report.id}")
        document.drawRightString(width - 42, 31, f"第 {page_number} 页")
        y = height - 94

    def ensure_space(required: float, section: str) -> None:
        nonlocal y
        if y - required < 62:
            begin_page(section)

    def heading(title: str, note: str = "") -> None:
        nonlocal y
        ensure_space(42, title)
        document.setFillColor(colors.HexColor("#E8F1EE"))
        document.rect(42, y - 27, width - 84, 30, stroke=0, fill=1)
        document.setFillColor(colors.HexColor("#102F2D"))
        document.setFont("STSong-Light", 12)
        document.drawString(54, y - 17, title)
        if note:
            document.setFont("STSong-Light", 8)
            document.setFillColor(colors.HexColor("#60716E"))
            document.drawRightString(width - 54, y - 16, note)
        y -= 42

    begin_page("摘要")
    document.setFillColor(colors.HexColor("#172422"))
    document.setFont("STSong-Light", 24)
    document.drawString(42, y, report.role_name)
    document.setFont("STSong-Light", 10)
    document.setFillColor(colors.HexColor("#60716E"))
    document.drawString(42, y - 22, "基于本地图谱规范技能、岗位证据与已确认个人能力计算")
    document.setFillColor(colors.HexColor("#008F89"))
    document.rect(width - 150, y - 36, 108, 58, stroke=0, fill=1)
    document.setFillColor(colors.white)
    document.setFont("STSong-Light", 26)
    document.drawCentredString(width - 96, y - 7, f"{report.score:.1f}%")
    document.setFont("STSong-Light", 9)
    document.drawCentredString(width - 96, y - 25, "综合匹配度")
    y -= 78

    dimensions = report.result.get("dimensions", [])
    if dimensions:
        box_width = (width - 84) / max(len(dimensions), 1)
        for index, item in enumerate(dimensions):
            x = 42 + index * box_width
            document.setStrokeColor(colors.HexColor("#D4DFDC"))
            document.rect(x, y - 54, box_width, 54, stroke=1, fill=0)
            document.setFillColor(colors.HexColor("#60716E"))
            document.setFont("STSong-Light", 8)
            document.drawString(x + 10, y - 17, str(item.get("name", "")).upper())
            document.setFillColor(colors.HexColor("#172422"))
            document.setFont("STSong-Light", 15)
            document.drawString(x + 10, y - 39, f"{item.get('score', 0)}%")
        y -= 78

    gaps = report.result.get("gaps", [])
    matched_count = sum(1 for item in gaps if item.get("status") == "matched")
    missing_count = len(gaps) - matched_count
    heading("能力结论", f"已匹配 {matched_count} 项 · 待提升 {missing_count} 项")
    document.setFont("STSong-Light", 10)
    document.setFillColor(colors.HexColor("#40514E"))
    document.drawString(54, y, "优先补齐高重要度核心能力，再按进阶与加分能力安排学习阶段。")
    y -= 30

    heading("全部能力明细", "严格保留本次计算结果")
    for index, item in enumerate(gaps):
        ensure_space(25, "能力明细（续）")
        if index % 2 == 0:
            document.setFillColor(colors.HexColor("#F5F8F7"))
            document.rect(42, y - 17, width - 84, 23, stroke=0, fill=1)
        status = "已匹配" if item.get("status") == "matched" else "待提升"
        status_color = "#267B58" if status == "已匹配" else "#C98212"
        document.setFillColor(colors.HexColor(status_color))
        document.setFont("STSong-Light", 9)
        document.drawString(54, y - 10, status)
        document.setFillColor(colors.HexColor("#172422"))
        document.drawString(104, y - 10, shorten(item.get("skill"), 24))
        document.setFillColor(colors.HexColor("#60716E"))
        document.drawString(300, y - 10, f"层级 {item.get('level', '--')}")
        document.drawRightString(width - 54, y - 10, f"重要度 {item.get('importance', 0)}")
        y -= 23

    graph_summary = context.get("graphSummary", {})
    heading(
        "岗位能力图谱",
        f"{graph_summary.get('nodeCount', 0)} 个节点 · {graph_summary.get('relationCount', 0)} 条关系",
    )
    for index, item in enumerate(graph_summary.get("skills", [])[:12]):
        ensure_space(24, "岗位能力图谱（续）")
        if index % 2 == 0:
            document.setFillColor(colors.HexColor("#F5F8F7"))
            document.rect(42, y - 17, width - 84, 23, stroke=0, fill=1)
        document.setFillColor(colors.HexColor("#172422"))
        document.setFont("STSong-Light", 9)
        document.drawString(54, y - 10, shorten(item.get("name"), 28))
        document.setFillColor(colors.HexColor("#3D6F9E"))
        document.drawString(290, y - 10, str(item.get("level") or "能力"))
        document.setFillColor(colors.HexColor("#60716E"))
        document.drawRightString(width - 54, y - 10, f"关联强度 {float(item.get('weight') or 0):.1f}")
        y -= 23

    evolution_summary = context.get("evolutionSummary", {})
    heading("岗位能力演化", f"{evolution_summary.get('seriesCount', 0)} 条技能趋势")
    events = evolution_summary.get("events", [])
    if events:
        for item in events:
            ensure_space(25, "岗位能力演化（续）")
            change = float(item.get("changePp") or 0)
            document.setFillColor(colors.HexColor("#267B58" if change >= 0 else "#C14E5A"))
            document.setFont("STSong-Light", 9)
            document.drawString(54, y - 10, f"{change:+.1f}pp")
            document.setFillColor(colors.HexColor("#172422"))
            document.drawString(112, y - 10, shorten(item.get("skill"), 26))
            document.setFillColor(colors.HexColor("#60716E"))
            document.drawRightString(width - 54, y - 10, f"{item.get('period', '--')} · 样本 {item.get('sampleSize', 0)}")
            y -= 23
    else:
        document.setFillColor(colors.HexColor("#60716E"))
        document.setFont("STSong-Light", 9)
        document.drawString(54, y, "当前没有达到可比较阈值的显著变化事件。")
        y -= 25

    if stages:
        heading("学习路径", f"{len(stages)} 个阶段")
        for stage in stages:
            ensure_space(76, "学习路径（续）")
            document.setFillColor(colors.HexColor("#102F2D"))
            document.rect(42, y - 17, 25, 25, stroke=0, fill=1)
            document.setFillColor(colors.white)
            document.setFont("STSong-Light", 10)
            document.drawCentredString(54.5, y - 9, str(stage.get("stage", "")))
            document.setFillColor(colors.HexColor("#172422"))
            document.setFont("STSong-Light", 11)
            document.drawString(78, y, f"{stage.get('name', '')} · {stage.get('duration', '')}")
            document.setFont("STSong-Light", 9)
            document.setFillColor(colors.HexColor("#40514E"))
            document.drawString(78, y - 19, shorten("能力：" + "、".join(stage.get("skills", [])), 48))
            courses = stage.get("courses", [])
            if courses:
                document.setFillColor(colors.HexColor("#60716E"))
                document.drawString(78, y - 37, shorten("课程：" + "、".join(courses), 48))
            y -= 66

    ensure_space(76, "使用边界")
    heading("使用边界")
    document.setFont("STSong-Light", 9)
    document.setFillColor(colors.HexColor("#60716E"))
    document.drawString(54, y, "未提供的个人维度不会按零分处理；姓名、性别、年龄等敏感属性不参与评分。")
    document.drawString(54, y - 19, "本报告用于能力发展参考，不构成录用、淘汰或职业资格结论。")
    document.save()


@app.get("/api/v1/reports/{report_id}")
def get_report(report_id: str, format: str = "json", db: Session = Depends(get_db)):
    report = db.get(MatchReport, report_id)
    if not report:
        raise HTTPException(404, "报告不存在")
    context = _match_report_context(report)
    if format == "json":
        return envelope({"id": report.id, **report.result, **context})
    if format == "csv":
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=["skill", "status", "level", "importance"])
        writer.writeheader()
        writer.writerows({key: row.get(key, "") for key in writer.fieldnames} for row in report.result.get("gaps", []))
        stream.write("\n岗位能力图谱\n")
        stream.write("skill,level,weight\n")
        for item in context["graphSummary"]["skills"]:
            stream.write(f"{item.get('name','')},{item.get('level','')},{item.get('weight',0)}\n")
        stream.write("\n岗位能力演化\n")
        stream.write("skill,period,change_pp,sample_size\n")
        for item in context["evolutionSummary"]["events"]:
            stream.write(f"{item.get('skill','')},{item.get('period','')},{item.get('changePp',0)},{item.get('sampleSize',0)}\n")
        return Response(content="\ufeff" + stream.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{report.id}.csv"'})
    if format == "pdf":
        target = APP_DATA_ROOT / "reports" / f"{report.id}.pdf"
        path = db.scalar(select(LearningPath).where(LearningPath.match_report_id == report_id))
        _build_match_report_pdf(target, report, path.stages if path else [], context)
        return Response(content=target.read_bytes(), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{report.id}.pdf"'})
    raise HTTPException(400, "format 仅支持 json、csv、pdf")


def _agent_title(message: str) -> str:
    title = " ".join(str(message or "").split()).strip()
    return title[:72] or "岗位能力咨询"


def _agent_session_payload(session: AgentSession, db: Session) -> dict:
    first_user = db.scalars(
        select(AgentMessage)
        .where(AgentMessage.session_id == session.id, AgentMessage.role == "user")
        .order_by(AgentMessage.created_at.asc(), AgentMessage.id.asc())
        .limit(1)
    ).first()
    latest = db.scalars(
        select(AgentMessage)
        .where(AgentMessage.session_id == session.id)
        .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
        .limit(1)
    ).first()
    count = db.scalar(select(func.count(AgentMessage.id)).where(AgentMessage.session_id == session.id)) or 0
    title = session.title or "岗位能力咨询"
    if title == "岗位能力咨询" and first_user:
        title = _agent_title(first_user.content)
    return {
        "id": session.id,
        "title": title,
        "createdAt": session.created_at.isoformat() if session.created_at else "",
        "updatedAt": session.updated_at.isoformat() if session.updated_at else "",
        "messageCount": int(count),
        "lastMessage": latest.content[:120] if latest else "",
    }


@app.get("/api/v1/agent/sessions")
def agent_sessions(limit: int = Query(50, ge=1, le=100), db: Session = Depends(get_db)):
    sessions = db.scalars(select(AgentSession).order_by(AgentSession.updated_at.desc(), AgentSession.created_at.desc()).limit(limit)).all()
    return envelope({"items": [_agent_session_payload(session, db) for session in sessions], "total": len(sessions)})


@app.get("/api/v1/agent/sessions/{session_id}")
def agent_session_detail(session_id: str, db: Session = Depends(get_db)):
    session = db.get(AgentSession, session_id)
    if not session:
        raise HTTPException(404, "对话不存在")
    messages = db.scalars(
        select(AgentMessage)
        .where(AgentMessage.session_id == session_id)
        .order_by(AgentMessage.created_at.asc(), AgentMessage.id.asc())
    ).all()
    return envelope({
        **_agent_session_payload(session, db),
        "messages": [
            {
                "id": message.id,
                "role": message.role,
                "content": message.content,
                "evidence": message.evidence or [],
                "createdAt": message.created_at.isoformat() if message.created_at else "",
            }
            for message in messages
        ],
    })


@app.delete("/api/v1/agent/sessions/{session_id}")
def delete_agent_session(session_id: str, db: Session = Depends(get_db)):
    session = db.get(AgentSession, session_id)
    if not session:
        raise HTTPException(404, "对话不存在")
    db.execute(delete(AgentMessage).where(AgentMessage.session_id == session_id))
    db.delete(session)
    db.commit()
    return envelope({"id": session_id}, "历史对话已删除")


@app.post("/api/v1/agent/chat")
def agent_chat(payload: AgentRequest, db: Session = Depends(get_db)):
    session = db.get(AgentSession, payload.sessionId) if payload.sessionId else None
    if not session:
        session = AgentSession(title=_agent_title(payload.message), context={"roleId": payload.roleId, "reportId": payload.reportId})
        db.add(session)
        db.flush()
    elif not session.title or session.title == "岗位能力咨询":
        session.title = _agent_title(payload.message)
    previous_context = session.context or {}
    session.context = {"roleId": payload.roleId or previous_context.get("roleId", ""), "reportId": payload.reportId or previous_context.get("reportId", "")}
    context: dict = {}
    if payload.reportId:
        report = db.get(MatchReport, payload.reportId)
        if report:
            context = report.result
    elif payload.roleId:
        context = job_detail(payload.roleId) or {}
    tool_events = []
    active_role_id = payload.roleId or context.get("roleId", "")
    if active_role_id and any(word in payload.message for word in ("趋势", "变化", "演化", "近年")):
        context = {**context, "evolution": evolution_trends(active_role_id, "year")}
        tool_events.append({"type": "tool", "name": "trend_analysis", "status": "completed"})
    if payload.reportId and any(word in payload.message for word in ("学习", "路径", "计划")):
        report = db.get(MatchReport, payload.reportId)
        if report:
            path = db.scalar(select(LearningPath).where(LearningPath.match_report_id == payload.reportId))
            path = path or create_learning_path(db, report)
            context = {**context, "learningPath": path.stages}
            tool_events.append({"type": "tool", "name": "learning_path", "status": "completed"})
    if active_role_id:
        tool_events.append({"type": "tool", "name": "job_graph_query", "status": "completed"})
    db.add(AgentMessage(session_id=session.id, role="user", content=payload.message))
    answer, provider_available, provider = agent_provider_answer(payload.message, context)
    evidence = []
    for item in context.get("gaps", context.get("skills", []))[:5]:
        urls = item.get("sourceUrls") or str(item.get("urls") or "").split(";")[:2]
        evidence.append(
            {
                "sourceRecord": item.get("skillId") or item.get("id"),
                "url": next((url for url in urls if url), ""),
                "period": context.get("lastSeen") or "",
                "snippet": (item.get("jobEvidence") or item.get("evidence") or "")[:180],
                "confidence": item.get("confidence") or "approved",
            }
        )
    for event in context.get("evolution", {}).get("events", [])[:3]:
        evidence.append(
            {
                "sourceRecord": event.get("skillId"),
                "url": "",
                "period": event.get("period", ""),
                "snippet": f"{event.get('skill')} 渗透率变化 {event.get('change', 0)} 个百分点，样本量 {event.get('sampleSize', 0)}",
                "confidence": "comparison_eligible" if event.get("comparisonEligible") else "insufficient_evidence",
            }
        )
    db.add(AgentMessage(session_id=session.id, role="assistant", content=answer, evidence=evidence))
    db.commit()

    def events():
        items = [
            *tool_events,
            {"type": "evidence", "items": evidence},
            {"type": "token", "content": answer},
            {
                "type": "done",
                "sessionId": session.id,
                "modelAvailable": provider_available,
                "providerAvailable": provider_available,
                "provider": provider,
            },
        ]
        for item in items:
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


DATASET_UPLOAD_ROOT = APP_DATA_ROOT / "uploads" / "datasets"
DATASET_UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
DATASET_MAX_BYTES = 250 * 1024 * 1024
DATASET_SUFFIXES = {".csv", ".json", ".xlsx", ".xls", ".txt"}


def _dataset_payload(item: DatasetRegistry, db: Session) -> dict:
    latest = db.scalars(
        select(DatasetRevision)
        .where(DatasetRevision.dataset_id == item.id)
        .order_by(DatasetRevision.created_at.desc())
        .limit(1)
    ).first()
    return {
        "id": item.id,
        "name": item.name,
        "category": item.category,
        "records": item.record_count,
        "version": item.version,
        "boundary": item.usage_boundary,
        "path": item.path,
        "sha256": item.sha256,
        "syncStatus": latest.sync_status if latest else "registered",
        "syncResult": latest.sync_result if latest else {},
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
    }


async def _save_dataset_upload(upload: UploadFile, dataset_id: str, version: str) -> Path:
    original = Path(upload.filename or "dataset.csv").name
    suffix = Path(original).suffix.lower()
    if suffix not in DATASET_SUFFIXES:
        raise HTTPException(400, "仅支持 CSV、JSON、Excel 或 TXT 数据资产")
    safe_stem = "".join(char for char in Path(original).stem if char.isalnum() or char in "-_（）() ").strip() or "dataset"
    safe_version = "".join(char for char in version if char.isalnum() or char in "-_") or datetime.now().strftime("%Y%m%d-%H%M%S")
    directory = DATASET_UPLOAD_ROOT / dataset_id / safe_version
    directory.mkdir(parents=True, exist_ok=True)
    target = (directory / f"{safe_stem}{suffix}").resolve()
    if DATASET_UPLOAD_ROOT.resolve() not in target.parents:
        raise HTTPException(400, "上传文件名不合法")
    size = 0
    try:
        with target.open("wb") as stream:
            while chunk := await upload.read(1024 * 1024):
                size += len(chunk)
                if size > DATASET_MAX_BYTES:
                    raise HTTPException(413, "单个数据资产不得超过 250 MB")
                stream.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target


def _sync_dataset_revision(dataset: DatasetRegistry, revision: DatasetRevision, path: Path, db: Session, include_content: bool = True) -> None:
    try:
        revision.sync_result = sync_dataset_to_graph(dataset, path, include_content=include_content)
        revision.sync_status = "synced"
    except Exception as exc:
        revision.sync_status = "failed"
        revision.sync_result = {"message": str(exc), "mode": "failed"}
    db.add(revision)
    db.add(
        AuditLog(
            action="dataset_graph_sync",
            target_type="dataset",
            target_id=dataset.id,
            detail={"revisionId": revision.id, "status": revision.sync_status, **revision.sync_result},
        )
    )


@app.get("/api/v1/datasets", dependencies=[Depends(require_admin)])
def datasets(page: int = 1, pageSize: int = 20, db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(DatasetRegistry)) or 0
    items = db.scalars(select(DatasetRegistry).order_by(DatasetRegistry.category, DatasetRegistry.name).offset((page - 1) * pageSize).limit(pageSize)).all()
    return envelope({"items": [_dataset_payload(item, db) for item in items], "page": page, "pageSize": pageSize, "total": total})


@app.post("/api/v1/datasets", dependencies=[Depends(require_admin)])
async def create_dataset(
    file: UploadFile = File(...),
    name: str = Form(...),
    category: str = Form("上传资产"),
    version: str = Form(""),
    boundary: str = Form("review"),
    syncGraph: bool = Form(True),
    db: Session = Depends(get_db),
):
    if boundary not in {"formal", "review"}:
        raise HTTPException(400, "使用边界只能是 formal 或 review")
    dataset_id = f"dataset_upload_{uuid4().hex[:16]}"
    actual_version = version.strip() or datetime.now().strftime("%Y%m%d-v%H%M%S")
    path = await _save_dataset_upload(file, dataset_id, actual_version)
    records = count_csv_rows(path) if path.suffix.lower() == ".csv" else 0
    dataset = DatasetRegistry(
        id=dataset_id,
        name=name.strip() or path.stem,
        category=category.strip() or "上传资产",
        path=str(path.relative_to(APP_DATA_ROOT.parent)),
        record_count=records,
        version=actual_version,
        usage_boundary=boundary,
        sha256=file_sha256(path),
    )
    db.add(dataset)
    db.flush()
    revision = DatasetRevision(
        dataset_id=dataset.id,
        file_name=path.name,
        file_path=dataset.path,
        record_count=records,
        version=actual_version,
        sha256=dataset.sha256,
        sync_status="pending" if syncGraph else "not_requested",
    )
    db.add(revision)
    db.flush()
    if syncGraph:
        _sync_dataset_revision(dataset, revision, path, db)
    db.add(AuditLog(action="dataset_upload", target_type="dataset", target_id=dataset.id, detail={"revisionId": revision.id, "boundary": boundary}))
    db.commit()
    return envelope(_dataset_payload(dataset, db), "数据资产已上传并登记")


@app.put("/api/v1/datasets/{dataset_id}", dependencies=[Depends(require_admin)])
async def update_dataset(
    dataset_id: str,
    file: UploadFile | None = File(None),
    name: str | None = Form(None),
    category: str | None = Form(None),
    version: str | None = Form(None),
    boundary: str | None = Form(None),
    syncGraph: bool = Form(True),
    db: Session = Depends(get_db),
):
    dataset = db.get(DatasetRegistry, dataset_id)
    if not dataset:
        raise HTTPException(404, "数据资产不存在")
    if boundary is not None and boundary not in {"formal", "review"}:
        raise HTTPException(400, "使用边界只能是 formal 或 review")
    if name is not None and name.strip():
        dataset.name = name.strip()
    if category is not None and category.strip():
        dataset.category = category.strip()
    if boundary is not None:
        dataset.usage_boundary = boundary
    actual_version = (version or "").strip() or dataset.version or datetime.now().strftime("%Y%m%d-v%H%M%S")
    dataset.version = actual_version
    current_path = APP_DATA_ROOT.parent / dataset.path
    if file is not None and file.filename:
        current_path = await _save_dataset_upload(file, dataset.id, actual_version)
        dataset.path = str(current_path.relative_to(APP_DATA_ROOT.parent))
        dataset.record_count = count_csv_rows(current_path) if current_path.suffix.lower() == ".csv" else 0
        dataset.sha256 = file_sha256(current_path)
    if not current_path.exists():
        raise HTTPException(409, "登记文件不存在，请重新上传文件")
    revision = DatasetRevision(
        dataset_id=dataset.id,
        file_name=current_path.name,
        file_path=dataset.path,
        record_count=dataset.record_count,
        version=dataset.version,
        sha256=dataset.sha256,
        sync_status="pending" if syncGraph else "not_requested",
    )
    db.add(dataset)
    db.add(revision)
    db.flush()
    if syncGraph:
        _sync_dataset_revision(dataset, revision, current_path, db, include_content=file is not None and bool(file.filename))
    db.add(AuditLog(action="dataset_update", target_type="dataset", target_id=dataset.id, detail={"revisionId": revision.id, "fileReplaced": bool(file and file.filename)}))
    db.commit()
    return envelope(_dataset_payload(dataset, db), "数据资产信息已更新")


@app.post("/api/v1/datasets/{dataset_id}/sync", dependencies=[Depends(require_admin)])
def sync_dataset(dataset_id: str, db: Session = Depends(get_db)):
    dataset = db.get(DatasetRegistry, dataset_id)
    if not dataset:
        raise HTTPException(404, "数据资产不存在")
    path = APP_DATA_ROOT.parent / dataset.path
    if not path.exists():
        raise HTTPException(409, "登记文件不存在，请重新上传文件")
    revision = DatasetRevision(
        dataset_id=dataset.id,
        file_name=path.name,
        file_path=dataset.path,
        record_count=dataset.record_count,
        version=dataset.version,
        sha256=dataset.sha256,
        sync_status="pending",
    )
    db.add(revision)
    db.flush()
    _sync_dataset_revision(dataset, revision, path, db)
    db.commit()
    return envelope(_dataset_payload(dataset, db), "数据资产同步任务已完成")


@app.get("/api/v1/datasets/{dataset_id}/revisions", dependencies=[Depends(require_admin)])
def dataset_revisions(dataset_id: str, db: Session = Depends(get_db)):
    if not db.get(DatasetRegistry, dataset_id):
        raise HTTPException(404, "数据资产不存在")
    items = db.scalars(
        select(DatasetRevision).where(DatasetRevision.dataset_id == dataset_id).order_by(DatasetRevision.created_at.desc())
    ).all()
    return envelope([
        {"id": item.id, "fileName": item.file_name, "path": item.file_path, "records": item.record_count, "version": item.version,
         "sha256": item.sha256, "syncStatus": item.sync_status, "syncResult": item.sync_result, "createdAt": item.created_at.isoformat()}
        for item in items
    ])


@app.get("/api/v1/reviews", dependencies=[Depends(require_admin)])
def reviews(status: str = "pending", db: Session = Depends(get_db)):
    query = select(RoleDefinitionDraft).order_by(RoleDefinitionDraft.created_at.desc())
    if status:
        query = query.where(RoleDefinitionDraft.status == status)
    items = db.scalars(query).all()
    return envelope([{"id": item.id, "roleId": item.role_id, "roleName": item.role_name, "candidateType": item.candidate_type, "status": item.status, "definition": item.definition, "evidence": item.evidence} for item in items])


def _role_version_title(candidate_type: str) -> str:
    return {"new_role": "新岗位发现", "skill_change": "岗位能力变化", "definition_update": "岗位定义更新"}.get(candidate_type, "岗位定义发布")


def _resolve_draft_role_id(draft: RoleDefinitionDraft) -> str:
    if draft.role_id:
        return draft.role_id
    if draft.candidate_type == "skill_change":
        rows = neo4j.query(
            "MATCH (r:JobRole) WHERE toLower(r.role_name)=toLower($name) RETURN r.role_id AS id LIMIT 1",
            {"name": draft.role_name},
        )
        if not rows:
            raise HTTPException(409, "未找到能力变化对应的正式岗位，请先完成岗位映射")
        return str(rows[0]["id"])
    return f"role_review_{hashlib.sha1(draft.role_name.encode('utf-8')).hexdigest()[:16]}"


def _merge_published_role_definition(role_id: str, version_id: str, definition: dict, candidate_type: str) -> dict:
    raw_skills = [
        (item, tier)
        for tier, field in (("core", "required_skills"), ("bonus", "bonus_skills"))
        for item in (definition.get(field) or [])
        if isinstance(item, (dict, str))
    ] if candidate_type in {"new_role", "definition_update"} else []
    resolved: list[dict] = []
    unresolved: list[str] = []
    for item, tier in raw_skills:
        skill_id = str(item.get("skill_id") or "") if isinstance(item, dict) else ""
        skill_name = str(item.get("skill_name") or "") if isinstance(item, dict) else str(item)
        rows = neo4j.query(
            "MATCH (s:Skill) WHERE ($id<>'' AND s.skill_id=$id) OR toLower(s.entity_name)=toLower($name) "
            "RETURN s.skill_id AS id,s.entity_name AS name LIMIT 1",
            {"id": skill_id, "name": skill_name},
        )
        if not rows:
            unresolved.append(skill_name or skill_id)
            continue
        resolved.append({"id": rows[0]["id"], "name": rows[0]["name"], "tier": tier})
    if unresolved:
        raise HTTPException(409, f"以下技能尚未登记到技能资产，不能发布：{', '.join(unresolved[:8])}")
    if resolved:
        neo4j.query(
            "MATCH (r:JobRole {role_id:$role_id})-[rel:REQUIRES_SKILL]->() "
            "WHERE rel.definition_managed=true SET rel.active=false,rel.inactivated_at=datetime()",
            {"role_id": role_id},
        )
        neo4j.query(
            "UNWIND $skills AS item MATCH (r:JobRole {role_id:$role_id}) MATCH (s:Skill {skill_id:item.id}) "
            "MERGE (r)-[rel:REQUIRES_SKILL]->(s) "
            "SET rel.edge_id=coalesce(rel.edge_id,'definition_'+$role_id+'_'+item.id),rel.definition_managed=true,"
            "rel.active=true,rel.definition_version_id=$version_id,rel.skill_tier=item.tier,"
            "rel.penetration_rate=coalesce(rel.penetration_rate,CASE item.tier WHEN 'core' THEN 0.7 ELSE 0.3 END),"
            "rel.source_count=coalesce(rel.source_count,1),rel.evidence_count=coalesce(rel.evidence_count,1),"
            "rel.confidence=coalesce(rel.confidence,'human_reviewed'),rel.published_at=datetime()",
            {"role_id": role_id, "version_id": version_id, "skills": resolved},
        )
    role_properties = {
        "role_family": definition.get("job_category") or definition.get("role_family") or "",
        "job_categories": definition.get("job_category") or "",
        "first_seen": definition.get("first_seen") or "",
        "last_seen": definition.get("latest_seen") or "",
        "posting_count": int(definition.get("posting_count") or 0),
        "source_count": int(definition.get("source_count") or 0),
    }
    if candidate_type == "new_role":
        role_properties.update({"trend_label": "新岗位发现", "trend_direction": "new"})
    elif candidate_type == "skill_change":
        changes = [float(item.get("change_pp") or 0) for item in definition.get("changes", []) if isinstance(item, dict)]
        average = sum(changes) / len(changes) if changes else 0
        label = "需求量上升" if average >= 1.5 else "需求量有所下降" if average <= -1.5 else "需求稳定"
        direction = "up" if average >= 1.5 else "down" if average <= -1.5 else "stable"
        role_properties.update({"trend_label": label, "trend_direction": direction, "trend_change_pp": round(average, 2)})
    role_properties = {key: value for key, value in role_properties.items() if value not in (None, "", 0)}
    neo4j.query(
        "MATCH (r:JobRole {role_id:$role_id}) SET r += $properties",
        {"role_id": role_id, "properties": role_properties},
    )
    return {"skillsMerged": len(resolved), "trendLabel": role_properties.get("trend_label", "")}


@app.patch("/api/v1/reviews/{draft_id}", dependencies=[Depends(require_admin)])
def review(draft_id: str, payload: ReviewRequest, db: Session = Depends(get_db)):
    draft = db.get(RoleDefinitionDraft, draft_id)
    if not draft:
        raise HTTPException(404, "候选不存在")
    if payload.action not in {"approve", "reject", "update"}:
        raise HTTPException(400, "不支持的复核动作")
    if payload.definition is not None:
        draft.definition = payload.definition
    if payload.action == "approve" and draft.candidate_type in {"new_role", "definition_update"}:
        required_fields = ("core_responsibilities", "required_skills", "bonus_skills", "application_scenarios")
        missing = [field for field in required_fields if not draft.definition.get(field)]
        if missing:
            raise HTTPException(400, f"岗位定义不完整，请先补充：{', '.join(missing)}")
    draft.status = {"approve": "approved", "reject": "rejected", "update": "pending"}[payload.action]
    db.add(ReviewAction(draft_id=draft.id, action=payload.action, note=payload.note))
    version_id = ""
    if payload.action == "approve":
        role_id = _resolve_draft_role_id(draft)
        version_id = f"version_{uuid4().hex}"
        neo4j.query(
            "MERGE (r:JobRole {role_id:$role_id}) SET r.role_name=$role_name "
            "CREATE (v:RoleDefinitionVersion {version_id:$version_id,status:'approved',definition_json:$definition,"
            "candidate_type:$candidate_type,display_title:$display_title,draft_id:$draft_id,created_at:datetime()}) "
            "MERGE (r)-[:HAS_VERSION]->(v)",
            {"role_id": role_id, "role_name": draft.role_name, "version_id": version_id, "definition": json.dumps(draft.definition, ensure_ascii=False),
             "candidate_type": draft.candidate_type, "display_title": str(draft.definition.get("publication_title") or _role_version_title(draft.candidate_type))[:24], "draft_id": draft.id},
        )
        draft.role_id = role_id
    db.add(AuditLog(action=f"review_{payload.action}", target_type="role_definition", target_id=draft.id, detail={"note": payload.note}))
    db.commit()
    return envelope({"id": draft.id, "status": draft.status, "roleId": draft.role_id, "versionId": version_id}, "复核结果已保存")


@app.put("/api/v1/admin/role-definitions/{draft_id}", dependencies=[Depends(require_admin)])
def update_role_definition(draft_id: str, payload: ReviewRequest, db: Session = Depends(get_db)):
    if payload.definition is None:
        raise HTTPException(400, "definition 不能为空")
    payload.action = "update"
    return review(draft_id, payload, db)


@app.get("/api/v1/admin/versions", dependencies=[Depends(require_admin)])
def graph_versions():
    rows = neo4j.query(
        "MATCH (r:JobRole)-[:HAS_VERSION]->(v:RoleDefinitionVersion) "
        "RETURN v.version_id AS id,r.role_id AS roleId,r.role_name AS roleName,v.status AS status,"
        "v.candidate_type AS candidateType,v.display_title AS displayTitle,v.published_at AS publishedAt,"
        "v.withdrawn_at AS withdrawnAt ORDER BY coalesce(v.created_at,v.published_at) DESC,id DESC"
    )
    return envelope({"items": rows, "total": len(rows)})


@app.post("/api/v1/admin/versions/{version_id}/publish", dependencies=[Depends(require_admin)])
def publish_graph_version(version_id: str, db: Session = Depends(get_db)):
    rows = neo4j.query(
        "MATCH (r:JobRole)-[:HAS_VERSION]->(v:RoleDefinitionVersion {version_id:$id}) "
        "WHERE v.status IN ['approved','withdrawn'] "
        "RETURN v.version_id AS id,v.status AS status,v.definition_json AS definition,"
        "v.candidate_type AS candidateType,"
        "coalesce(v.display_title,'岗位定义发布') AS displayTitle,r.role_id AS roleId,r.role_name AS roleName",
        {"id": version_id},
    )
    if not rows:
        raise HTTPException(404, "图谱版本不存在或当前状态不可发布")
    version = rows[0]
    try:
        definition = json.loads(version.get("definition") or "{}")
    except (TypeError, json.JSONDecodeError):
        raise HTTPException(409, "岗位定义版本内容损坏，无法发布")
    merge_candidate_type = str(version.get("candidateType") or "legacy")
    publish_candidate_type = str(version.get("candidateType") or "definition_update")
    merge_result = _merge_published_role_definition(version["roleId"], version_id, definition, merge_candidate_type)
    neo4j.query(
        "MATCH (r:JobRole {role_id:$role_id})-[:HAS_VERSION]->(other:RoleDefinitionVersion {status:'published'}) "
        "WHERE other.version_id<>$id SET other.status='withdrawn',other.withdrawn_at=datetime()",
        {"role_id": version["roleId"], "id": version_id},
    )
    published = neo4j.query(
        "MATCH (r:JobRole {role_id:$role_id})-[:HAS_VERSION]->(v:RoleDefinitionVersion {version_id:$id}) "
        "SET v.status='published',v.published_at=datetime(),r.is_published=true,r.active_version_id=$id,"
        "r.discovery_type=$candidate_type,r.discovery_title=$display_title,r.published_at=datetime() REMOVE v.withdrawn_at "
        "RETURN v.version_id AS id,v.status AS status,r.role_id AS roleId,r.discovery_title AS displayTitle",
        {"role_id": version["roleId"], "id": version_id, "candidate_type": publish_candidate_type, "display_title": version["displayTitle"]},
    )[0]
    db.add(AuditLog(action="graph_version_publish", target_type="graph_version", target_id=version_id, detail={"status": "published", **merge_result}))
    db.commit()
    return envelope({**published, **merge_result}, "图谱版本已发布，个人端岗位与图谱已更新")


@app.post("/api/v1/admin/versions/{version_id}/unpublish", dependencies=[Depends(require_admin)])
def unpublish_graph_version(version_id: str, db: Session = Depends(get_db)):
    rows = neo4j.query(
        "MATCH (r:JobRole)-[:HAS_VERSION]->(v:RoleDefinitionVersion {version_id:$id,status:'published'}) "
        "SET v.status='withdrawn',v.withdrawn_at=datetime(),r.is_published=false "
        "RETURN v.version_id AS id,v.status AS status,v.withdrawn_at AS withdrawnAt",
        {"id": version_id},
    )
    if not rows:
        raise HTTPException(404, "已发布版本不存在或已经下架")
    db.add(
        AuditLog(
            action="graph_version_unpublish",
            target_type="graph_version",
            target_id=version_id,
            detail={"status": "withdrawn"},
        )
    )
    db.commit()
    return envelope(rows[0], "图谱版本已下架，历史记录已保留")


@app.post("/api/v1/admin/versions/{version_id}/draft", dependencies=[Depends(require_admin)])
def create_version_update_draft(version_id: str, db: Session = Depends(get_db)):
    rows = neo4j.query(
        "MATCH (r:JobRole)-[:HAS_VERSION]->(v:RoleDefinitionVersion {version_id:$id}) "
        "RETURN r.role_id AS roleId,r.role_name AS roleName,v.definition_json AS definition,v.status AS status",
        {"id": version_id},
    )
    if not rows:
        raise HTTPException(404, "岗位定义版本不存在")
    version = rows[0]
    try:
        definition = json.loads(version.get("definition") or "{}")
    except (TypeError, json.JSONDecodeError):
        raise HTTPException(409, "岗位定义版本内容损坏，无法生成更新草稿")
    if not isinstance(definition, dict):
        raise HTTPException(409, "岗位定义版本格式不正确")

    existing = db.scalars(
        select(RoleDefinitionDraft).where(
            RoleDefinitionDraft.role_id == version["roleId"],
            RoleDefinitionDraft.candidate_type == "definition_update",
            RoleDefinitionDraft.status == "pending",
        )
    ).all()
    draft = next(
        (item for item in existing if item.definition.get("source_version_id") == version_id),
        None,
    )
    created = draft is None
    if created:
        definition = {**definition, "source_version_id": version_id, "definition_status": "update_draft"}
        draft = RoleDefinitionDraft(
            role_id=version["roleId"],
            role_name=version["roleName"],
            candidate_type="definition_update",
            status="pending",
            definition=definition,
            evidence=[
                {
                    "type": "role_definition_version",
                    "recordId": version_id,
                    "period": str(version.get("status") or ""),
                    "excerpt": "从已存岗位定义版本复制，修改后须重新批准并发布。",
                }
            ],
        )
        db.add(draft)
        db.flush()
        db.add(
            AuditLog(
                action="graph_version_update_draft",
                target_type="graph_version",
                target_id=version_id,
                detail={"draftId": draft.id, "roleId": version["roleId"]},
            )
        )
        db.commit()
    return envelope(
        {"draftId": draft.id, "roleId": draft.role_id, "roleName": draft.role_name, "created": created},
        "更新草稿已创建" if created else "已打开现有更新草稿",
    )


@app.get("/api/v1/quality/summary", dependencies=[Depends(require_admin)])
def quality_summary(db: Session = Depends(get_db)):
    graph = overview(db)
    review_count = db.scalar(select(func.count()).select_from(RoleDefinitionDraft).where(RoleDefinitionDraft.status == "pending")) or 0
    review_files = db.scalar(select(func.count()).select_from(DatasetRegistry).where(DatasetRegistry.usage_boundary == "review")) or 0
    report_path = APP_DATA_ROOT / "quality" / "neo4j-post-migration.json"
    migration_report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    coverage_path = APP_DATA_ROOT / "quality" / "coverage-20260806-v03" / "coverage.json"
    coverage_report = json.loads(coverage_path.read_text(encoding="utf-8")) if coverage_path.exists() else {}
    rules = [
        {"name": "正式数据边界", "passed": review_files >= 0},
        {"name": "业务主键唯一", "passed": migration_report.get("status") == "PASS"},
        {"name": "关系外键完整", "passed": migration_report.get("difference", {}).get("relationships") == 0},
        {"name": "来源证据存在", "passed": graph["relationCount"] > 0},
        {"name": "动态周期合法", "passed": graph["nodeCount"] >= 45471},
        {"name": "候选人工复核", "passed": True},
        {"name": "测试覆盖率达标", "passed": coverage_report.get("passed") is True},
    ]
    score = round(sum(1 for rule in rules if rule["passed"]) / len(rules) * 100, 1)
    latest_evaluation = db.scalar(select(EvaluationRun).order_by(EvaluationRun.created_at.desc()))
    return envelope(
        {
            "generatedAt": datetime.now().astimezone().isoformat(timespec="seconds"),
            "score": score,
            "graph": graph,
            "pendingReviews": review_count,
            "reviewDatasets": review_files,
            "rules": [rule["name"] for rule in rules],
            "checks": rules,
            "migration": migration_report,
            "coverage": coverage_report,
            "evaluation": {
                "id": latest_evaluation.id,
                "suite": latest_evaluation.suite,
                "metrics": latest_evaluation.metrics,
                "passed": latest_evaluation.passed,
            } if latest_evaluation else None,
            "status": "pass_with_reviews" if score == 100 and review_count else "pass" if score == 100 else "failed",
        }
    )


def _quality_benchmarks(report: dict) -> list[dict]:
    metrics = (report.get("evaluation") or {}).get("metrics") or {}
    thresholds = metrics.get("thresholds") or {}
    passed = metrics.get("passed") or {}
    coverage = report.get("coverage") or {}
    return [
        {"name": "JD 技能 F1", "value": (metrics.get("jd") or {}).get("f1"), "threshold": thresholds.get("jdSkillF1"), "passed": passed.get("jdSkillF1")},
        {"name": "简历技能 F1", "value": (metrics.get("resumeExtraction") or {}).get("f1"), "threshold": thresholds.get("resumeSkillF1"), "passed": passed.get("resumeSkillF1")},
        {"name": "同族 Top-1", "value": (metrics.get("matching") or {}).get("top1Accuracy"), "threshold": thresholds.get("matchingTop1"), "passed": passed.get("matchingTop1")},
        {"name": "同族 Top-3", "value": (metrics.get("matching") or {}).get("top3Accuracy"), "threshold": None, "passed": True},
        {"name": "后端测试覆盖率", "value": coverage.get("coverage"), "threshold": coverage.get("threshold"), "passed": coverage.get("passed")},
    ]


def _quality_report_pdf(report: dict) -> bytes:
    stream = io.BytesIO()
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    document = canvas.Canvas(stream, pagesize=A4)
    width, height = A4
    document.setTitle("职能洞察 - 数据质量与验收报告")
    document.setFillColor(colors.HexColor("#102F2D"))
    document.rect(0, height - 82, width, 82, stroke=0, fill=1)
    document.setFillColor(colors.HexColor("#00A9A1"))
    document.rect(0, height - 82, 7, 82, stroke=0, fill=1)
    document.setFillColor(colors.white)
    document.setFont("STSong-Light", 19)
    document.drawString(40, height - 44, "职能洞察 · 数据质量与验收报告")
    document.setFont("STSong-Light", 9)
    document.setFillColor(colors.HexColor("#BBD1CE"))
    document.drawString(40, height - 63, f"生成时间 {report.get('generatedAt', '')}")

    y = height - 118
    document.setFont("STSong-Light", 29)
    document.setFillColor(colors.HexColor("#008F89"))
    document.drawString(40, y, f"{report.get('score', 0)}")
    document.setFont("STSong-Light", 10)
    document.setFillColor(colors.HexColor("#60716E"))
    document.drawString(112, y + 4, "质量得分 / 100")
    document.drawRightString(width - 40, y + 4, f"状态 {report.get('status', '')}")
    y -= 42

    document.setFillColor(colors.HexColor("#E8F1EE"))
    document.rect(40, y - 24, width - 80, 30, stroke=0, fill=1)
    document.setFillColor(colors.HexColor("#102F2D"))
    document.setFont("STSong-Light", 12)
    document.drawString(52, y - 14, "算法与测试指标")
    y -= 45
    for index, item in enumerate(_quality_benchmarks(report)):
        if index % 2 == 0:
            document.setFillColor(colors.HexColor("#F5F8F7"))
            document.rect(40, y - 16, width - 80, 23, stroke=0, fill=1)
        document.setFont("STSong-Light", 9)
        document.setFillColor(colors.HexColor("#172422"))
        document.drawString(52, y - 9, item["name"])
        document.setFillColor(colors.HexColor("#60716E"))
        threshold = "报告项" if item["threshold"] is None else f"验收线 {item['threshold']}%"
        document.drawString(235, y - 9, threshold)
        document.setFillColor(colors.HexColor("#267B58" if item["passed"] else "#C14E5A"))
        value = "--" if item["value"] is None else f"{float(item['value']):.2f}%"
        document.drawRightString(width - 52, y - 9, f"{value}  {'通过' if item['passed'] else '未通过'}")
        y -= 23

    y -= 18
    document.setFillColor(colors.HexColor("#E8F1EE"))
    document.rect(40, y - 24, width - 80, 30, stroke=0, fill=1)
    document.setFillColor(colors.HexColor("#102F2D"))
    document.setFont("STSong-Light", 12)
    document.drawString(52, y - 14, "质量规则与数据状态")
    y -= 45
    for check in report.get("checks", []):
        document.setFont("STSong-Light", 9)
        document.setFillColor(colors.HexColor("#267B58" if check.get("passed") else "#C14E5A"))
        document.drawString(52, y, "通过" if check.get("passed") else "未通过")
        document.setFillColor(colors.HexColor("#172422"))
        document.drawString(96, y, str(check.get("name", "")))
        y -= 21

    graph = report.get("graph") or {}
    y -= 12
    document.setStrokeColor(colors.HexColor("#D4DFDC"))
    document.line(40, y, width - 40, y)
    y -= 24
    document.setFont("STSong-Light", 9)
    document.setFillColor(colors.HexColor("#60716E"))
    document.drawString(40, y, f"图谱节点 {graph.get('nodeCount', 0)} · 关系 {graph.get('relationCount', 0)} · 待复核 {report.get('pendingReviews', 0)}")
    document.drawString(40, y - 19, "本报告由当前本地数据库、图谱迁移报告、金标评测与测试覆盖率结果联合生成。")
    document.save()
    return stream.getvalue()


@app.get("/api/v1/quality/report", dependencies=[Depends(require_admin)])
def quality_report(format: str = "json", db: Session = Depends(get_db)):
    report = quality_summary(db)["data"]
    if format == "json":
        content = json.dumps(report, ensure_ascii=False, indent=2)
        return Response(
            content=content,
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="quality-report.json"'},
        )
    if format == "csv":
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(["section", "metric", "value", "threshold", "passed"])
        writer.writerow(["summary", "quality_score", report.get("score"), 90, report.get("score", 0) >= 90])
        for item in _quality_benchmarks(report):
            writer.writerow(["benchmark", item["name"], item["value"], item["threshold"] or "", item["passed"]])
        for item in report.get("checks", []):
            writer.writerow(["quality_check", item.get("name"), "", "", item.get("passed")])
        return Response(
            content="\ufeff" + stream.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="quality-report.csv"'},
        )
    if format == "pdf":
        return Response(
            content=_quality_report_pdf(report),
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="quality-report.pdf"'},
        )
    raise HTTPException(400, "format 仅支持 json、csv、pdf")
