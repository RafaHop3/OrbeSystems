'use client';

import React, { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  Check,
  CheckCircle2,
  Copy,
  CreditCard,
  FileCheck2,
  FileSpreadsheet,
  KeyRound,
  Landmark,
  Loader2,
  Lock,
  QrCode,
  RefreshCw,
  ShieldCheck,
  Upload,
} from 'lucide-react';
import {
  billingApi,
  fiscalBankingApi,
  hybridPaymentsApi,
  type FiscalBankingStatusOut,
  type OfxStatementItem,
} from '@/lib/api';
import { useIdempotentKey } from '@/hooks/useIdempotentKey';

const BANK_OPTIONS = [
  { code: 'SICOOB', compe: '756', label: 'Sicoob (756)', badge: 'Cooperativa' },
  { code: 'SICREDI', compe: '748', label: 'Sicredi (748)', badge: 'Cooperativa' },
  { code: 'CORA', compe: '403', label: 'Cora SCD (403)', badge: 'PJ Digital' },
  { code: 'BANCO_INTER', compe: '077', label: 'Banco Inter (077)', badge: 'PJ Digital' },
  { code: 'BANCO_DO_BRASIL', compe: '001', label: 'Banco do Brasil (001)', badge: 'Tradicional' },
  { code: 'ITAU', compe: '341', label: 'Itaú Empresas (341)', badge: 'Tradicional' },
];

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = String(reader.result || '');
      const clean = res.includes(',') ? res.split(',', 2)[1] : res;
      resolve(clean);
    };
    reader.onerror = () => reject(new Error('Falha ao ler arquivo local.'));
    reader.readAsDataURL(file);
  });
}

