"""Adapter BYOA InfinitePay Checkout Integrado: POST /links (options + X-Api-Key inchk_) e POST /payment_check."""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional

import httpx
from fastapi import HTTPException

from services.payments.base import BasePaymentProvider, ChargeLinkResult, PaymentVerificationResult

DEFAULT_INFINITEPAY_BASE_URL = "https://api.infinitepay.io/invoices/public/checkout"


def normalize_infinitepay_handle(raw: Optional[str]) -> str:
    clean = re.sub(r"^\$+", "", (raw or "").strip())
    if not clean or not re.fullmatch(r"[A-Za-z0-9._-]{2,80}", clean):
        raise HTTPException(status_code=422, detail="InfiniteTag (handle) inválida.")
    return clean


class InfinitePayProviderAdapter(BasePaymentProvider):
    provider_name = "INFINITEPAY"

    def __init__(
        self,
        handle: str,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.handle = normalize_infinitepay_handle(handle)
        self.api_key = (api_key or "").strip()
        if self.api_key and not self.api_key.startswith("inchk_"):
            raise HTTPException(status_code=422, detail="API Key InfinitePay deve iniciar com 'inchk_'.")
        self.base_url = (base_url or os.environ.get("INFINITEPAY_BASE_URL") or DEFAULT_INFINITEPAY_BASE_URL).rstrip("/")
        self.transport = transport

    def _headers(self) -> Dict[str, str]:
        h = {"Content-Type": "application/json", "User-Agent": "INHO-ERP-OrbeSystems/2.0"}
        if self.api_key:
            h["X-Api-Key"] = self.api_key
        return h

    def _client(self) -> httpx.AsyncClient:
        kw: Dict[str, Any] = {"timeout": 12.0}
        if self.transport is not None:
            kw["transport"] = self.transport
        return httpx.AsyncClient(**kw)

    async def check_account(self) -> Dict[str, Any]:
        return {
            "connected": bool(self.handle),
            "handle": self.handle,
            "has_api_key": bool(self.api_key),
            "account_status": "CONFIGURED_WITH_KEY" if self.api_key else "HANDLE_ONLY",
        }

    async def create_checkout_link(
        self,
        *,
        order_nsu: str,
        amount_cents: int,
        description: str,
        redirect_url: str,
        webhook_url: str,
        valid_until: Optional[str] = None,
        single_payment: bool = True,
        require_delivery_address: bool = False,
        customer: Optional[Dict[str, Any]] = None,
        items: Optional[List[Dict[str, Any]]] = None,
    ) -> ChargeLinkResult:
        if amount_cents <= 0:
            raise HTTPException(status_code=422, detail="Valor da cobrança InfinitePay deve ser positivo.")
        payload: Dict[str, Any] = {
            "handle": self.handle,
            "order_nsu": str(order_nsu),
            "redirect_url": redirect_url,
            "webhook_url": webhook_url,
            "items": items or [{"quantity": 1, "price": int(amount_cents), "description": (description or "Cobrança INHO")[:120]}],
        }
        if customer:
            payload["customer"] = customer
        if self.api_key:
            opts: Dict[str, Any] = {
                "single_payment": bool(single_payment),
                "require_delivery_address": bool(require_delivery_address),
            }
            if valid_until:
                opts["valid_until"] = valid_until
            payload["options"] = opts

        async with self._client() as client:
            r = await client.post(f"{self.base_url}/links", json=payload, headers=self._headers())
        if r.status_code not in (200, 201):
            raise HTTPException(status_code=502, detail=f"InfinitePay /links falhou (HTTP {r.status_code}).")
        body = r.json() or {}
        url = str(body.get("url") or body.get("checkout_url") or "").strip()
        if not url:
            raise HTTPException(status_code=502, detail="InfinitePay não retornou URL de checkout.")
        return ChargeLinkResult(
            provider="INFINITEPAY",
            checkout_url=url,
            external_id=str(body.get("slug") or body.get("id") or "") or None,
            order_nsu=str(order_nsu),
            raw=body,
        )

    async def verify_payment(
        self,
        *,
        order_nsu: str,
        transaction_nsu: str,
        slug: Optional[str] = None,
    ) -> PaymentVerificationResult:
        """Consulta /payment_check usando handle vindo do banco (nunca do webhook externo)."""
        body_req: Dict[str, Any] = {
            "handle": self.handle,
            "order_nsu": str(order_nsu),
            "transaction_nsu": str(transaction_nsu),
        }
        if slug:
            body_req["slug"] = str(slug)
        async with self._client() as client:
            r = await client.post(f"{self.base_url}/payment_check", json=body_req, headers=self._headers())
        if r.status_code != 200:
            return PaymentVerificationResult(provider="INFINITEPAY", success=False, paid=False, raw={"http_status": r.status_code})
        data = r.json() or {}
        amt = int(data.get("amount") or 0)
        paid_amt = int(data.get("paid_amount") if data.get("paid_amount") is not None else amt)
        return PaymentVerificationResult(
            provider="INFINITEPAY",
            success=bool(data.get("success", True)),
            paid=bool(data.get("paid", False)),
            amount_cents=amt,
            paid_amount_cents=paid_amt,
            capture_method=data.get("capture_method"),
            transaction_nsu=str(data.get("transaction_nsu") or transaction_nsu),
            raw=data,
        )
