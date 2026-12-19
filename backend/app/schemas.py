from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field

Role = Literal["admin", "manager", "member"]


class CompanyRegistration(BaseModel):
    company_name: str = Field(min_length=2, max_length=180)
    name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserView(BaseModel):
    id: int
    company_id: int
    company_name: str
    name: str
    email: str
    role: str
    is_platform_admin: bool = False
    is_demo: bool = False


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserView


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class MemberView(ORM):
    id: int
    name: str
    email: str
    role: str
    created_at: datetime


class InviteCreate(BaseModel):
    email: EmailStr
    role: Role = "member"


class InviteView(ORM):
    id: int
    email: str
    role: str
    expires_at: datetime
    accepted_at: datetime | None
    created_at: datetime


class InviteAccept(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=10, max_length=128)


class RoleUpdate(BaseModel):
    role: Role


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=10, max_length=128)


class CheckoutRequest(BaseModel):
    plan: Literal["pro", "enterprise"]


ProcessStatus = Literal["todo", "in_progress", "blocked", "done"]
Priority = Literal["low", "medium", "high"]


class ProcessIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=5000)
    status: ProcessStatus = "todo"
    priority: Priority = "medium"
    owner_id: int | None = None
    due_date: date | None = None


class ProcessView(ORM):
    id: int
    title: str
    description: str
    status: str
    priority: str
    owner_id: int | None
    created_by: int | None
    due_date: date | None
    created_at: datetime
    updated_at: datetime


class IntegrationIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    url: str = Field(min_length=8, max_length=500, pattern=r"^https?://")
    secret: str = Field(default="", max_length=255)
    is_active: bool = True


class IntegrationView(ORM):
    id: int
    name: str
    kind: str
    url: str
    has_secret: bool = False
    is_active: bool
    last_status: str
    created_at: datetime


class AutomationIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=2000)
    trigger_type: Literal["manual", "schedule"] = "manual"
    interval_minutes: int | None = Field(default=None, ge=5, le=60 * 24 * 31)
    action_type: Literal["create_process", "webhook", "log"]
    action_config: dict = Field(default_factory=dict)
    minutes_saved: int = Field(default=0, ge=0, le=10000)
    is_active: bool = True


class AutomationView(ORM):
    id: int
    name: str
    description: str
    trigger_type: str
    interval_minutes: int | None
    action_type: str
    action_config: dict
    minutes_saved: int
    is_active: bool
    last_run_at: datetime | None
    next_run_at: datetime | None
    created_at: datetime


class RunView(ORM):
    id: int
    automation_id: int
    trigger: str
    status: str
    output: str
    started_at: datetime
    finished_at: datetime | None


class DocumentView(ORM):
    id: int
    original_name: str
    content_type: str
    size_bytes: int
    analysis: dict
    created_at: datetime


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    document_id: int | None = None
    web_search: bool = False


class ChatMessageView(ORM):
    id: int
    role: str
    content: str
    created_at: datetime


class ClientCreate(BaseModel):
    company_name: str = Field(min_length=2, max_length=180)
    admin_name: str = Field(min_length=2, max_length=160)
    admin_email: EmailStr
    admin_password: str = Field(min_length=10, max_length=128)
    plan: Literal["free", "pro", "enterprise"] = "free"


class CompanyDelete(BaseModel):
    company_name: str = Field(max_length=180)


class SubscriptionUpdate(BaseModel):
    plan: Literal["free", "pro", "enterprise"]
    status: Literal["active", "trial", "past_due", "suspended"]
    current_period_end: date | None = None
    notes: str = Field(default="", max_length=500)
