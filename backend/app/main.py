from __future__ import annotations

import io
import logging
import mimetypes
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased, joinedload

from .config import get_settings
from .database import Base, SessionLocal, engine, get_db
from .models import AuthToken, DataSim, Project, Recommendation, Score, Submission, Task, User
from .schemas import (
    AnalyticsOut,
    LoginRequest,
    LoginResponse,
    ProjectCreate,
    ProjectOut,
    RecommendationOut,
    ScoreCreate,
    SubmissionOut,
    SummaryOut,
    TaskCreate,
    TaskOut,
    UserOut,
)
from .security import hash_password, new_session_token, token_expiry, token_hash, verify_password


settings = get_settings()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("tianzexin")

app = FastAPI(title=settings.app_name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_logger(request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    logger.info(
        "请求完成 method=%s path=%s status=%s cost_ms=%s",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
    )
    return response


def ensure_database_ready() -> None:
    for attempt in range(60):
        try:
            with engine.connect():
                return
        except Exception as exc:  # pragma: no cover - 仅用于启动重试
            logger.warning("数据库连接失败，正在重试 %s/60：%s", attempt + 1, exc)
            time.sleep(2)
    raise RuntimeError("数据库连接失败，已停止启动")


def normalize_text(value: str) -> str:
    return value.strip()


def get_user_from_token(db: Session, auth_header: str | None) -> User:
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="未登录或登录已失效")
    raw_token = auth_header.removeprefix("Bearer ").strip()
    if not raw_token:
        raise HTTPException(status_code=401, detail="未登录或登录已失效")

    token_row = db.query(AuthToken).filter(AuthToken.token_hash == token_hash(raw_token)).first()
    if token_row is None or token_row.expires_at < datetime.utcnow():
        raise HTTPException(status_code=401, detail="未登录或登录已失效")

    user = db.query(User).filter(User.id == token_row.user_id).first()
    if user is None:
        raise HTTPException(status_code=401, detail="未登录或登录已失效")
    return user


def require_roles(user: User, *roles: str) -> None:
    if user.role not in roles:
        raise HTTPException(status_code=403, detail="当前账号没有操作权限")


def load_font_name() -> str | None:
    candidates = [
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.otf"),
        Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.otf"),
    ]
    for path in candidates:
        if path.exists():
            font_name = "NotoSansCJK"
            if font_name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(font_name, str(path), subfontIndex=0))
            return font_name
    return None


def build_pdf_report(submission: Submission, reviewer_name: str | None) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )
    font_name = load_font_name()
    styles = getSampleStyleSheet()
    base_style = ParagraphStyle(
        "ChineseBase",
        parent=styles["BodyText"],
        fontName=font_name or "Helvetica",
        fontSize=11,
        leading=15,
        textColor=colors.HexColor("#1f2937"),
    )
    title_style = ParagraphStyle(
        "ChineseTitle",
        parent=styles["Title"],
        fontName=font_name or "Helvetica-Bold",
        fontSize=20,
        leading=26,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=10,
    )
    subtitle_style = ParagraphStyle(
        "ChineseSubTitle",
        parent=styles["Heading2"],
        fontName=font_name or "Helvetica-Bold",
        fontSize=13,
        leading=18,
        textColor=colors.HexColor("#334155"),
        spaceAfter=6,
    )

    rows = [
        ["字段", "内容"],
        ["提交编号", str(submission.id)],
        ["任务名称", submission.task.title],
        ["项目名称", submission.task.project.title],
        ["提交学生", submission.student.username],
        ["提交时间", submission.submitted_at.strftime("%Y-%m-%d %H:%M:%S")],
        ["评分", f"{submission.score.score:.1f}" if submission.score else "未评分"],
        ["评语", submission.score.feedback if submission.score else "暂无"],
        ["评阅人", reviewer_name or "暂无"],
    ]

    table = Table(rows, colWidths=[35 * mm, 120 * mm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f766e")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, -1), font_name or "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("LEADING", (0, 0), (-1, -1), 14),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.whitesmoke, colors.HexColor("#eef6f7")]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )

    story = [
        Paragraph("天择新财经跨专业综合实训平台", title_style),
        Paragraph("成绩报告", subtitle_style),
        Spacer(1, 4 * mm),
        Paragraph(f"本报告由系统自动生成，生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", base_style),
        Spacer(1, 8 * mm),
        table,
        Spacer(1, 6 * mm),
        Paragraph("说明：本报告用于课程实训过程留档，支持教师评阅与学生复盘。", base_style),
    ]
    doc.build(story)
    return buffer.getvalue()


