'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import {
  FileText,
  CheckCircle2,
  Loader2,
  ShieldCheck,
  Download,
  Settings2,
  AlertCircle,
} from 'lucide-react';
import {
  API_BASE_URL,
  billingApi,
  BillingInvoice,
  fiscalBankingApi,
  NFSeEmissionItem,
} from '@/lib/api';
import { auth } from '@/lib/auth';
import { useIdempotentKey } from '@/hooks/useIdempotentKey';

export default function NfsePage() {
  const [invoices, setInvoices] = useState<BillingInvoice[]>([]);
  const [emissionsByInvoice, setEmissionsByInvoice] = useState<Record<string, NFSeEmissionItem>>({});
  const [hasCertPfx, setHasCertPfx] = useState<boolean>(false);
  const [loading, setLoading] = useState(true);
  const [emittingId, setEmittingId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const nfseIdem = useIdempotentKey('nfse-emit');

  async function load() {
    setLoading(true);
    try {
      const [invData, emissions, status] = await Promise.all([
        billingApi.list(),
        fiscalBankingApi.listNfseEmissions().catch(() => [] as NFSeEmissionItem[]),
        fiscalBankingApi.getStatus().catch(() => null),
      ]);
      setInvoices(invData);
      const map: Record<string, NFSeEmissionItem> = {};
      for (const em of emissions) {
        map[em.billing_invoice_id] = em;
      }
      setEmissionsByInvoice(map);
      setHasCertPfx(Boolean(status?.step1_fiscal?.has_certificate_pfx));
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function handleEmitRealNfse(inv: BillingInvoice) {
    setFeedback(null);
    setEmittingId(inv.id);
    try {
      const res = await nfseIdem.executeIdempotent((idemKey) =>
        fiscalBankingApi.emitNfse(inv.id, idemKey)
      );
      setFeedback({
        type: 'ok',
        text: res.idempotent_replay
          ? `NFS-e Nº ${res.nfse_number || res.dps_number} já estava autorizada (proteção anti-duplicidade ativa).`
          : `NFS-e Nº ${res.nfse_number || res.dps_number} emitida com sucesso na SEFIN Nacional!`,
      });
      await load();
    } catch (err: any) {
      setFeedback({
        type: 'err',
        text: err?.message || 'Erro ao emitir NFS-e Nacional. Verifique o Certificado A1 e o CPF/CNPJ do tomador.',
      });
    } finally {
      setEmittingId(null);
    }
  }

  async function handleDownloadFile(invoiceId: string, kind: 'xml' | 'danfse') {
    const token = auth.getAccessToken();
    const res = await fetch(`${API_BASE_URL}/api/v1/fiscal-banking/nfse/${encodeURIComponent(invoiceId)}/${kind}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      credentials: 'include',
    });
    if (!res.ok) {
      setFeedback({ type: 'err', text: `Arquivo ${kind.toUpperCase()} ainda não disponível para esta nota.` });
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = kind === 'xml' ? `nfse_${invoiceId.slice(0, 8)}.xml` : `danfse_${invoiceId.slice(0, 8)}.pdf`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="min-h-screen bg-[#F8FAFC] p-6 lg:p-8 font-sans text-[#0F172A]">
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-terminal-border pb-5">
          <div>
            <div className="flex items-center gap-2 text-emerald-700 text-xs font-bold uppercase tracking-widest mb-1">
              <span className="w-2 h-2 rounded-full bg-emerald-600 animate-pulse" />
              Recebimentos • SEFIN Nacional (Custo R$ 0/nota)
            </div>
            <h1 className="text-2xl font-extrabold tracking-wide flex items-center gap-3">
              Notas Fiscais de Serviço (NFS-e Nacional)
              <FileText size={22} className="text-emerald-700" />
            </h1>
            <p className="text-xs text-[#64748B] mt-1">
              Emissão 100% automática com o Certificado A1 (`.pfx`) da própria empresa e trava idempotente anti-duplicidade.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Link
              href="/dashboard/configuracoes/fiscal-bancario"
              className="px-3.5 py-2 rounded-xl bg-[#0F172A] text-white text-xs font-bold flex items-center gap-1.5 hover:bg-slate-800"
            >
              <Settings2 size={15} /> Configurar Certificado A1 (3 Passos)
            </Link>
            <div className="hidden md:flex items-center gap-2 px-3.5 py-2 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-bold">
              <ShieldCheck size={16} /> Padrão SEFIN Nacional (DPS)
            </div>
          </div>
        </div>

        {!loading && !hasCertPfx && (
          <div className="p-4 rounded-2xl bg-amber-50 border border-amber-200 text-xs text-[#8B6508] font-semibold flex flex-col md:flex-row md:items-center justify-between gap-3">
            <span className="flex items-center gap-2">
              <AlertCircle size={16} />
              Cadastre seu Certificado Digital A1 (`.pfx`) no Wizard de 3 Passos para ativar a emissão fiscal real com validade jurídica.
            </span>
            <Link
              href="/dashboard/configuracoes/fiscal-bancario"
              className="px-3 py-1.5 rounded-xl bg-[#8B6508] text-white font-bold whitespace-nowrap"
            >
              Abrir Wizard 3 Passos
            </Link>
          </div>
        )}

        {feedback && (
          <div
            className={`p-3.5 rounded-2xl border text-xs font-bold ${
              feedback.type === 'ok'
                ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                : 'bg-red-50 border-red-200 text-red-800'
            }`}
          >
            {feedback.text}
          </div>
        )}

        <div className="bg-white shadow-sm border border-terminal-border rounded-2xl overflow-hidden">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#F1F5F9] border-b border-terminal-border text-[#64748B] uppercase tracking-wider">
              <tr>
                <th className="px-6 py-4">Tomador</th>
                <th className="px-6 py-4">CPF / CNPJ</th>
                <th className="px-6 py-4 text-right">Valor Serviço</th>
                <th className="px-6 py-4">Fatura</th>
                <th className="px-6 py-4">Status NFS-e (DPS)</th>
                <th className="px-6 py-4 text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-terminal-border">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-6 py-10 text-center text-[#64748B]">
                    <Loader2 className="animate-spin mx-auto mb-2" size={20} /> Carregando faturas e notas fiscais...
                  </td>
                </tr>
              ) : invoices.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-6 py-12 text-center text-[#64748B]">
                    Nenhuma fatura disponível para emissão de NFS-e.
                  </td>
                </tr>
              ) : (
                invoices.map((inv) => {
                  const em = emissionsByInvoice[inv.id];
                  const isIssued = em?.status === 'ISSUED';
                  const isBusy = emittingId === inv.id;
                  return (
                    <tr key={inv.id} className="hover:bg-slate-50/70">
                      <td className="px-6 py-4 font-bold">{inv.customer_name}</td>
                      <td className="px-6 py-4 font-mono text-[11px] text-[#475569]">{inv.customer_doc || '—'}</td>
                      <td className="px-6 py-4 text-right font-extrabold">
                        R$ {Number(inv.amount).toFixed(2)}
                      </td>
                      <td className="px-6 py-4">
                        <span
                          className={`px-2.5 py-1 rounded-full text-[10px] font-bold ${
                            inv.status === 'PAID'
                              ? 'bg-emerald-100 text-emerald-800'
                              : 'bg-slate-100 text-slate-700'
                          }`}
                        >
                          {inv.status}
                        </span>
                      </td>
                      <td className="px-6 py-4">
                        {isIssued ? (
                          <div className="flex flex-col">
                            <span className="inline-flex items-center gap-1 text-emerald-700 font-extrabold">
                              <CheckCircle2 size={14} /> NFS-e Nº {em.nfse_number || em.dps_number}
                            </span>
                            {em.chave_acesso && (
                              <span className="text-[10px] font-mono text-[#64748B] truncate max-w-[180px]">
                                {em.chave_acesso}
                              </span>
                            )}
                          </div>
                        ) : em?.status === 'FAILED' ? (
                          <span className="text-red-700 font-bold text-[11px]">
                            Falha ({em.error_code || 'SEFIN'})
                          </span>
                        ) : (
                          <span className="text-[#64748B] font-medium">Aguardando emissão</span>
                        )}
                      </td>
                      <td className="px-6 py-4 text-right space-x-2">
                        {isIssued ? (
                          <>
                            {em.has_xml && (
                              <button
                                type="button"
                                onClick={() => handleDownloadFile(inv.id, 'xml')}
                                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 text-[#0F172A] font-bold hover:bg-slate-100"
                              >
                                <Download size={13} /> XML
                              </button>
                            )}
                            {em.has_danfse && (
                              <button
                                type="button"
                                onClick={() => handleDownloadFile(inv.id, 'danfse')}
                                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-700 text-white font-bold hover:bg-emerald-800"
                              >
                                <Download size={13} /> DANFSe
                              </button>
                            )}
                          </>
                        ) : (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleEmitRealNfse(inv)}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#0F172A] text-white font-bold hover:bg-slate-800 disabled:opacity-50"
                          >
                            {isBusy ? <Loader2 size={13} className="animate-spin" /> : <FileText size={13} />}
                            Emitir NFS-e
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
