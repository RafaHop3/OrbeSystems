# Orbe Systems & INHO ERP — Monorepo Oficial

Repositório corporativo unificado contendo dois produtos com isolamento lógico e operacional:

1. **INHO ERP (`inho_backend/` + `inho_frontend/`)** — Plataforma SaaS Multi-Tenant de Gestão Financeira, Cooperativismo, CRM, Contratos, Contabilidade/DRE, PDV (compatível com Stripe Terminal) e Triagem Assistida OrBrick-IA.
2. **Orbe Systems Hub (`backend/` + `frontend/`)** — Portal institucional, SSO Administrativo Central e laboratório técnico de P&D (`orbesystems.com.br`).

---

## Arquitetura Produtiva & Segurança (Manuais 51 a 60)

```text
orbe-systems/
├── inho_backend/    # FastAPI Async (SQLAlchemy + asyncpg) — Core SaaS Multi-Tenant (:8001)
├── inho_frontend/   # Next.js App Router — Portal INHO (inho.orbesystems.com.br)
├── backend/         # FastAPI Sync — Orbe Hub API & Governança SSO (:8000)
├── frontend/        # Next.js App Router — Portal Orbe Systems (www.orbesystems.com.br)
├── whatsapp_bot/    # Microserviço Node.js/Baileys (:3001 loopback + HMAC-SHA256 fail-closed)
└── ec2_compose.yml  # Orquestração Docker Compose de Produção (AWS EC2 + Loopback DB/Redis)
```

### Controles de Segurança Ativos
* **Isolamento Multi-Tenant:** Filtragem estrita por `business_id` e Row-Level Security (RLS) no PostgreSQL (Supabase Pooler `:6543`).
* **Domínios Criptográficos Separados:** Cofre `MultiFernet` AES-256 (`FERNET_KEYS`) 100% desacoplado da assinatura JWT (`SECRET_KEY`), com senhas em `bcrypt`.
* **Sessão & RBAC:** Revogação persistente de tokens em `inho.revoked_tokens`, cookie `HttpOnly` restrito a `Path=/api/v1/auth`, RBAC estrito (`super_admin`, `admin`, `operator`, `viewer` somente-leitura) e suporte a 2FA TOTP (`ENFORCE_ADMIN_MFA`).
* **Webhooks & CORS:** Assinatura HMAC-SHA256 *fail-closed* e CORS restrito exclusivamente aos domínios oficiais `*.orbesystems.com.br`.

---

## Matriz de Módulos: Produção Real vs. Simulado / Beta

| Módulo | Status Atual | Detalhamento Técnico |
| :--- | :---: | :--- |
| **Core ERP (Cadastros, Cooperados, CRM, Contratos, DRE, Auditoria)** | **Produção** | Persistência PostgreSQL real isolada por `business_id` e trilha imutável. |
| **Checkout de Assinaturas & Stripe Terminal (Maquininha)** | **Produção** | Integração real via SDK Stripe Live (`Session.retrieve` server-side e `PaymentIntent`). |
| **Assistente IA & Triagem OrBrick-IA** | **Produção / Beta** | Integração opcional com Google Gemini REST e fallback heurístico local determinístico + busca léxica/trigrama na base do tenant. |
| **OrBrick Predict (`services/orbrick_predict.py`)** | **Produção (CPU-Only)** | Retenção de cooperados/contratos, semáforo e projeção de caixa 30/60/90d ponderada por risco (100% Python determinístico, anti-OOM). |
| **Vertical 5: INHO Tech & Serviços B2B (`/dashboard/tech-services`)** | **Produção** | Contratos MRR, geração de fatura PIX, projetos, chamados com SLA e Termômetro Teto MEI R$ 81k/ano. |
| **NFS-e Nacional (`services/nfse_service.py`)** | **Produção (BYOA `.pfx`)** | Emissão via `pynfse-nacional` usando o certificado A1 `.pfx` do tenant no cofre `MultiFernet` + fail-safe OrBrick sem `.pfx`. |
| **PIX, Boletos & Links (`Asaas` + `InfinitePay` BYOA + `.OFX`/`.CSV`)** | **Produção (BYOA)** | Asaas API v3 (webhook fail-closed idempotente) + InfinitePay (`/links` + `/payment_check`) + importador `.OFX`/`.CSV`. |
| **Rotacionador Multi-Tenant v1 (`services/key_rotator_service.py`)** | **Interno Orbe v1** | Envelope Encryption `AES-256-GCM` + KEK `MultiFernet`, TOTP + OTP e-mail e pipeline `Create -> Sync -> Verify -> Revoke`. |
| **NFS-e / NF-e (`services/nfe_provider.py`)** | **Simulado / Beta** | Emite prévia interna (`SIMULATED_BETA`) sem validade fiscal SEFAZ; requer conector homologado (Focus NFe / eNotas) para emissão fiscal real. |
| **Boletos & PIX Dinâmico (`routers/billing.py`)** | **Simulado / Beta** | Gera payload de demonstração (`SIMULADO_BETA_PIX`) enquanto não houver credencial real de PSP/Banco (`Asaas / Efí / Inter`) configurada no cofre do tenant. |
| **Conectores Open Finance (`routers/open_finance.py`)** | **Sandbox / Beta** | Simulação local de conciliação; integração real requer contrato com agregador participante (Pluggy / Belvo). |

---

## Execução Local e Testes (`inho_backend`)

```powershell
cd inho_backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# Suíte de testes isolada em SQLite efêmero (nunca aponta para banco produtivo)
$env:APP_ENV="test"
$env:DATABASE_URL="sqlite+aiosqlite:///./test_inho.db"
python -m pytest -v tests/ --ignore=tests/test_playwright_automator.py
```
