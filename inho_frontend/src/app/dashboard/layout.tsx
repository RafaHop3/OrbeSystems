'use client';

import { useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { Menu, ShieldCheck, Crown, Building2, KeyRound, X, Eye, EyeOff, HelpCircle, MonitorDown, Cloud } from 'lucide-react';
import { auth } from '@/lib/auth';
import { useAuth } from '@/lib/AuthContext';
import { authApi, sanitizeDisplayName } from '@/lib/api';
import Sidebar from '@/components/Sidebar';
import OrbeAssistantRoot from '@/components/OrbeAssistantRoot';
import QuickFeedbackWidget from '@/components/QuickFeedbackWidget';

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);
  const { user, activeBusinessId, setActiveBusinessId, isLoading } = useAuth();
  const [canRender, setCanRender] = useState(false);

  // PWA Install Prompt (Atalho na Área de Trabalho sem instalação local)
  const [deferredPwaPrompt, setDeferredPwaPrompt] = useState<any>(null);
  const [showPwaGuide, setShowPwaGuide] = useState(false);

  // Modal Global de Troca de Senha no Topo do Painel
  const [showPwdModal, setShowPwdModal] = useState(false);
  const [currPwd, setCurrPwd] = useState('');
  const [newPwd, setNewPwd] = useState('');
  const [confPwd, setConfPwd] = useState('');
  const [showPwds, setShowPwds] = useState(false);
  const [pwdLoading, setPwdLoading] = useState(false);
  const [pwdMsg, setPwdMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  useEffect(() => {
    const onBeforeInstall = (e: Event) => {
      e.preventDefault();
      setDeferredPwaPrompt(e);
    };
    const onOpenPwd = () => {
      setPwdMsg(null);
      setShowPwdModal(true);
    };
    window.addEventListener('beforeinstallprompt', onBeforeInstall);
    window.addEventListener('inho-open-password-modal', onOpenPwd);
    return () => {
      window.removeEventListener('beforeinstallprompt', onBeforeInstall);
      window.removeEventListener('inho-open-password-modal', onOpenPwd);
    };
  }, []);

  const handleInstallPwaShortcut = async () => {
    if (deferredPwaPrompt) {
      deferredPwaPrompt.prompt();
      try {
        await deferredPwaPrompt.userChoice;
      } catch {
        // ignore
      }
      setDeferredPwaPrompt(null);
    } else {
      setShowPwaGuide(true);
    }
  };

  const handleOpenScreenTutor = () => {
    if (typeof window !== 'undefined') {
      window.dispatchEvent(
        new CustomEvent('orbe-ai-open-tutor', {
          detail: { query: 'Como usar esta tela passo a passo em linguagem simples?' },
        })
      );
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPwdMsg(null);
    if (!currPwd.trim() || !newPwd.trim()) {
      setPwdMsg({ type: 'err', text: 'Preencha a senha atual e a nova senha.' });
      return;
    }
    if (newPwd.trim().length < 8) {
      setPwdMsg({ type: 'err', text: 'A nova senha deve ter no mínimo 8 caracteres.' });
      return;
    }
    if (newPwd.trim() !== confPwd.trim()) {
      setPwdMsg({ type: 'err', text: 'A confirmação da nova senha não confere.' });
      return;
    }
    setPwdLoading(true);
    try {
      await authApi.changePassword(currPwd.trim(), newPwd.trim());
      setPwdMsg({ type: 'ok', text: 'Senha alterada com sucesso!' });
      setCurrPwd('');
      setNewPwd('');
      setConfPwd('');
      setTimeout(() => {
        setShowPwdModal(false);
        setPwdMsg(null);
      }, 1500);
    } catch (err: any) {
      setPwdMsg({ type: 'err', text: err?.message || 'Erro ao alterar a senha. Verifique sua senha atual.' });
    } finally {
      setPwdLoading(false);
    }
  };

  useEffect(() => {
    if (isLoading) return;

    if (!auth.isAuthenticated() || auth.isExpired() || !user) {
      auth.clear();
      router.replace('/login');
    } else {
      const userBizId = (user as any).business_id ? String((user as any).business_id) : null;
      if (!activeBusinessId && userBizId) {
        setActiveBusinessId(userBizId);
        setCanRender(true);
      } else if (['admin', 'super_admin'].includes((user.role || '').toLowerCase()) && !activeBusinessId) {
        router.replace('/onboarding');
      } else {
        setCanRender(true);
      }
    }
  }, [router, user, activeBusinessId, setActiveBusinessId, isLoading]);

  if (!canRender) {
    return (
      <div className="min-h-screen bg-[#F8FAFC] flex items-center justify-center">
        <div className="w-9 h-9 border-2 border-[#B8860B] border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }

  return (
    <div className="flex min-h-screen bg-[#F8FAFC] text-[#0F172A] font-sans">
      {/* Sidebar */}
      <Sidebar mobileOpen={mobileOpen} setMobileOpen={setMobileOpen} />

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0 h-screen overflow-hidden">
        {/* Top Bar com linguagem clara, Tutora da Tela e Atalho na Área de Trabalho */}
        <header className="flex items-center justify-between px-4 sm:px-6 py-3 bg-white/95 backdrop-blur-md border-b border-[#E2E8F0] sticky top-0 z-20 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileOpen(true)}
              className="md:hidden p-1.5 text-[#475569] hover:text-[#0F172A] bg-[#F1F5F9] rounded-lg border border-[#E2E8F0] hover:border-[#B8860B] transition-colors"
            >
              <Menu size={18} />
            </button>
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#F1F5F9] border border-slate-200 text-[#0F172A] text-[10px] font-extrabold uppercase tracking-widest">
                <Crown size={11} className="text-[#B8860B]" />
                Orbe INHO
              </span>
              <span
                data-testid="active-tenant-header-badge"
                className="hidden sm:inline-flex items-center gap-1.5 text-xs font-extrabold text-[#0F172A] pl-2 border-l border-[#E2E8F0]"
              >
                <Building2 size={13} className="text-[#B8860B]" />
                {user?.business_name || 'Minha Empresa'}
              </span>
              {user?.full_name && (
                <span
                  data-testid="active-operator-header-badge"
                  className="hidden md:inline-flex items-center gap-1 text-[11px] font-semibold text-[#64748B] pl-2 border-l border-[#E2E8F0]"
                >
                  {sanitizeDisplayName(user.full_name)}
                </span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2">
            <div className="hidden xl:flex items-center gap-1.5 px-3 py-1 rounded-lg bg-emerald-50/70 border border-emerald-200 text-[11px] text-emerald-800 font-semibold">
              <Cloud size={13} className="text-emerald-600" />
              <span>Sistema 100% na nuvem (sem instalar)</span>
            </div>

            <button
              type="button"
              onClick={handleInstallPwaShortcut}
              className="hidden lg:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#F8FAFC] hover:bg-slate-100 border border-[#E2E8F0] text-[#334155] font-bold text-[11px] transition-all"
              title="Criar um ícone do Orbe INHO na Área de Trabalho mantendo tudo na nuvem"
            >
              <MonitorDown size={13} className="text-[#B8860B]" />
              <span>Fixar na Área de Trabalho</span>
            </button>

            <button
              type="button"
              onClick={handleOpenScreenTutor}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-sky-50 hover:bg-sky-100 border border-sky-200 text-sky-900 font-extrabold text-[11px] transition-all shadow-sm"
              title="Abrir a Orbe IA explicando passo a passo como usar esta tela (Alt+A)"
            >
              <HelpCircle size={13} className="text-sky-700" />
              <span className="hidden sm:inline">Como usar esta tela?</span>
              <span className="sm:hidden">Ajuda</span>
            </button>

            <button
              type="button"
              onClick={() => {
                setPwdMsg(null);
                setShowPwdModal(true);
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-amber-50/80 hover:bg-amber-100 border border-amber-300 text-[#8B6508] font-extrabold text-[11px] uppercase tracking-wider transition-all shadow-sm"
              title="Alterar sua senha de acesso quando desejar"
            >
              <KeyRound size={13} className="text-[#B8860B]" />
              <span className="hidden sm:inline">Trocar Senha</span>
            </button>
          </div>
        </header>

        {/* Scrollable Page Wrapper */}
        <main className="flex-1 overflow-y-auto bg-[#F8FAFC] pb-16">
          {children}
        </main>
      </div>

      {/* Modal Orientativo: Fixar Atalho PWA na Área de Trabalho */}
      {showPwaGuide && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-sm p-4">
          <div className="bg-white rounded-3xl border border-[#E2E8F0] shadow-2xl w-full max-w-md p-6 space-y-4 animate-fade-in">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3">
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-center text-emerald-700">
                  <MonitorDown size={18} />
                </div>
                <div>
                  <h3 className="text-sm font-extrabold text-[#0F172A]">Criar Atalho na Área de Trabalho</h3>
                  <p className="text-[11px] text-[#64748B]">Experiência de aplicativo 100% na nuvem</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowPwaGuide(false)}
                className="p-1.5 rounded-lg text-[#64748B] hover:text-[#0F172A]"
              >
                <X size={18} />
              </button>
            </div>

            <div className="text-xs text-[#334155] space-y-2.5 leading-relaxed">
              <p>
                O <strong>Orbe INHO</strong> funciona <strong>100% na nuvem</strong> (não precisa instalar programas pesados nem fazer backup manual).
              </p>
              <p>Para deixar um ícone direto na sua Área de Trabalho ou tela inicial do celular:</p>
              <ol className="list-decimal ml-4 space-y-1.5 font-medium text-[#0F172A]">
                <li>
                  No <strong>Google Chrome</strong> ou <strong>Microsoft Edge</strong>, clique no ícone de computador com seta na barra de endereço (canto superior direito) ou no menu <strong>⋮ → Salvar e compartilhar → Instalar Orbe INHO</strong>.
                </li>
                <li>
                  Confirme em <strong>Instalar</strong>: o atalho aparecerá na sua Área de Trabalho abrindo em janela limpa com 1 clique!
                </li>
              </ol>
            </div>

            <div className="flex justify-end pt-1">
              <button
                type="button"
                onClick={() => setShowPwaGuide(false)}
                className="px-5 py-2.5 rounded-xl bg-gradient-to-r from-[#9A6F0B] via-[#C59B27] to-[#9A6F0B] text-white text-xs font-extrabold uppercase tracking-wider"
              >
                Entendi
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Modal Global: Trocar Minha Senha */}
      {showPwdModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-sm p-4">
          <div className="bg-white rounded-3xl border border-[#E2E8F0] shadow-2xl w-full max-w-md p-6 relative animate-fade-in">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-4 mb-4">
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-xl bg-amber-50 border border-amber-200 flex items-center justify-center text-[#8B6508]">
                  <KeyRound size={18} />
                </div>
                <div>
                  <h3 className="text-sm font-extrabold text-[#0F172A] uppercase tracking-wide">Trocar Minha Senha</h3>
                  <p className="text-[11px] text-[#64748B]">{user?.email}</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowPwdModal(false)}
                className="p-1.5 rounded-lg text-[#64748B] hover:text-[#0F172A] hover:bg-slate-100"
              >
                <X size={18} />
              </button>
            </div>

            <form onSubmit={handleChangePassword} className="space-y-4">
              {pwdMsg && (
                <div
                  className={`p-3 rounded-xl text-xs font-bold border ${
                    pwdMsg.type === 'ok'
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : 'bg-red-50 text-red-700 border-red-200'
                  }`}
                >
                  {pwdMsg.text}
                </div>
              )}

              <div className="space-y-1">
                <div className="flex items-center justify-between">
                  <label className="text-[11px] font-extrabold text-[#475569] uppercase tracking-wider">
                    Senha Atual
                  </label>
                  <button
                    type="button"
                    onClick={() => setShowPwds((p) => !p)}
                    className="inline-flex items-center gap-1 text-[11px] font-bold text-[#8B6508] hover:underline"
                  >
                    {showPwds ? <EyeOff size={13} /> : <Eye size={13} />}
                    {showPwds ? 'Ocultar senhas' : 'Ver senhas'}
                  </button>
                </div>
                <input
                  type={showPwds ? 'text' : 'password'}
                  value={currPwd}
                  onChange={(e) => setCurrPwd(e.target.value)}
                  placeholder="Digite sua senha atual"
                  className="w-full bg-[#F8FAFC] border border-[#E2E8F0] rounded-xl px-3.5 py-2.5 text-sm text-[#0F172A] focus:outline-none focus:border-[#B8860B] focus:bg-white"
                />
              </div>

              <div className="space-y-1">
                <label className="text-[11px] font-extrabold text-[#475569] uppercase tracking-wider block">
                  Nova Senha (mín. 8 caracteres)
                </label>
                <input
                  type={showPwds ? 'text' : 'password'}
                  value={newPwd}
                  onChange={(e) => setNewPwd(e.target.value)}
                  placeholder="Digite a nova senha"
                  className="w-full bg-[#F8FAFC] border border-[#E2E8F0] rounded-xl px-3.5 py-2.5 text-sm text-[#0F172A] focus:outline-none focus:border-[#B8860B] focus:bg-white"
                />
              </div>

              <div className="space-y-1">
                <label className="text-[11px] font-extrabold text-[#475569] uppercase tracking-wider block">
                  Confirmar Nova Senha
                </label>
                <input
                  type={showPwds ? 'text' : 'password'}
                  value={confPwd}
                  onChange={(e) => setConfPwd(e.target.value)}
                  placeholder="Repita a nova senha"
                  className="w-full bg-[#F8FAFC] border border-[#E2E8F0] rounded-xl px-3.5 py-2.5 text-sm text-[#0F172A] focus:outline-none focus:border-[#B8860B] focus:bg-white"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowPwdModal(false)}
                  className="px-4 py-2.5 rounded-xl border border-slate-200 text-xs font-bold text-slate-600 hover:bg-slate-100"
                >
                  Cancelar
                </button>
                <button
                  type="submit"
                  disabled={pwdLoading}
                  className="px-5 py-2.5 rounded-xl bg-gradient-to-r from-[#9A6F0B] via-[#C59B27] to-[#9A6F0B] text-white text-xs font-extrabold uppercase tracking-wider shadow-sm hover:brightness-105 disabled:opacity-50"
                >
                  {pwdLoading ? 'Salvando...' : 'Salvar Nova Senha'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Botão Discreto: Anotar / Reportar Problema (Rodapé Esquerdo) */}
      <QuickFeedbackWidget />

      {/* Orbe Assistant AI — Super-Operador com Poder ROOT & Tutora da Tela (Universal) */}
      <OrbeAssistantRoot />
    </div>
  );
}
