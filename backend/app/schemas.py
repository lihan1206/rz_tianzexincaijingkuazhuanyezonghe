from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: str
    major: str
    created_at: datetime


class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=4, max_length=128)


class LoginResponse(BaseModel):
    token: str
    user: UserOut


class TaskBase(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=5)
    deadline: datetime
    status: str = Field(default="待完成")


class TaskOut(TaskBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int


class ProjectBase(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=5)
    duration: int = Field(ge=1, le=365)
    status: str = Field(default="进行中")


class ProjectOut(ProjectBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_by: int
    created_at: datetime
    tasks: list[TaskOut] = Field(default_factory=list)


class ProjectCreate(ProjectBase):
    pass


class TaskCreate(TaskBase):
    pass


class SubmissionCreate(BaseModel):
    content: str = Field(min_length=1)


class SubmissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    user_id: int
    file_name: str | None
    file_path: str | None
    content: str
    submitted_at: datetime
    score: float | None = None
    feedback: str | None = None
    reviewer_name: str | None = None
    task_title: str | None = None
    project_title: str | None = None
    student_name: str | None = None


class ScoreCreate(BaseModel):
    score: float = Field(ge=0, le=100)
    feedback: str = Field(min_length=2, max_length=2000)


class RecommendationOut(BaseModel):
    id: int
    user_id: int
    project_id: int
    reason: str
    project_title: str
    project_status: str
    project_duration: int


class DataPointOut(BaseModel):
    id: int
    project_id: int
    type: str
    value: float
    timestamp: datetime


class SummaryOut(BaseModel):
    project_count: int
    task_count: int
    submission_count: int
    average_score: float
    role_breakdown: dict[str, int]
    task_status_breakdown: dict[str, int]


class AnalyticsOut(BaseModel):
    series: list[dict]
    top_projects: list[dict]