export default function FiscalBancarioWizardPage() {
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [statusData, setStatusData] = useState<FiscalBankingStatusOut | null>(null);
  const [statements, setStatements] = useState<OfxStatementItem[]>([]);
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  // Hooks de Idempotência para POSTs críticos
  const step1Idem = useIdempotentKey('wiz-step1');
  const step2Idem = useIdempotentKey('wiz-step2');
  const step3Idem = useIdempotentKey('wiz-step3');
  const ofxIdem = useIdempotentKey('ofx-import');
  const pixTestIdem = useIdempotentKey('e2e-pix5');

  // Passo 1: Fiscal & Certificado A1 (.pfx)
  const [cnpj, setCnpj] = useState('');
  const [municipalReg, setMunicipalReg] = useState('');
  const [ibgeCode, setIbgeCode] = useState('4314902');
  const [dpsSerie, setDpsSerie] = useState('900');
  const [serviceCode, setServiceCode] = useState('010501');
  const [cTribMun, setCTribMun] = useState('');
  const [taxRegime, setTaxRegime] = useState('simples_nacional');
  const [nfseEnv, setNfseEnv] = useState('producao');
  const [autoIssue, setAutoIssue] = useState(true);
  const [cep, setCep] = useState('');
  const [uf, setUf] = useState('RS');
  const [bairro, setBairro] = useState('');
  const [logradouro, setLogradouro] = useState('');
  const [numero, setNumero] = useState('');
  const [pfxFile, setPfxFile] = useState<File | null>(null);
  const [pfxPassword, setPfxPassword] = useState('');

  // Passo 2: Asaas PIX & Boleto
  const [usePlatformGateway, setUsePlatformGateway] = useState(true);
  const [asaasApiKey, setAsaasApiKey] = useState('');
  const [asaasWebhookSecret, setAsaasWebhookSecret] = useState('');
  const [verifyOnline, setVerifyOnline] = useState(false);
  const [copiedWebhook, setCopiedWebhook] = useState(false);
  const [infEnabledFlag, setInfEnabledFlag] = useState(false);
  const [infHandle, setInfHandle] = useState('');
  const [infApiKey, setInfApiKey] = useState('');
  const [infSavedHandle, setInfSavedHandle] = useState<string | null>(null);
  const [savingInf, setSavingInf] = useState(false);
  const [pilotUrl, setPilotUrl] = useState<string | null>(null);
  const infLinkIdem = useIdempotentKey('infpay-pilot-1brl');

  // Passo 3: Banco & Importador OFX/CSV + Teste E2E R$ 5,00
  const [bankCode, setBankCode] = useState('SICOOB');
  const [ofxFile, setOfxFile] = useState<File | null>(null);
  const [importingOfx, setImportingOfx] = useState(false);
  const [ofxSummary, setOfxSummary] = useState<{
    imported_count: number;
    skipped_duplicates: number;
    reconciled_invoices_count: number;
    source_format: string;
  } | null>(null);

  // Teste Rápido PIX Real R$ 5,00
  const [testCustomerName, setTestCustomerName] = useState('Teste E2E Produção Orbe');
  const [testCustomerDoc, setTestCustomerDoc] = useState('');
  const [testCustomerPhone, setTestCustomerPhone] = useState('');
  const [creatingTestPix, setCreatingTestPix] = useState(false);
  const [createdTestPix, setCreatedTestPix] = useState<{
    id: string;
    pix_code?: string | null;
    pix_qr_url?: string | null;
    external_invoice_url?: string | null;
  } | null>(null);
  const [copiedPix, setCopiedPix] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [st, stmts, hp] = await Promise.all([
        fiscalBankingApi.getStatus(),
        fiscalBankingApi.listStatements(20).catch(() => []),
        hybridPaymentsApi.listProviders().catch(() => ({ business_id: "", infinitepay_module_enabled: false, providers: [] })),
      ]);
      setStatusData(st);
      setStatements(stmts);
      setInfEnabledFlag(Boolean(hp?.infinitepay_module_enabled));
      const ipRow = (hp?.providers || []).find((p) => p.provider === 'INFINITEPAY');
      if (ipRow?.handle) {
        setInfSavedHandle(ipRow.handle);
        setInfHandle(ipRow.handle);
      }
      setCnpj(st.cnpj || '');
      setMunicipalReg(st.municipal_registration || '');
      setIbgeCode(st.ibge_municipality_code || st.step1_fiscal.address?.codigo_municipio || '4314902');
      setDpsSerie(st.nfse_dps_serie || '900');
      setServiceCode(st.nfse_service_code || '010501');
      setCTribMun(st.step1_fiscal.c_tributacao_municipio || '');
      setTaxRegime(st.step1_fiscal.tax_regime || 'simples_nacional');
      setNfseEnv(st.step1_fiscal.nfse_environment || 'producao');
      setAutoIssue(st.nfse_auto_issue);
      setCep(st.step1_fiscal.address?.cep || '');
      setUf(st.step1_fiscal.address?.uf || 'RS');
      setBairro(st.step1_fiscal.address?.bairro || '');
      setLogradouro(st.step1_fiscal.address?.logradouro || '');
      setNumero(st.step1_fiscal.address?.numero || '');
      setUsePlatformGateway(st.step2_asaas.platform_key_available && !st.step2_asaas.tenant_key_configured);
      if (st.default_bank_code) {
        setBankCode(st.default_bank_code);
      }
    } catch (err: any) {
      setFeedback({ type: 'err', text: err?.message || 'Erro ao carregar status fiscal e bancário.' });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function handleSaveInfinitePay(ev: React.FormEvent) {
    ev.preventDefault();
    setFeedback(null);
    setSavingInf(true);
    try {
      const saved = await hybridPaymentsApi.saveInfinitePay({
        handle: infHandle.trim(),
        api_key: infApiKey.trim() || undefined,
        is_enabled: true,
      });
      setInfSavedHandle(saved.handle || infHandle.trim());
      setInfApiKey('');
      setFeedback({ type: 'ok', text: `InfinitePay conectada ($${saved.handle})!` });
    } catch (err: any) {
      setFeedback({ type: 'err', text: err?.message || 'Erro ao salvar InfinitePay.' });
    } finally {
      setSavingInf(false);
    }
  }

  async function handlePilotInfinitePay1Brl() {
    setFeedback(null);
    setSavingInf(true);
    try {
      const link = await infLinkIdem.executeIdempotent((key) =>
        hybridPaymentsApi.createInfinitePayLink({ amount_brl: 1, description: 'Piloto Real PIX R$ 1,00 (Taxa Zero)' }, key)
      );
      setPilotUrl(link.checkout_url);
      setFeedback({ type: 'ok', text: 'Link piloto de R$ 1,00 gerado na InfinitePay.' });
    } catch (err: any) {
      setFeedback({ type: 'err', text: err?.message || 'Erro ao gerar link piloto InfinitePay.' });
    } finally {
      setSavingInf(false);
    }
  }

  async function handleSaveStep1(e: React.FormEvent) {
    e.preventDefault();
    setFeedback(null);
    setSaving(true);
    try {
      let pfxB64: string | undefined;
      if (pfxFile) {
        if (!pfxPassword.trim()) {
          throw new Error('Informe a senha do certificado digital A1 (.pfx).');
        }
        pfxB64 = await fileToBase64(pfxFile);
      }

      const res = await step1Idem.executeIdempotent((idemKey) =>
        fiscalBankingApi.saveStep1Fiscal(
          {
            cnpj,
            municipal_registration: municipalReg,
            ibge_municipality_code: ibgeCode,
            nfse_dps_serie: dpsSerie,
            nfse_service_code: serviceCode,
            c_tributacao_municipio: cTribMun || undefined,
            tax_regime: taxRegime,
            nfse_environment: nfseEnv,
            nfse_auto_issue: autoIssue,
            cep,
            uf,
            bairro,
            logradouro,
            numero,
            pfx_base64: pfxB64,
            pfx_password: pfxPassword || undefined,
          },
          idemKey
        )
      );

      setPfxFile(null);
      setPfxPassword('');
      setFeedback({
        type: 'ok',
        text: res.has_certificate_pfx
          ? `Passo 1 salvo no Cofre MultiFernet! Certificado validado: ${res.cert_subject || 'ICP-Brasil A1'}.`
          : 'Dados fiscais do Passo 1 salvos com sucesso.',
      });
      await loadAll();
      setStep(2);
    } catch (err: any) {
      setFeedback({ type: 'err', text: err?.message || 'Falha ao salvar Passo 1.' });
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveStep2(e: React.FormEvent) {
    e.preventDefault();
    setFeedback(null);
    setSaving(true);
    try {
      const res = await step2Idem.executeIdempotent((idemKey) =>
        fiscalBankingApi.saveStep2Asaas(
          {
            use_platform_gateway: usePlatformGateway,
            asaas_api_key: asaasApiKey.trim() || undefined,
            asaas_webhook_secret: asaasWebhookSecret.trim() || undefined,
            verify_online: verifyOnline,
          },
          idemKey
        )
      );
      setAsaasApiKey('');
      setAsaasWebhookSecret('');
      setFeedback({
        type: 'ok',
        text: res.account_info?.commercial_name
          ? `Passo 2 conectado ao Asaas (${res.account_info.commercial_name})!`
          : 'Passo 2 (PIX/Boleto Asaas + Webhook Fail-Closed) salvo com sucesso!',
      });
      await loadAll();
      setStep(3);
    } catch (err: any) {
      setFeedback({ type: 'err', text: err?.message || 'Falha ao validar/salvar credenciais Asaas.' });
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveStep3(e: React.FormEvent) {
    e.preventDefault();
    setFeedback(null);
    setSaving(true);
    try {
      await step3Idem.executeIdempotent((idemKey) =>
        fiscalBankingApi.saveStep3Bank(
          {
            default_bank_code: bankCode,
            complete_onboarding: true,
          },
          idemKey
        )
      );
      setFeedback({
        type: 'ok',
        text: `Onboarding 3 Passos concluído! Banco principal (${bankCode}) ativo para conciliação.`,
      });
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: 'err', text: err?.message || 'Erro ao concluir Passo 3.' });
    } finally {
      setSaving(false);
    }
  }

  async function handleImportOfx() {
    if (!ofxFile) return;
    setFeedback(null);
    setImportingOfx(true);
    try {
      const b64 = await fileToBase64(ofxFile);
      const res = await ofxIdem.executeIdempotent((idemKey) =>
        fiscalBankingApi.importOfxOrCsv(
          {
            filename: ofxFile.name,
            content_base64: b64,
            bank_code: bankCode,
            auto_reconcile: true,
          },
          idemKey
        )
      );
      setOfxSummary(res);
      setOfxFile(null);
      setFeedback({
        type: 'ok',
        text: `Extrato ${res.source_format} processado: ${res.imported_count} novos, ${res.skipped_duplicates} duplicados ignorados e ${res.reconciled_invoices_count} faturas baixadas!`,
      });
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: 'err', text: err?.message || 'Erro ao importar arquivo OFX/CSV.' });
    } finally {
      setImportingOfx(false);
    }
  }

  async function handleCreateRealPix5Test(e: React.FormEvent) {
    e.preventDefault();
    setFeedback(null);
    if (!testCustomerDoc.trim()) {
      setFeedback({ type: 'err', text: 'Informe um CPF ou CNPJ válido para gerar o PIX real de R$ 5,00 no Asaas.' });
      return;
    }
    setCreatingTestPix(true);
    try {
      const inv = await pixTestIdem.executeIdempotent((idemKey) =>
        billingApi.create(
          {
            customer_name: testCustomerName.trim() || 'Teste E2E Produção',
            customer_doc: testCustomerDoc.trim(),
            customer_phone: testCustomerPhone.trim() || undefined,
            amount: 5.0,
            due_date: new Date(Date.now() + 86400000).toISOString(),
            payment_method: 'PIX',
            description: 'Validação E2E Produção Onda 2 (PIX Real R$ 5,00 -> Webhook -> NFS-e -> OrBrick)',
          },
          idemKey
        )
      );
      setCreatedTestPix({
        id: inv.id,
        pix_code: inv.pix_code,
        pix_qr_url: inv.pix_qr_url,
        external_invoice_url: (inv as any).external_invoice_url,
      });
      setFeedback({
        type: 'ok',
        text: 'Cobrança PIX de R$ 5,00 gerada com proteção Idempotency-Key! Pague o QR Code para acionar o Webhook + Baixa + NFS-e + OrBrick.',
      });
    } catch (err: any) {
      setFeedback({ type: 'err', text: err?.message || 'Erro ao gerar cobrança PIX de teste.' });
    } finally {
      setCreatingTestPix(false);
    }
  }

  const webhookUrl = statusData?.step2_asaas.webhook_url || 'https://inho-api.orbesystems.com.br/api/v1/webhooks/asaas';

  return (
    <div className="min-h-screen bg-[#F8FAFC] p-6 lg:p-8 font-sans text-[#0F172A]">
      <div className="max-w-5xl mx-auto space-y-6">
        {/* Top Bar */}
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-[#E2E8F0] pb-5">
          <div>
            <Link
              href="/dashboard/settings"
              className="inline-flex items-center gap-1.5 text-xs font-bold text-[#64748B] hover:text-[#0F172A] mb-2"
            >
              <ArrowLeft size={14} /> Voltar às Configurações
            </Link>
            <h1 className="text-2xl font-extrabold tracking-tight flex items-center gap-3">
              Configuração Fiscal & Bancária em 3 Passos
              <ShieldCheck size={24} className="text-emerald-600" />
            </h1>
            <p className="text-xs text-[#64748B] mt-1">
              NFS-e Nacional 100% automática com seu Certificado A1 (R$ 0/nota), PIX/Boleto Asaas e Conciliação OFX/CSV gratuita.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="px-3 py-1.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-[11px] font-bold flex items-center gap-1.5">
              <Lock size={13} /> Cofre MultiFernet AES-256
            </span>
            {statusData?.fiscal_onboarding_completed && (
              <span className="px-3 py-1.5 rounded-xl bg-amber-50 border border-amber-200 text-[#8B6508] text-[11px] font-extrabold flex items-center gap-1.5">
                <CheckCircle2 size={13} /> Onboarding 100% Ativo
              </span>
            )}
          </div>
        </div>

        {/* Stepper Visual 3 Passos */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {[
            {
              n: 1 as const,
              title: '1. Fiscal & Certificado A1',
              sub: statusData?.step1_fiscal.has_certificate_pfx ? 'Certificado .pfx protegido no cofre' : 'CNPJ, DPS e upload .pfx',
              done: Boolean(statusData?.step1_fiscal.has_certificate_pfx),
              icon: FileCheck2,
            },
            {
              n: 2 as const,
              title: '2. PIX & Boleto (Asaas)',
              sub: statusData?.step2_asaas.effective_ready ? 'Gateway & Webhook prontos' : 'Chave API + Webhook Secret',
              done: Boolean(statusData?.step2_asaas.effective_ready),
              icon: CreditCard,
            },
            {
              n: 3 as const,
              title: '3. Banco & Extrato OFX/CSV',
              sub: statusData?.default_bank_code
                ? `Banco ${statusData.default_bank_code} (${statusData.metrics.ofx_statements_count} lançamentos)`
                : 'Sicoob, Sicredi, Cora, Inter...',
              done: Boolean(statusData?.fiscal_onboarding_completed),
              icon: Landmark,
            },
          ].map((item) => {
            const active = step === item.n;
            const Icon = item.icon;
            return (
              <button
                key={item.n}
                type="button"
                onClick={() => setStep(item.n)}
                className={`text-left p-4 rounded-2xl border transition-all flex items-start gap-3 ${
                  active
                    ? 'bg-white border-[#0F172A] shadow-md ring-2 ring-slate-900/5'
                    : 'bg-white/70 border-[#E2E8F0] hover:bg-white'
                }`}
              >
                <div
                  className={`w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0 ${
                    item.done
                      ? 'bg-emerald-100 text-emerald-700 border border-emerald-200'
                      : active
                      ? 'bg-[#0F172A] text-white'
                      : 'bg-slate-100 text-slate-600'
                  }`}
                >
                  {item.done ? <CheckCircle2 size={18} /> : <Icon size={18} />}
                </div>
                <div className="min-w-0">
                  <p className="text-xs font-extrabold text-[#0F172A]">{item.title}</p>
                  <p className="text-[11px] text-[#64748B] truncate mt-0.5">{item.sub}</p>
                </div>
              </button>
            );
          })}
        </div>

        {/* Feedback Banner */}
        {feedback && (
          <div
            className={`p-4 rounded-2xl border text-xs font-bold flex items-center justify-between ${
              feedback.type === 'ok'
                ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                : 'bg-red-50 border-red-200 text-red-800'
            }`}
          >
            <span>{feedback.text}</span>
            <button type="button" onClick={() => setFeedback(null)} className="text-[11px] underline ml-4">
              Fechar
            </button>
          </div>
        )}

        {loading ? (
          <div className="bg-white rounded-3xl border border-[#E2E8F0] p-12 text-center text-xs text-[#64748B]">
            <Loader2 size={22} className="animate-spin mx-auto mb-2" /> Carregando Cofre Fiscal & Bancário...
          </div>
        ) : (
          <>
            {/* PASSO 1 */}
            {step === 1 && (
              <form onSubmit={handleSaveStep1} className="bg-white rounded-3xl border border-[#E2E8F0] shadow-sm p-6 space-y-5">
                <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-4">
                  <div>
                    <h2 className="text-base font-extrabold flex items-center gap-2">
                      <Building2 size={18} className="text-[#8B6508]" />
                      Passo 1 — Emissão Automática de NFS-e Nacional (Custo R$ 0)
                    </h2>
                    <p className="text-xs text-[#64748B] mt-0.5">
                      O certificado `.pfx` e a senha são criptografados com MultiFernet e usados direto na SEFIN Nacional.
                    </p>
                  </div>
                  {statusData?.step1_fiscal.has_certificate_pfx && (
                    <span className="px-3 py-1 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800 text-[11px] font-bold">
                      Certificado A1 Configurado
                    </span>
                  )}
                </div>

                {statusData?.step1_fiscal.cert_subject && (
                  <div className="p-3.5 rounded-2xl bg-slate-50 border border-slate-200 text-xs flex flex-col md:flex-row md:items-center justify-between gap-2">
                    <div>
                      <span className="font-bold text-slate-700">Titular A1 atual:</span>{' '}
                      <span className="font-mono text-[11px] text-slate-900">{statusData.step1_fiscal.cert_subject}</span>
                    </div>
                    {statusData.step1_fiscal.cert_expires_at && (
                      <span className="text-[11px] font-bold text-emerald-700">
                        Válido até {new Date(statusData.step1_fiscal.cert_expires_at).toLocaleDateString('pt-BR')}
                      </span>
                    )}
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">CNPJ do Prestador</label>
                    <input
                      type="text"
                      value={cnpj}
                      onChange={(e) => setCnpj(e.target.value)}
                      placeholder="00.000.000/0001-00"
                      className="w-full px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs font-medium"
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">Inscrição Municipal</label>
                    <input
                      type="text"
                      value={municipalReg}
                      onChange={(e) => setMunicipalReg(e.target.value)}
                      placeholder="Ex: 1234567"
                      className="w-full px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs font-medium"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">Código IBGE Município (7 dígitos)</label>
                    <input
                      type="text"
                      value={ibgeCode}
                      onChange={(e) => setIbgeCode(e.target.value)}
                      placeholder="Ex: 4314902 (Porto Alegre)"
                      className="w-full px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs font-medium"
                      required
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">Série DPS</label>
                    <input
                      type="text"
                      value={dpsSerie}
                      onChange={(e) => setDpsSerie(e.target.value)}
                      className="w-full px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs font-medium"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">Item Serviço LC 116 (6 díg.)</label>
                    <input
                      type="text"
                      value={serviceCode}
                      onChange={(e) => setServiceCode(e.target.value)}
                      placeholder="010501"
                      className="w-full px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs font-medium"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">Regime Tributário</label>
                    <select
                      value={taxRegime}
                      onChange={(e) => setTaxRegime(e.target.value)}
                      className="w-full px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs font-medium bg-white"
                    >
                      <option value="simples_nacional">Simples Nacional</option>
                      <option value="mei">MEI</option>
                      <option value="lucro_presumido">Lucro Presumido</option>
                      <option value="regime_normal">Regime Normal / Cooperativa</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">Ambiente SEFIN</label>
                    <select
                      value={nfseEnv}
                      onChange={(e) => setNfseEnv(e.target.value)}
                      className="w-full px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs font-medium bg-white"
                    >
                      <option value="producao">Produção (Validade Fiscal)</option>
                      <option value="homologacao">Homologação (Testes)</option>
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">CEP</label>
                    <input
                      type="text"
                      value={cep}
                      onChange={(e) => setCep(e.target.value)}
                      placeholder="90010-000"
                      className="w-full px-3 py-2 rounded-xl border border-[#CBD5E1] text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">UF</label>
                    <input
                      type="text"
                      maxLength={2}
                      value={uf}
                      onChange={(e) => setUf(e.target.value.toUpperCase())}
                      className="w-full px-3 py-2 rounded-xl border border-[#CBD5E1] text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">Bairro</label>
                    <input
                      type="text"
                      value={bairro}
                      onChange={(e) => setBairro(e.target.value)}
                      placeholder="Centro"
                      className="w-full px-3 py-2 rounded-xl border border-[#CBD5E1] text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">Logradouro</label>
                    <input
                      type="text"
                      value={logradouro}
                      onChange={(e) => setLogradouro(e.target.value)}
                      placeholder="Rua / Av."
                      className="w-full px-3 py-2 rounded-xl border border-[#CBD5E1] text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">Número</label>
                    <input
                      type="text"
                      value={numero}
                      onChange={(e) => setNumero(e.target.value)}
                      placeholder="100"
                      className="w-full px-3 py-2 rounded-xl border border-[#CBD5E1] text-xs"
                    />
                  </div>
                </div>

                {/* Upload Certificado Digital A1 (.pfx) */}
                <div className="p-4 rounded-2xl bg-[#F8FAFC] border border-dashed border-[#94A3B8] space-y-3">
                  <div className="flex items-center gap-2 text-xs font-extrabold text-[#0F172A]">
                    <KeyRound size={16} className="text-[#8B6508]" />
                    Certificado Digital ICP-Brasil Modelo A1 (`.pfx` ou `.p12`)
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-[11px] font-bold text-[#475569] mb-1">
                        Selecionar arquivo `.pfx` {statusData?.step1_fiscal.has_certificate_pfx ? '(opcional p/ substituir)' : ''}
                      </label>
                      <input
                        type="file"
                        accept=".pfx,.p12"
                        onChange={(e) => setPfxFile(e.target.files?.[0] || null)}
                        className="w-full text-xs file:mr-3 file:px-3 file:py-2 file:rounded-xl file:border-0 file:bg-[#0F172A] file:text-white file:font-bold"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-bold text-[#475569] mb-1">Senha do Certificado A1</label>
                      <input
                        type="password"
                        value={pfxPassword}
                        onChange={(e) => setPfxPassword(e.target.value)}
                        placeholder={pfxFile ? 'Digite a senha do .pfx' : 'Preencha ao enviar novo .pfx'}
                        className="w-full px-3.5 py-2 rounded-xl border border-[#CBD5E1] text-xs bg-white"
                      />
                    </div>
                  </div>
                </div>

                <label className="flex items-center gap-2.5 text-xs font-bold text-[#0F172A] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={autoIssue}
                    onChange={(e) => setAutoIssue(e.target.checked)}
                    className="rounded border-slate-300"
                  />
                  Emitir NFS-e automaticamente e enviar no WhatsApp (OrBrick) assim que o PIX/Boleto for pago
                </label>

                <div className="flex justify-end pt-2">
                  <button
                    type="submit"
                    disabled={saving}
                    className="px-5 py-2.5 rounded-xl bg-[#0F172A] hover:bg-slate-800 text-white text-xs font-extrabold flex items-center gap-2 disabled:opacity-60"
                  >
                    {saving ? <Loader2 size={15} className="animate-spin" /> : null}
                    Salvar Passo 1 e Avançar <ArrowRight size={15} />
                  </button>
                </div>
              </form>
            )}

            {/* PASSO 2 */}
            {step === 2 && (
              <div className="space-y-6">
              <form onSubmit={handleSaveStep2} className="bg-white rounded-3xl border border-[#E2E8F0] shadow-sm p-6 space-y-5">
                <div className="border-b border-[#E2E8F0] pb-4">
                  <h2 className="text-base font-extrabold flex items-center gap-2">
                    <CreditCard size={18} className="text-emerald-600" />
                    Passo 2 — Cobrança PIX & Boleto com Baixa Automática (Asaas)
                  </h2>
                  <p className="text-xs text-[#64748B] mt-0.5">
                    Configure sua chave de produção Asaas ou utilize o gateway já ativo no servidor da Orbe.
                  </p>
                </div>

                <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200 space-y-2">
                  <p className="text-[11px] font-extrabold uppercase text-[#475569]">
                    URL do Webhook para colar no painel do Asaas (Integrações &gt; Webhooks):
                  </p>
                  <div className="flex items-center gap-2">
                    <code className="flex-1 px-3 py-2 rounded-xl bg-white border border-slate-200 text-xs font-mono text-[#0F172A] overflow-x-auto">
                      {webhookUrl}
                    </code>
                    <button
                      type="button"
                      onClick={() => {
                        navigator.clipboard.writeText(webhookUrl);
                        setCopiedWebhook(true);
                        setTimeout(() => setCopiedWebhook(false), 2000);
                      }}
                      className="px-3 py-2 rounded-xl bg-[#0F172A] text-white text-xs font-bold flex items-center gap-1.5"
                    >
                      {copiedWebhook ? <Check size={14} /> : <Copy size={14} />}
                      {copiedWebhook ? 'Copiado' : 'Copiar'}
                    </button>
                  </div>
                </div>

                {statusData?.step2_asaas.platform_key_available && (
                  <label className="flex items-center gap-2.5 p-3.5 rounded-2xl bg-emerald-50/70 border border-emerald-200 text-xs font-bold text-emerald-900 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={usePlatformGateway}
                      onChange={(e) => setUsePlatformGateway(e.target.checked)}
                    />
                    Usar credencial Asaas de produção configurada no `.env` seguro do servidor EC2
                  </label>
                )}

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">
                      Chave de API Asaas Própria (Opcional se usar servidor)
                    </label>
                    <input
                      type="password"
                      value={asaasApiKey}
                      onChange={(e) => setAsaasApiKey(e.target.value)}
                      placeholder="$aact_prod_..."
                      className="w-full px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">
                      Webhook Auth Token (`asaas-access-token`)
                    </label>
                    <input
                      type="password"
                      value={asaasWebhookSecret}
                      onChange={(e) => setAsaasWebhookSecret(e.target.value)}
                      placeholder="Token secreto de 32+ caracteres definido no Asaas"
                      className="w-full px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs font-mono"
                    />
                  </div>
                </div>

                <label className="flex items-center gap-2 text-xs font-semibold text-[#475569] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={verifyOnline}
                    onChange={(e) => setVerifyOnline(e.target.checked)}
                  />
                  Testar conectividade online com a API v3 do Asaas agora (`/v3/myAccount`)
                </label>

                <div className="flex items-center justify-between pt-2">
                  <button
                    type="button"
                    onClick={() => setStep(1)}
                    className="px-4 py-2 rounded-xl border border-[#CBD5E1] text-xs font-bold text-[#475569]"
                  >
                    Voltar ao Passo 1
                  </button>
                  <button
                    type="submit"
                    disabled={saving}
                    className="px-5 py-2.5 rounded-xl bg-[#0F172A] hover:bg-slate-800 text-white text-xs font-extrabold flex items-center gap-2 disabled:opacity-60"
                  >
                    {saving ? <Loader2 size={15} className="animate-spin" /> : null}
                    Salvar Passo 2 e Avançar <ArrowRight size={15} />
                  </button>
                </div>
              </form>

              {/* Card Independente: InfinitePay BYOA */}
              <form
                onSubmit={handleSaveInfinitePay}
                data-testid="infinitepay-byoa-card"
                className="bg-white rounded-3xl border border-[#E2E8F0] shadow-sm p-6 space-y-4"
              >
                <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3">
                  <div>
                    <h3 className="text-base font-extrabold text-[#0F172A]">
                      Card Independente — InfinitePay (BYOA · PIX Taxa Zero &amp; Link Parcelado)
                    </h3>
                    <p className="text-xs text-[#64748B] mt-0.5">
                      Opcional e aditivo: não altera o webhook do Asaas. Exige confirmação automática via `/payment_check`.
                    </p>
                  </div>
                  <span className={`text-[10px] font-extrabold uppercase px-2.5 py-1 rounded-full ${infEnabledFlag ? 'bg-emerald-50 text-emerald-800 border border-emerald-200' : 'bg-slate-100 text-slate-600 border border-slate-200'}`}>
                    {infEnabledFlag ? (infSavedHandle ? `Ativa ($${infSavedHandle})` : 'Módulo Liberado') : 'Desativado no Nó'}
                  </span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">InfiniteTag (`handle`)</label>
                    <input
                      value={infHandle}
                      onChange={(e) => setInfHandle(e.target.value)}
                      placeholder="sua-infinitetag (sem $)"
                      disabled={!infEnabledFlag}
                      className="w-full px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs font-mono disabled:bg-slate-100"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-bold text-[#475569] uppercase mb-1">API Key (`X-Api-Key: inchk_...`)</label>
                    <input
                      type="password"
                      value={infApiKey}
                      onChange={(e) => setInfApiKey(e.target.value)}
                      placeholder="inchk_..."
                      disabled={!infEnabledFlag}
                      className="w-full px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs font-mono disabled:bg-slate-100"
                    />
                  </div>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <div className="text-[11px] text-[#64748B] font-mono">
                    Webhook: https://inho-api.orbesystems.com.br/api/v1/webhooks/infinitepay
                  </div>
                  <div className="flex items-center gap-2">
                    {infEnabledFlag && infSavedHandle && (
                      <button
                        type="button"
                        disabled={savingInf}
                        onClick={handlePilotInfinitePay1Brl}
                        className="px-3.5 py-2 rounded-xl border border-emerald-300 bg-emerald-50 text-emerald-900 text-xs font-extrabold"
                      >
                        Piloto Real PIX R$ 1,00
                      </button>
                    )}
                    <button
                      type="submit"
                      disabled={!infEnabledFlag || savingInf || !infHandle.trim()}
                      className="px-4 py-2 rounded-xl bg-[#0F172A] text-white text-xs font-extrabold disabled:opacity-50"
                    >
                      Salvar InfinitePay
                    </button>
                  </div>
                </div>
                {pilotUrl && (
                  <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-xs flex items-center justify-between gap-2">
                    <span className="truncate font-mono text-emerald-900">{pilotUrl}</span>
                    <a href={pilotUrl} target="_blank" rel="noreferrer" className="px-3 py-1 rounded-lg bg-emerald-700 text-white font-bold shrink-0">
                      Abrir Checkout
                    </a>
                  </div>
                )}
              </form>
              </div>
            )}

            {/* PASSO 3 */}
            {step === 3 && (
              <div className="space-y-6">
                <form onSubmit={handleSaveStep3} className="bg-white rounded-3xl border border-[#E2E8F0] shadow-sm p-6 space-y-5">
                  <div className="border-b border-[#E2E8F0] pb-4">
                    <h2 className="text-base font-extrabold flex items-center gap-2">
                      <Landmark size={18} className="text-[#8B6508]" />
                      Passo 3 — Banco Principal & Conciliação `.OFX` / `.CSV` Gratuita
                    </h2>
                    <p className="text-xs text-[#64748B] mt-0.5">
                      Selecione o banco operacional (ex: Sicoob, Sicredi ou Cora) e importe extratos sem risco de duplicidade.
                    </p>
                  </div>

                  <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                    {BANK_OPTIONS.map((b) => {
                      const selected = bankCode === b.code;
                      return (
                        <button
                          key={b.code}
                          type="button"
                          onClick={() => setBankCode(b.code)}
                          className={`p-3.5 rounded-2xl border text-left transition-all ${
                            selected
                              ? 'bg-[#0F172A] text-white border-[#0F172A] shadow-sm'
                              : 'bg-[#F8FAFC] text-[#0F172A] border-[#E2E8F0] hover:bg-white'
                          }`}
                        >
                          <span
                            className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full ${
                              selected ? 'bg-white/15 text-amber-200' : 'bg-slate-200 text-slate-700'
                            }`}
                          >
                            {b.badge}
                          </span>
                          <p className="text-xs font-extrabold mt-2">{b.label}</p>
                        </button>
                      );
                    })}
                  </div>

                  <div className="flex items-center justify-between pt-2">
                    <button
                      type="button"
                      onClick={() => setStep(2)}
                      className="px-4 py-2 rounded-xl border border-[#CBD5E1] text-xs font-bold text-[#475569]"
                    >
                      Voltar ao Passo 2
                    </button>
                    <button
                      type="submit"
                      disabled={saving}
                      className="px-5 py-2.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-extrabold flex items-center gap-2 disabled:opacity-60"
                    >
                      {saving ? <Loader2 size={15} className="animate-spin" /> : <CheckCircle2 size={16} />}
                      Concluir Onboarding 3 Passos
                    </button>
                  </div>
                </form>

                {/* Importador OFX/CSV Idempotente */}
                <div className="bg-white rounded-3xl border border-[#E2E8F0] shadow-sm p-6 space-y-4">
                  <div className="flex items-center justify-between">
                    <div>
                      <h3 className="text-sm font-extrabold flex items-center gap-2">
                        <FileSpreadsheet size={17} className="text-emerald-600" />
                        Importar Extrato Bancário (`.OFX` ou `.CSV`)
                      </h3>
                      <p className="text-xs text-[#64748B]">
                        Protegido por `ON CONFLICT DO NOTHING` (`FITID`/hash): reenviar o mesmo arquivo nunca duplica lançamentos.
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={loadAll}
                      className="p-2 rounded-xl border border-[#E2E8F0] text-[#64748B] hover:text-[#0F172A]"
                      title="Atualizar lançamentos"
                    >
                      <RefreshCw size={15} />
                    </button>
                  </div>

                  <div className="flex flex-col md:flex-row items-stretch md:items-center gap-3">
                    <input
                      type="file"
                      accept=".ofx,.csv,.txt"
                      onChange={(e) => setOfxFile(e.target.files?.[0] || null)}
                      className="flex-1 text-xs file:mr-3 file:px-3.5 file:py-2 file:rounded-xl file:border-0 file:bg-slate-900 file:text-white file:font-bold"
                    />
                    <button
                      type="button"
                      disabled={!ofxFile || importingOfx}
                      onClick={handleImportOfx}
                      className="px-4 py-2.5 rounded-xl bg-[#0F172A] text-white text-xs font-extrabold flex items-center justify-center gap-2 disabled:opacity-50"
                    >
                      {importingOfx ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />}
                      Importar & Conciliar
                    </button>
                  </div>

                  {ofxSummary && (
                    <div className="grid grid-cols-3 gap-3 pt-1">
                      <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-center">
                        <p className="text-lg font-extrabold text-emerald-800">{ofxSummary.imported_count}</p>
                        <p className="text-[11px] font-bold text-emerald-700">Novos Lançamentos</p>
                      </div>
                      <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-center">
                        <p className="text-lg font-extrabold text-slate-800">{ofxSummary.skipped_duplicates}</p>
                        <p className="text-[11px] font-bold text-slate-600">Duplicados Ignorados</p>
                      </div>
                      <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-center">
                        <p className="text-lg font-extrabold text-[#8B6508]">{ofxSummary.reconciled_invoices_count}</p>
                        <p className="text-[11px] font-bold text-[#8B6508]">Faturas Conciliadas</p>
                      </div>
                    </div>
                  )}

                  {statements.length > 0 && (
                    <div className="border border-[#E2E8F0] rounded-2xl overflow-hidden mt-2">
                      <table className="w-full text-left text-xs">
                        <thead className="bg-[#F1F5F9] text-[#64748B] uppercase text-[10px]">
                          <tr>
                            <th className="px-4 py-2.5">Data</th>
                            <th className="px-4 py-2.5">Banco</th>
                            <th className="px-4 py-2.5">Histórico</th>
                            <th className="px-4 py-2.5 text-right">Valor</th>
                            <th className="px-4 py-2.5 text-center">Status</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#E2E8F0]">
                          {statements.slice(0, 8).map((s) => (
                            <tr key={s.id}>
                              <td className="px-4 py-2.5 whitespace-nowrap">
                                {s.posted_at ? new Date(s.posted_at).toLocaleDateString('pt-BR') : '-'}
                              </td>
                              <td className="px-4 py-2.5 font-bold">{s.bank_code}</td>
                              <td className="px-4 py-2.5 truncate max-w-xs">{s.memo || s.fitid}</td>
                              <td
                                className={`px-4 py-2.5 text-right font-extrabold ${
                                  s.tx_type === 'CREDIT' ? 'text-emerald-700' : 'text-red-700'
                                }`}
                              >
                                {s.tx_type === 'CREDIT' ? '+' : '-'} R$ {Number(s.amount).toFixed(2)}
                              </td>
                              <td className="px-4 py-2.5 text-center">
                                {s.reconciled ? (
                                  <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-[10px] font-bold">
                                    Conciliado
                                  </span>
                                ) : (
                                  <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 text-[10px] font-semibold">
                                    Importado
                                  </span>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>

                {/* Validação E2E Real: PIX R$ 5,00 */}
                <form
                  onSubmit={handleCreateRealPix5Test}
                  className="bg-white rounded-3xl border border-[#E2E8F0] shadow-sm p-6 space-y-4"
                >
                  <div>
                    <h3 className="text-sm font-extrabold flex items-center gap-2">
                      <QrCode size={17} className="text-[#8B6508]" />
                      Validação E2E Produção — Gerar PIX Real de R$ 5,00
                    </h3>
                    <p className="text-xs text-[#64748B]">
                      Testa o fluxo ponta a ponta com `useIdempotentKey`: Pagamento PIX &rarr; Webhook Asaas &rarr; Baixa Automática &rarr; NFS-e &rarr; OrBrick.
                    </p>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    <input
                      type="text"
                      value={testCustomerName}
                      onChange={(e) => setTestCustomerName(e.target.value)}
                      placeholder="Nome do Pagador"
                      className="px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs"
                      required
                    />
                    <input
                      type="text"
                      value={testCustomerDoc}
                      onChange={(e) => setTestCustomerDoc(e.target.value)}
                      placeholder="CPF ou CNPJ do Pagador (obrigatório)"
                      className="px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs"
                      required
                    />
                    <input
                      type="text"
                      value={testCustomerPhone}
                      onChange={(e) => setTestCustomerPhone(e.target.value)}
                      placeholder="WhatsApp (ex: 51999999999)"
                      className="px-3.5 py-2.5 rounded-xl border border-[#CBD5E1] text-xs"
                    />
                  </div>

                  <div className="flex justify-end">
                    <button
                      type="submit"
                      disabled={creatingTestPix}
                      className="px-4 py-2.5 rounded-xl bg-[#8B6508] hover:bg-[#705106] text-white text-xs font-extrabold flex items-center gap-2 disabled:opacity-60"
                    >
                      {creatingTestPix ? <Loader2 size={15} className="animate-spin" /> : <QrCode size={15} />}
                      Gerar PIX Real de R$ 5,00
                    </button>
                  </div>

                  {createdTestPix && (
                    <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200 space-y-3">
                      <p className="text-xs font-extrabold text-emerald-800">
                        Cobrança `{createdTestPix.id.slice(0, 8)}` criada! Copie o código PIX abaixo:
                      </p>
                      {createdTestPix.pix_code && (
                        <div className="flex items-center gap-2">
                          <input
                            type="text"
                            readOnly
                            value={createdTestPix.pix_code}
                            className="flex-1 px-3 py-2 rounded-xl bg-white border border-slate-200 text-[11px] font-mono"
                          />
                          <button
                            type="button"
                            onClick={() => {
                              navigator.clipboard.writeText(createdTestPix.pix_code || '');
                              setCopiedPix(true);
                              setTimeout(() => setCopiedPix(false), 2000);
                            }}
                            className="px-3 py-2 rounded-xl bg-[#0F172A] text-white text-xs font-bold flex items-center gap-1"
                          >
                            {copiedPix ? <Check size={14} /> : <Copy size={14} />}
                            {copiedPix ? 'Copiado' : 'Copiar PIX'}
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                </form>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
