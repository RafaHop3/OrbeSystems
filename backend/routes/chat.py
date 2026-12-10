import hashlib
import os
import re
import time
from collections import OrderedDict
from typing import Any, Dict, List, Optional

import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from config import settings

router = APIRouter()

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
OLLAMA_DEFAULT_URL = "http://localhost:11434/api/chat"

# ── Deterministic LGPD PII Scrubber (Manual 49 §3.3) ─────────────────────────
_CPF_RE = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
_CNPJ_RE = re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+?55\s*)?(?:\(?\d{2}\)?\s*)?(?:9\d{4}|\d{4})[-\s]?\d{4}\b")
_CARD_RE = re.compile(r"\b\d{13,19}\b")
_CEP_RE = re.compile(r"\b\d{5}-\d{3}\b")
_MONEY_RE = re.compile(r"R\$\s*\d{1,3}(?:\.\d{3})*(?:,\d{2})?|\b\d{1,3}(?:\.\d{3})+,\d{2}\b", re.IGNORECASE)
_SECRET_RE = re.compile(r"\b(inho_[a-f0-9]{16,}|sk-[a-zA-Z0-9]{16,}|Bearer\s+[a-zA-Z0-9_\-\.]+)\b", re.IGNORECASE)

_SEMANTIC_CACHE: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
_MAX_CACHE_ENTRIES = 1500
_CACHE_TTL_SEC = 3600.0


class ChatRequest(BaseModel):
    message: Optional[str] = None
    system_prompt: Optional[str] = None
    context: Optional[Dict[str, Any]] = None
    user_message: Optional[str] = None
    intent: Optional[str] = None
    privacy_mode: Optional[str] = "anonymized"  # "public" | "anonymized" | "strict"


def scrub_pii_lgpd(text: str, mask_financial: bool = True) -> Dict[str, Any]:
    if not text:
        return {"text": "", "pii_detected": False, "redactions": []}
    cleaned = text
    redactions: List[str] = []
    patterns = [
        ("SECRET", _SECRET_RE, "[SECRET_REDACTED]"),
        ("CNPJ", _CNPJ_RE, "[CNPJ_REDACTED_LGPD]"),
        ("CPF", _CPF_RE, "[CPF_REDACTED_LGPD]"),
        ("EMAIL", _EMAIL_RE, "[EMAIL_REDACTED_LGPD]"),
        ("CARD_OR_ACCOUNT", _CARD_RE, "[ACCOUNT_REDACTED_LGPD]"),
        ("CEP", _CEP_RE, "[CEP_REDACTED_LGPD]"),
        ("PHONE", _PHONE_RE, "[PHONE_REDACTED_LGPD]"),
    ]
    if mask_financial:
        patterns.append(("FINANCIAL_VALUE", _MONEY_RE, "[AMOUNT_REDACTED_LGPD]"))

    for label, rgx, repl in patterns:
        if rgx.search(cleaned):
            redactions.append(label)
            cleaned = rgx.sub(repl, cleaned)

    return {
        "text": cleaned,
        "pii_detected": len(redactions) > 0,
        "redactions": redactions,
    }


def _cache_lookup(tenant_id: str, clean_query: str) -> Optional[Dict[str, Any]]:
    norm = " ".join(sorted(set(re.findall(r"[a-z0-9à-ÿ]{3,}", clean_query.lower()))))
    if not norm:
        return None
    key = hashlib.sha256(f"{tenant_id}::{norm}".encode("utf-8")).hexdigest()
    item = _SEMANTIC_CACHE.get(key)
    if not item:
        return None
    if time.time() > item["expires_at"]:
        _SEMANTIC_CACHE.pop(key, None)
        return None
    _SEMANTIC_CACHE.move_to_end(key)
    return item


def _cache_store(tenant_id: str, clean_query: str, reply: str, provider: str) -> None:
    norm = " ".join(sorted(set(re.findall(r"[a-z0-9à-ÿ]{3,}", clean_query.lower()))))
    if not norm or not reply:
        return
    key = hashlib.sha256(f"{tenant_id}::{norm}".encode("utf-8")).hexdigest()
    if key not in _SEMANTIC_CACHE and len(_SEMANTIC_CACHE) >= _MAX_CACHE_ENTRIES:
        _SEMANTIC_CACHE.popitem(last=False)
    _SEMANTIC_CACHE[key] = {
        "reply": reply,
        "provider": provider,
        "expires_at": time.time() + _CACHE_TTL_SEC,
    }


