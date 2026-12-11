"""
INHO – Serviço de Emissão Automática de NFS-e Nacional (Onda 2 — Custo R$ 0)
Integração direta via `pynfse-nacional` + Certificado A1 (.pfx) do próprio cliente no Cofre MultiFernet:
- Trava idempotente `SELECT ... FOR UPDATE` por `billing_invoice_id`;
- Alocação monotônica e única de DPS por `(business_id, dps_serie, dps_number)`;
- Recuperação automática em caso de timeout/duplicidade SEFIN (`recover_nfse_by_dps`);
- Download do XML/DANFSe e envio deduplicado no OrBrick WhatsApp.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import re
import tempfile
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Callable, Optional

import httpx
from cryptography.hazmat.primitives.serialization import pkcs12
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.idempotency import claim_orbrick_dispatch_once
from core.security import decrypt_secret, encrypt_secret
from models.models import (
    BillingInvoice,
    Business,
    FiscalVault,
    NFSeEmission,
    OmnichannelLog,
    OmnichannelStatus,
)
from services.messaging import format_whatsapp_phone

logger = logging.getLogger("inho.nfse")


def _digits_only(val: Optional[str]) -> str:
    return re.sub(r"\D", "", val or "")


def inspect_and_validate_pfx(pfx_bytes: bytes, password: str) -> dict:
    """
    Valida o arquivo .pfx/.p12 ICP-Brasil A1 e sua senha em memória,
    extraindo titular (CN), serial e validade sem gravar nada em disco.
    """
    if not pfx_bytes:
        raise ValueError("Arquivo de certificado .pfx vazio.")
    if password is None:
        raise ValueError("A senha do certificado A1 é obrigatória.")

    try:
        private_key, cert, _additional = pkcs12.load_key_and_certificates(
            pfx_bytes,
            password.encode("utf-8") if password else None,
        )
    except Exception as exc:
        raise ValueError(f"Não foi possível abrir o certificado .pfx (verifique a senha informada): {exc}") from exc

    if private_key is None or cert is None:
        raise ValueError("O arquivo .pfx não contém chave privada e certificado X.509 válidos.")

    expires_at = getattr(cert, "not_valid_after_utc", None)
    if expires_at is None:
        naive_exp = cert.not_valid_after
        expires_at = naive_exp.replace(tzinfo=timezone.utc)

    if expires_at < datetime.now(timezone.utc):
        raise ValueError(f"Certificado A1 expirado em {expires_at.strftime('%d/%m/%Y')}.")

    subject_str = cert.subject.rfc4514_string()
    serial_hex = format(cert.serial_number, "X")

    return {
        "subject": subject_str[:255],
        "serial": serial_hex[:120],
        "expires_at": expires_at,
    }


async def upsert_fiscal_vault_certificate(
    db: AsyncSession,
    *,
    business_id: str,
    pfx_bytes: Optional[bytes] = None,
    pfx_password: Optional[str] = None,
    nfse_environment: str = "producao",
    tax_regime: str = "simples_nacional",
    op_simp_nac: Optional[int] = None,
    c_tributacao_municipio: Optional[str] = None,
    aliquota_simples: Optional[Decimal] = None,
    address_dict: Optional[dict] = None,
) -> FiscalVault:
    """Salva/atualiza certificado .pfx + senha criptografados com MultiFernet no cofre do tenant."""
    vault = (
        await db.execute(select(FiscalVault).where(FiscalVault.business_id == str(business_id)))
    ).scalar_one_or_none()

    if vault is None:
        vault = FiscalVault(
            business_id=str(business_id),
            nfse_environment=(nfse_environment or "producao").strip().lower(),
            tax_regime=(tax_regime or "simples_nacional").strip().lower(),
        )
        db.add(vault)

    if pfx_bytes is not None:
        meta = inspect_and_validate_pfx(pfx_bytes, pfx_password or "")
        pfx_b64 = base64.b64encode(pfx_bytes).decode("ascii")
        vault.pfx_encrypted = encrypt_secret(pfx_b64)
        vault.pfx_password_encrypted = encrypt_secret(pfx_password or "")
        vault.cert_subject = meta["subject"]
        vault.cert_serial = meta["serial"]
        vault.cert_expires_at = meta["expires_at"]

    if nfse_environment:
        vault.nfse_environment = nfse_environment.strip().lower()
    if tax_regime:
        vault.tax_regime = tax_regime.strip().lower()
    if op_simp_nac is not None:
        vault.op_simp_nac = op_simp_nac
    if c_tributacao_municipio is not None:
        vault.c_tributacao_municipio = c_tributacao_municipio.strip() or None
    if aliquota_simples is not None:
        vault.aliquota_simples = aliquota_simples
    if address_dict is not None:
        vault.address_json = json.dumps(address_dict, ensure_ascii=False)

    await db.flush()
    return vault


def _build_dps_object(
    *,
    business: Business,
    vault: FiscalVault,
    invoice: BillingInvoice,
    dps_serie: str,
    dps_number: int,
):
    """Constrói o objeto DPS validado do `pynfse_nacional` (v0.9.5)."""
    from pynfse_nacional import DPS, Endereco, Prestador, Servico, Tomador

    cnpj_prestador = _digits_only(business.cnpj)
    if len(cnpj_prestador) != 14:
        raise ValueError("CNPJ da empresa prestadora ausente ou inválido (14 dígitos necessários para NFS-e Nacional).")

    addr_raw = {}
    if vault.address_json:
        try:
            addr_raw = json.loads(vault.address_json) or {}
        except Exception:
            addr_raw = {}

    ibge_code = _digits_only(
        addr_raw.get("codigo_municipio")
        or getattr(business, "ibge_municipality_code", None)
        or "4314902"  # fallback Porto Alegre/RS caso não informado no endereço
    )
    if len(ibge_code) != 7:
        ibge_code = ibge_code.ljust(7, "0")[:7]

    cep_digits = _digits_only(addr_raw.get("cep") or "90010000")
    if len(cep_digits) != 8:
        cep_digits = cep_digits.ljust(8, "0")[:8]

    prestador_endereco = Endereco(
        logradouro=(addr_raw.get("logradouro") or "Sede Administrativa")[:125],
        numero=(addr_raw.get("numero") or "SN")[:15],
        complemento=(addr_raw.get("complemento") or None),
        bairro=(addr_raw.get("bairro") or "Centro")[:60],
        codigo_municipio=ibge_code,
        uf=(addr_raw.get("uf") or "RS")[:2].upper(),
        cep=cep_digits,
    )

    prestador = Prestador(
        cnpj=cnpj_prestador,
        inscricao_municipal=_digits_only(business.municipal_registration) or None,
        razao_social=(business.name or "Empresa Prestadora")[:150],
        endereco=prestador_endereco,
    )

    doc_tomador = _digits_only(invoice.customer_doc)
    tomador_kwargs: dict[str, Any] = {
        "razao_social": (invoice.customer_name or "Cliente Tomador")[:150],
    }
    if len(doc_tomador) == 11:
        tomador_kwargs["cpf"] = doc_tomador
    elif len(doc_tomador) == 14:
        tomador_kwargs["cnpj"] = doc_tomador
    else:
        raise ValueError(
            "CPF (11 dígitos) ou CNPJ (14 dígitos) do cliente tomador é obrigatório para emitir NFS-e Nacional."
        )
    if invoice.customer_email:
        tomador_kwargs["email"] = invoice.customer_email.strip()
    tomador = Tomador(**tomador_kwargs)

    raw_code = _digits_only(getattr(business, "nfse_service_code", None) or "010501")
    codigo_lc116 = raw_code[:6].ljust(6, "0") if raw_code else "010501"
    gross_amount = Decimal(str(invoice.amount or "0.00")).quantize(Decimal("0.01"))

    servico_kwargs: dict[str, Any] = {
        "codigo_lc116": codigo_lc116,
        "discriminacao": (invoice.description or f"Prestação de serviços - Fatura {str(invoice.id)[:8]}")[:2000],
        "valor_servicos": gross_amount,
    }
    if vault.c_tributacao_municipio:
        servico_kwargs["codigo_tributacao_municipal"] = vault.c_tributacao_municipio
    if vault.aliquota_simples is not None:
        servico_kwargs["aliquota_simples"] = Decimal(str(vault.aliquota_simples))

    servico = Servico(**servico_kwargs)

    comp_dt = invoice.data_competencia or invoice.due_date or datetime.now(timezone.utc)
    competencia_str = comp_dt.strftime("%Y-%m")
    regime = (vault.tax_regime or "simples_nacional").strip().lower()
    if regime not in ("simples_nacional", "mei", "lucro_presumido", "lucro_real", "regime_normal"):
        regime = "simples_nacional"

    dps_kwargs: dict[str, Any] = {
        "serie": str(dps_serie or "900"),
        "numero": int(dps_number),
        "competencia": competencia_str,
        "data_emissao": datetime.now(timezone.utc),
        "prestador": prestador,
        "tomador": tomador,
        "servico": servico,
        "regime_tributario": regime,
        "incentivador_cultural": False,
    }
    if vault.op_simp_nac is not None:
        dps_kwargs["op_simp_nac"] = int(vault.op_simp_nac)

    return DPS(**dps_kwargs)


def _execute_sefin_submission_sync(
    *,
    pfx_bytes: bytes,
    pfx_password: str,
    ambiente: str,
    dps: Any,
    client_factory: Optional[Callable[..., Any]] = None,
) -> dict:
    """
    Executa a transmissão mTLS síncrona para a SEFIN Nacional usando arquivo temporário
    efêmero com wipe garantido no bloco `finally`.
    """
    from pynfse_nacional import NFSeClient

    tmp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(prefix="inho_a1_", suffix=".pfx", delete=False) as tmp:
            tmp.write(pfx_bytes)
            tmp.flush()
            tmp_path = tmp.name
        try:
            os.chmod(tmp_path, 0o600)
        except Exception:
            pass

        factory = client_factory or NFSeClient
        client = factory(
            cert_path=tmp_path,
            cert_password=pfx_password,
            ambiente=("producao" if ambiente == "producao" else "homologacao"),
        )

        resp = client.submit_dps(dps)
        if getattr(resp, "success", False):
            chave = getattr(resp, "chave_acesso", None)
            nfse_num = getattr(resp, "nfse_number", None)
            xml_nfse = getattr(resp, "xml_nfse", None)
            danfse_b64: Optional[str] = None
            if chave and hasattr(client, "download_danfse"):
                try:
                    pdf_bytes = client.download_danfse(chave)
                    if pdf_bytes:
                        danfse_b64 = base64.b64encode(pdf_bytes).decode("ascii")
                except Exception as pdf_exc:
                    logger.warning(f"[NFSe] DANFSe PDF indisponível no momento para {chave}: {pdf_exc}")
            return {
                "success": True,
                "chave_acesso": chave,
                "nfse_number": str(nfse_num) if nfse_num is not None else None,
                "xml_nfse": xml_nfse,
                "danfse_pdf_b64": danfse_b64,
                "dps_id": getattr(dps, "id_dps", None),
            }

        err_code = str(getattr(resp, "error_code", "") or "")
        err_msg = str(getattr(resp, "error_message", "") or "Erro SEFIN Nacional")
        # Recuperação idempotente caso o DPS já tenha sido autorizado na SEFIN (e0014 / duplicidade)
        if ("e0014" in err_code.lower() or "duplic" in err_msg.lower()) and getattr(dps, "id_dps", None):
            if hasattr(client, "recover_nfse_by_dps"):
                outcome = client.recover_nfse_by_dps(dps.id_dps)
                if getattr(outcome, "status", "") == "success" and getattr(outcome, "result", None):
                    res = outcome.result
                    chave = getattr(res, "chave_acesso", None)
                    return {
                        "success": True,
                        "chave_acesso": chave,
                        "nfse_number": str(getattr(res, "nfse_number", "") or ""),
                        "xml_nfse": getattr(res, "xml_nfse", None),
                        "danfse_pdf_b64": None,
                        "dps_id": getattr(dps, "id_dps", None),
                    }

        return {
            "success": False,
            "error_code": err_code or "SEFIN_REJECTED",
            "error_message": err_msg,
            "dps_id": getattr(dps, "id_dps", None),
        }
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


async def _dispatch_nfse_via_orbrick(
    db: AsyncSession,
    *,
    business: Business,
    invoice: BillingInvoice,
    emission: NFSeEmission,
) -> bool:
    """Envia confirmação e dados da NFS-e emitida via OrBrick WhatsApp com deduplicação estrita."""
    raw_phone = (invoice.customer_phone or os.environ.get("ORBE_DEFAULT_WHATSAPP", "")).strip()
    clean_phone = format_whatsapp_phone(raw_phone)
    if not clean_phone:
        return False

    dedup_key = f"nfse_issued:{invoice.id}:{emission.chave_acesso or emission.dps_number}"
    should_send = await claim_orbrick_dispatch_once(db, dedup_key, business_id=str(business.id))
    if not should_send:
        return False

    amt_fmt = f"R$ {float(invoice.amount):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    msg_text = (
        f"🧾 *NFS-e EMITIDA AUTOMATICAMENTE - {business.name}*\n"
        f"Olá, *{invoice.customer_name}*! Sua Nota Fiscal de Serviço referente a *{amt_fmt}* foi autorizada.\n"
        f"• Nº NFS-e: `{emission.nfse_number or emission.dps_number}`\n"
        f"• Chave de Acesso: `{emission.chave_acesso or 'Processada'}`"
    )

    if business.user_id:
        db.add(
            OmnichannelLog(
                business_id=business.id,
                sender_id=business.user_id,
                channel="WHATSAPP",
                recipient=clean_phone,
                message_content=msg_text,
                status=OmnichannelStatus.SENT.value,
            )
        )

    baileys_url = os.environ.get("BAILEYS_INTERNAL_URL", "http://127.0.0.1:3001/send")
    try:
        async with httpx.AsyncClient(timeout=4.0) as http_client:
            await http_client.post(baileys_url, json={"phone": clean_phone, "message": msg_text})
    except Exception as exc:
        logger.warning(f"[NFSe->OrBrick] Bot WhatsApp offline ou indisponível no momento: {exc}")

    return True


async def emit_nfse_for_invoice(
    db: AsyncSession,
    billing_invoice_id: str,
    *,
    business_id: Optional[str] = None,
    dispatch_orbrick: bool = True,
    client_factory: Optional[Callable[..., Any]] = None,
) -> dict:
    """
    Emite NFS-e Nacional de forma 100% idempotente para `billing_invoice_id`:
    1. Trava a fatura com `SELECT ... FOR UPDATE` (Postgres);
    2. Se já existir `NFSeEmission` com status `ISSUED`, retorna imediatamente (`idempotent_replay=True`);
    3. Aloca DPS único por `(business_id, dps_serie)` sob lock em `Business`;
    4. Descriptografa `.pfx` + senha via MultiFernet, transmite via `pynfse-nacional` e notifica no OrBrick.
    """
    is_sqlite = os.environ.get("DATABASE_URL", "").startswith("sqlite")
    if not is_sqlite:
        await db.execute(text("SET LOCAL lock_timeout = '5s'"))

    inv_stmt = select(BillingInvoice).where(BillingInvoice.id == str(billing_invoice_id))
    if business_id:
        inv_stmt = inv_stmt.where(BillingInvoice.business_id == str(business_id))
    if not is_sqlite:
        inv_stmt = inv_stmt.with_for_update()

    invoice = (await db.execute(inv_stmt)).scalar_one_or_none()
    if invoice is None:
        raise HTTPException(status_code=404, detail="Fatura não encontrada para emissão de NFS-e.")

    # 1. Verifica emissão já existente para esta fatura (nunca emite nota duplicada!)
    existing_stmt = select(NFSeEmission).where(NFSeEmission.billing_invoice_id == str(invoice.id))
    if not is_sqlite:
        existing_stmt = existing_stmt.with_for_update()
    existing_emission = (await db.execute(existing_stmt)).scalar_one_or_none()

    if existing_emission and existing_emission.status == "ISSUED":
        return {
            "status": "ISSUED",
            "idempotent_replay": True,
            "emission_id": str(existing_emission.id),
            "billing_invoice_id": str(invoice.id),
            "dps_serie": existing_emission.dps_serie,
            "dps_number": existing_emission.dps_number,
            "nfse_number": existing_emission.nfse_number,
            "chave_acesso": existing_emission.chave_acesso,
            "orbrick_dispatched": bool(existing_emission.orbrick_dispatched),
        }

    # 2. Carrega Business sob lock para alocação monotônica de DPS
    biz_stmt = select(Business).where(Business.id == invoice.business_id)
    if not is_sqlite:
        biz_stmt = biz_stmt.with_for_update()
    business = (await db.execute(biz_stmt)).scalar_one_or_none()
    if business is None:
        raise HTTPException(status_code=404, detail="Empresa prestadora não encontrada.")

    vault = (
        await db.execute(
            select(FiscalVault).where(
                FiscalVault.business_id == str(business.id),
                FiscalVault.is_active == True,  # noqa: E712
            )
        )
    ).scalar_one_or_none()

    if vault is None or not vault.pfx_encrypted:
        raise HTTPException(
            status_code=400,
            detail="Certificado Digital A1 (.pfx) ainda não configurado no Cofre Fiscal da empresa.",
        )

    pfx_b64 = decrypt_secret(vault.pfx_encrypted)
    pfx_password = decrypt_secret(vault.pfx_password_encrypted or "")
    try:
        pfx_bytes = base64.b64decode(pfx_b64)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Falha ao decodificar certificado A1 do cofre: {exc}")

    dps_serie = (getattr(business, "nfse_dps_serie", None) or "900").strip()
    if existing_emission is not None:
        # Reaproveita o mesmo número de DPS caso a tentativa anterior tenha falhado por rede
        dps_number = int(existing_emission.dps_number)
        emission = existing_emission
    else:
        dps_number = int(getattr(business, "nfse_next_dps_number", 1) or 1)
        business.nfse_next_dps_number = dps_number + 1
        emission = NFSeEmission(
            business_id=str(business.id),
            billing_invoice_id=str(invoice.id),
            dps_serie=dps_serie,
            dps_number=dps_number,
            ambiente=(vault.nfse_environment or getattr(settings, "NFSE_AMBIENTE", "producao") or "producao"),
            status="PENDING",
        )
        db.add(emission)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Conflito de concorrência na alocação de DPS/NFS-e para esta fatura. Tente novamente.",
            )

    try:
        dps_obj = _build_dps_object(
            business=business,
            vault=vault,
            invoice=invoice,
            dps_serie=dps_serie,
            dps_number=dps_number,
        )
    except ValueError as val_err:
        emission.status = "FAILED"
        emission.error_code = "VALIDATION_ERROR"
        emission.error_message = str(val_err)
        await db.commit()
        raise HTTPException(status_code=422, detail=str(val_err))

    ambiente = (vault.nfse_environment or getattr(settings, "NFSE_AMBIENTE", "producao") or "producao").strip().lower()
    result = await asyncio.to_thread(
        _execute_sefin_submission_sync,
        pfx_bytes=pfx_bytes,
        pfx_password=pfx_password,
        ambiente=ambiente,
        dps=dps_obj,
        client_factory=client_factory,
    )

    emission.dps_id = result.get("dps_id")
    if result.get("success"):
        emission.status = "ISSUED"
        emission.nfse_number = result.get("nfse_number") or str(dps_number)
        emission.chave_acesso = result.get("chave_acesso")
        emission.xml_nfse = result.get("xml_nfse")
        emission.danfse_pdf_b64 = result.get("danfse_pdf_b64")
        emission.error_code = None
        emission.error_message = None
        emission.issued_at = datetime.now(timezone.utc)

        if dispatch_orbrick:
            sent = await _dispatch_nfse_via_orbrick(
                db, business=business, invoice=invoice, emission=emission
            )
            emission.orbrick_dispatched = bool(sent)

        await db.commit()
        return {
            "status": "ISSUED",
            "idempotent_replay": False,
            "emission_id": str(emission.id),
            "billing_invoice_id": str(invoice.id),
            "dps_serie": emission.dps_serie,
            "dps_number": emission.dps_number,
            "dps_id": emission.dps_id,
            "nfse_number": emission.nfse_number,
            "chave_acesso": emission.chave_acesso,
            "orbrick_dispatched": bool(emission.orbrick_dispatched),
        }

    emission.status = "FAILED"
    emission.error_code = result.get("error_code")
    emission.error_message = result.get("error_message")
    await db.commit()
    raise HTTPException(
        status_code=502,
        detail=f"SEFIN Nacional recusou o DPS ({emission.error_code}): {emission.error_message}",
    )
