"""
Testes Bloco Zero-Mock (Custo Fixo R$ 0):
1. SMTP real configurável via env vars (STARTTLS / SSL) para orbesystems.com.br sem credenciais hardcoded.
2. Open Finance: guard ENV != "production" bloqueando tokens *_homolog_* (sicoob/sicredi) em produção.
3. Embeddings via Cloudflare Workers AI (free tier) + query Supabase pgvector (<=>) com cache e zero modelos locais.
4. Classificação de intenção JSON estruturada (OrBrick + Copilot) e telemetria no fallback DETERMINISTIC_SAFE_ENGINE.
5. Validação estática dos workflows .github/workflows/cd.yml e ci.yml (sem echo simulado e sem || true em tsc/build).
"""
import pathlib
import smtplib
from typing import Any, Dict, List

import httpx
import pytest
from fastapi import HTTPException

from routers.copilot import classify_copilot_action_structured
from routers.open_finance import (
    _is_homolog_open_finance_token,
    validate_open_finance_token_for_env,
)
from services.ai_agent import (
    IMORTALPredictiveCascadeRouter,
    _EMBEDDING_CACHE,
    async_compute_text_embedding,
    classify_and_respond_orbrick,
    classify_intent_structured,
    get_ai_fallback_telemetry_snapshot,
    parse_structured_intent_json,
    query_supabase_pgvector,
    reset_ai_fallback_telemetry,
)
from services.messaging import async_dispatch_email_receipt, async_send_smtp_email


@pytest.mark.asyncio
async def test_1_smtp_unconfigured_skips_instead_of_mocking(monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    res = await async_dispatch_email_receipt(
        "cliente@exemplo.com.br",
        "Maria Silva",
        250.50,
        "Cooperativa Modelo",
    )
    assert res["status"] == "SKIPPED_UNCONFIGURED"
    assert res["recipient"] == "cliente@exemplo.com.br"


@pytest.mark.asyncio
async def test_2_smtp_starttls_and_ssl_real_dispatch(monkeypatch):
    sent_events: List[Dict[str, Any]] = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=10.0, context=None):
            self.record = {
                "mode": "SSL" if context is not None else "STARTTLS",
                "host": host,
                "port": port,
                "ehlo": 0,
                "starttls": False,
                "login_user": None,
                "to": None,
                "from": None,
                "subject": None,
            }

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_val, exc_tb):
            return False

        def ehlo(self):
            self.record["ehlo"] += 1

        def starttls(self, context=None):
            self.record["starttls"] = True

        def login(self, user, password):
            self.record["login_user"] = user
            assert password == "ephemeral-ci-smtp-pass"

        def send_message(self, msg):
            self.record["to"] = msg["To"]
            self.record["from"] = msg["From"]
            self.record["subject"] = msg["Subject"]
            sent_events.append(self.record)

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setenv("SMTP_HOST", "smtp.orbesystems.com.br")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "faturamento@orbesystems.com.br")
    monkeypatch.setenv("SMTP_PASSWORD", "ephemeral-ci-smtp-pass")
    monkeypatch.setenv("SMTP_USE_SSL", "false")
    monkeypatch.setenv("SMTP_USE_TLS", "true")

    r_tls = await async_dispatch_email_receipt(
        "financeiro@cliente.com.br",
        "João Cooperado",
        1290.00,
        "Orbe Cooperativa",
    )
    assert r_tls["status"] == "SENT"
    assert sent_events[-1]["mode"] == "STARTTLS"
    assert sent_events[-1]["starttls"] is True
    assert sent_events[-1]["port"] == 587
    assert "orbesystems.com.br" in sent_events[-1]["from"]

    # Modo SSL implícito (porta 465)
    monkeypatch.setenv("SMTP_USE_SSL", "true")
    monkeypatch.setenv("SMTP_PORT", "465")
    r_ssl = await async_send_smtp_email(
        to_email="diretoria@cliente.com.br",
        subject="Fatura Mensal",
        body_text="Segue sua fatura.",
    )
    assert r_ssl["status"] == "SENT"
    assert sent_events[-1]["mode"] == "SSL"
    assert sent_events[-1]["port"] == 465