def _build_orbrick_rag_prompt(req: ChatRequest, strict_external_scrub: bool = False) -> tuple[str, str]:
    """
    Constrói o System Prompt e User Prompt para o Orbe Core Brain (Hub-and-Spoke),
    isolando o conhecimento RAG por `tenant_id` e aplicando anonimização LGPD estrita
    sempre que o destino for rota gratuita pública (`strict_external_scrub=True`).
    """
    base_sys = req.system_prompt or (
        "Você é o Orbe Core Brain (assistente oficial OrBrick-IA da Orbe Systems). "
        "Processe apenas raciocínio textual e regras do tenant sem jamais executar escrita direta no banco. "
        "Responda de forma profissional, empática, clara e objetiva em português do Brasil."
    )
    raw_user = (req.user_message or req.message or "").strip()
    user_msg = scrub_pii_lgpd(raw_user, mask_financial=strict_external_scrub)["text"]
    ctx = req.context or {}
    if not ctx:
        return scrub_pii_lgpd(base_sys, mask_financial=strict_external_scrub)["text"], user_msg

    inst_name = ctx.get("institution_name") or "Instituição"
    first_name = "Associado(a)" if strict_external_scrub else (ctx.get("contact_first_name") or "Cliente")
    churn_risk = ctx.get("churn_risk_level") or "LOW"
    cbm_summary = ctx.get("cbm_predictive_summary") or ""
    invoices = ctx.get("open_invoices_summary") or []
    rag_docs = ctx.get("tenant_rag_docs") or []
    recent_history = ctx.get("recent_history") or []

    rag_block = ""
    if rag_docs:
        chunks_txt = "\n".join(
            f"- [{d.get('category', 'REGULAMENTO')}] {d.get('title', 'Norma')}: "
            f"{scrub_pii_lgpd(str(d.get('content', '')), mask_financial=strict_external_scrub)['text']}"
            for d in rag_docs[:4]
        )
        rag_block = (
            f"\n\n--- BASE DE CONHECIMENTO RAG EXCLUSIVA ({inst_name.upper()}) ---\n"
            f"{chunks_txt}\n"
            f"--- FIM DO REGULAMENTO DO CONTRATANTE ---"
        )

    if strict_external_scrub:
        inv_block = f"\n\n--- RESUMO OPERACIONAL ANONIMIZADO ---\nTítulos em aberto: {len(invoices)}."
    elif invoices:
        inv_lines = "\n".join(
            f"- Fatura #{i.get('invoice_ref')}: R$ {float(i.get('amount', 0)):.2f} | Vencimento: {i.get('due_date')} | Status: {i.get('status')}"
            for i in invoices[:5]
        )
        inv_block = f"\n\n--- FATURAS EM ABERTO DO CLIENTE ---\n{inv_lines}"
    else:
        inv_block = "\n\n--- FATURAS EM ABERTO DO CLIENTE ---\nNenhuma fatura pendente no momento."

    history_block = ""
    if recent_history:
        h_lines = "\n".join(
            f"{h.get('role', 'user')}: {scrub_pii_lgpd(str(h.get('content', '')), mask_financial=strict_external_scrub)['text']}"
            for h in recent_history[-6:]
        )
        history_block = f"\n\n--- HISTÓRICO RECENTE ---\n{h_lines}"

    predictive_tone = (
        "ATENÇÃO PREDITIVA CBM: Cliente em zona de atenção de retenção. Adote tom acolhedor dentro do regulamento."
        if churn_risk in ("HIGH", "CRITICAL")
        else "Cliente com saúde comportamental estável. Mantenha atendimento ágil, cordial e resolutivo."
    )

    full_sys = (
        f"{base_sys}\n"
        f"Instituição Contratante: {inst_name}\n"
        f"Atendimento: {first_name} | Perfil CBM: {churn_risk} {cbm_summary}\n"
        f"Diretriz: {predictive_tone}"
        f"{rag_block}"
        f"{inv_block}"
        f"{history_block}"
    )
    return full_sys, user_msg


