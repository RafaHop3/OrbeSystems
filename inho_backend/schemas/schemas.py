from datetime import datetime
from decimal import Decimal
from typing import Optional, List
from uuid import UUID

from pydantic import BaseModel, Field, EmailStr

from models.models import UserRole, AuditAction


# ── Auth ──────────────────────────────────────────────────────────
class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=8)



class WelcomeSetupRequest(BaseModel):
    session_id: str
    password: str = Field(..., min_length=6)
    email: Optional[str] = None
    business_name: Optional[str] = None
    phone: Optional[str] = None

class WebhookProvisionRequest(BaseModel):
    email: EmailStr
    full_name: str
    hashed_password: str


class LoginRequest(BaseModel):
    email: Optional[str] = None
    username: Optional[str] = None
    password: str = ""
    mfa_code: Optional[str] = None


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    full_name: Optional[str] = None
    email: Optional[str] = None


class RefreshRequest(BaseModel):
    refresh_token: str


class MFASetupResponse(BaseModel):
    secret: str
    provisioning_uri: str
    issuer: str = "INHO Platform"
    backup_codes: List[str]


class MFAVerifyRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=12)


class MFAStatusResponse(BaseModel):
    is_mfa_enabled: bool = False
    is_mandatory: bool = False
    role: str = "admin"
    backup_codes_remaining: int = 0


class MFADisableRequest(BaseModel):
    password: Optional[str] = None
    code: Optional[str] = None


# ── User ──────────────────────────────────────────────────────────
from pydantic import field_validator

