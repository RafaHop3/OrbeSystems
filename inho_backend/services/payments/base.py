"""Adapters BYOA de provedores de pagamento (Manual 53 v2 / 55)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class ChargeLinkResult:
    provider: str
    checkout_url: str
    external_id: Optional[str] = None
    order_nsu: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PaymentVerificationResult:
    provider: str
    success: bool
    paid: bool
    amount_cents: int = 0
    paid_amount_cents: int = 0
    capture_method: Optional[str] = None
    transaction_nsu: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)


class BasePaymentProvider(ABC):
    provider_name: str = "BASE"

    @abstractmethod
    async def check_account(self) -> Dict[str, Any]:
        """Consulta dados cadastrais/status da conta do lojista no provedor."""