def _synthesize_orbe_rag_predictive_reply(req: ChatRequest) -> Optional[str]:
    """
    Síntese RAG Preditiva Autônoma da Orbe Systems (Fallback Determinístico Zero Latência).
    """
    ctx = req.context or {}
    rag_docs = ctx.get("tenant_rag_docs") or []
    if not rag_docs:
        return None

    inst_name = ctx.get("institution_name") or "nossa instituição"
    first_name = ctx.get("contact_first_name") or "Cooperado(a)"
    churn_risk = ctx.get("churn_risk_level") or "LOW"
    invoices = ctx.get("open_invoices_summary") or []
    top_doc = rag_docs[0]
    doc_title = top_doc.get("title", "Regulamento Oficial")
    doc_content = (top_doc.get("content") or "").strip()

    retention_note = ""
    if churn_risk in ("HIGH", "CRITICAL"):
        retention_note = (
            "\n\n💡 *Atendimento Prioritário CBM:* Identificamos seu perfil especial em nossa base e "
            "temos condições diferenciadas de acompanhamento caso precise de suporte personalizado."
        )

    inv_note = ""
    if invoices and req.intent in ("SEGUNDA_VIA_PIX", "DUVIDA_FATURA", "NEGOCIACAO_PRAZO"):
        inv = invoices[0]
        amt = float(inv.get("amount", 0.0))
        amt_str = f"R$ {amt:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        due_str = str(inv.get("due_date", ""))[:10]
        pix_code = inv.get("pix_code")
        inv_note = f"\n\n📄 *Resumo Financeiro Atual:* Consta título de *{amt_str}* (vencimento {due_str})."
        if pix_code and req.intent == "SEGUNDA_VIA_PIX":
            inv_note += f"\nChave/Código PIX Copia e Cola:\n*{pix_code}*"

    return (
        f"Olá, {first_name}! Conforme a diretriz oficial de *{inst_name}* "
        f"(*{doc_title}*):\n\n"
        f"{doc_content}"
        f"{inv_note}"
        f"{retention_note}"
    )


