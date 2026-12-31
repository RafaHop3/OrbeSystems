'use client';

import { useState, useEffect, Suspense } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { ShieldCheck, ArrowRight, Users, Crown, MessageSquare, CreditCard, Sparkles, Eye, EyeOff } from 'lucide-react';
import QRCode from 'qrcode';
import { useAuth } from '@/lib/AuthContext';
import { authApi } from '@/lib/api';
import { addLoginLog } from '@/lib/loginLog';

function LoginContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { login, enrollConfirmMfa } = useAuth();

  const [form, setForm] = useState({ email: '', password: '' });
  const [showPassword, setShowPassword] = useState(false);
  const [showMfa, setShowMfa] = useState(false);
  const [mfaCode, setMfaCode] = useState('');
  const [mustChangePassword, setMustChangePassword] = useState(false);
  const [pendingRedirectUser, setPendingRedirectUser] = useState<any>(null);
  const [newPassword, setNewPassword] = useState('');
  const [confirmNewPassword, setConfirmNewPassword] = useState('');
  const [mfaEnrollData, setMfaEnrollData] = useState<{
    mfa_enrollment_token: string;
    secret: string;
    provisioning_uri: string;
    backup_codes: string[];
    qrDataUrl: string;
  } | null>(null);
  const [loginMode, setLoginMode] = useState<'selection' | 'colaborador' | 'proprietario'>('selection');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const ssoToken = searchParams.get('token') || searchParams.get('sso_token');
    if (ssoToken) {
      localStorage.setItem('inho_access_token', ssoToken);
      router.push('/dashboard');
    }
  }, [searchParams, router]);

  const handleLoginSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (mustChangePassword) {
      if (newPassword.trim().length < 8) {
        setError('A nova senha deve ter pelo menos 8 caracteres.');
        return;
      }
      if (newPassword !== confirmNewPassword) {
        setError('As senhas não coincidem. Confira e tente novamente.');
        return;
      }
      setLoading(true);
      setError('');
      try {
        await authApi.changePassword(form.password, newPassword.trim());
        const u = pendingRedirectUser;
        if (u && u.role === 'super_admin') {
          router.push('/admin');
        } else {
          router.push('/dashboard');
        }
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : 'Erro ao atualizar senha.');
      } finally {
        setLoading(false);
      }
      return;
    }

    if (mfaEnrollData) {
      if (!mfaCode || mfaCode.trim().length < 6) {
        setError('Digite o código de 6 dígitos exibido no seu Authenticator App.');
        return;
      }
      setLoading(true);
      setError('');
      try {
        const res = await enrollConfirmMfa(mfaEnrollData.mfa_enrollment_token, mfaCode);
        if (res.requiresPasswordChange) {
          setMfaEnrollData(null);
          setPendingRedirectUser(res.user);
          setMustChangePassword(true);
          setError('Authenticator ativado! Agora defina sua nova senha pessoal para concluir o primeiro acesso.');
          return;
        }
        const loggedUser = res.user;
        if (loggedUser && loggedUser.role === 'super_admin') {
          router.push('/admin');
        } else {
          router.push('/dashboard');
        }
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : 'Código 2FA inválido.');
      } finally {
        setLoading(false);
      }
      return;
    }

    if (!form.email || !form.password) {
      setError('Preencha e-mail e senha.');
      return;
    }
    setLoading(true);
    setError('');
    const payload = {
      email: form.email,
      password: form.password,
      ...(showMfa && mfaCode.trim() ? { mfa_code: mfaCode.trim() } : {}),
    };
    try {
      const loggedUser = await login(payload);
      await addLoginLog({ timestamp: new Date().toISOString(), payload: { email: form.email }, result: loggedUser });
      if (loggedUser && loggedUser.role === 'super_admin') {
        router.push('/admin');
      } else {
        router.push('/dashboard');
      }
    } catch (err: unknown) {
      const rawDetail = (err as any)?.rawDetail;
      if (rawDetail === 'MFA_REQUIRED' || (typeof rawDetail === 'string' && rawDetail.includes('MFA_REQUIRED'))) {
        setShowMfa(true);
        setError('Informe o código de segurança de 6 dígitos gerado no aplicativo autenticador do seu celular.');
        return;
      }
      if (rawDetail && typeof rawDetail === 'object' && rawDetail.code === 'MFA_ENROLLMENT_REQUIRED') {
        const qrDataUrl = await QRCode.toDataURL(rawDetail.provisioning_uri || '');
        setMfaEnrollData({
          mfa_enrollment_token: rawDetail.mfa_enrollment_token,
          secret: rawDetail.secret,
          provisioning_uri: rawDetail.provisioning_uri,
          backup_codes: Array.isArray(rawDetail.backup_codes) ? rawDetail.backup_codes : [],
          qrDataUrl,
        });
        setError('');
        return;
      }
      const msg = err instanceof Error ? err.message : String(err);
      await addLoginLog({ timestamp: new Date().toISOString(), payload: { email: form.email }, error: msg });
      setError(msg || 'Credenciais inválidas ou acesso não autorizado.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#F8FAFC] grid-bg flex flex-col items-center justify-center px-4 relative overflow-hidden font-sans">
      {/* Ambient Executive Gold Lights */}
      <div className="absolute inset-0 pointer-events-none" aria-hidden="true">
        <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-[#D4AF37]/12 rounded-full blur-3xl animate-float" />
        <div className="absolute bottom-1/4 right-1/4 w-80 h-80 bg-emerald-500/8 rounded-full blur-3xl animate-float-delayed" />
      </div>

      <div className="relative w-full max-w-md">
        {/* Brand Header */}
        <div className="text-center mb-8 animate-fade-in flex flex-col items-center">
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#F1F5F9] border border-slate-200 text-[#8B6508] text-[10px] font-extrabold uppercase tracking-widest mb-4 shadow-sm">
            <Crown size={12} className="text-[#B8860B]" />
            Padrão Executivo Ouro
          </div>
          <div className="w-16 h-16 rounded-2xl bg-inho-gold-gradient shadow-inho-gold flex items-center justify-center mb-4 border border-slate-300 relative">
            <span className="font-sans font-black text-3xl text-white absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2">I</span>
          </div>
          <h1 className="text-3xl font-black text-[#0F172A] mb-1.5 tracking-tight">
            Portal <span className="text-shimmer">INHO</span>
          </h1>
          <p className="text-[#64748B] text-xs font-bold tracking-widest uppercase">
            Plataforma Executiva de Gestão & Governança
          </p>
        </div>

        {/* Executive Porcelain Card */}
        <div className="bg-white rounded-3xl p-6 md:p-8 border border-[#E2E8F0] shadow-[0_20px_50px_-15px_rgba(15,23,42,0.08)] animate-slide-up relative overflow-hidden">
          <div className="absolute top-0 inset-x-0 h-1 bg-gradient-to-r from-[#9A6F0B] via-[#D4AF37] to-[#9A6F0B]" />

          {loginMode === 'selection' ? (
            <div className="space-y-4">
              <div className="text-center mb-6">
                <p className="text-[#475569] text-sm font-medium">Selecione o seu perfil executivo de acesso para entrar no sistema.</p>
              </div>

              {/* Path 1: Proprietário / Diretoria */}
              <button
                onClick={() => setLoginMode('proprietario')}
                className="group w-full p-5 bg-[#F1F5F9] hover:bg-[#F1F5F9] border border-[#E2E8F0] hover:border-[#D4AF37] rounded-2xl transition-all flex items-start gap-4 text-left shadow-sm"
              >
                <div className="w-11 h-11 rounded-xl bg-gradient-to-br from-[#F1F5F9] to-[#F3E5AB] border border-slate-200 flex items-center justify-center flex-shrink-0 group-hover:scale-105 transition-transform">
                  <ShieldCheck size={22} className="text-[#8B6508]" />
                </div>
                <div className="flex-1">
                  <h3 className="text-[#0F172A] font-extrabold text-sm tracking-wide mb-1">Proprietário / Admin</h3>
                  <p className="text-xs text-[#64748B] leading-relaxed">
                    Acesso administrativo e diretoria focado em governança, finanças e visão consolidada.
                  </p>
                </div>
              </button>

              {/* Path 2: Equipe / Sub-usuários */}
              <button
                onClick={() => setLoginMode('colaborador')}
                className="group w-full p-5 bg-[#F1F5F9] hover:bg-emerald-50/70 border border-[#E2E8F0] hover:border-emerald-400 rounded-2xl transition-all flex items-start gap-4 text-left shadow-sm"
              >
                <div className="w-11 h-11 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-center flex-shrink-0 group-hover:scale-105 transition-transform">
                  <Users size={22} className="text-emerald-700" />
                </div>
                <div className="flex-1">
                  <h3 className="text-[#0F172A] font-extrabold text-sm tracking-wide mb-1">Equipe / Colaborador</h3>
                  <p className="text-xs text-[#64748B] leading-relaxed">
                    Acesso operacional para colaboradores e operadores vinculados à instituição.
                  </p>
                </div>
              </button>
            </div>
          ) : (
            <div className="space-y-6">
              <div className="flex items-center gap-3 border-b border-[#E2E8F0] pb-4">
                <button
                  onClick={() => setLoginMode('selection')}
                  className="w-8 h-8 rounded-full bg-[#F1F5F9] border border-[#E2E8F0] flex items-center justify-center text-[#475569] hover:text-[#0F172A] hover:border-[#B8860B] transition-colors font-bold"
                >
                  ←
                </button>
                <div>
                  <h2 className="text-[#0F172A] font-extrabold text-sm">
                    {loginMode === 'proprietario' ? 'Entrar como Proprietário' : 'Entrar como Colaborador'}
                  </h2>
                  <p className="text-xs text-[#64748B]">
                    {loginMode === 'proprietario'
                      ? 'Gestão Financeira, Corporativa e Administrativa'
                      : 'Use suas credenciais cadastradas pelo gestor.'}
                  </p>
                </div>
              </div>

              <form onSubmit={handleLoginSubmit} className="space-y-5" noValidate>
                {error && (
                  <div className="px-4 py-3 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs font-semibold">
                    {error}
                  </div>
                )}
                <div className="space-y-1.5">
                  <label className="text-[#475569] text-[11px] font-extrabold uppercase tracking-wider pl-1">E-mail de Acesso</label>
                  <input
                    type="email"
                    name="email"
                    value={form.email}
                    onChange={e => setForm(f => ({ ...f, email: e.target.value }))}
                    placeholder="Seu e-mail institucional"
                    className="w-full bg-[#F1F5F9] border border-[#E2E8F0] rounded-xl px-4 py-3.5 text-[#0F172A] text-sm focus:outline-none focus:border-[#B8860B] focus:bg-white transition-colors"
                  />
                </div>
                <div className="space-y-1.5 pt-1">
                  <label className="text-[#475569] text-[11px] font-extrabold uppercase tracking-wider pl-1">Senha de Segurança</label>
                  <div className="relative">
                    <input
                      type={showPassword ? 'text' : 'password'}
                      name="password"
                      value={form.password}
                      onChange={e => setForm(f => ({ ...f, password: e.target.value }))}
                      placeholder="Sua senha secreta"
                      className="w-full bg-[#F1F5F9] border border-[#E2E8F0] rounded-xl pl-4 pr-11 py-3.5 text-[#0F172A] text-sm focus:outline-none focus:border-[#B8860B] focus:bg-white transition-colors"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword(prev => !prev)}
                      aria-label={showPassword ? 'Ocultar senha' : 'Ver senha'}
                      title={showPassword ? 'Ocultar senha' : 'Ver senha'}
                      className="absolute right-3 top-1/2 -translate-y-1/2 p-1.5 text-[#64748B] hover:text-[#0F172A] transition-colors"
                    >
                      {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                    </button>
                  </div>
                </div>
                {mustChangePassword && (
                  <div className="space-y-3 p-4 rounded-2xl bg-emerald-50/80 border border-emerald-300 animate-fade-in">
                    <div className="text-xs font-extrabold text-emerald-800 uppercase flex items-center gap-1.5">
                      <ShieldCheck size={15} /> Troca Obrigatória de Senha (Primeiro Acesso)
                    </div>
                    <div>
                      <label className="text-slate-700 text-[11px] font-bold uppercase tracking-wider pl-1 block mb-1">
                        Nova Senha Pessoal (mín. 8 caracteres)
                      </label>
                      <input
                        type="password"
                        value={newPassword}
                        onChange={e => setNewPassword(e.target.value)}
                        placeholder="Digite sua nova senha"
                        className="w-full bg-white border border-emerald-300 rounded-xl px-4 py-2.5 text-[#0F172A] text-sm focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="text-slate-700 text-[11px] font-bold uppercase tracking-wider pl-1 block mb-1">
                        Confirmar Nova Senha
                      </label>
                      <input
                        type="password"
                        value={confirmNewPassword}
                        onChange={e => setConfirmNewPassword(e.target.value)}
                        placeholder="Repita a nova senha"
                        className="w-full bg-white border border-emerald-300 rounded-xl px-4 py-2.5 text-[#0F172A] text-sm focus:outline-none"
                      />
                    </div>
                  </div>
                )}
                {mfaEnrollData && (
                  <div className="space-y-3 p-4 rounded-2xl bg-amber-50/80 border border-amber-300 animate-fade-in">
                    <div className="text-xs font-extrabold text-[#8B6508] uppercase flex items-center gap-1.5">
                      <ShieldCheck size={15} /> Código de Segurança no Celular (6 dígitos)
                    </div>
                    <div className="bg-white/95 p-3 rounded-xl border border-amber-200/80 text-[11px] text-slate-600 leading-relaxed space-y-1.5">
                      <p>
                        <strong className="text-slate-900">Por que exigimos o Authenticator App no primeiro acesso?</strong>{' '}
                        Para proteger seus dados financeiros, emissões fiscais, movimentações PIX e sigilo LGPD contra invasões. Com a autenticação em duas etapas (2FA), mesmo que sua senha seja descoberta, ninguém consegue acessar sua conta sem o código temporário gerado offline no seu próprio celular — garantindo muito mais segurança, privacidade e tranquilidade para você e sua empresa.
                      </p>
                      <p className="pt-0.5">
                        Ainda não tem um aplicativo autenticador ou quer ver o passo a passo ilustrado?{' '}
                        <Link
                          href="/tutorial-authenticator"
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 font-extrabold text-[#B8860B] hover:text-[#8B6508] underline decoration-2 underline-offset-2"
                        >
                          Acesse aqui o Tutorial Completo do Authenticator App e veja os principais aplicativos recomendados →
                        </Link>
                      </p>
                    </div>
                    <div className="flex flex-col items-center gap-2 bg-white p-3 rounded-xl border border-amber-200">
                      <img src={mfaEnrollData.qrDataUrl} alt="QR Code Authenticator" className="w-44 h-44" />
                      <div className="text-[10px] font-mono text-slate-600 break-all text-center">
                        Chave manual: <strong className="text-slate-900">{mfaEnrollData.secret}</strong>
                      </div>
                    </div>
                    {mfaEnrollData.backup_codes.length > 0 && (
                      <div className="bg-white p-2.5 rounded-xl border border-slate-200">
                        <p className="text-[10px] font-bold uppercase text-slate-600 mb-1">
                          Códigos de Emergência (uso único — guarde em local seguro):
                        </p>
                        <div className="grid grid-cols-2 gap-1 font-mono text-[10px] text-slate-800">
                          {mfaEnrollData.backup_codes.map((c) => (
                            <span key={c} className="px-1.5 py-0.5 bg-slate-100 rounded text-center">{c}</span>
                          ))}
                        </div>
                      </div>
                    )}
                    <div>
                      <label className="text-[#8B6508] text-[11px] font-extrabold uppercase tracking-wider pl-1 block mb-1">
                        Código de 6 dígitos do App
                      </label>
                      <input
                        type="text"
                        maxLength={6}
                        value={mfaCode}
                        onChange={e => setMfaCode(e.target.value.replace(/\D/g, ''))}
                        placeholder="000000"
                        className="w-full text-center text-xl font-mono tracking-[0.4em] font-black bg-white border border-[#D4AF37] rounded-xl py-2.5 text-[#0F172A] focus:outline-none"
                      />
                    </div>
                  </div>
                )}
                {showMfa && (
                  <div className="space-y-1.5 pt-1 animate-fade-in">
                    <label className="text-[#8B6508] text-[11px] font-extrabold uppercase tracking-wider pl-1 flex items-center gap-1">
                      <ShieldCheck size={14} /> Código de segurança no celular (6 dígitos)
                      <Link
                        href="/tutorial-authenticator"
                        target="_blank"
                        rel="noopener noreferrer"
                        className="ml-auto text-[10px] font-bold text-[#B8860B] hover:text-[#8B6508] underline normal-case tracking-normal"
                      >
                        Dúvidas? Ver tutorial do Authenticator →
                      </Link>
                    </label>
                    <input
                      type="text"
                      maxLength={9}
                      value={mfaCode}
                      onChange={e => setMfaCode(e.target.value.trim())}
                      placeholder="000000"
                      className="w-full text-center text-xl font-mono tracking-[0.4em] font-black bg-[#F1F5F9] border border-[#D4AF37] rounded-xl py-3 text-[#0F172A] focus:outline-none focus:border-[#B8860B]"
                    />
                  </div>
                )}
                <div className="pt-2">
                  <button
                    type="submit"
                    disabled={loading}
                    className="w-full py-4 bg-gradient-to-r from-[#9A6F0B] via-[#C59B27] to-[#9A6F0B] text-white font-extrabold text-sm rounded-xl hover:brightness-105 transition-all flex items-center justify-center gap-2 shadow-inho-gold disabled:opacity-50"
                  >
                    {loading ? 'Validando Acesso...' : 'Acessar Painel Executivo'}
                    {!loading && <ArrowRight size={16} />}
                  </button>
                </div>
              </form>
            </div>
          )}
        </div>

        {/* Subscription & Plans Executive Banner */}
        <div className="mt-6 bg-white/95 backdrop-blur-md border border-[#E2E8F0] hover:border-[#D4AF37] rounded-3xl p-5 shadow-[0_10px_30px_-10px_rgba(15,23,42,0.06)] transition-all animate-fade-in">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-1.5 text-xs font-black text-[#0F172A]">
              <Sparkles size={15} className="text-[#B8860B]" />
              <span>Não possui uma assinatura ativa?</span>
            </div>
            <span className="text-[10px] font-extrabold uppercase tracking-wider px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
              2 Meses Grátis no Anual
            </span>
          </div>

          <p className="text-xs text-[#64748B] mb-3 leading-relaxed">
            Escolha seu plano 100% SaaS para acesso imediato ao INHO ERP, Orbe Assistant AI (RBAC), integração via software Stripe Terminal e Governança Ouro.
          </p>

          {/* Pricing Badges */}
          <div className="grid grid-cols-3 gap-2 mb-4 text-center">
            <div className="p-2 rounded-xl bg-[#F8FAFC] border border-slate-200">
              <span className="block text-[10px] font-bold text-slate-500 uppercase">Essencial</span>
              <span className="text-xs font-black text-[#0F172A]">R$ 290<span className="text-[9px] font-normal text-slate-400">/m</span></span>
            </div>
            <div className="p-2 rounded-xl bg-purple-50/60 border border-purple-200">
              <span className="block text-[10px] font-bold text-purple-700 uppercase">Pro + IA</span>
              <span className="text-xs font-black text-purple-950">R$ 590<span className="text-[9px] font-normal text-purple-400">/m</span></span>
            </div>
            <div className="p-2 rounded-xl bg-amber-50/60 border border-amber-200">
              <span className="block text-[10px] font-bold text-[#8B6508] uppercase">Enterprise</span>
              <span className="text-xs font-black text-[#0F172A]">R$ 990<span className="text-[9px] font-normal text-amber-500">/m</span></span>
            </div>
          </div>

          <div className="flex flex-col gap-2">
            <a
              href="https://orbesystems.com.br/assinar"
              target="_blank"
              rel="noopener noreferrer"
              className="w-full py-2.5 px-4 rounded-xl bg-gradient-to-r from-[#9A6F0B] via-[#C59B27] to-[#9A6F0B] text-white text-xs font-extrabold flex items-center justify-center gap-2 shadow-sm hover:brightness-105 transition-all text-center"
            >
              <CreditCard size={14} />
              <span>Assinar Planos INHO</span>
              <ArrowRight size={13} />
            </a>

            <a
              href={
                process.env.NEXT_PUBLIC_SUPPORT_WHATSAPP
                  ? `https://wa.me/${process.env.NEXT_PUBLIC_SUPPORT_WHATSAPP.replace(/\D/g, '')}?text=Ol%C3%A1%21%20Gostaria%20de%20assinar%20e%20ativar%20o%20ORBE%20INHO%20para%20minha%20empresa.`
                  : 'https://orbesystems.com.br/contato'
              }
              target="_blank"
              rel="noopener noreferrer"
              className="w-full py-2 px-4 rounded-xl bg-[#F8FAFC] hover:bg-emerald-50/60 border border-slate-200 hover:border-emerald-300 text-xs font-bold text-slate-700 hover:text-emerald-700 transition-all flex items-center justify-center gap-2"
            >
              <MessageSquare size={14} className="text-emerald-600" />
              <span>Falar com OrBrick no WhatsApp</span>
            </a>
          </div>
        </div>

        {/* Security Footer */}
        <div className="mt-8 flex items-center justify-center gap-2 text-[#64748B] text-[11px] font-semibold">
          <ShieldCheck size={14} className="text-[#B8860B]" />
          <span className="uppercase tracking-widest">Sistema 100% na nuvem (sem instalar) • Orbe Systems</span>
        </div>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-[#F8FAFC] flex items-center justify-center text-[#8B6508] font-bold">Carregando Portal Executivo...</div>}>
      <LoginContent />
    </Suspense>
  );
}
