'use client';

import { useState } from 'react';

import Link from 'next/link';
import {
  ArrowRight, Globe2, ShieldCheck, TrendingUp, Users, MessageSquare,
  Zap, Lock, BarChart3, CheckCircle2, ChevronRight, Layers, CreditCard, Sparkles, Check, Store, Building2, Bot
} from 'lucide-react';
import Header from '@/components/Header';
import Footer from '@/components/Footer';
import Counter from '@/components/Counter';
import { PlasmaBackground } from '@/components/ui/plasma-background';
import { Particles } from '@/components/ui/particles';
import { GlassButton } from '@/components/ui/glass-button';
import { AuroraText } from '@/components/ui/aurora-text';
import { MagicCard } from '@/components/ui/magic-card';
import { FeatureCarousel } from '@/components/ui/feature-carousel';

// ── Data ─────────────────────────────────────────────────────────
const stats = [
  { value: 5, suffix: '', label: 'Níveis de RBAC', icon: Users },
  { value: 7, suffix: '', label: 'Eventos de Auditoria', icon: BarChart3 },
  { value: 3, suffix: '', label: 'Camadas de Segurança', icon: Zap },
  { value: 100, suffix: '%', label: 'Operações Auditadas', icon: Globe2 },
];

const features = [
  {
    icon: ShieldCheck,
    title: 'Segurança por Design',
    description: 'Arquitetura Zero-Trust com JWT rotativo, RBAC granular e logs de auditoria imutáveis. Cada operação é rastreada em tempo real.',
    color: 'gold',
    tag: 'Security by Design',
  },
  {
    icon: TrendingUp,
    title: 'Impacto Mensurável',
    description: 'Cada transação é vinculada a métricas de impacto social verificáveis. Transparência total, da origem ao destino.',
    color: 'green',
    tag: 'ESG Compliance',
  },
  {
    icon: Zap,
    title: 'Alta Disponibilidade',
    description: 'FastAPI assíncrono com conexões em pool ao PostgreSQL. Latência de milissegundos, mesmo sob alta carga.',
    color: 'blue',
    tag: '99.9% SLA',
  },
  {
    icon: Globe2,
    title: 'Alcance Global',
    description: 'Suporte a múltiplas moedas, integração com Open Finance e gateways internacionais. Sem fronteiras financeiras.',
    color: 'gold',
    tag: 'Multi-Currency',
  },
  {
    icon: Layers,
    title: 'RBAC Granular',
    description: 'Controle de acesso baseado em funções com 5 níveis de permissão. Do Super Admin ao Cliente — cada dado protegido.',
    color: 'green',
    tag: 'Role-Based Access',
  },
  {
    icon: Lock,
    title: 'Open Finance Ready',
    description: 'Infraestrutura preparada para integração com Banco Central, PIX e APIs de Open Finance. Conformidade regulatória nativa.',
    color: 'blue',
    tag: 'LGPD & Open Finance',
  },
];

const principles = [
  'Auditoria imutável de 100% das operações',
  'Criptografia end-to-end em repouso e em trânsito',
  'Rate limiting e proteção contra brute-force',
  'Migrações de banco versionadas com Alembic',
  'Conformidade LGPD desde a fundação',
  'Monitoramento de anomalias em tempo real',
];

// ── Color Map ─────────────────────────────────────────────────────
const colorMap = {
  gold: { bg: 'bg-inho-gold/10', border: 'border-inho-gold/20', text: 'text-inho-gold', glow: 'hover:shadow-inho-gold' },
  green: { bg: 'bg-inho-green/10', border: 'border-inho-green/20', text: 'text-inho-green', glow: 'hover:shadow-inho-green' },
  blue: { bg: 'bg-inho-blue/10', border: 'border-inho-blue/20', text: 'text-inho-blue', glow: 'hover:glow-green' },
};