@router.post("/chat")
async def chat_with_ai(request: ChatRequest):
    raw_msg = (request.user_message or request.message or "").strip()
    if not raw_msg:
        raise HTTPException(status_code=400, detail="Mensagem vazia.")

    ctx = request.context or {}
    tenant_id = str(ctx.get("tenant_id") or "public_orbe")
    privacy_mode = (request.privacy_mode or ctx.get("privacy_mode") or "anonymized").strip().lower()

    pii_scan = scrub_pii_lgpd(raw_msg, mask_financial=True)
    cached = _cache_lookup(tenant_id, pii_scan["text"])
    if cached:
        return {
            "reply": cached["reply"],
            "provider": f"{cached['provider']}_SEMANTIC_CACHE",
            "cache_hit": True,
            "pii_scrubbed": True,
            "redactions": pii_scan["redactions"],
        }

    sys_prompt, clean_user = _build_orbrick_rag_prompt(request, strict_external_scrub=False)
    strict_sys, strict_user = _build_orbrick_rag_prompt(request, strict_external_scrub=True)

    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    cf_account = os.environ.get("CF_ACCOUNT_ID", "").strip()
    cf_token = os.environ.get("CF_API_TOKEN", "").strip()
    gemini_key = (getattr(settings, "GEMINI_API_KEY", "") or os.environ.get("GEMINI_API_KEY", "")).strip()
    ollama_url = os.environ.get("OLLAMA_BASE_URL", "").strip()

    # 1. Tier 1 — Groq Free Open-Weight Cascade (openai/gpt-oss-120b / qwen3)
    if groq_key and privacy_mode != "strict":
        groq_model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b").strip()
        try:
            resp = requests.post(
                GROQ_CHAT_URL,
                headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                json={
                    "model": groq_model,
                    "messages": [
                        {"role": "system", "content": strict_sys},
                        {"role": "user", "content": strict_user},
                    ],
                    "max_tokens": 400,
                    "temperature": 0.3,
                },
                timeout=6,
            )
            if resp.status_code == 200:
                text_out = (resp.json().get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
                if text_out:
                    _cache_store(tenant_id, pii_scan["text"], text_out, "ORBE_GROQ_OPENWEIGHT")
                    return {
                        "reply": text_out,
                        "provider": "ORBE_GROQ_OPENWEIGHT",
                        "cache_hit": False,
                        "pii_scrubbed": True,
                        "redactions": pii_scan["redactions"],
                    }
        except Exception as e:
            print(f"[Orbe Core Brain] Groq skip: {e}")

    # 2. Tier 2 — Cloudflare Workers AI (@cf/openai/gpt-oss-120b)
    if cf_account and cf_token and privacy_mode != "strict":
        cf_model = os.environ.get("CF_AI_MODEL", "@cf/openai/gpt-oss-120b").strip()
        cf_url = f"https://api.cloudflare.com/client/v4/accounts/{cf_account}/ai/run/{cf_model}"
        try:
            resp = requests.post(
                cf_url,
                headers={"Authorization": f"Bearer {cf_token}", "Content-Type": "application/json"},
                json={
                    "messages": [
                        {"role": "system", "content": strict_sys},
                        {"role": "user", "content": strict_user},
                    ],
                },
                timeout=6,
            )
            if resp.status_code == 200:
                res_obj = resp.json().get("result") or {}
                text_out = (res_obj.get("response") or "").strip()
                if text_out:
                    _cache_store(tenant_id, pii_scan["text"], text_out, "ORBE_CF_WORKERS_AI")
                    return {
                        "reply": text_out,
                        "provider": "ORBE_CF_WORKERS_AI",
                        "cache_hit": False,
                        "pii_scrubbed": True,
                        "redactions": pii_scan["redactions"],
                    }
        except Exception as e:
            print(f"[Orbe Core Brain] Cloudflare Workers AI skip: {e}")

    # 3. Tier 3 — Google Gemini Flash Free (BLOQUEADO para privacy_mode=='strict'; recebe SOMENTE payload anonimizado sem PII!)
    if gemini_key and privacy_mode != "strict":
        try:
            gemini_model = getattr(settings, "GEMINI_MODEL", "gemini-2.5-flash") or "gemini-2.5-flash"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{gemini_model}:generateContent?key={gemini_key}"
            resp = requests.post(
                url,
                json={
                    "system_instruction": {"parts": [{"text": strict_sys}]},
                    "contents": [{"role": "user", "parts": [{"text": strict_user}]}],
                    "generationConfig": {"temperature": 0.35, "maxOutputTokens": 380},
                },
                timeout=6,
            )
            if resp.status_code == 200:
                data = resp.json()
                text_out = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                    .strip()
                )
                if text_out:
                    _cache_store(tenant_id, pii_scan["text"], text_out, "ORBE_GEMINI_ANONYMIZED_LLM")
                    return {
                        "reply": text_out,
                        "provider": "ORBE_GEMINI_ANONYMIZED_LLM",
                        "cache_hit": False,
                        "pii_scrubbed": True,
                        "redactions": pii_scan["redactions"],
                    }
        except Exception as e:
            print(f"[Orbe Core Brain] Gemini skip: {e}")

    # 4. Tier 4 — Ollama Local Privado (Gemma 4 26B A4B / Qwen3 — Seguro para privacy_mode=='strict')
    if ollama_url:
        ollama_model = os.environ.get("OLLAMA_MODEL", "gemma4:e4b").strip()
        target_ollama = ollama_url if ollama_url.endswith("/api/chat") else f"{ollama_url.rstrip('/')}/api/chat"
        try:
            resp = requests.post(
                target_ollama,
                json={
                    "model": ollama_model,
                    "stream": False,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": clean_user},
                    ],
                },
                timeout=8,
            )
            if resp.status_code == 200:
                text_out = ((resp.json().get("message") or {}).get("content") or "").strip()
                if text_out:
                    _cache_store(tenant_id, pii_scan["text"], text_out, "ORBE_OLLAMA_LOCAL_PRIVATE")
                    return {
                        "reply": text_out,
                        "provider": "ORBE_OLLAMA_LOCAL_PRIVATE",
                        "cache_hit": False,
                        "pii_scrubbed": True,
                        "redactions": pii_scan["redactions"],
                    }
        except Exception as e:
            print(f"[Orbe Core Brain] Ollama local skip: {e}")

    # 5. Tier 5 — Motor Autônomo de Síntese RAG Preditiva da Orbe Systems (Zero Latência)
    rag_synthesized = _synthesize_orbe_rag_predictive_reply(request)
    if rag_synthesized:
        return {
            "reply": rag_synthesized,
            "provider": "ORBE_RAG_PREDICTIVE_ENGINE",
            "cache_hit": False,
            "pii_scrubbed": True,
            "redactions": pii_scan["redactions"],
        }

    return {
        "reply": "",
        "provider": "ORBE_FALLBACK_DELEGATED",
        "cache_hit": False,
        "pii_scrubbed": True,
        "redactions": pii_scan["redactions"],
    }