class UserOut(BaseModel):
    id: UUID | str
    email: str
    full_name: Optional[str] = "Administrador"
    role: str
    role_label: Optional[str] = None
    is_active: Optional[bool] = True
    is_verified: Optional[bool] = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    business_id: Optional[UUID | str] = None
    business_name: Optional[str] = None
    plan_tier: Optional[str] = None
    vertical_type: Optional[str] = None
    cooperativa_module_enabled: Optional[bool] = False
    turismo_module_enabled: Optional[bool] = False
    tech_services_module_enabled: Optional[bool] = False
    cbm_predictive_enabled: Optional[bool] = False
    infinitepay_module_enabled: Optional[bool] = False

    @field_validator("full_name", mode="before")
    @classmethod
    def _dedupe_full_name(cls, v):
        if not v:
            return v
        s = str(v).strip()
        n = len(s)
        if n >= 6 and n % 2 == 0 and s[: n // 2].strip() == s[n // 2 :].strip():
            return s[: n // 2].strip()
        parts = s.split()
        if len(parts) >= 4 and len(parts) % 2 == 0 and parts[: len(parts) // 2] == parts[len(parts) // 2 :]:
            return " ".join(parts[: len(parts) // 2])
        return s

    @field_validator("role", mode="before")
    @classmethod
    def _normalize_role(cls, v):
        raw = (v.value if hasattr(v, "value") else str(v or "admin")).strip().lower()
        if raw in ("superadmin", "super_admin"):
            return "super_admin"
        if raw in ("admin", "premium", "user"):
            return "admin"
        return raw

    class Config:
        from_attributes = True

class UserUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=100)
    password: Optional[str] = Field(None, min_length=8)
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=8)
    role: UserRole = UserRole.OPERATOR
    is_active: bool = True
    business_id: Optional[UUID] = None


# ── AuditLog ──────────────────────────────────────────────────────
class AuditLogOut(BaseModel):
    id: UUID
    user_id: Optional[UUID]
    user_name: Optional[str] = None
    user_role: Optional[str] = None
    business_id: Optional[UUID] = None
    action: AuditAction
    entity: str
    entity_id: Optional[str]
    detail: Optional[str]
    ip_address: Optional[str]
    user_agent: Optional[str]
    timestamp: datetime

    class Config:
        from_attributes = True



# ── Advances ──────────────────────────────────────────────────────
from models.models import (
    ContractStatus, SalesOrderStatus,
    PaymentMethod, CashRegisterStatus
)



# ── Contracts ─────────────────────────────────────────────────────
class ContractCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    contact_name: str = Field(..., min_length=1, max_length=255)
    contact_doc: Optional[str] = None
    record_type: str
    total_value: Decimal = Field(..., gt=0)
    installments: int = Field(1, ge=1)
    frequency: Optional[str] = None
    start_date: datetime
    end_date: Optional[datetime] = None

class ContractOut(BaseModel):
    id: UUID
    title: str
    contact_name: str
    contact_doc: Optional[str]
    record_type: str
    total_value: Decimal
    installments: int
    frequency: Optional[str]
    start_date: datetime
    end_date: Optional[datetime]
    status: ContractStatus
    created_at: datetime
    class Config:
        from_attributes = True


# ── SalesOrders ───────────────────────────────────────────────────
class SalesOrderCreate(BaseModel):
    customer_name: str = Field(..., min_length=1, max_length=255)
    customer_doc: Optional[str] = None
    description: Optional[str] = None
    amount: Decimal = Field(..., gt=0)
    issue_date: datetime
    due_date: datetime

class SalesOrderOut(BaseModel):
    id: UUID
    customer_name: str
    customer_doc: Optional[str]
    description: Optional[str]
    amount: Decimal
    status: SalesOrderStatus
    invoice_number: Optional[str]
    nfe_key: Optional[str]
    nfe_status: Optional[str]
    issue_date: datetime
    due_date: datetime
    created_at: datetime
    class Config:
        from_attributes = True


# ── PDV ───────────────────────────────────────────────────────────
class OpenRegisterRequest(BaseModel):
    opening_balance: Decimal = Field(0, ge=0)

class PDVSaleCreate(BaseModel):
    customer_name: Optional[str] = None
    total_amount: Decimal = Field(..., gt=0)
    payment_method: PaymentMethod
    description: Optional[str] = None

class PDVSaleOut(BaseModel):
    id: UUID
    cash_register_id: UUID
    customer_name: Optional[str]
    total_amount: Decimal
    payment_method: PaymentMethod
    description: Optional[str]
    created_at: datetime
    class Config:
        from_attributes = True

class CashRegisterOut(BaseModel):
    id: UUID
    operator_id: Optional[UUID]
    opening_balance: Decimal
    closing_balance: Optional[Decimal]
    status: CashRegisterStatus
    opened_at: datetime
    closed_at: Optional[datetime]
    class Config:
        from_attributes = True




# ── PCO (Organizational Climate) ──────────────────────────────────
from models.pco_models import PCOSurveyStatus, PCOQuestionType, PCOIndicator

class PCOQuestionOut(BaseModel):
    id: UUID
    survey_id: UUID
    indicator: PCOIndicator
    q_type: PCOQuestionType
    text: str
    options: Optional[str] = None
    order_index: int
    required: bool

    class Config:
        from_attributes = True

class PCOSurveyOut(BaseModel):
    id: UUID
    title: str
    description: Optional[str] = None
    status: PCOSurveyStatus
    is_anonymous: bool
    opens_at: Optional[datetime] = None
    closes_at: Optional[datetime] = None
    questions: List[PCOQuestionOut] = []

    class Config:
        from_attributes = True

class PCOAnswerSubmit(BaseModel):
    question_id: UUID
    score: Optional[int] = None
    bool_value: Optional[bool] = None
    text_value: Optional[str] = None

class PCOResponseSubmit(BaseModel):
    answers: List[PCOAnswerSubmit]


# ── Ghost Engine Schemas ──────────────────────────────────────────
from models.models import DataBrokerMethod, PrivacyRequestStatus

class DataBrokerOut(BaseModel):
    id: UUID
    name: str
    dpo_email: Optional[str] = None
    delete_url: Optional[str] = None
    method: DataBrokerMethod
    category: str
    is_active: bool

    class Config:
        from_attributes = True


class PrivacyRequestCreate(BaseModel):
    broker_id: UUID
    full_name: str
    cpf: str
    email: str


class PrivacyRequestOut(BaseModel):
    id: UUID
    user_id: UUID
    broker_id: UUID
    status: PrivacyRequestStatus
    sent_at: Optional[datetime] = None
    last_checked_at: Optional[datetime] = None
    notes: Optional[str] = None

    class Config:
        from_attributes = True


class DPOResponseParseRequest(BaseModel):
    request_id: UUID
    email_body: str


class DPOResponseParseResult(BaseModel):
    request_id: UUID
    detected_status: PrivacyRequestStatus
    is_deletion_confirmed: bool
    requires_documents: bool
    confidence: float
    reasoning: str
    requested_docs: List[str] = []
    summary: str