def user_out(user: User) -> UserOut:
    return UserOut.model_validate(user)


def task_out(task: Task) -> TaskOut:
    return TaskOut.model_validate(task)


def project_out(project: Project) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        title=project.title,
        description=project.description,
        duration=project.duration,
        status=project.status,
        created_by=project.created_by,
        created_at=project.created_at,
        tasks=[task_out(task) for task in project.tasks],
    )


def submission_out(row) -> SubmissionOut:
    return SubmissionOut(
        id=row.id,
        task_id=row.task_id,
        user_id=row.user_id,
        file_name=row.file_name,
        file_path=row.file_path,
        content=row.content,
        submitted_at=row.submitted_at,
        score=getattr(row, "score_value", None),
        feedback=getattr(row, "feedback_value", None),
        reviewer_name=getattr(row, "reviewer_name", None),
        task_title=getattr(row, "task_title", None),
        project_title=getattr(row, "project_title", None),
        student_name=getattr(row, "student_name", None),
    )


def create_seed_user(db: Session, username: str, password: str, role: str, major: str) -> User:
    salt, hashed = hash_password(password)
    user = User(username=username, password_salt=salt, password_hash=hashed, role=role, major=major)
    db.add(user)
    db.flush()
    return user


def seed_initial_data(db: Session) -> None:
    if db.query(User).count() == 0:
        admin = create_seed_user(db, "admin", "123456", "admin", "管理")
        teacher = create_seed_user(db, "teacher01", "123456", "teacher", "财务管理")
        student = create_seed_user(db, "student01", "123456", "student", "信息管理")
        student2 = create_seed_user(db, "student02", "123456", "student", "市场营销")
        db.flush()
        logger.info("已创建默认账号")
    else:
        admin = db.query(User).filter(User.username == "admin").first()
        teacher = db.query(User).filter(User.username == "teacher01").first()
        student = db.query(User).filter(User.username == "student01").first()
        student2 = db.query(User).filter(User.username == "student02").first()

    if db.query(Project).count() == 0 and admin and teacher:
        projects = [
            Project(
                title="财务数据分析实训",
                description="围绕企业财务报表与预算控制开展分析，训练学生的数据解读与决策表达能力。",
                duration=21,
                status="进行中",
                created_by=teacher.id,
            ),
            Project(
                title="市场营销策略洞察",
                description="结合用户画像、渠道投放与转化分析，构建完整的营销分析闭环。",
                duration=18,
                status="进行中",
                created_by=teacher.id,
            ),
            Project(
                title="综合经营模拟沙盘",
                description="模拟企业经营全过程，覆盖采购、销售、现金流与团队协作任务。",
                duration=30,
                status="进行中",
                created_by=admin.id,
            ),
        ]
        db.add_all(projects)
        db.flush()

        tasks = [
            Task(
                project_id=projects[0].id,
                title="读取财务报表并输出分析结论",
                description="分析资产负债表、利润表和现金流量表，形成一页结构化结论。",
                deadline=datetime.utcnow() + timedelta(days=7),
                status="待完成",
            ),
            Task(
                project_id=projects[0].id,
                title="预算偏差与风险提示",
                description="根据预算与实际数据计算偏差，给出风险提示与改进建议。",
                deadline=datetime.utcnow() + timedelta(days=12),
                status="待完成",
            ),
            Task(
                project_id=projects[1].id,
                title="营销渠道效果拆解",
                description="从曝光、点击、转化三个层面分析投放效果，提出优化建议。",
                deadline=datetime.utcnow() + timedelta(days=8),
                status="待完成",
            ),
            Task(
                project_id=projects[2].id,
                title="企业经营周报生成",
                description="结合销售、库存、成本和现金流数据生成经营周报。",
                deadline=datetime.utcnow() + timedelta(days=10),
                status="待完成",
            ),
        ]
        db.add_all(tasks)
        db.flush()

        submissions = [
            Submission(
                task_id=tasks[0].id,
                user_id=student.id,
                content="已完成财务三表联动分析，建议关注应收账款周转率与现金回笼节奏。",
                file_name="财务分析报告.docx",
                file_path="/data/uploads/sample_finance.docx",
                submitted_at=datetime.utcnow() - timedelta(days=1),
            ),
            Submission(
                task_id=tasks[2].id,
                user_id=student2.id,
                content="从渠道效果看，短视频投放的转化率最高，建议继续加大测试预算。",
                file_name="营销洞察表.xlsx",
                file_path="/data/uploads/sample_marketing.xlsx",
                submitted_at=datetime.utcnow() - timedelta(days=2),
            ),
        ]
        db.add_all(submissions)
        db.flush()

        db.add_all(
            [
                Score(
                    submission_id=submissions[0].id,
                    score=92.0,
                    feedback="分析逻辑清晰，数据解读准确，建议补充图表说明。",
                    reviewer_id=teacher.id,
                ),
                Score(
                    submission_id=submissions[1].id,
                    score=88.5,
                    feedback="思路完整，结论较有说服力，可增加渠道成本对比。",
                    reviewer_id=teacher.id,
                ),
            ]
        )

        data_points = []
        month_base = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        for index, project in enumerate(projects, start=1):
            for offset in range(6):
                data_points.append(
                    DataSim(
                        project_id=project.id,
                        type="营收",
                        value=120 + index * 15 + offset * 8,
                        timestamp=month_base - timedelta(days=30 * (5 - offset)),
                    )
                )
                data_points.append(
                    DataSim(
                        project_id=project.id,
                        type="成本",
                        value=70 + index * 10 + offset * 4,
                        timestamp=month_base - timedelta(days=30 * (5 - offset)),
                    )
                )
        db.add_all(data_points)
        db.flush()

    if db.query(Recommendation).count() == 0 and student and student2:
        finance_project = db.query(Project).filter(Project.title.contains("财务")).first()
        marketing_project = db.query(Project).filter(Project.title.contains("营销")).first()
        comprehensive_project = db.query(Project).filter(Project.title.contains("综合")).first()
        if finance_project:
            db.add(
                Recommendation(
                    user_id=student.id,
                    project_id=finance_project.id,
                    reason="你的专业偏向信息管理，财务实训可以强化数据建模和指标分析能力。",
                )
            )
        if marketing_project:
            db.add(
                Recommendation(
                    user_id=student2.id,
                    project_id=marketing_project.id,
                    reason="市场营销方向和你的专业匹配度高，适合继续深化投放分析与用户洞察。",
                )
            )
        if comprehensive_project and student:
            db.add(
                Recommendation(
                    user_id=student.id,
                    project_id=comprehensive_project.id,
                    reason="综合经营模拟适合训练跨模块协作能力，也适合信息管理专业同学参与。",
                )
            )

    db.commit()


