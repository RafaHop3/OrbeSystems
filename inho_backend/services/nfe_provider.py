"""
INHO – NF-e / NFS-e Provider (Modo Simulado / Beta v1)

Interface abstrata para pré-visualização e simulação interna de faturamento.
ATENÇÃO: Não emite documento fiscal real junto à SEFAZ ou Prefeitura Municipal.
Para emissão fiscal com validade jurídica, integrar provedor homologado (Focus NFe / eNotas / NFe.io).
"""
import hashlib
from datetime import datetime, timezone


def issue_nfe_mock(order) -> dict:
    """
    Gera registro interno de faturamento em MODO SIMULADO / BETA para um SalesOrder,
    identificando explicitamente a ausência de autorização SEFAZ real.
    """
    seed = f"{order.id}{order.amount}{datetime.now(timezone.utc).isoformat()}"
    digest = hashlib.sha256(seed.encode()).hexdigest()
    nfe_key = f"SIMULADO-BETA-SEM-VALOR-FISCAL-{digest[:13].upper()}"
    invoice_number = f"SIM-NF-{str(order.id)[:8].upper()}"

    return {
        "invoice_number": invoice_number,
        "nfe_key": nfe_key,
        "status": "SIMULATED_BETA",
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "mock": True,
        "simulated_beta": True,
        "notice": "Documento em modo Simulado / Beta (sem validade fiscal SEFAZ/Prefeitura).",
    }
