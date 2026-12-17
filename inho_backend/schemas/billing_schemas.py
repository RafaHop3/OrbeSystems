from uuid import UUID
from datetime import datetime
from pydantic import BaseModel, ConfigDict, field_validator, model_validator
from typing import Optional, List
from decimal import Decimal
from models.models import BillingStatus, PaymentMethod, InvoiceType

class BillingInvoiceCreate(BaseModel):
    category_id: Optional[UUID] = None
    cooperado_id: Optional[UUID] = None
    crm_contact_id: Optional[UUID] = None
    invoice_type: Optional[InvoiceType] = InvoiceType.OUTROS
    customer_name: str
    customer_phone: Optional[str] = None
    customer_email: Optional[str] = None
    customer_doc: Optional[str] = None
    amount: Decimal
    due_date: datetime
    data_competencia: Optional[datetime] = None
    payment_method: Optional[PaymentMethod] = PaymentMethod.PIX
    billing_type: Optional[str] = None
    gateway_provider: Optional[str] = None
    description: Optional[str] = None
    project_id: Optional[str] = None

    @model_validator(mode='before')
    @classmethod
    def _preserve_requested_billing_type(cls, data):
        if isinstance(data, dict):
            raw_pm = str(data.get('payment_method') or '').strip().upper()
            if raw_pm in ('BOLETO', 'LINK', 'INFINITEPAY') and not data.get('billing_type'):
                data = dict(data)
                data['billing_type'] = raw_pm
        return data

    @field_validator('payment_method', mode='before')
    @classmethod
    def _normalize_payment_method(cls, v):
        if isinstance(v, str) and v.strip().upper() in ('BOLETO', 'LINK', 'INFINITEPAY'):
            return PaymentMethod.OTHER
        return v



    @field_validator('invoice_type', mode='before')

    @classmethod

    def _normalize_invoice_type(cls, v):

        if isinstance(v, str) and v.strip().upper() == 'INTEGRALIZACAO_COTA':

            return InvoiceType.INTEGRALIZACAO_INICIAL

        return v

class BillingInvoiceStatusUpdate(BaseModel):
    status: BillingStatus

class BillingInvoiceOut(BaseModel):
    id: UUID
    business_id: UUID
    cooperado_id: Optional[UUID] = None
    crm_contact_id: Optional[UUID] = None
    category_id: Optional[UUID] = None
    invoice_type: InvoiceType
    customer_name: str
    customer_phone: Optional[str]
    customer_email: Optional[str]
    customer_doc: Optional[str]
    amount: Decimal
    due_date: datetime
    data_competencia: Optional[datetime]
    status: BillingStatus
    pix_code: Optional[str]
    pix_qr_url: Optional[str]
    payment_method: PaymentMethod
    description: Optional[str]
    project_id: Optional[str]
    notification_count: int
    last_notification_sent_at: Optional[datetime]
    viewed_at: Optional[datetime]
    remaining_balance: Optional[Decimal]
    external_payment_id: Optional[str] = None
    external_invoice_url: Optional[str] = None
    gateway_provider: Optional[str] = None
    transaction_nsu: Optional[str] = None
    created_by_name: Optional[str] = None
    updated_by_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class StripeCheckoutRequest(BaseModel):
    plan_tier: str = "INHO_PRO_IA"
    billing_cycle: str = "MONTHLY"
    success_url: Optional[str] = None
    cancel_url: Optional[str] = None


class StripeCheckoutResponse(BaseModel):
    checkout_url: str
    session_id: Optional[str] = None
    plan_tier: str
    billing_cycle: str
    amount_cents: int



class PublicCheckoutRequest(BaseModel):
    plan_tier: str = "INHO_PRO_IA"
    billing_cycle: str = "MONTHLY"
    business_name: str
    email: str
    phone: str
    success_url: Optional[str] = None
    cancel_url: Optional[str] = None


class SessionInfoResponse(BaseModel):
    session_id: str
    email: Optional[str] = None
    business_name: Optional[str] = None
    phone: Optional[str] = None
    plan_tier: str = "INHO_PRO_IA"
    billing_cycle: str = "MONTHLY"
    amount_total: Optional[int] = None
    payment_status: str = "paid"
    status: str = "complete"

class BillingNotificationOut(BaseModel):
    invoice_id: UUID
    channel: str  # 'WHATSAPP' | 'EMAIL'
    recipient: str
    whatsapp_url: Optional[str] = None
    message_body: str
    sent_at: datetime
    status: str

class BillingStatsOut(BaseModel):
    total_invoices: int
    pending_amount: str
    paid_amount: str
    overdue_amount: str
    notifications_sent: int

# ── Bulk & Actions ────────────────────────────────────────────────
class BulkInvoiceAction(BaseModel):
    invoice_ids: List[UUID]

class PartialSettle(BaseModel):
    amount_paid: Decimal

# ── Recurrence ────────────────────────────────────────────────────
class RecurrenceCreate(BaseModel):
    category_id: Optional[UUID] = None
    crm_contact_id: Optional[UUID] = None
    cooperado_id: Optional[UUID] = None
    description: str
    amount: Decimal
    frequency: str  # DAILY, WEEKLY, MONTHLY, ANNUAL
    first_due_date: datetime
    parcel_total: Optional[int] = None
    payment_method: Optional[PaymentMethod] = PaymentMethod.PIX

class RecurrenceOut(BaseModel):
    id: UUID
    business_id: UUID
    category_id: Optional[UUID]
    crm_contact_id: Optional[UUID]
    cooperado_id: Optional[UUID]
    description: str
    amount: Decimal
    frequency: str
    first_due_date: datetime
    next_due_date: Optional[datetime]
    parcel_total: Optional[int]
    parcel_current: int