@app.on_event("startup")
def on_startup() -> None:
    ensure_database_ready()
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    logger.info("服务启动完成")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "message": "服务正常运行"}


@app.post("/api/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: Annotated[Session, Depends(get_db)]) -> LoginResponse:
    user = db.query(User).filter(User.username == normalize_text(payload.username)).first()
    if user is None or not verify_password(payload.password, user.password_salt, user.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    raw_token = new_session_token()
    db.add(
        AuthToken(
            token_hash=token_hash(raw_token),
            user_id=user.id,
            expires_at=token_expiry(settings.token_ttl_hours),
        )
    )
    db.commit()
    return LoginResponse(token=raw_token, user=user_out(user))


@app.get("/api/auth/me", response_model=UserOut)
def me(
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> UserOut:
    return user_out(get_user_from_token(db, authorization))


@app.get("/api/summary", response_model=SummaryOut)
def summary(
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> SummaryOut:
    get_user_from_token(db, authorization)
    project_count = db.query(Project).count()
    task_count = db.query(Task).count()
    submission_count = db.query(Submission).count()
    avg_score = db.query(func.avg(Score.score)).scalar() or 0.0
    role_breakdown = {
        row.role: row.total
        for row in db.query(User.role, func.count(User.id).label("total")).group_by(User.role).all()
    }
    task_status_breakdown = {
        row.status: row.total
        for row in db.query(Task.status, func.count(Task.id).label("total")).group_by(Task.status).all()
    }
    return SummaryOut(
        project_count=project_count,
        task_count=task_count,
        submission_count=submission_count,
        average_score=float(avg_score),
        role_breakdown=role_breakdown,
        task_status_breakdown=task_status_breakdown,
    )


@app.get("/api/projects", response_model=list[ProjectOut])
def list_projects(
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> list[ProjectOut]:
    get_user_from_token(db, authorization)
    projects = db.query(Project).options(joinedload(Project.tasks)).order_by(Project.id.desc()).all()
    return [project_out(project) for project in projects]


@app.get("/api/projects/{project_id}", response_model=ProjectOut)
def get_project(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> ProjectOut:
    get_user_from_token(db, authorization)
    project = (
        db.query(Project)
        .options(joinedload(Project.tasks))
        .filter(Project.id == project_id)
        .first()
    )
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    return project_out(project)


@app.post("/api/projects", response_model=ProjectOut)
def create_project(
    payload: ProjectCreate,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> ProjectOut:
    user = get_user_from_token(db, authorization)
    require_roles(user, "admin", "teacher")
    project = Project(
        title=normalize_text(payload.title),
        description=normalize_text(payload.description),
        duration=payload.duration,
        status=payload.status,
        created_by=user.id,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project_out(
        db.query(Project)
        .options(joinedload(Project.tasks))
        .filter(Project.id == project.id)
        .first()
    )


@app.put("/api/projects/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: int,
    payload: ProjectCreate,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> ProjectOut:
    user = get_user_from_token(db, authorization)
    require_roles(user, "admin", "teacher")
    project = db.query(Project).filter(Project.id == project_id).first()
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    project.title = normalize_text(payload.title)
    project.description = normalize_text(payload.description)
    project.duration = payload.duration
    project.status = payload.status
    db.commit()
    return project_out(
        db.query(Project)
        .options(joinedload(Project.tasks))
        .filter(Project.id == project.id)
        .first()
    )


@app.delete("/api/projects/{project_id}")
def delete_project(
    project_id: int,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    user = get_user_from_token(db, authorization)
    require_roles(user, "admin", "teacher")
    project = db.query(Project).filter(Project.id == project_id).first()
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    db.delete(project)
    db.commit()
    return {"message": "项目已删除"}


@app.post("/api/projects/{project_id}/tasks", response_model=TaskOut)
def create_task(
    project_id: int,
    payload: TaskCreate,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> TaskOut:
    user = get_user_from_token(db, authorization)
    require_roles(user, "admin", "teacher")
    project = db.query(Project).filter(Project.id == project_id).first()
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    task = Task(
        project_id=project.id,
        title=normalize_text(payload.title),
        description=normalize_text(payload.description),
        deadline=payload.deadline,
        status=payload.status,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task_out(task)


@app.put("/api/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int,
    payload: TaskCreate,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> TaskOut:
    user = get_user_from_token(db, authorization)
    require_roles(user, "admin", "teacher")
    task = db.query(Task).filter(Task.id == task_id).first()
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    task.title = normalize_text(payload.title)
    task.description = normalize_text(payload.description)
    task.deadline = payload.deadline
    task.status = payload.status
    db.commit()
    db.refresh(task)
    return task_out(task)


@app.delete("/api/tasks/{task_id}")
def delete_task(
    task_id: int,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    user = get_user_from_token(db, authorization)
    require_roles(user, "admin", "teacher")
    task = db.query(Task).filter(Task.id == task_id).first()
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    db.delete(task)
    db.commit()
    return {"message": "任务已删除"}


@app.post("/api/tasks/{task_id}/submit", response_model=SubmissionOut)
async def submit_task(
    task_id: int,
    content: Annotated[str, Form()],
    file: Annotated[UploadFile | None, File()] = None,
    *,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> SubmissionOut:
    user = get_user_from_token(db, authorization)
    if user.role != "student":
        raise HTTPException(status_code=403, detail="只有学生账号可以提交任务")
    task = db.query(Task).filter(Task.id == task_id).first()
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    file_name = None
    file_path = None
    if file is not None:
        file_name = file.filename or "未命名文件"
        safe_name = f"{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{file_name}"
        file_path_obj = settings.upload_dir / safe_name
        file_bytes = await file.read()
        file_path_obj.write_bytes(file_bytes)
        file_path = str(file_path_obj)

    submission = Submission(
        task_id=task.id,
        user_id=user.id,
        content=normalize_text(content),
        file_name=file_name,
        file_path=file_path,
    )
    db.add(submission)
    db.commit()
    db.refresh(submission)
    row = (
        db.query(Submission, Score.score.label("score_value"), Score.feedback.label("feedback_value"))
        .outerjoin(Score, Score.submission_id == Submission.id)
        .filter(Submission.id == submission.id)
        .first()
    )
    return submission_out(row[0])


@app.get("/api/submissions", response_model=list[SubmissionOut])
def list_submissions(
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> list[SubmissionOut]:
    user = get_user_from_token(db, authorization)
    reviewer = aliased(User)
    student_user = aliased(User)
    query = (
        db.query(
            Submission,
            Score.score.label("score_value"),
            Score.feedback.label("feedback_value"),
            reviewer.username.label("reviewer_name"),
            Task.title.label("task_title"),
            Project.title.label("project_title"),
            student_user.username.label("student_name"),
        )
        .join(Task, Task.id == Submission.task_id)
        .join(Project, Project.id == Task.project_id)
        .outerjoin(Score, Score.submission_id == Submission.id)
        .join(student_user, student_user.id == Submission.user_id)
        .outerjoin(reviewer, reviewer.id == Score.reviewer_id)
        .order_by(Submission.submitted_at.desc())
    )
    if user.role == "student":
        query = query.filter(Submission.user_id == user.id)
    rows = query.all()
    result: list[SubmissionOut] = []
    for row in rows:
        submission = row[0]
        result.append(
            SubmissionOut(
                id=submission.id,
                task_id=submission.task_id,
                user_id=submission.user_id,
                file_name=submission.file_name,
                file_path=submission.file_path,
                content=submission.content,
                submitted_at=submission.submitted_at,
                score=row.score_value,
                feedback=row.feedback_value,
                reviewer_name=row.reviewer_name,
                task_title=row.task_title,
                project_title=row.project_title,
                student_name=row.student_name,
            )
        )
    return result


@app.post("/api/submissions/{submission_id}/score")
def score_submission(
    submission_id: int,
    payload: ScoreCreate,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    user = get_user_from_token(db, authorization)
    require_roles(user, "admin", "teacher")
    submission = db.query(Submission).filter(Submission.id == submission_id).first()
    if submission is None:
        raise HTTPException(status_code=404, detail="提交记录不存在")
    score_row = db.query(Score).filter(Score.submission_id == submission_id).first()
    if score_row is None:
        score_row = Score(
            submission_id=submission_id,
            score=payload.score,
            feedback=normalize_text(payload.feedback),
            reviewer_id=user.id,
        )
        db.add(score_row)
    else:
        score_row.score = payload.score
        score_row.feedback = normalize_text(payload.feedback)
        score_row.reviewer_id = user.id
    db.commit()
    return {"message": "评分已保存"}


def generate_recommendations_for_user(db: Session, user: User) -> list[Recommendation]:
    projects = db.query(Project).order_by(Project.id.asc()).all()
    existing = db.query(Recommendation).filter(Recommendation.user_id == user.id).all()
    if existing:
        return existing

    candidates: list[tuple[int, Project, str]] = []
    for project in projects:
        score = 0
        if user.major and user.major in project.title:
            score += 30
        if "财务" in user.major and "财务" in project.title:
            score += 40
        if "市场" in user.major and "市场" in project.title:
            score += 40
        if "信息" in user.major and ("数据" in project.title or "综合" in project.title):
            score += 25
        if "经营" in project.title or "模拟" in project.title:
            score += 15
        if score > 0:
            reason = f"根据你的专业“{user.major}”与项目主题匹配度，建议优先参加该实训。"
            candidates.append((score, project, reason))

    if not candidates:
        for project in projects[:2]:
            candidates.append((10, project, "该项目适合作为通用能力提升任务，建议尽快尝试。"))

    candidates.sort(key=lambda item: item[0], reverse=True)
    selected = candidates[:3]
    rows = []
    for _, project, reason in selected:
        rows.append(
            Recommendation(
                user_id=user.id,
                project_id=project.id,
                reason=reason,
            )
        )
    db.add_all(rows)
    db.commit()
    return rows


@app.get("/api/recommendations", response_model=list[RecommendationOut])
def list_recommendations(
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> list[RecommendationOut]:
    user = get_user_from_token(db, authorization)
    rows = generate_recommendations_for_user(db, user)
    result: list[RecommendationOut] = []
    for row in rows:
        project = db.query(Project).filter(Project.id == row.project_id).first()
        if project is None:
            continue
        result.append(
            RecommendationOut(
                id=row.id,
                user_id=row.user_id,
                project_id=row.project_id,
                reason=row.reason,
                project_title=project.title,
                project_status=project.status,
                project_duration=project.duration,
            )
        )
    return result


@app.get("/api/analytics", response_model=AnalyticsOut)
def analytics(
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> AnalyticsOut:
    get_user_from_token(db, authorization)
    items = (
        db.query(
            Project.title.label("project_title"),
            DataSim.type.label("type"),
            func.sum(DataSim.value).label("value"),
        )
        .join(Project, Project.id == DataSim.project_id)
        .group_by(Project.title, DataSim.type)
        .order_by(Project.title.asc(), DataSim.type.asc())
        .all()
    )
    series = [
        {"name": f"{row.project_title}-{row.type}", "value": float(row.value)}
        for row in items
    ]
    top_projects = (
        db.query(Project.title.label("name"), func.count(Submission.id).label("value"))
        .join(Task, Task.project_id == Project.id)
        .join(Submission, Submission.task_id == Task.id)
        .group_by(Project.title)
        .order_by(func.count(Submission.id).desc())
        .all()
    )
    return AnalyticsOut(
        series=series,
        top_projects=[{"name": row.name, "value": int(row.value)} for row in top_projects],
    )


@app.get("/api/reports/submissions/{submission_id}.pdf")
def download_report(
    submission_id: int,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> Response:
    user = get_user_from_token(db, authorization)
    submission = (
        db.query(Submission)
        .options(joinedload(Submission.task).joinedload(Task.project), joinedload(Submission.student), joinedload(Submission.score).joinedload(Score.reviewer))
        .filter(Submission.id == submission_id)
        .first()
    )
    if submission is None:
        raise HTTPException(status_code=404, detail="提交记录不存在")
    if user.role == "student" and submission.user_id != user.id:
        raise HTTPException(status_code=403, detail="当前账号没有查看该报告的权限")

    reviewer_name = submission.score.reviewer.username if submission.score and submission.score.reviewer else None
    pdf_bytes = build_pdf_report(submission, reviewer_name)
    headers = {"Content-Disposition": f'attachment; filename="成绩报告_{submission.id}.pdf"'}
    return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)


@app.get("/api/files/{submission_id}")
def download_uploaded_file(
    submission_id: int,
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> Response:
    user = get_user_from_token(db, authorization)
    submission = db.query(Submission).filter(Submission.id == submission_id).first()
    if submission is None or submission.file_path is None:
        raise HTTPException(status_code=404, detail="文件不存在")
    if user.role == "student" and submission.user_id != user.id:
        raise HTTPException(status_code=403, detail="当前账号没有查看该文件的权限")

    file_path = Path(submission.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="文件已丢失")
    media_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    return Response(
        content=file_path.read_bytes(),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{file_path.name}"'},
    )
