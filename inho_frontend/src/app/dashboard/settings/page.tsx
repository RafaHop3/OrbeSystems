'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import {
  ArrowLeft,
  Settings,
  Key,
  Building2,
  CreditCard,
  Shield,
  ShieldCheck,
  Smartphone,
  Lock,
  Plus,
  Trash2,
  CheckCircle2,
  Copy,
  Check,
  RefreshCw,
  Activity,
  RotateCw,
} from 'lucide-react';
import QRCode from 'qrcode';
import OrBrickRagCard from '@/components/OrBrickRagCard';
import OrBrickSimulatorCard from '@/components/OrBrickSimulatorCard';
import { BookOpen, ShieldAlert } from 'lucide-react';
import { useAuth } from '@/lib/AuthContext';
import {
  businessesApi,
  settingsApi,
  authApi,
  ApiTokenItem,
  BankIntegrationItem,
  BusinessOut,
  terminalApi,
} from '@/lib/api';

export default function SettingsPage() {
  const { user } = useAuth();
  const normRole = (user?.role || 'admin').toLowerCase();
  const isCompanyAdmin = normRole === 'admin' || normRole === 'super_admin';

  const [activeTab, setActiveTab] = useState<'COMPANY' | 'SECURITY' | 'BANKS' | 'API' | 'TELEMETRY' | 'ORBRICK_RAG' | 'ORBRICK_SIMULATOR' | 'TERMINAL_POS'>('COMPANY');
  const [loading, setLoading] = useState(true);

  // Company / Tenant & Plan Overview
  const [business, setBusiness] = useState<BusinessOut | null>(null);
  const [planOverview, setPlanOverview] = useState<any>(null);

  // Bank Integrations
  const [banks, setBanks] = useState<BankIntegrationItem[]>([]);
  const [newBankName, setNewBankName] = useState('BANCO_INTER');
  const [newBankKey, setNewBankKey] = useState('');
  const [creatingBank, setCreatingBank] = useState(false);

  // API Tokens
  const [tokens, setTokens] = useState<ApiTokenItem[]>([]);
  const [newTokenName, setNewTokenName] = useState('');
  const [creatingToken, setCreatingToken] = useState(false);
  const [newlyCreatedPlainToken, setNewlyCreatedPlainToken] = useState<string | null>(null);
  const [copiedToken, setCopiedToken] = useState(false);

  // APM Telemetry & Secret Rotation
  const [telemetry, setTelemetry] = useState<any>(null);
  const [rotatingSecrets, setRotatingSecrets] = useState(false);
  const [rotationResult, setRotationResult] = useState<string | null>(null);

  // Stripe Terminal Readers
  const [readers, setReaders] = useState<any[]>([]);
  const [regCode, setRegCode] = useState('');
  const [readerLabel, setReaderLabel] = useState('');
  const [registeringReader, setRegisteringReader] = useState(false);
  const [readerMsg, setReaderMsg] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  // Trocar Minha Senha (Segurança da Conta)
  const [currPwd, setCurrPwd] = useState('');
  const [newPwd, setNewPwd] = useState('');
  const [confPwd, setConfPwd] = useState('');
  const [pwdSaving, setPwdSaving] = useState(false);
  const [pwdFeedback, setPwdFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  // Autenticação em 2 Etapas (2FA / Authenticator — Opcional p/ Clientes, Obrigatório p/ Super Admin)
  const [mfaStatus, setMfaStatus] = useState<{
    is_mfa_enabled: boolean;
    is_mandatory: boolean;
    role: string;
    backup_codes_remaining: number;
  } | null>(null);
  const [mfaSetupDraft, setMfaSetupDraft] = useState<{
    secret: string;
    provisioning_uri: string;
    backup_codes: string[];
    qrDataUrl: string;
  } | null>(null);
  const [mfaVerifyCode, setMfaVerifyCode] = useState('');
  const [mfaDisableOpen, setMfaDisableOpen] = useState(false);
  const [mfaDisablePassword, setMfaDisablePassword] = useState('');
  const [mfaDisableCode, setMfaDisableCode] = useState('');
  const [mfaBusy, setMfaBusy] = useState(false);
  const [mfaFeedback, setMfaFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [copiedSecret, setCopiedSecret] = useState(false);
  const [copiedBackup, setCopiedBackup] = useState(false);

  const handleStartMfaSetup = async () => {
    setMfaFeedback(null);
    setMfaBusy(true);
    try {
      const data = await authApi.mfaSetup();
      const qrDataUrl = await QRCode.toDataURL(data.provisioning_uri || '');
      setMfaSetupDraft({
        secret: data.secret,
        provisioning_uri: data.provisioning_uri,
        backup_codes: Array.isArray(data.backup_codes) ? data.backup_codes : [],
        qrDataUrl,
      });
      setMfaVerifyCode('');
    } catch (err: any) {
      setMfaFeedback({ type: 'err', text: err?.message || 'Não foi possível gerar o QR Code do 2FA.' });
    } finally {
      setMfaBusy(false);
    }
  };

  const handleConfirmMfaVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    setMfaFeedback(null);
    if (mfaVerifyCode.trim().length < 6) {
      setMfaFeedback({ type: 'err', text: 'Digite o código de 6 dígitos exibido no seu aplicativo autenticador.' });
      return;
    }
    setMfaBusy(true);
    try {
      await authApi.mfaVerify(mfaVerifyCode.trim());
      setMfaSetupDraft(null);
      setMfaVerifyCode('');
      setMfaFeedback({ type: 'ok', text: 'Autenticação em 2 etapas (2FA) ativada com sucesso! Guarde seus códigos de emergência em local seguro.' });
      const updated = await authApi.mfaStatus().catch(() => null);
      if (updated) setMfaStatus(updated);
    } catch (err: any) {
      setMfaFeedback({ type: 'err', text: err?.message || 'Código 2FA inválido ou expirado. Confira os 6 dígitos e tente novamente.' });
    } finally {
      setMfaBusy(false);
    }
  };

  const handleConfirmMfaDisable = async (e: React.FormEvent) => {
    e.preventDefault();
    setMfaFeedback(null);
    if (!mfaDisablePassword.trim() && !mfaDisableCode.trim()) {
      setMfaFeedback({ type: 'err', text: 'Informe sua senha atual ou o código de 6 dígitos do aplicativo para desativar o 2FA.' });
      return;
    }
    setMfaBusy(true);
    try {
      await authApi.mfaDisable({
        ...(mfaDisablePassword.trim() ? { password: mfaDisablePassword.trim() } : {}),
        ...(mfaDisableCode.trim() ? { code: mfaDisableCode.trim() } : {}),
      });
      setMfaDisableOpen(false);
      setMfaDisablePassword('');
      setMfaDisableCode('');
      setMfaFeedback({ type: 'ok', text: 'Autenticação em 2 etapas (2FA) desativada. Você pode reativá-la a qualquer momento.' });
      const updated = await authApi.mfaStatus().catch(() => null);
      if (updated) setMfaStatus(updated);
    } catch (err: any) {
      setMfaFeedback({ type: 'err', text: err?.message || 'Não foi possível desativar o 2FA. Confira sua senha ou código.' });
    } finally {
      setMfaBusy(false);
    }
  };

  const handleSettingsChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPwdFeedback(null);
    if (!currPwd.trim() || !newPwd.trim()) {
      setPwdFeedback({ type: 'err', text: 'Preencha sua senha atual e a nova senha.' });
      return;
    }
    if (newPwd.trim().length < 8) {
      setPwdFeedback({ type: 'err', text: 'A nova senha deve ter no mínimo 8 caracteres.' });
      return;
    }
    if (newPwd.trim() !== confPwd.trim()) {
      setPwdFeedback({ type: 'err', text: 'A confirmação da nova senha não confere.' });
      return;
    }
    setPwdSaving(true);
    try {
      await authApi.changePassword(currPwd.trim(), newPwd.trim());
      setPwdFeedback({ type: 'ok', text: 'Senha atualizada com sucesso!' });
      setCurrPwd('');
      setNewPwd('');
      setConfPwd('');
    } catch (err: any) {
      setPwdFeedback({ type: 'err', text: err?.message || 'Não foi possível alterar a senha. Verifique a senha atual.' });
    } finally {
      setPwdSaving(false);
    }
  };

  const loadSettings = async () => {
    setLoading(true);
    try {
      const mfaInfo = await authApi.mfaStatus().catch(() => null);
      if (mfaInfo) setMfaStatus(mfaInfo);

      const roleCheck = (mfaInfo?.role || user?.role || 'admin').toLowerCase();
      const canManageCompany = roleCheck === 'admin' || roleCheck === 'super_admin' || roleCheck === 'superadmin';
      if (!canManageCompany) {
        const bizList = await businessesApi.list().catch(() => []);
        if (Array.isArray(bizList) && bizList.length > 0) {
          setBusiness(bizList[0]);
        }
        return;
      }

      const [bizList, bankList, tokenList, apmData, overview, readerList] = await Promise.all([
        businessesApi.list().catch(() => []),
        settingsApi.listBanks().catch(() => []),
        settingsApi.listTokens().catch(() => []),
        settingsApi.getTelemetry().catch(() => null),
        settingsApi.getSettings().catch(() => null),
        terminalApi.listReaders().catch(() => []),
      ]);
      if (Array.isArray(bizList) && bizList.length > 0) {
        setBusiness(bizList[0]);
      }
      setBanks(Array.isArray(bankList) ? bankList : []);
      setTokens(Array.isArray(tokenList) ? tokenList : []);
      setTelemetry(apmData);
      setPlanOverview(overview);
      setReaders(Array.isArray(readerList) ? readerList : []);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search);
      if (params.get('tab')?.toLowerCase() === 'security') {
        setActiveTab('SECURITY');
      }
    }
    loadSettings();
  }, []);

  useEffect(() => {
    if (user && !isCompanyAdmin) {
      setActiveTab('SECURITY');
    }
  }, [user, isCompanyAdmin]);

  const handleRegisterReader = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!regCode.trim() || !readerLabel.trim()) return;
    setRegisteringReader(true);
    setReaderMsg(null);
    try {
      const res = await terminalApi.registerReader({
        registration_code: regCode.trim(),
        label: readerLabel.trim(),
      });
      setReaderMsg({ type: 'success', text: `Maquininha "${res.label}" (${res.stripe_reader_id}) pareada com sucesso!` });
      setRegCode('');
      setReaderLabel('');
      await loadSettings();
    } catch (err: any) {
      setReaderMsg({ type: 'error', text: err?.message || 'Falha ao parear maquininha no Stripe Terminal.' });
    } finally {
      setRegisteringReader(false);
    }
  };

  const handleCreateBank = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newBankKey.trim()) return;
    setCreatingBank(true);
    try {
      await settingsApi.createBank({
        bank_name: newBankName,
        api_key: newBankKey.trim(),
      });
      setNewBankKey('');
      await loadSettings();
    } catch (err: any) {
      alert(err?.message || 'Erro ao conectar integração bancária.');
    } finally {
      setCreatingBank(false);
    }
  };

  const handleDeleteBank = async (id: string) => {
    try {
      await settingsApi.deleteBank(id);
      await loadSettings();
    } catch (err: any) {
      alert(err?.message || 'Erro ao remover integração bancária.');
    }
  };

  const handleCreateToken = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTokenName.trim()) return;
    setCreatingToken(true);
    try {
      const created = await settingsApi.createToken(newTokenName.trim());
      setNewTokenName('');
      if (created?.plain_token) {
        setNewlyCreatedPlainToken(created.plain_token);
      }
      await loadSettings();
    } catch (err: any) {
      alert(err?.message || 'Erro ao gerar chave de API.');
    } finally {
      setCreatingToken(false);
    }
  };

  const handleRevokeToken = async (id: string) => {
    try {
      await settingsApi.revokeToken(id);
      await loadSettings();
    } catch (err: any) {
      alert(err?.message || 'Erro ao revogar token.');
    }
  };

  const handleRotateSecrets = async () => {
    setRotatingSecrets(true);
    setRotationResult(null);
    try {
      const res = await settingsApi.rotateSecrets();
      setRotationResult(
        `Rotação MultiFernet concluída (${res.rotated_bank_integrations} integrações bancárias e ${res.rotated_totp_secrets} TOTP re-criptografados com bloqueio SELECT FOR UPDATE).`
      );
      await loadSettings();
    } catch (err: any) {
      alert(err?.message || 'Erro ao rotacionar chaves.');
    } finally {
      setRotatingSecrets(false);
    }
  };

  const copyPlainToken = () => {
    if (!newlyCreatedPlainToken) return;
    navigator.clipboard.writeText(newlyCreatedPlainToken);
    setCopiedToken(true);
    setTimeout(() => setCopiedToken(false), 2000);
  };

  const renderMfaAndPasswordSection = () => (
    <div className="space-y-6">
      {/* Card: Autenticação em 2 Etapas (2FA / Authenticator App — Opcional p/ Clientes) */}
      <div className="bg-[#F8FAFC] border border-[#E2E8F0] rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <h3 className="text-base font-extrabold text-[#0F172A] flex items-center gap-2">
              <Smartphone size={18} className="text-[#B8860B]" />
              Autenticação em 2 Etapas (2FA / Aplicativo Autenticador)
            </h3>
            <p className="text-xs text-[#475569] leading-relaxed max-w-2xl">
              {mfaStatus?.is_mandatory
                ? 'Sua conta possui nível Super Administrador da plataforma, com proteção 2FA obrigatória (ENFORCE_ADMIN_MFA ativo).'
                : '100% opcional para clientes INHO: ative ou desative quando desejar usando Google Authenticator, Microsoft Authenticator ou Authy no celular.'}{' '}
              <Link
                href="/tutorial-authenticator"
                target="_blank"
                className="text-[#8B6508] font-bold hover:underline"
              >
                Ver passo a passo ilustrado &rarr;
              </Link>
            </p>
          </div>

          <span
            className={`px-3 py-1 rounded-full text-[11px] font-extrabold uppercase tracking-wider border ${
              mfaStatus?.is_mfa_enabled
                ? 'bg-emerald-50 text-emerald-800 border-emerald-300'
                : mfaStatus?.is_mandatory
                ? 'bg-amber-50 text-amber-800 border-amber-300'
                : 'bg-white text-slate-600 border-slate-300'
            }`}
          >
            {mfaStatus?.is_mfa_enabled
              ? mfaStatus?.is_mandatory
                ? '2FA Ativo (Obrigatório)'
                : '2FA Ativo (Opcional)'
              : mfaStatus?.is_mandatory
              ? 'Pendente de Ativação'
              : 'Desativado (Opcional)'}
          </span>
        </div>

        {mfaFeedback && (
          <div
            className={`p-3 rounded-xl text-xs font-bold border ${
              mfaFeedback.type === 'ok'
                ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                : 'bg-red-50 text-red-700 border-red-200'
            }`}
          >
            {mfaFeedback.text}
          </div>
        )}

        {!mfaStatus?.is_mfa_enabled && !mfaSetupDraft && (
          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <p className="text-xs text-[#64748B]">
              Ao clicar ao lado, geraremos o QR Code exclusivo da sua conta ({user?.email || 'usuário ativo'}). O 2FA só passa a valer depois que você confirmar os 6 dígitos.
            </p>
            <button
              type="button"
              onClick={handleStartMfaSetup}
              disabled={mfaBusy}
              className="inline-flex items-center gap-2 bg-gradient-to-r from-[#9A6F0B] via-[#C59B27] to-[#9A6F0B] text-white font-extrabold px-4 py-2.5 rounded-xl text-xs uppercase tracking-wider shadow-sm hover:brightness-105 disabled:opacity-50 transition-all"
            >
              <ShieldCheck size={15} />
              {mfaBusy ? 'Gerando QR Code...' : 'Ativar 2FA (Gerar QR Code)'}
            </button>
          </div>
        )}

        {mfaSetupDraft && (
          <div className="bg-white border border-amber-200 rounded-2xl p-5 space-y-5 animate-fade-in">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-5 items-center">
              <div className="flex flex-col items-center justify-center bg-[#F8FAFC] border border-slate-200 rounded-2xl p-4">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={mfaSetupDraft.qrDataUrl}
                  alt="QR Code Authenticator 2FA"
                  className="w-44 h-44 rounded-xl border border-slate-200 bg-white p-1"
                />
                <span className="text-[10px] font-bold text-[#64748B] uppercase tracking-wider mt-2 text-center">
                  Aponte a câmera do Authenticator
                </span>
              </div>

              <div className="md:col-span-2 space-y-4">
                <div>
                  <label className="text-[11px] font-mono uppercase text-[#64748B] block mb-1">
                    1. Ou digite a chave manual no aplicativo:
                  </label>
                  <div className="flex items-center gap-2">
                    <code className="flex-1 bg-[#F8FAFC] border border-slate-200 rounded-xl px-3 py-2 text-xs font-mono font-bold text-[#0F172A] select-all break-all">
                      {mfaSetupDraft.secret}
                    </code>
                    <button
                      type="button"
                      onClick={() => {
                        navigator.clipboard.writeText(mfaSetupDraft.secret);
                        setCopiedSecret(true);
                        setTimeout(() => setCopiedSecret(false), 2000);
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs font-bold text-[#0F172A]"
                    >
                      {copiedSecret ? <Check size={14} className="text-emerald-600" /> : <Copy size={14} />}
                      {copiedSecret ? 'Copiado' : 'Copiar'}
                    </button>
                  </div>
                </div>

                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="text-[11px] font-mono uppercase text-[#64748B]">
                      2. Guarde seus 8 códigos de emergência (uso único caso perca o celular):
                    </label>
                    <button
                      type="button"
                      onClick={() => {
                        navigator.clipboard.writeText(mfaSetupDraft.backup_codes.join('\n'));
                        setCopiedBackup(true);
                        setTimeout(() => setCopiedBackup(false), 2000);
                      }}
                      className="inline-flex items-center gap-1 text-[11px] font-bold text-[#8B6508] hover:underline"
                    >
                      {copiedBackup ? <Check size={12} /> : <Copy size={12} />}
                      {copiedBackup ? 'Códigos copiados!' : 'Copiar todos'}
                    </button>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 bg-[#F8FAFC] border border-slate-200 rounded-xl p-3">
                    {mfaSetupDraft.backup_codes.map((bc) => (
                      <span
                        key={bc}
                        className="text-[11px] font-mono font-bold text-[#0F172A] bg-white border border-slate-200 rounded-lg px-2 py-1 text-center select-all"
                      >
                        {bc}
                      </span>
                    ))}
                  </div>
                </div>

                <form onSubmit={handleConfirmMfaVerify} className="flex flex-wrap items-end gap-3 pt-1">
                  <div className="flex-1 min-w-[180px]">
                    <label className="text-[11px] font-mono uppercase text-[#0F172A] font-bold block mb-1">
                      3. Digite o código de 6 dígitos gerado no celular *
                    </label>
                    <input
                      type="text"
                      inputMode="numeric"
                      maxLength={6}
                      required
                      value={mfaVerifyCode}
                      onChange={(e) => setMfaVerifyCode(e.target.value.replace(/\D/g, ''))}
                      placeholder="000000"
                      className="w-full bg-[#F8FAFC] border border-slate-300 rounded-xl px-3.5 py-2.5 text-sm font-mono font-extrabold tracking-widest text-[#0F172A] outline-none focus:border-[#B8860B] focus:bg-white"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={mfaBusy}
                    className="bg-emerald-600 hover:bg-emerald-700 text-white font-extrabold px-5 py-2.5 rounded-xl text-xs uppercase tracking-wider transition-all disabled:opacity-50"
                  >
                    {mfaBusy ? 'Validando...' : 'Confirmar e Ativar 2FA'}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setMfaSetupDraft(null);
                      setMfaVerifyCode('');
                    }}
                    className="px-4 py-2.5 rounded-xl border border-slate-200 text-xs font-bold text-slate-600 hover:bg-slate-100"
                  >
                    Cancelar
                  </button>
                </form>
              </div>
            </div>
          </div>
        )}

        {mfaStatus?.is_mfa_enabled && (
          <div className="pt-2 border-t border-slate-200 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="text-xs text-[#334155]">
                Proteção TOTP ativa para <strong>{user?.email}</strong>
                {typeof mfaStatus.backup_codes_remaining === 'number' && (
                  <span className="ml-2 text-[#64748B]">
                    ({mfaStatus.backup_codes_remaining} códigos de emergência disponíveis)
                  </span>
                )}
              </div>

              {mfaStatus.is_mandatory ? (
                <span className="inline-flex items-center gap-1.5 text-xs font-bold text-[#8B6508] bg-amber-50 border border-amber-200 px-3 py-1.5 rounded-xl">
                  <Lock size={13} /> Obrigatório para Super Admin
                </span>
              ) : !mfaDisableOpen ? (
                <button
                  type="button"
                  onClick={() => {
                    setMfaFeedback(null);
                    setMfaDisableOpen(true);
                  }}
                  className="px-4 py-2 rounded-xl border border-red-300 bg-white hover:bg-red-50 text-red-700 text-xs font-extrabold uppercase tracking-wider transition-all"
                >
                  Desativar 2FA
                </button>
              ) : null}
            </div>

            {!mfaStatus.is_mandatory && mfaDisableOpen && (
              <form
                onSubmit={handleConfirmMfaDisable}
                className="bg-white border border-red-200 rounded-xl p-4 grid grid-cols-1 md:grid-cols-3 gap-3 items-end animate-fade-in"
              >
                <div>
                  <label className="text-[11px] font-mono uppercase text-[#64748B] block mb-1">
                    Confirme com sua Senha Atual
                  </label>
                  <input
                    type="password"
                    value={mfaDisablePassword}
                    onChange={(e) => setMfaDisablePassword(e.target.value)}
                    placeholder="Sua senha atual"
                    className="w-full bg-[#F8FAFC] border border-slate-300 rounded-lg p-2.5 text-xs text-[#0F172A] outline-none focus:border-red-400"
                  />
                </div>
                <div>
                  <label className="text-[11px] font-mono uppercase text-[#64748B] block mb-1">
                    Ou Código 2FA / Emergência
                  </label>
                  <input
                    type="text"
                    value={mfaDisableCode}
                    onChange={(e) => setMfaDisableCode(e.target.value)}
                    placeholder="6 dígitos ou XXXX-XXXX"
                    className="w-full bg-[#F8FAFC] border border-slate-300 rounded-lg p-2.5 text-xs font-mono text-[#0F172A] outline-none focus:border-red-400"
                  />
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="submit"
                    disabled={mfaBusy}
                    className="flex-1 bg-red-600 hover:bg-red-700 text-white font-extrabold px-4 py-2.5 rounded-lg text-xs uppercase tracking-wider transition-all disabled:opacity-50"
                  >
                    {mfaBusy ? 'Desativando...' : 'Confirmar Desativação'}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setMfaDisableOpen(false);
                      setMfaDisablePassword('');
                      setMfaDisableCode('');
                    }}
                    className="px-3 py-2.5 rounded-lg border border-slate-200 text-xs font-bold text-slate-600 hover:bg-slate-100"
                  >
                    Cancelar
                  </button>
                </div>
              </form>
            )}
          </div>
        )}
      </div>

      {/* Card: Segurança da Conta — Trocar Minha Senha */}
      <div className="bg-[#F8FAFC] border border-[#E2E8F0] rounded-2xl p-5 space-y-4">
        <div>
          <h3 className="text-base font-bold text-[#0F172A] flex items-center gap-2">
            <Key size={17} className="text-inho-teal" />
            Segurança da Conta — Trocar Minha Senha
          </h3>
          <p className="text-xs text-inho-muted mt-0.5">
            Altere sua senha pessoal de acesso à plataforma quando desejar.
          </p>
        </div>

        {pwdFeedback && (
          <div
            className={`p-3 rounded-xl text-xs font-bold border ${
              pwdFeedback.type === 'ok'
                ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                : 'bg-red-50 text-red-700 border-red-200'
            }`}
          >
            {pwdFeedback.text}
          </div>
        )}

        <form onSubmit={handleSettingsChangePassword} className="grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
          <div>
            <label className="text-[11px] font-mono uppercase text-inho-muted block mb-1">
              Senha Atual *
            </label>
            <input
              type="password"
              required
              value={currPwd}
              onChange={(e) => setCurrPwd(e.target.value)}
              placeholder="Sua senha atual"
              className="w-full bg-white border border-inho-border rounded-lg p-2.5 text-xs text-[#0F172A] outline-none focus:border-inho-teal"
            />
          </div>
          <div>
            <label className="text-[11px] font-mono uppercase text-inho-muted block mb-1">
              Nova Senha (mín. 8 caract.) *
            </label>
            <input
              type="password"
              required
              value={newPwd}
              onChange={(e) => setNewPwd(e.target.value)}
              placeholder="Nova senha"
              className="w-full bg-white border border-inho-border rounded-lg p-2.5 text-xs text-[#0F172A] outline-none focus:border-inho-teal"
            />
          </div>
          <div>
            <label className="text-[11px] font-mono uppercase text-inho-muted block mb-1">
              Confirmar Nova Senha *
            </label>
            <input
              type="password"
              required
              value={confPwd}
              onChange={(e) => setConfPwd(e.target.value)}
              placeholder="Repita a nova senha"
              className="w-full bg-white border border-inho-border rounded-lg p-2.5 text-xs text-[#0F172A] outline-none focus:border-inho-teal"
            />
          </div>
          <button
            type="submit"
            disabled={pwdSaving}
            className="bg-inho-teal hover:bg-[#9A6F0B] text-white font-extrabold px-4 py-2.5 rounded-lg text-xs uppercase tracking-wider transition-all"
          >
            {pwdSaving ? 'Atualizando...' : 'Trocar Senha'}
          </button>
        </form>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-inho-black p-6 lg:p-8">
      <div className="max-w-5xl mx-auto space-y-6">
        {/* Header */}
        <div className="flex items-center justify-between gap-4 border-b border-inho-border pb-6">
          <div className="flex items-center gap-4">
            <Link
              href="/dashboard"
              className="text-inho-muted hover:text-[#0F172A] transition-colors bg-inho-dark p-2 rounded-xl"
            >
              <ArrowLeft size={20} />
            </Link>
            <div>
              <h1 className="text-2xl font-bold text-[#0F172A] flex items-center gap-2">
                Configurações da Empresa & Suporte Oficial
                <Settings size={22} className="text-[#64748B]" />
              </h1>
              <p className="text-xs text-inho-muted mt-1">
                Gerencie dados da sua empresa, regras e documentos da IA, conexões bancárias, maquininhas e canais de suporte.
              </p>
            </div>
          </div>
          <button
            onClick={loadSettings}
            className="bg-[#F1F5F9] hover:bg-[#F1F5F9] text-[#0F172A] border border-[#E2E8F0] p-2.5 rounded-xl transition-colors"
            title="Recarregar configurações"
          >
            <RefreshCw size={16} className={loading ? 'animate-spin text-inho-teal' : ''} />
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-8">
          {/* Lateral Menu */}
          <div className="space-y-2">
            {isCompanyAdmin && (
              <button
                onClick={() => setActiveTab('COMPANY')}
                className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl text-xs font-bold transition-all ${
                  activeTab === 'COMPANY'
                    ? 'bg-inho-teal/10 text-inho-teal border border-inho-teal/30'
                    : 'text-inho-muted hover:bg-[#F1F5F9] hover:text-[#0F172A]'
                }`}
              >
                <Building2 size={16} /> Dados da Empresa
              </button>
            )}
            <button
              onClick={() => setActiveTab('SECURITY')}
              className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl text-xs font-bold transition-all ${
                activeTab === 'SECURITY'
                  ? 'bg-emerald-500/10 text-emerald-800 border border-emerald-500/30 font-extrabold'
                  : 'text-inho-muted hover:bg-[#F1F5F9] hover:text-[#0F172A]'
              }`}
            >
              <ShieldCheck size={16} className="text-emerald-700" /> Segurança &amp; 2FA {mfaStatus?.is_mfa_enabled ? '(Ativo)' : '(Opcional)'}
            </button>
            {isCompanyAdmin && (
              <>
                <button
                  onClick={() => setActiveTab('BANKS')}
                  className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl text-xs font-bold transition-all ${
                    activeTab === 'BANKS'
                      ? 'bg-inho-teal/10 text-inho-teal border border-inho-teal/30'
                      : 'text-inho-muted hover:bg-[#F1F5F9] hover:text-[#0F172A]'
                  }`}
                >
                  <CreditCard size={16} /> Integrações Bancárias ({banks.length})
                </button>
                <button
                  onClick={() => setActiveTab('API')}
                  className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl text-xs font-bold transition-all ${
                    activeTab === 'API'
                      ? 'bg-inho-teal/10 text-inho-teal border border-inho-teal/30'
                      : 'text-inho-muted hover:bg-[#F1F5F9] hover:text-[#0F172A]'
                  }`}
                >
                  <Key size={16} /> Chaves de API ({tokens.length})
                </button>
                <button
                  onClick={() => setActiveTab('ORBRICK_RAG')}
                  className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl text-xs font-bold transition-all ${
                    activeTab === 'ORBRICK_RAG'
                      ? 'bg-amber-500/10 text-[#8B6508] border border-amber-500/30 font-extrabold'
                      : 'text-inho-muted hover:bg-[#F1F5F9] hover:text-[#0F172A]'
                  }`}
                >
                  <BookOpen size={16} className="text-[#B8860B]" /> Regras e Documentos da Empresa
                </button>
                <button
                  onClick={() => setActiveTab('ORBRICK_SIMULATOR')}
                  className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl text-xs font-bold transition-all ${
                    activeTab === 'ORBRICK_SIMULATOR'
                      ? 'bg-red-500/10 text-red-600 border border-red-500/30 font-extrabold'
                      : 'text-inho-muted hover:bg-[#F1F5F9] hover:text-[#0F172A]'
                  }`}
                >
                  <ShieldAlert size={16} className="text-red-600" /> Simulador Cyber Safety
                </button>
                <button
                  onClick={() => setActiveTab('TERMINAL_POS')}
                  className={`flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-extrabold uppercase tracking-wider transition-all ${
                    activeTab === 'TERMINAL_POS'
                      ? 'bg-gradient-to-r from-[#9A6F0B] to-[#C59B27] text-white shadow-sm'
                      : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
                  }`}
                >
                  <CreditCard size={15} /> Maquininha (Stripe Terminal)
                </button>
                <button
                  onClick={() => setActiveTab('TELEMETRY')}
                  className={`w-full flex items-center gap-3 px-4 py-3 rounded-xl text-xs font-bold transition-all ${
                    activeTab === 'TELEMETRY'
                      ? 'bg-inho-teal/10 text-inho-teal border border-inho-teal/30'
                      : 'text-inho-muted hover:bg-[#F1F5F9] hover:text-[#0F172A]'
                  }`}
                >
                  <Activity size={16} /> Telemetria APM & KMS
                </button>
              </>
            )}
          </div>

          {/* Content Area */}
          <div className="md:col-span-3">
            {activeTab === 'COMPANY' && (
              <div className="glassmorphism p-6 rounded-2xl border border-inho-border space-y-6 animate-fade-in">
                {/* Card Fase 3: Sistema 100% na Nuvem, Implantação Assistida & Suporte Oficial */}
                <div className="bg-emerald-50/70 border border-emerald-200 rounded-2xl p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-extrabold text-[#0F172A] flex items-center gap-2">
                      <Shield size={17} className="text-emerald-700" />
                      Sistema 100% na Nuvem (Sem Instalação Local) &amp; Suporte Oficial Orbe INHO
                    </h3>
                    <span className="px-2.5 py-0.5 rounded-full bg-white border border-emerald-300 text-[10px] font-extrabold text-emerald-800 uppercase">
                      Backup Criptografado &amp; Atualização Automática
                    </span>
                  </div>
                  <p className="text-xs text-[#334155] leading-relaxed">
                    O Orbe INHO roda integralmente na nuvem pelo navegador (ou pelo atalho fixado na Área de Trabalho), com cópia de segurança automática e proteção contínua. Você nunca precisa instalar executáveis ou atualizar computadores manualmente.
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1 text-xs">
                    <div className="bg-white p-3 rounded-xl border border-emerald-200">
                      <p className="font-extrabold text-[#0F172A]">1. Carga Inicial Assistida</p>
                      <p className="text-[11px] text-[#64748B] mt-0.5">
                        Apoio na importação da sua planilha inicial, configuração das regras da empresa e primeiro acesso da equipe.
                      </p>
                    </div>
                    <div className="bg-white p-3 rounded-xl border border-emerald-200">
                      <p className="font-extrabold text-[#0F172A]">2. Canal Oficial de Chamados</p>
                      <p className="text-[11px] text-[#64748B] mt-0.5">
                        Botão <strong>Anotar / Reportar problema</strong> no rodapé (captura a tela automaticamente) e WhatsApp oficial.
                      </p>
                    </div>
                    <div className="bg-white p-3 rounded-xl border border-emerald-200">
                      <p className="font-extrabold text-[#0F172A]">3. Prazos &amp; Treinamento</p>
                      <p className="text-[11px] text-[#64748B] mt-0.5">
                        Resposta prioritária em até 4h úteis, sessões curtas para operadores e <strong>Orbe IA Tutora 24h</strong>.
                      </p>
                    </div>
                  </div>
                </div>

                {/* Card: Plano & Franquia da Instituição (Novos Planos 05/11/2026) */}
                <div className="bg-gradient-to-br from-[#0F172A] to-[#1E293B] text-white p-6 rounded-2xl border border-inho-border shadow-xl space-y-5">
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-4">
                    <div>
                      <span className="text-[10px] font-mono tracking-widest text-inho-teal uppercase block">
                        Governança de Licenciamento &amp; Franquias
                      </span>
                      <h3 className="text-xl font-bold flex items-center gap-2 mt-0.5">
                        <CreditCard size={20} className="text-inho-teal" />
                        Plano &amp; Franquia da Instituição
                      </h3>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className={`px-3 py-1 rounded-full text-xs font-bold tracking-wide ${
                        (planOverview?.plan_tier || business?.plan_tier) === 'INHO_COOPERATIVA_OURO'
                          ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                          : (planOverview?.plan_tier || business?.plan_tier) === 'INHO_PRO_IA'
                          ? 'bg-purple-500/20 text-purple-300 border border-purple-500/40'
                          : 'bg-teal-500/20 text-teal-300 border border-teal-500/40'
                      }`}>
                        {planOverview?.plan_details?.badge || 'PADRÃO EXECUTIVO OURO'}
                      </span>
                      <span className="text-xs font-mono text-slate-400 bg-white/5 px-2.5 py-1 rounded-lg">
                        {planOverview?.billing_cycle === 'ANNUAL' ? 'Ciclo Anual' : 'Ciclo Mensal'}
                      </span>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
                    {/* Operadores */}
                    <div className="bg-white/5 border border-white/10 rounded-xl p-4">
                      <div className="text-xs font-mono text-slate-400 uppercase">Operadores Ativos</div>
                      <div className="text-2xl font-extrabold text-white mt-1">
                        {planOverview?.operators_count ?? 2} <span className="text-xs font-normal text-slate-400">/ {planOverview?.max_operators ?? business?.max_operators ?? 25} inclusos</span>
                      </div>
                      <div className="text-[11px] text-emerald-400 mt-1 flex items-center gap-1">
                        <CheckCircle2 size={12} /> RBAC Multi-Nível Ativo
                      </div>
                    </div>

                    {/* Diretrizes RAG */}
                    <div className="bg-white/5 border border-white/10 rounded-xl p-4">
                      <div className="text-xs font-mono text-slate-400 uppercase">Base RAG / Treinamento</div>
                      <div className="text-2xl font-extrabold text-white mt-1">
                        {planOverview?.rag_chunks_count ?? 2} <span className="text-xs font-normal text-slate-400">diretrizes</span>
                      </div>
                      <div className="text-[11px] text-emerald-400 mt-1 flex items-center gap-1">
                        <CheckCircle2 size={12} /> {planOverview?.ai_rag_enabled ?? true ? 'Upload PDF/DOCX Liberado' : 'Consulte Upgrade'}
                      </div>
                    </div>

                    {/* Cota IA Mensal */}
                    <div className="bg-white/5 border border-white/10 rounded-xl p-4">
                      <div className="text-xs font-mono text-slate-400 uppercase">Franquia OrBrick-IA</div>
                      <div className="text-2xl font-extrabold text-inho-teal mt-1">
                        {planOverview?.monthly_ai_quota ?? business?.monthly_ai_quota ?? 5000} <span className="text-xs font-normal text-slate-400">mensagens/mês</span>
                      </div>
                      <div className="text-[11px] text-slate-400 mt-1">
                        Inferência c/ Kill-Switch Zero-Trust
                      </div>
                    </div>

                    {/* Valor do Plano */}
                    <div className="bg-white/5 border border-white/10 rounded-xl p-4">
                      <div className="text-xs font-mono text-slate-400 uppercase">Investimento</div>
                      <div className="text-2xl font-extrabold text-amber-400 mt-1">
                        R$ {((planOverview?.monthly_price_cents ?? business?.monthly_price_cents ?? 99000) / 100).toFixed(2).replace('.', ',')}
                        <span className="text-xs font-normal text-slate-400">/mês</span>
                      </div>
                      <div className="text-[11px] text-slate-400 mt-1">
                        Fatura &amp; NFS-e Automáticas
                      </div>
                    </div>
                  </div>

                  <div className="bg-white/5 border border-white/10 rounded-xl p-4 text-xs text-slate-300 flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-4">
                      <span className="font-bold text-white">Módulos Habilitados:</span>
                      <span className="inline-flex items-center gap-1 text-emerald-400">✓ Core ERP &amp; PDV</span>
                      <span className="inline-flex items-center gap-1 text-emerald-400">✓ Central WhatsApp OrBrick</span>
                      <span className="inline-flex items-center gap-1 text-emerald-400">✓ CBM &amp; RFM Preditivo</span>
                      <span className="inline-flex items-center gap-1 text-emerald-400">✓ Cooperativismo &amp; Open Finance</span>
                    </div>
                    <Link
                      href="https://orbesystems.com.br/assinar"
                      target="_blank"
                      className="text-inho-teal hover:underline font-mono text-xs"
                    >
                      Ver Tabela Comercial &rarr;
                    </Link>
                  </div>
                </div>

                <h2 className="text-lg font-bold text-[#0F172A] border-b border-inho-border pb-3">
                  Perfil da Organização (Tenant Ativo)
                </h2>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="text-xs font-mono uppercase text-inho-muted block mb-1">
                      Razão Social / Nome da Organização
                    </label>
                    <input
                      type="text"
                      readOnly
                      value={business?.name || 'Orbe Systems / Cooperativa INHO'}
                      className="w-full bg-inho-dark border border-inho-border rounded-lg p-2.5 text-sm text-[#0F172A] outline-none"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-mono uppercase text-inho-muted block mb-1">CNPJ</label>
                    <input
                      type="text"
                      readOnly
                      value={business?.cnpj || 'Não informado'}
                      className="w-full bg-inho-dark border border-inho-border rounded-lg p-2.5 text-sm text-[#0F172A] font-mono outline-none"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-mono uppercase text-inho-muted block mb-1">
                      Categoria Operacional
                    </label>
                    <input
                      type="text"
                      readOnly
                      value={business?.category || 'COOPERATIVA'}
                      className="w-full bg-inho-dark border border-inho-border rounded-lg p-2.5 text-sm text-inho-teal font-mono outline-none"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-mono uppercase text-inho-muted block mb-1">
                      Tenant ID (Isolamento Multi-Tenant)
                    </label>
                    <input
                      type="text"
                      readOnly
                      value={business?.id || 'Ativo'}
                      className="w-full bg-inho-dark border border-inho-border rounded-lg p-2.5 text-xs text-[#64748B] font-mono outline-none"
                    />
                  </div>
                </div>

                {/* Segurança da Conta: 2FA Opcional + Troca de Senha */}
                <div className="pt-4 border-t border-inho-border">
                  {renderMfaAndPasswordSection()}
                </div>
              </div>
            )}

            {activeTab === 'SECURITY' && (
              <div className="glassmorphism p-6 rounded-2xl border border-inho-border space-y-6 animate-fade-in">
                <div className="border-b border-inho-border pb-4">
                  <h2 className="text-lg font-extrabold text-[#0F172A] flex items-center gap-2">
                    <ShieldCheck size={20} className="text-emerald-700" />
                    Configurações de Segurança da Conta ({user?.full_name || user?.email})
                  </h2>
                  <p className="text-xs text-inho-muted mt-1">
                    Gerencie sua verificação em 2 etapas (QR Code Authenticator — opcional para clientes) e sua senha pessoal de acesso.
                  </p>
                </div>
                {renderMfaAndPasswordSection()}
              </div>
            )}

            {activeTab === 'BANKS' && (
              <div className="glassmorphism p-6 rounded-2xl border border-inho-border space-y-6 animate-fade-in">
                <div>
                  <h2 className="text-lg font-bold text-[#0F172A]">Integrações Bancárias & Webhooks PIX/Boleto</h2>
                  <p className="text-xs text-inho-muted mt-0.5">
                    As credenciais são criptografadas com AES-256 (MultiFernet) antes de persistirem no banco.
                  </p>
                </div>

                <form
                  onSubmit={handleCreateBank}
                  className="bg-inho-dark/70 border border-inho-border p-4 rounded-xl grid grid-cols-1 md:grid-cols-3 gap-3 items-end"
                >
                  <div>
                    <label className="text-[11px] font-mono uppercase text-inho-muted block mb-1">
                      Instituição Bancária
                    </label>
                    <select
                      value={newBankName}
                      onChange={(e) => setNewBankName(e.target.value)}
                      className="w-full bg-[#F1F5F9] border border-inho-border rounded-lg p-2 text-xs text-[#0F172A] outline-none focus:border-inho-teal"
                    >
                      <option value="BANCO_INTER">Banco Inter (PIX & Boleto)</option>
                      <option value="CORA">Banco Cora</option>
                      <option value="ASAAS">Asaas Pagamentos</option>
                      <option value="SICOOB">Sicoob Cooperativo</option>
                      <option value="SICREDI">Sicredi</option>
                      <option value="ITAU">Itaú Empresas</option>
                    </select>
                  </div>
                  <div>
                    <label className="text-[11px] font-mono uppercase text-inho-muted block mb-1">
                      API Key / Client Secret *
                    </label>
                    <input
                      type="password"
                      required
                      value={newBankKey}
                      onChange={(e) => setNewBankKey(e.target.value)}
                      placeholder="Cole a chave secreta da API bancária..."
                      className="w-full bg-[#F1F5F9] border border-inho-border rounded-lg p-2 text-xs text-[#0F172A] outline-none focus:border-inho-teal"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={creatingBank}
                    className="bg-inho-teal hover:bg-[#9A6F0B] text-white font-black px-4 py-2 rounded-lg text-xs transition-all flex items-center justify-center gap-1.5"
                  >
                    <Plus size={14} /> {creatingBank ? 'Criptografando...' : 'Conectar Banco'}
                  </button>
                </form>

                <div className="space-y-3">
                  {banks.length === 0 ? (
                    <div className="p-8 text-center text-xs text-inho-muted border border-dashed border-inho-border rounded-xl">
                      Nenhuma integração bancária configurada para esta empresa.
                    </div>
                  ) : (
                    banks.map((b) => (
                      <div
                        key={b.id}
                        className="p-4 rounded-xl bg-inho-dark border border-inho-border flex items-center justify-between"
                      >
                        <div className="flex items-center gap-4">
                          <div className="w-10 h-10 rounded-lg bg-[#F1F5F9] flex items-center justify-center text-inho-teal font-black font-mono">
                            {b.bank_name.substring(0, 2)}
                          </div>
                          <div>
                            <h3 className="text-sm font-bold text-[#0F172A] flex items-center gap-2">
                              {b.bank_name}
                              {b.is_active && <CheckCircle2 size={14} className="text-emerald-700" />}
                            </h3>
                            <p className="text-[11px] text-inho-muted font-mono mt-0.5">{b.webhook_url}</p>
                          </div>
                        </div>
                        <button
                          onClick={() => handleDeleteBank(b.id)}
                          className="text-xs text-red-700 hover:underline flex items-center gap-1"
                        >
                          <Trash2 size={14} /> Desconectar
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}

            {activeTab === 'API' && (
              <div className="glassmorphism p-6 rounded-2xl border border-inho-border space-y-6 animate-fade-in">
                <div>
                  <h2 className="text-lg font-bold text-[#0F172A] flex items-center gap-2">
                    <Shield size={18} className="text-inho-teal" /> Chaves de API (Personal Access Tokens)
                  </h2>
                  <p className="text-xs text-inho-muted mt-0.5">
                    Tokens autenticados via SHA-256 para integrações externas com N8N, ERPs e Webhooks.
                  </p>
                </div>

                {newlyCreatedPlainToken && (
                  <div className="p-4 rounded-xl bg-inho-teal/10 border border-inho-teal/40 space-y-2">
                    <p className="text-xs font-bold text-inho-teal">
                      Copie sua nova chave de API agora — por segurança ela não será exibida novamente:
                    </p>
                    <div className="flex items-center justify-between gap-2 bg-white p-2.5 rounded-lg border border-inho-teal/30">
                      <code className="text-xs font-mono text-[#0F172A] break-all">{newlyCreatedPlainToken}</code>
                      <button
                        onClick={copyPlainToken}
                        className="px-3 py-1.5 rounded bg-inho-teal text-white font-bold text-xs flex items-center gap-1 shrink-0"
                      >
                        {copiedToken ? <Check size={13} /> : <Copy size={13} />}
                        {copiedToken ? 'Copiado' : 'Copiar'}
                      </button>
                    </div>
                  </div>
                )}

                <form onSubmit={handleCreateToken} className="flex gap-3">
                  <input
                    type="text"
                    required
                    value={newTokenName}
                    onChange={(e) => setNewTokenName(e.target.value)}
                    placeholder="Identificação do Token (Ex: Integração N8N / Contabilidade)"
                    className="flex-1 bg-inho-dark border border-inho-border rounded-xl px-4 py-2 text-xs text-[#0F172A] outline-none focus:border-inho-teal"
                  />
                  <button
                    type="submit"
                    disabled={creatingToken}
                    className="bg-[#F1F5F9] hover:bg-white/20 text-[#0F172A] font-bold px-4 py-2 rounded-xl text-xs transition-colors flex items-center gap-1.5"
                  >
                    <Plus size={14} /> {creatingToken ? 'Gerando...' : 'Gerar Novo Token'}
                  </button>
                </form>

                <div className="overflow-x-auto border border-inho-border rounded-xl">
                  <table className="w-full text-left text-sm text-inho-text">
                    <thead className="bg-inho-dark border-b border-inho-border text-inho-muted font-mono text-[10px] uppercase">
                      <tr>
                        <th className="px-4 py-3">Identificação</th>
                        <th className="px-4 py-3">Hash SHA-256</th>
                        <th className="px-4 py-3">Criado em</th>
                        <th className="px-4 py-3 text-right">Ação</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-inho-border/40 text-xs">
                      {tokens.length === 0 ? (
                        <tr>
                          <td colSpan={4} className="px-4 py-8 text-center text-inho-muted">
                            Nenhum token de API ativo.
                          </td>
                        </tr>
                      ) : (
                        tokens.map((t) => (
                          <tr key={t.id}>
                            <td className="px-4 py-3 font-bold text-[#0F172A]">{t.name}</td>
                            <td className="px-4 py-3 font-mono text-inho-muted">
                              {t.token_hash.substring(0, 16)}...
                            </td>
                            <td className="px-4 py-3 font-mono text-inho-muted">
                              {new Date(t.created_at).toLocaleDateString('pt-BR')}
                            </td>
                            <td className="px-4 py-3 text-right">
                              <button
                                onClick={() => handleRevokeToken(t.id)}
                                className="text-red-700 hover:bg-red-500/10 p-1.5 rounded transition-colors"
                                title="Revogar Token"
                              >
                                <Trash2 size={14} />
                              </button>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {activeTab === 'ORBRICK_RAG' && (
              <div className="space-y-4 animate-fade-in">
                <OrBrickRagCard />
              </div>
            )}

            {activeTab === 'ORBRICK_SIMULATOR' && (
              <div className="space-y-4 animate-fade-in">
                <OrBrickSimulatorCard />
              </div>
            )}

            {activeTab === 'TELEMETRY' && (
              <div className="glassmorphism p-6 rounded-2xl border border-inho-border space-y-6 animate-fade-in">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-inho-border pb-4">
                  <div>
                    <h2 className="text-lg font-bold text-[#0F172A] flex items-center gap-2">
                      <Activity size={18} className="text-inho-teal" /> Telemetria APM & Rotação MultiFernet
                    </h2>
                    <p className="text-xs text-inho-muted mt-0.5">
                      Monitoramento de latência em tempo real (LRU Eviction max {telemetry?.max_capacity || 300} rotas) e rotação de chaves.
                    </p>
                  </div>
                  <button
                    onClick={handleRotateSecrets}
                    disabled={rotatingSecrets}
                    className="bg-inho-teal/15 hover:bg-inho-teal/25 text-inho-teal border border-inho-teal/40 font-bold px-4 py-2 rounded-xl text-xs flex items-center gap-2 transition-all"
                  >
                    <RotateCw size={14} className={rotatingSecrets ? 'animate-spin' : ''} />
                    {rotatingSecrets ? 'Rotacionando...' : 'Rotacionar Chaves MultiFernet'}
                  </button>
                </div>

                {rotationResult && (
                  <div className="p-3.5 rounded-xl bg-green-500/10 border border-green-500/30 text-xs text-green-300 font-mono">
                    {rotationResult}
                  </div>
                )}

                <div className="overflow-x-auto border border-inho-border rounded-xl">
                  <table className="w-full text-left text-xs text-inho-text">
                    <thead className="bg-inho-dark border-b border-inho-border text-inho-muted font-mono text-[10px] uppercase">
                      <tr>
                        <th className="px-4 py-3">Rota Normalizada</th>
                        <th className="px-4 py-3">Req.</th>
                        <th className="px-4 py-3">Média (ms)</th>
                        <th className="px-4 py-3">Máx (ms)</th>
                        <th className="px-4 py-3">&gt;500ms</th>
                        <th className="px-4 py-3 text-right">Erros 5xx</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-inho-border/40 font-mono">
                      {!telemetry?.endpoints?.length ? (
                        <tr>
                          <td colSpan={6} className="px-4 py-8 text-center text-inho-muted">
                            Nenhuma métrica registrada ainda.
                          </td>
                        </tr>
                      ) : (
                        telemetry.endpoints.slice(0, 15).map((ep: any) => (
                          <tr key={ep.route} className="hover:bg-white/[0.02]">
                            <td className="px-4 py-2.5 text-[#0F172A] font-bold">{ep.route}</td>
                            <td className="px-4 py-2.5 text-inho-muted">{ep.requests}</td>
                            <td className="px-4 py-2.5 text-inho-teal">{ep.avg_ms} ms</td>
                            <td className="px-4 py-2.5 text-[#0F172A]">{ep.max_ms} ms</td>
                            <td className="px-4 py-2.5 text-amber-700">{ep.slow_requests_gt_500ms}</td>
                            <td
                              className={`px-4 py-2.5 text-right font-bold ${
                                ep.errors_5xx > 0 ? 'text-red-700' : 'text-emerald-700'
                              }`}
                            >
                              {ep.errors_5xx}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