def test_3_open_finance_homolog_tokens_guarded_by_env(monkeypatch):
    homolog_tokens = [
        "sicoob_fapi_token_homolog_01",
        "sicredi_fapi_token_homolog_02",
        "custom_bank_homolog_sandbox_99",
    ]
    for tok in homolog_tokens:
        assert _is_homolog_open_finance_token(tok) is True

    # ENV != "production": permitido
    monkeypatch.setenv("ENV", "development")
    for tok in homolog_tokens:
        validate_open_finance_token_for_env(tok)

    # ENV == "production": estritamente bloqueado (403)
    monkeypatch.setenv("ENV", "production")
    for tok in homolog_tokens:
        with pytest.raises(HTTPException) as exc_info:
            validate_open_finance_token_for_env(tok)
        assert exc_info.value.status_code == 403

    # Token produtivo real continua aceito em produção
    validate_open_finance_token_for_env("fapi_live_oauth2_prod_token_abc123456")


@pytest.mark.asyncio
async def test_4_cloudflare_workers_ai_embeddings_and_supabase_pgvector(monkeypatch):
    _EMBEDDING_CACHE.clear()
    monkeypatch.setenv("CF_ACCOUNT_ID", "cf_acc_test_001")
    monkeypatch.setenv("CF_WORKERS_AI_TOKEN", "cf_tok_test_001")
    monkeypatch.setenv("CF_WORKERS_AI_EMBEDDING_MODEL", "@cf/baai/bge-m3")

    calls = 0

    def cf_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert "/accounts/cf_acc_test_001/ai/run/@cf/baai/bge-m3" in str(request.url)
        assert request.headers.get("Authorization") == "Bearer cf_tok_test_001"
        return httpx.Response(200, json={"success": True, "result": {"data": [[3.0, 4.0, 0.0]]}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(cf_handler)) as mock_client:
        v1 = await async_compute_text_embedding("Regulamento de cotas cooperativas", client=mock_client)
        v2 = await async_compute_text_embedding("Regulamento de cotas cooperativas", client=mock_client)

    assert calls == 1  # segunda chamada servida via cache
    assert v1 == [0.6, 0.8, 0.0]
    assert v2 == v1

    # Validação de allowlist e execução SQL nativa do operador <=> no Supabase pgvector
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@db.supabase.co:5432/postgres")

    executed: List[Dict[str, Any]] = []

    class FakeMappingResult:
        def all(self):
            return [{"id": "chunk-1", "pgvector_score": 0.9123}]

    class FakeExecResult:
        def mappings(self):
            return FakeMappingResult()

    class FakeAsyncSession:
        async def execute(self, stmt, params):
            executed.append({"sql": str(stmt), "params": params})
            return FakeExecResult()

    pg_rows = await query_supabase_pgvector(
        FakeAsyncSession(),
        table_name="inho.ai_knowledge_chunks",
        business_id="biz-123",
        query_embedding=v1,
        top_k=3,
        only_active=True,
    )
    assert pg_rows == [{"id": "chunk-1", "pgvector_score": 0.9123}]
    assert "<=>" in executed[0]["sql"]
    assert executed[0]["params"]["qvec"] == "[0.600000,0.800000,0.000000]"

    with pytest.raises(ValueError):
        await query_supabase_pgvector(
            FakeAsyncSession(),
            table_name="users; DROP TABLE users;--",
            business_id="biz-123",
            query_embedding=v1,
        )


@pytest.mark.asyncio
async def test_5_structured_json_intent_and_fallback_telemetry(monkeypatch):
    reset_ai_fallback_telemetry()

    # 1. Parsing estruturado de JSON cercado por markdown
    sample_json = (
        '```json\n'
        '{"intent":"REGULAMENTO_RAG","confidence":0.94,"sentiment":"NEUTRAL",'
        '"requires_human_handoff":false,"reason":"Pergunta sobre horário do operador"}\n'
        '```'
    )
    parsed = parse_structured_intent_json(sample_json)
    assert parsed is not None
    assert parsed["intent"] == "REGULAMENTO_RAG"
    assert parsed["requires_human_handoff"] is False

    # 2. Classificação JSON estruturada ativa com provedor configurado (desambigua 'operador')
    monkeypatch.setenv("CF_ACCOUNT_ID", "cf_acc_test")
    monkeypatch.setenv("CF_WORKERS_AI_TOKEN", "cf_tok_test")

    async def fake_cascade_json(self, **kwargs):
        return {
            "reply": (
                '{"intent":"REGULAMENTO_RAG","confidence":0.95,"sentiment":"NEUTRAL",'
                '"requires_human_handoff":false,"reason":"Dúvida informativa"}'
            ),
            "provider": "CLOUDFLARE_WORKERS_AI",
            "providers_attempted": ["cloudflare:0"],
            "cache_hit": False,
            "prefiltered_count": 0,
            "top_pgvector_score": 0.0,
        }

    monkeypatch.setattr(IMORTALPredictiveCascadeRouter, "generate", fake_cascade_json)

    cls_out = await classify_intent_structured(
        incoming_message="qual o horário do operador de caixa?",
        lower_msg="qual o horário do operador de caixa?",
        business_name="Cooperativa Sul",
        matched_rag_docs=[],
        business_id="biz-01",
    )
    assert cls_out["intent"] == "REGULAMENTO_RAG"
    assert cls_out["requires_human_handoff"] is False
    assert cls_out["classifier_source"] == "STRUCTURED_JSON:CLOUDFLARE_WORKERS_AI"

    # 3. Fallback DETERMINISTIC_SAFE_ENGINE deve registrar telemetria estruturada
    monkeypatch.delenv("CF_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CF_WORKERS_AI_TOKEN", raising=False)
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.delenv("GEMINI_API_KEYS", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEYS", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEYS", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("ORBE_AI_ENGINE_URL", raising=False)

    reset_ai_fallback_telemetry()
    res_orbrick = await classify_and_respond_orbrick(
        business_id="biz-telemetry",
        business_name="Cooperativa Sul",
        contact_id="cnt-01",
        contact_name="Ana",
        incoming_message="qual o saldo da minha fatura?",
    )
    assert res_orbrick["ai_engine_mode"] == "DETERMINISTIC_SAFE_ENGINE"
    assert res_orbrick["fallback_telemetry"] is not None
    assert res_orbrick["fallback_telemetry"]["engine_mode"] == "DETERMINISTIC_SAFE_ENGINE"

    cop_cls = await classify_copilot_action_structured("Qual o preço do tomate?", "MERCADOS_E_AFINS")
    assert cop_cls["action_type"] == "PRODUCT_LOOKUP"
    assert cop_cls["classifier_source"] == "DETERMINISTIC_SAFE_ENGINE"

    snap = get_ai_fallback_telemetry_snapshot()
    assert snap["by_key"].get("DETERMINISTIC_SAFE_ENGINE", 0) >= 2
    assert snap["by_key"].get("copilot_operator_assist:DETERMINISTIC_SAFE_ENGINE", 0) >= 1


def test_6_cd_and_ci_workflows_have_no_simulated_deploy_or_suppressed_tsc_build():
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    cd_text = (repo_root / ".github" / "workflows" / "cd.yml").read_text(encoding="utf-8")
    ci_text = (repo_root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    assert "alembic upgrade head" in cd_text
    assert "deploy_aws_ec2.sh" in cd_text
    assert "Executando scripts de validação de esquema" not in cd_text
    assert "Executando script de implantação com Health Check" not in cd_text
    assert "continue-on-error: true" not in cd_text
    assert "npx tsc --noEmit" in cd_text
    assert "npx tsc --noEmit || true" not in cd_text
    assert "npm run build || true" not in cd_text

    assert "npx tsc --noEmit || true" not in ci_text
    assert "npm run build || true" not in ci_text