export default function HomePage() {
  const [billingCycle, setBillingCycle] = useState<'monthly' | 'annual'>('monthly');
  return (
    <div className="min-h-screen bg-inho-black overflow-x-hidden">
      <Header />

      {/* ══ HERO ═════════════════════════════════════════════════ */}
      <section
        id="hero"
        className="relative min-h-screen flex items-center justify-center overflow-hidden"
        aria-label="Hero Section"
      >
        <PlasmaBackground />
        <Particles className="opacity-80 mix-blend-screen" />

        <div className="relative z-10 max-w-7xl mx-auto px-6 lg:px-8 py-32 text-center">
          {/* Badge */}
          <div className="inline-flex items-center gap-2 glassmorphism rounded-full px-5 py-2.5 mb-8 animate-fade-in border border-inho-gold/30 shadow-[0_0_20px_rgba(245,166,35,0.2)]">
            <div className="w-2 h-2 bg-inho-green rounded-full animate-pulse" />
            <span className="font-mono text-xs text-inho-text uppercase tracking-widest font-semibold">
              Fase 2 — Orbe Platform Otimizada
            </span>
          </div>

          {/* Headline */}
          <h1 className="text-5xl sm:text-6xl lg:text-7xl xl:text-8xl font-black leading-tight mb-8 animate-slide-up drop-shadow-2xl">
            <span className="text-[#0F172A]">Finanças com</span>
            <br />
            <AuroraText text="Propósito Global" />
          </h1>

          {/* Sub */}
          <p className="max-w-2xl mx-auto text-lg sm:text-xl text-[#0F172A] leading-relaxed mb-12 animate-fade-in drop-shadow-md">
            Uma plataforma de gestão financeira construída para <strong className="text-[#0F172A]">alta disponibilidade</strong>,
            <strong className="text-inho-gold"> máxima segurança</strong> e impacto social
            <strong className="text-inho-green"> mensurável e global</strong>.
          </p>

          {/* CTAs */}
          <div className="flex flex-col sm:flex-row items-center justify-center gap-4 animate-slide-up">
            <GlassButton
              glowColor="green"
              onClick={() => window.open('mailto:contato@orbesystems.com.br?subject=INHO%20Orbe%20Systems&body=Ol%C3%A1%21%20Gostaria%20de%20assinar%20e%20ativar%20o%20ORBE%20INHO%20para%20minha%20empresa.', '_blank')}
              className="w-full sm:w-auto min-w-[220px] justify-center bg-emerald-600 hover:bg-emerald-700 text-white border-none shadow-sm flex items-center gap-2"
            >
              <MessageSquare size={18} />
              Assinar no WhatsApp (OrBrick)
            </GlassButton>
            <GlassButton glowColor="blue" onClick={() => window.location.href = '#about'} className="w-full sm:w-auto min-w-[200px] justify-center text-[#0F172A] border-[#E2E8F0]">
              Conhecer a visão
              <ChevronRight size={18} />
            </GlassButton>
          </div>

          {/* Trust row */}
          <div className="flex flex-wrap items-center justify-center gap-6 mt-14 text-inho-muted text-sm animate-fade-in">
            {['LGPD Compliant', 'Open Finance Ready', '99.9% SLA', 'Auditoria Imutável'].map(t => (
              <span key={t} className="flex items-center gap-2">
                <CheckCircle2 size={14} className="text-inho-green flex-shrink-0" />
                {t}
              </span>
            ))}
          </div>
        </div>

        {/* Scroll indicator */}
        <div className="absolute bottom-10 left-1/2 -translate-x-1/2 flex flex-col items-center gap-2 animate-float" aria-hidden="true">
          <div className="w-px h-12 bg-gradient-to-b from-transparent to-inho-gold/50" />
          <div className="w-1.5 h-1.5 bg-inho-gold rounded-full" />
        </div>
      </section>

      {/* ══ STATS ════════════════════════════════════════════════ */}
      <section id="stats" aria-label="Estatísticas" className="py-20 border-y border-inho-border bg-inho-dark/50">
        <div className="max-w-7xl mx-auto px-6 lg:px-8">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-8">
            {stats.map(({ value, suffix, label, icon: Icon }) => (
              <div key={label} className="text-center flex flex-col items-center gap-3">
                <div className="w-12 h-12 rounded-2xl bg-inho-gold/10 border border-inho-gold/20 flex items-center justify-center">
                  <Icon size={20} className="text-inho-gold" />
                </div>
                <div className="text-3xl sm:text-4xl font-black text-shimmer">
                  <Counter end={value} suffix={suffix} />
                </div>
                <p className="text-inho-muted text-sm font-medium">{label}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* ══ ABOUT ════════════════════════════════════════════════ */}
      <section id="about" aria-label="Sobre o INHO" className="py-28 max-w-7xl mx-auto px-6 lg:px-8">
        <div className="grid lg:grid-cols-2 gap-16 items-center">
          <div className="flex flex-col gap-6">
            <div className="inline-flex items-center gap-2 glassmorphism rounded-full px-4 py-2 w-fit">
              <Globe2 size={14} className="text-inho-gold" />
              <span className="font-mono text-xs text-inho-muted uppercase tracking-widest">Missão e Visão</span>
            </div>
            <h2 className="text-4xl sm:text-5xl font-black text-inho-text leading-tight">
              Tecnologia que <span className="text-shimmer">transforma</span> realidades
            </h2>
            <p className="text-inho-muted text-lg leading-relaxed">
              O INHO nasceu da convicção de que ferramentas financeiras de classe institucional devem estar acessíveis a organizações que geram impacto social real. Nossa missão é democratizar a gestão financeira de alta performance.
            </p>
            <p className="text-inho-muted leading-relaxed">
              Construído sobre uma infraestrutura assíncrona de alta disponibilidade — FastAPI, PostgreSQL e Next.js — o INHO oferece processamento financeiro seguro, auditável e escalável, do primeiro centavo ao bilionésimo.
            </p>
            <GlassButton glowColor="gold" onClick={() => window.location.href = '/login'} className="w-fit">
              Acessar a Plataforma <ArrowRight size={16} className="group-hover:translate-x-1 transition-transform" />
            </GlassButton>
          </div>

          {/* Visual card */}
          <div className="relative">
            <div className="glassmorphism rounded-3xl p-8 border border-inho-gold/10 hover:border-inho-gold/30 transition-all duration-500">
              <div className="font-mono text-xs text-inho-muted mb-6 uppercase tracking-widest flex items-center gap-2">
                <div className="w-2 h-2 bg-inho-green rounded-full animate-pulse" />
                Sistema Operacional · API v1.0.0
              </div>
              {[
                { label: 'Isolamento RLS', value: 'AS RESTRICTIVE', color: 'text-inho-gold' },
                { label: 'Criptografia', value: 'AES-256 MultiFernet', color: 'text-inho-green' },
                { label: 'DB Pool', value: '5/10 conn (Pooler)', color: 'text-inho-blue' },
                { label: 'Trilha Forense', value: 'SHA-256 AuditLog', color: 'text-inho-gold' },
                { label: 'Disponibilidade Alvo', value: '99.9% SLA', color: 'text-inho-green' },
              ].map(({ label, value, color }) => (
                <div key={label} className="flex items-center justify-between py-3 border-b border-inho-border last:border-0">
                  <span className="text-inho-muted text-sm font-mono">{label}</span>
                  <span className={`text-sm font-bold font-mono ${color}`}>{value}</span>
                </div>
              ))}
            </div>
            <div className="absolute -inset-4 bg-inho-gold/5 rounded-3xl blur-2xl -z-10" aria-hidden="true" />
          </div>
        </div>
      </section>

      {/* ══ FEATURES ═════════════════════════════════════════════ */}
      <section id="impact" aria-label="Funcionalidades" className="py-28 bg-inho-dark/30">
        <div className="max-w-7xl mx-auto px-6 lg:px-8">
          <div className="text-center mb-16">
            <div className="inline-flex items-center gap-2 glassmorphism rounded-full px-4 py-2 mb-6">
              <Layers size={14} className="text-inho-gold" />
              <span className="font-mono text-xs text-inho-muted uppercase tracking-widest">Plataforma Completa</span>
            </div>
            <h2 className="text-4xl sm:text-5xl font-black text-inho-text mb-4">
              Tudo que você precisa, <span className="text-shimmer">sem compromissos</span>
            </h2>
            <p className="text-inho-muted text-lg max-w-2xl mx-auto">
              Uma stack moderna construída para resistir ao tempo, escalar sem dor e auditável por design desde o primeiro commit.
            </p>
          </div>

          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-6">
            {features.map(({ icon: Icon, title, description, color, tag }) => {
              const c = colorMap[color as keyof typeof colorMap];
              return (
                <article
                  key={title}
                  className={`glassmorphism rounded-2xl p-7 border ${c.border} ${c.glow} hover:shadow-lg hover:-translate-y-1 transition-all duration-300 flex flex-col gap-5 group cursor-default`}
                >
                  <div className="flex items-start justify-between">
                    <div className={`w-12 h-12 rounded-xl ${c.bg} border ${c.border} flex items-center justify-center flex-shrink-0`}>
                      <Icon size={22} className={c.text} />
                    </div>
                    <span className={`font-mono text-[10px] ${c.text} bg-opacity-10 ${c.bg} border ${c.border} px-2.5 py-1 rounded-full uppercase tracking-widest`}>
                      {tag}
                    </span>
                  </div>
                  <div className="flex flex-col gap-2">
                    <h3 className="text-inho-text font-bold text-lg">{title}</h3>
                    <p className="text-inho-muted text-sm leading-relaxed">{description}</p>
                  </div>
                </article>
              );
            })}
          </div>
        </div>
      </section>

      {/* ══ SECURITY ═════════════════════════════════════════════ */}
      <section id="security" aria-label="Segurança" className="py-28 max-w-7xl mx-auto px-6 lg:px-8">
        <div className="grid lg:grid-cols-2 gap-16 items-center">
          {/* Checklist */}
          <div className="glassmorphism rounded-3xl p-8 border border-inho-green/10 hover:border-inho-green/30 transition-all duration-500">
            <div className="flex items-center gap-3 mb-8">
              <div className="w-10 h-10 rounded-xl bg-inho-green/10 border border-inho-green/20 flex items-center justify-center">
                <ShieldCheck size={20} className="text-inho-green" />
              </div>
              <div>
                <div className="font-bold text-inho-text">Security Checklist</div>
                <div className="font-mono text-xs text-inho-muted">Fase 1 — Cyber Safety Base</div>
              </div>
            </div>
            <div className="flex flex-col gap-3">
              {principles.map(p => (
                <div key={p} className="flex items-start gap-3">
                  <CheckCircle2 size={16} className="text-inho-green flex-shrink-0 mt-0.5" />
                  <span className="text-inho-muted text-sm">{p}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="flex flex-col gap-6">
            <div className="inline-flex items-center gap-2 glassmorphism rounded-full px-4 py-2 w-fit">
              <ShieldCheck size={14} className="text-inho-green" />
              <span className="font-mono text-xs text-inho-muted uppercase tracking-widest">Security by Design</span>
            </div>
            <h2 className="text-4xl sm:text-5xl font-black text-inho-text leading-tight">
              Segurança não é <span className="text-inho-green">uma feature</span> — é a base
            </h2>
            <p className="text-inho-muted text-lg leading-relaxed">
              Toda ação na plataforma gera um registro imutável de auditoria com timestamp, IP, entidade afetada e contexto completo. LGPD e conformidade regulatória não são afterthoughts — são o ponto de partida.
            </p>
            <p className="text-inho-muted leading-relaxed">
              Com RBAC de 5 níveis, rate limiting nas rotas de autenticação, middlewares CORS e rotação automática de tokens JWT, o INHO é blindado em todas as camadas.
            </p>
          </div>
        </div>
      </section>

      
      {/* ══ PRICING & PLANOS INHO ═══════════════════════════════════ */}
      <section id="pricing" aria-label="Planos de Assinatura" className="py-28 bg-[#0a0f1d] border-t border-inho-border/40 relative">
        <div className="max-w-7xl mx-auto px-6 lg:px-8">
          <div className="text-center mb-16">
            <div className="inline-flex items-center gap-2 glassmorphism rounded-full px-4 py-2 mb-6 border border-inho-gold/30">
              <Sparkles size={14} className="text-inho-gold" />
              <span className="font-mono text-xs text-inho-text uppercase tracking-widest font-semibold">Tabela de Preços Transparente</span>
            </div>
            <h2 className="text-4xl sm:text-5xl font-black text-white mb-4">
              Planos Desenhados para sua <span className="text-shimmer">Operação Escalar</span>
            </h2>
            <p className="text-slate-400 text-lg max-w-2xl mx-auto">
              Licenciamento 100% SaaS em nuvem: de comércios e mercados a redes, franquias e cooperativas com alta governança. Sem custos ocultos.
            </p>

            {/* Toggle Mensal / Anual */}
            <div className="mt-8 inline-flex items-center gap-2 p-1.5 rounded-2xl bg-slate-900/90 border border-slate-700/80 shadow-inner">
              <button
                type="button"
                onClick={() => setBillingCycle('monthly')}
                className={`px-5 py-2 rounded-xl text-xs font-black transition-all ${
                  billingCycle === 'monthly'
                    ? 'bg-gradient-to-r from-[#9A6F0B] via-[#C59B27] to-[#9A6F0B] text-white shadow-md'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                Mensal
              </button>
              <button
                type="button"
                onClick={() => setBillingCycle('annual')}
                className={`px-5 py-2 rounded-xl text-xs font-black transition-all flex items-center gap-2 ${
                  billingCycle === 'annual'
                    ? 'bg-gradient-to-r from-emerald-600 to-teal-500 text-white shadow-md'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                <span>Anual</span>
                <span className="px-2 py-0.5 rounded-full bg-emerald-400 text-slate-950 text-[10px] font-black uppercase tracking-wider animate-pulse">
                  2 Meses Grátis
                </span>
              </button>
            </div>
          </div>

          {/* 3 Pricing Cards */}
          <div className="grid md:grid-cols-3 gap-8 items-stretch">
            {/* 1. Essencial */}
            <div className="rounded-3xl p-8 bg-slate-900/60 border border-slate-800 hover:border-cyan-500/40 transition-all flex flex-col justify-between group">
              <div>
                <div className="flex items-center justify-between mb-4">
                  <span className="px-3 py-1 rounded-full bg-cyan-500/10 text-cyan-400 text-[11px] font-extrabold uppercase tracking-wider border border-cyan-500/20">
                    Entrada Rápida
                  </span>
                  <Store size={20} className="text-cyan-400" />
                </div>
                <h3 className="text-xl font-black text-white mb-1">INHO Essencial</h3>
                <p className="text-xs text-slate-400 mb-6">PMEs, Varejo & Serviços Recorrentes</p>

                <div className="mb-6">
                  <div className="flex items-baseline gap-1">
                    <span className="text-3xl font-black text-white">
                      {billingCycle === 'monthly' ? 'R$ 290' : 'R$ 241,66'}
                    </span>
                    <span className="text-xs text-slate-400 font-medium">/mês</span>
                  </div>
                  {billingCycle === 'annual' && (
                    <span className="text-[11px] text-emerald-400 font-bold block mt-1">
                      Faturado anualmente R$ 2.900 (Economia R$ 580)
                    </span>
                  )}
                </div>

                <div className="space-y-3 pt-4 border-t border-slate-800 text-xs text-slate-300">
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-cyan-400 flex-shrink-0 mt-0.5" />
                    <span>Até 3 operadores com controle de acesso (1 Admin + 2 Operadores)</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-cyan-400 flex-shrink-0 mt-0.5" />
                    <span>Core ERP: PDV Balcão, Gestão Financeira, Boletos e PIX</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-cyan-400 flex-shrink-0 mt-0.5" />
                    <span>Emissão de NFS-e (conforme disponibilidade/homologação municipal) e DRE Caixa/Competência</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-cyan-400 flex-shrink-0 mt-0.5" />
                    <span className="font-semibold text-white">Integração via software com Stripe Terminal (Smart POS e Tap to Pay — equipamento não incluso)</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-cyan-400 flex-shrink-0 mt-0.5" />
                    <span>Régua básica de cobrança via WhatsApp (D-3, D0, D+3)</span>
                  </div>
                </div>
              </div>

              <div className="pt-8">
                <a
                  href="https://orbesystems.com.br/assinar?plan=essencial"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="w-full py-3.5 px-4 rounded-xl bg-slate-800 hover:bg-cyan-600 text-white font-extrabold text-xs flex items-center justify-center gap-2 transition-all shadow-sm group-hover:bg-cyan-500 text-center"
                >
                  <CreditCard size={15} />
                  <span>Assinar Agora (Liberação Imediata)</span>
                  <ArrowRight size={13} />
                </a>
                <div className="mt-2.5 text-center">
                  <a
                    href="mailto:contato@orbesystems.com.br?subject=INHO%20Orbe%20Systems&body=Olá!%20Gostaria%20de%20tirar%20dúvidas%20sobre%20o%20INHO%20Essencial."
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-[11px] text-slate-400 hover:text-cyan-400 font-medium transition-colors"
                  >
                    Prefere tirar dúvidas no WhatsApp?
                  </a>
                </div>
              </div>
            </div>

            {/* 2. Pro + IA (Popular) */}
            <div className="rounded-3xl p-8 bg-slate-900/90 border-2 border-purple-500/60 shadow-[0_0_40px_rgba(168,85,247,0.15)] flex flex-col justify-between relative group scale-[1.02]">
              <div className="absolute -top-3.5 left-1/2 -translate-x-1/2 px-4 py-1 rounded-full bg-gradient-to-r from-purple-600 to-pink-500 text-white text-[10px] font-black uppercase tracking-widest shadow-md">
                Mais Popular • Mercados & Gestão
              </div>

              <div>
                <div className="flex items-center justify-between mb-4 pt-1">
                  <span className="px-3 py-1 rounded-full bg-purple-500/10 text-purple-400 text-[11px] font-extrabold uppercase tracking-wider border border-purple-500/20">
                    Comércio & Mercados
                  </span>
                  <Bot size={20} className="text-purple-400" />
                </div>
                <h3 className="text-xl font-black text-white mb-1">INHO Pro + OrBrick-IA</h3>
                <p className="text-xs text-purple-200/80 mb-6">Mercados, Varejo & Gestão Comercial Avançada</p>

                <div className="mb-6">
                  <div className="flex items-baseline gap-1">
                    <span className="text-3xl font-black text-white">
                      {billingCycle === 'monthly' ? 'R$ 590' : 'R$ 491,66'}
                    </span>
                    <span className="text-xs text-slate-400 font-medium">/mês</span>
                  </div>
                  {billingCycle === 'annual' && (
                    <span className="text-[11px] text-emerald-400 font-bold block mt-1">
                      Faturado anualmente R$ 5.900 (Economia R$ 1.180)
                    </span>
                  )}
                </div>

                <div className="space-y-3 pt-4 border-t border-purple-900/40 text-xs text-slate-300">
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-purple-400 flex-shrink-0 mt-0.5" />
                    <span>Até 8 operadores com RBAC granular</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-purple-400 flex-shrink-0 mt-0.5" />
                    <span className="font-semibold text-purple-200">Orbe Assistant AI (Alt+A): automação e suporte operacional respeitando permissões RBAC</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-purple-400 flex-shrink-0 mt-0.5" />
                    <span className="font-semibold text-white">Módulo Mercados: Múltiplos Caixas, Cancelamento F9 &amp; Compatibilidade Stripe Reader S700 (software)</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-purple-400 flex-shrink-0 mt-0.5" />
                    <span>OrBrick-IA no WhatsApp com Handoff Humano, Kill-Switch &amp; Treinamento RAG (até 25 docs/chunks)</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-purple-400 flex-shrink-0 mt-0.5" />
                    <span>Franquia de 2.500 inferências de IA/mês + CBM Preditivo (RFM, Churn e LTV)</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-purple-400 flex-shrink-0 mt-0.5" />
                    <span>Alçada Dual-Control (&gt; R$ 5.000), Balança EAN-13/PLU e módulo PCO</span>
                  </div>
                </div>
              </div>

              <div className="pt-8">
                <a
                  href="https://orbesystems.com.br/assinar?plan=pro"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="w-full py-3.5 px-4 rounded-xl bg-gradient-to-r from-purple-600 via-pink-600 to-purple-600 hover:brightness-110 text-white font-extrabold text-xs flex items-center justify-center gap-2 transition-all shadow-lg text-center"
                >
                  <CreditCard size={15} />
                  <span>Assinar Agora (Liberação Imediata)</span>
                  <ArrowRight size={13} />
                </a>
                <div className="mt-2.5 text-center">
                  <a
                    href="mailto:contato@orbesystems.com.br?subject=INHO%20Orbe%20Systems&body=Olá!%20Gostaria%20de%20tirar%20dúvidas%20sobre%20o%20INHO%20Pro."
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-[11px] text-purple-300 hover:text-white font-medium transition-colors"
                  >
                    Prefere tirar dúvidas no WhatsApp?
                  </a>
                </div>
              </div>
            </div>

            {/* 3. Enterprise & Corporativo */}
            <div className="rounded-3xl p-8 bg-slate-900/60 border border-[#D4AF37]/50 hover:border-[#D4AF37] transition-all flex flex-col justify-between group shadow-[0_0_30px_rgba(212,175,55,0.08)]">
              <div>
                <div className="flex items-center justify-between mb-4">
                  <span className="px-3 py-1 rounded-full bg-amber-500/10 text-amber-400 text-[11px] font-extrabold uppercase tracking-wider border border-amber-500/20">
                    Padrão Executivo Ouro
                  </span>
                  <Building2 size={20} className="text-[#D4AF37]" />
                </div>
                <h3 className="text-xl font-black text-white mb-1">Enterprise & Corporativo</h3>
                <p className="text-xs text-amber-200/80 mb-6">Grandes Empresas, Redes, Franquias & Negócios em Escala</p>

                <div className="mb-6">
                  <div className="flex items-baseline gap-1">
                    <span className="text-3xl font-black text-white">
                      {billingCycle === 'monthly' ? 'R$ 990' : 'R$ 825,00'}
                    </span>
                    <span className="text-xs text-slate-400 font-medium">/mês</span>
                  </div>
                  {billingCycle === 'annual' && (
                    <span className="text-[11px] text-emerald-400 font-bold block mt-1">
                      Faturado anualmente R$ 9.900 (Economia R$ 1.980)
                    </span>
                  )}
                </div>

                <div className="space-y-3 pt-4 border-t border-slate-800 text-xs text-slate-300">
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-amber-400 flex-shrink-0 mt-0.5" />
                    <span>De 10 a 25 operadores com trilha de auditoria imutável</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-amber-400 flex-shrink-0 mt-0.5" />
                    <span className="font-semibold text-amber-200">Governança Multi-Empresas, Quadro Societário e Alçada Dual-Control (&gt; R$ 5.000)</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-amber-400 flex-shrink-0 mt-0.5" />
                    <span>Retenções fiscais (INSS/IRRF/FATES) e relatórios gerenciais avançados</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-amber-400 flex-shrink-0 mt-0.5" />
                    <span>Emissão de NFS-e (conforme disponibilidade municipal) &amp; Informe de Rendimentos</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-amber-400 flex-shrink-0 mt-0.5" />
                    <span>Hub de Conciliação &amp; Integração Open Finance via conectores/webhooks parceiros (Pluggy/Belvo) e diretório COMPE/BACEN</span>
                  </div>
                  <div className="flex items-start gap-2.5">
                    <Check size={15} className="text-amber-400 flex-shrink-0 mt-0.5" />
                    <span>OrBrick-IA com RAG corporativo ilimitado + franquia de 5.000 inferências de IA/mês</span>
                  </div>
                </div>
              </div>

              <div className="pt-8">
                <a
                  href="https://orbesystems.com.br/assinar?plan=enterprise"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="w-full py-3.5 px-4 rounded-xl bg-gradient-to-r from-[#9A6F0B] via-[#D4AF37] to-[#9A6F0B] hover:brightness-110 text-white font-extrabold text-xs flex items-center justify-center gap-2 transition-all shadow-md text-center"
                >
                  <CreditCard size={15} />
                  <span>Contratar Agora (Liberação Imediata)</span>
                  <ArrowRight size={13} />
                </a>
                <div className="mt-2.5 text-center">
                  <a
                    href="mailto:contato@orbesystems.com.br?subject=INHO%20Orbe%20Systems&body=Olá!%20Gostaria%20de%20tirar%20dúvidas%20sobre%20o%20INHO%20Enterprise."
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-[11px] text-amber-300 hover:text-white font-medium transition-colors"
                  >
                    Prefere tirar dúvidas no WhatsApp?
                  </a>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Rodapé Obrigatório de Transparência 100% SaaS — Grade de Preços */}
      <div data-testid="saas-legal-disclaimer" className="bg-[#0a0f1d] pb-16 -mt-14 px-6 lg:px-8 relative z-10">
        <div className="max-w-7xl mx-auto">
          <div className="rounded-2xl p-5 bg-slate-900/80 border border-slate-700/60 text-xs text-slate-300 leading-relaxed">
            <strong className="text-inho-gold">Aviso Legal de Escopo SaaS: </strong>
            Todos os planos INHO ERP são 100% SaaS (licenciamento de software em nuvem). Equipamentos físicos como terminais Smart POS (Stripe Reader), balanças, leitores de código de barras e impressoras fiscais não estão inclusos na mensalidade e devem ser adquiridos separadamente pelo contratante. A emissão de notas fiscais (NFS-e) requer certificado digital válido e compatibilidade com a prefeitura do município.
          </div>
        </div>
      </div>

{/* ══ CTA FINAL ════════════════════════════════════════════ */}
      <section id="cta" aria-label="Call to Action" className="py-28 bg-inho-dark/50 border-y border-inho-border">
        <div className="max-w-4xl mx-auto px-6 lg:px-8 text-center">
          <h2 className="text-4xl sm:text-5xl font-black text-inho-text mb-6 leading-tight">
            Pronto para financiar <span className="text-shimmer">o futuro</span>?
          </h2>
          <p className="text-inho-muted text-lg mb-10 max-w-xl mx-auto">
            Junte-se à plataforma que une alta performance empresarial, conformidade e impacto social.
          </p>
          <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
            <a
              href="mailto:contato@orbesystems.com.br?subject=INHO%20Orbe%20Systems&body=Ol%C3%A1%21%20Gostaria%20de%20assinar%20e%20ativar%20o%20ORBE%20INHO%20para%20minha%20empresa."
              target="_blank"
              rel="noopener noreferrer"
              className="px-8 py-4 bg-emerald-600 hover:bg-emerald-700 text-white font-extrabold text-base rounded-2xl shadow-sm hover:shadow transition-all inline-flex items-center gap-2"
            >
              <MessageSquare size={18} />
              Falar com OrBrick no WhatsApp
            </a>
            <GlassButton glowColor="gold" onClick={() => window.location.href = '/login'} className="px-8 py-4 text-base font-black">
              Acessar a Plataforma
              <ArrowRight size={18} className="group-hover:translate-x-1 transition-transform" />
            </GlassButton>
          </div>
        </div>
      </section>

      <Footer />
    </div>
  );
}
