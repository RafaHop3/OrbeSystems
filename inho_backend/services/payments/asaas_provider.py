"""Adapter BYOA Asaas v3: commercialInfo, status e provisionamento de webhook PAYMENT_CONFIRMED."""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

import httpx
from fastapi import HTTPException

from core.config import settings
from services.payments.base import BasePaymentProvider

DEFAULT_ASAAS_EVENTS: List[str] = [
    "PAYMENT_CREATED",
    "PAYMENT_CONFIRMED",
    "PAYMENT_RECEIVED",
    "PAYMENT_OVERDUE",
    "PAYMENT_REFUNDED",
]


class AsaasProviderAdapter(BasePaymentProvider):
    provider_name = "ASAAS"

    def __init__(
        self,
        api_key: str,
        *,
        base_url: Optional[str] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.api_key = (api_key or "").strip().replace("$$aact", "$aact")
        self.base_url = (base_url or os.environ.get("ASAAS_BASE_URL") or settings.ASAAS_BASE_URL).rstrip("/")
        self.transport = transport

    def _headers(self) -> Dict[str, str]:
        if not self.api_key:
            raise HTTPException(status_code=400, detail="API Key do Asaas não informada.")
        return {
            "access_token": self.api_key,
            "Content-Type": "application/json",
            "User-Agent": "INHO-ERP-OrbeSystems/2.0",
        }

    def _client(self) -> httpx.AsyncClient:
        kw: Dict[str, Any] = {"timeout": 12.0}
        if self.transport is not None:
            kw["transport"] = self.transport
        return httpx.AsyncClient(**kw)

    async def check_account(self) -> Dict[str, Any]:
        async with self._client() as client:
            info_r = await client.get(f"{self.base_url}/myAccount/commercialInfo/", headers=self._headers())
            if info_r.status_code != 200:
                raise HTTPException(status_code=400, detail=f"Asaas commercialInfo falhou (HTTP {info_r.status_code}).")
            status_r = await client.get(f"{self.base_url}/myAccount/status/", headers=self._headers())
            st_body = status_r.json() if status_r.status_code == 200 else {}
        info = info_r.json() or {}
        return {
            "connected": True,
            "commercial_name": info.get("companyName") or info.get("name"),
            "cpf_cnpj": info.get("cpfCnpj"),
            "email": info.get("email"),
            "account_status": st_body.get("general") or st_body.get("commercialInfo") or "APPROVED",
            "status_detail": st_body,
        }

    async def ensure_webhook(
        self,
        *,
        webhook_url: str,
        auth_token: str,
        email: str,
        webhook_id: Optional[str] = None,
        events: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        ev_list = list(events or DEFAULT_ASAAS_EVENTS)
        if "PAYMENT_CONFIRMED" not in ev_list:
            ev_list.append("PAYMENT_CONFIRMED")
        payload = {
            "name": "INHO ERP BYOA Webhook",
            "url": webhook_url,
            "email": email,
            "enabled": True,
            "interrupted": False,
            "apiVersion": 3,
            "authToken": auth_token,
            "sendType": "SEQUENTIALLY",
            "events": ev_list,
        }
        async with self._client() as client:
            if webhook_id:
                r = await client.put(f"{self.base_url}/webhooks/{webhook_id}", json=payload, headers=self._headers())
            else:
                r = await client.post(f"{self.base_url}/webhooks", json=payload, headers=self._headers())
        if r.status_code not in (200, 201):
            raise HTTPException(status_code=502, detail=f"Falha ao registrar webhook no Asaas (HTTP {r.status_code}).")
        body = r.json() or {}
        return {"id": body.get("id"), "enabled": body.get("enabled", True), "events": body.get("events", ev_list)}
