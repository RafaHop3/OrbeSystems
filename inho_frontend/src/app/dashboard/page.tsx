'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useAuth } from '@/lib/AuthContext';
import { crmApi, billingApi } from '@/lib/api';
import FirstStepsChecklist from '@/components/FirstStepsChecklist';
import {
  Users2,
  Building,
  Store,
  Utensils,
  PlusCircle,
  Lock,
  ArrowRight,
  ArrowUpRight,
  LayoutTemplate,
  Crown,
  ShieldCheck,
  Landmark,
  Plane,
  QrCode,
  Smartphone,
  Bot,
  UserPlus,
  CalendarClock,
  Wallet,
  Bookmark,
  FileSpreadsheet,
  Monitor,
  MessageSquare,
  Eye,
} from 'lucide-react';

export default function DashboardHub() {
  const { user } = useAuth();
  const normRole = (user?.role || '').toLowerCase();
  const isAdmin = normRole === 'admin' || normRole === 'super_admin';

  // Operador abre direto na Visão Limpa de Operação; Gestor pode alternar entre Operação e Gestor
  const [viewLayer, setViewLayer] = useState<'OPERATOR' | 'MANAGER'>('OPERATOR');
  const [roleInitialized, setRoleInitialized] = useState(false);

  // Resumo rápido do dia para "Pendências de Hoje" e Checklist de 5 Passos
  const [todayPendingCount, setTodayPendingCount] = useState(0);
  const [pendingApprovalCount, setPendingApprovalCount] = useState(0);
  const [hasContacts, setHasContacts] = useState(false);
  const [hasTransactions, setHasTransactions] = useState(false);

  useEffect(() => {
    if (user && !roleInitialized) {
      setViewLayer(isAdmin ? 'MANAGER' : 'OPERATOR');
      setRoleInitialized(true);
    }
  }, [user, isAdmin, roleInitialized]);

  useEffect(() => {
    let active = true;
    async function loadDailySnapshot() {
      try {
        const [contacts, payables, invoices] = await Promise.all([
          crmApi.getContacts().catch(() => []),
          crmApi.getPayables().catch(() => []),
          billingApi.list().catch(() => []),
        ]);
        if (!active) return;

        const cList = Array.isArray(contacts) ? contacts : [];
        const pList = Array.isArray(payables) ? payables : [];
        const iList = Array.isArray(invoices) ? invoices : [];

        setHasContacts(cList.length > 0);
        setHasTransactions(pList.length > 0 || iList.length > 0);

        const todayEnd = new Date();
        todayEnd.setHours(23, 59, 59, 999);

        const duePayables = pList.filter((p) => {
          if (p.status === 'PAID' || p.status === 'CANCELLED') return false;
          const d = new Date(p.due_date);
          return d <= todayEnd;
        });

        const awaitingManager = pList.filter((p) => p.status === 'PENDING_APPROVAL');

        const dueInvoices = iList.filter((inv: any) => {
          if (inv.status === 'PAID' || inv.status === 'CANCELLED') return false;
          if (!inv.due_date) return false;
          return new Date(inv.due_date) <= todayEnd;
        });

        setTodayPendingCount(duePayables.length + dueInvoices.length);
        setPendingApprovalCount(awaitingManager.length);
      } catch {
        // silent fallback
      }
    }
    loadDailySnapshot();
    return () => {
      active = false;
    };
  }, []);

  const triggerPasswordModal = () => {
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent('inho-open-password-modal'));
    }
  };

  const triggerTutorIA = () => {
    if (typeof window !== 'undefined') {
      window.dispatchEvent(
        new CustomEvent('orbe-ai-open-tutor', {
          detail: { query: 'Como usar esta tela inicial passo a passo?' },
        })
      );
    }
  };

  const segments = [
    {
      id: 'cooperativa',
      title: 'Cooperativismo & Sócios',
      icon: Users2,
      description:
        'Gestão completa para Cooperativas com quadro de sócios, cotas-partes, rateio anual, conciliação bancária e atendimento integrado.',
      status: 'active',
      href: '/dashboard/cooperativa',
    },
    {
      id: 'supermercado',
      title: 'Mercados, Varejo & PDV',
      icon: Store,
      description:
        'Frente de Caixa rápida com leitor de código de barras, balança pesável, ajuda da Orbe IA e maquininha de cartão integrada.',
      status: 'active',
      href: '/dashboard/pdv',
    },
    {
      id: 'turismo',
      title: 'INHO Turismo & Milhas',
      icon: Plane,
      description:
        'Cotador Dinheiro vs Milhas, Proposta A/B/C para o cliente, controle de CPFs sem senhas, resultado da agência e atendimento automático.',
      status: 'active',
      href: '/dashboard/turismo',
    },
    {
      id: 'hotelaria',
      title: 'Redes de Hotelaria',
      icon: Building,
      description: 'Controle de hospedagem, consumo e diárias por unidade.',
      status: 'locked',
      href: '#',
    },
    {
      id: 'sindicato',
      title: 'Sindicatos, Associações & Governança',
      icon: LayoutTemplate,
      description: 'Arrecadação institucional, benefícios associativos e frente futura de licitações e governança.',
      status: 'locked',
      href: '#',
    },
    {
      id: 'restaurante',
      title: 'Gastronomia & Eventos',
      icon: Utensils,
      description: 'Gestão de mesas, pedidos em tempo real e controle de estoque.',
      status: 'locked',
      href: '#',
    },
  ];

  return (
    <div className="flex-1 overflow-y-auto min-h-full bg-[#F8FAFC]">
      <main className="max-w-[1500px] mx-auto p-5 lg:p-8 fade-in space-y-6">
        {/* Cabeçalho Limpo com Alternador de Camada (Operador vs Gestor) */}
        <div className="bg-white rounded-3xl p-6 lg:p-8 border border-[#E2E8F0] shadow-sm relative overflow-hidden">
          <div className="absolute top-0 inset-x-0 h-1.5 bg-gradient-to-r from-[#9A6F0B] via-[#D4AF37] to-[#059669]" />
          <div className="flex flex-col lg:flex-row justify-between items-start lg:items-center gap-5">
            <div>
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#F1F5F9] border border-slate-200 text-[#8B6508] text-[11px] font-extrabold uppercase tracking-wider mb-2">
                <Crown size={13} className="text-[#B8860B]" />
                {viewLayer === 'OPERATOR' ? 'Rotina do Dia a Dia • Visão Direta' : 'Visão do Gestor • Controle Completo'}
              </div>
              <h1 className="text-2xl lg:text-3xl font-black text-[#0F172A] tracking-tight">
                Olá, {user?.full_name?.split(' ')[0] || 'Bem-vindo'}! O que vamos fazer agora?
              </h1>
              <p className="text-[#64748B] text-xs sm:text-sm max-w-2xl mt-1 leading-relaxed">
                {viewLayer === 'OPERATOR'
                  ? 'Escolha abaixo uma das ações diretas para cadastrar, conferir pendências do dia ou lançar uma conta sem complicação.'
                  : 'Acompanhe os módulos ativos da empresa, aprovações acima de R$ 5.000,00, equipe, relatórios e documentos da IA.'}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2.5 shrink-0">
              {isAdmin && (
                <div
                  data-testid="dashboard-layer-switcher"
                  className="inline-flex p-1 rounded-2xl bg-[#F1F5F9] border border-[#E2E8F0]"
                >
                  <button
                    type="button"
                    onClick={() => setViewLayer('OPERATOR')}
                    className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-extrabold transition-all ${
                      viewLayer === 'OPERATOR'
                        ? 'bg-white text-[#0F172A] shadow-sm border border-slate-200'
                        : 'text-[#64748B] hover:text-[#0F172A]'
                    }`}
                  >
                    <Eye size={13} className="text-emerald-600" />
                    Visão Operador (Simples)
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewLayer('MANAGER')}
                    className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-extrabold transition-all ${
                      viewLayer === 'MANAGER'
                        ? 'bg-white text-[#8B6508] shadow-sm border border-amber-200'
                        : 'text-[#64748B] hover:text-[#0F172A]'
                    }`}
                  >
                    <Crown size={13} className="text-[#B8860B]" />
                    Visão Gestor
                  </button>
                </div>
              )}

              {isAdmin && viewLayer === 'MANAGER' && (
                <Link
                  href="/dashboard/users"
                  className="inline-flex items-center gap-2.5 px-5 py-3 bg-gradient-to-r from-[#9A6F0B] via-[#C59B27] to-[#9A6F0B] rounded-2xl text-white hover:brightness-105 transition-all shadow-sm text-xs font-extrabold uppercase tracking-wider"
                >
                  <PlusCircle size={18} />
                  <span>Cadastrar Equipe</span>
                </Link>
              )}
            </div>
          </div>
        </div>

        {/* Checklist de Primeiros 5 Passos (Fase 2 — Auto-treinamento progressivo) */}
        <FirstStepsChecklist
          userId={user?.id || user?.email || 'default'}
          hasContacts={hasContacts}
          hasTransactions={hasTransactions}
          onOpenPasswordModal={triggerPasswordModal}
          onTriggerTutorIA={triggerTutorIA}
        />

        {/* CAMADA 1: VISÃO LIMPA DO OPERADOR (4 AÇÕES DIRETAS DA ROTINA DIÁRIA) */}
        {viewLayer === 'OPERATOR' && (
          <div data-testid="operator-clean-dashboard" className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-5">
              {/* Ação 1: Novo Cadastro */}
              <Link
                href="/dashboard/contacts?new=1"
                className="group bg-white rounded-3xl p-6 border border-[#E2E8F0] hover:border-[#D4AF37] shadow-sm hover:shadow-md transition-all flex flex-col justify-between"
              >
                <div>
                  <div className="w-12 h-12 rounded-2xl bg-amber-50 border border-amber-200 flex items-center justify-center text-[#8B6508] mb-4 group-hover:scale-105 transition-transform">
                    <UserPlus size={24} />
                  </div>
                  <h2 className="text-lg font-black text-[#0F172A] mb-1.5">1. Novo Cadastro</h2>
                  <p className="text-xs text-[#64748B] leading-relaxed">
                    Cadastre clientes, fornecedores, funcionários ou sócios com preenchimento automático pelo CEP ou CNPJ.
                  </p>
                </div>
                <div className="mt-5 pt-3 border-t border-[#F1F5F9] flex items-center justify-between text-xs font-extrabold text-[#8B6508]">
                  <span>Abrir formulário simples</span>
                  <ArrowRight size={15} className="group-hover:translate-x-1 transition-transform" />
                </div>
              </Link>

              {/* Ação 2: Pendências de Hoje */}
              <Link
                href="/dashboard/payable"
                className="group bg-white rounded-3xl p-6 border border-[#E2E8F0] hover:border-emerald-400 shadow-sm hover:shadow-md transition-all flex flex-col justify-between"
              >
                <div>
                  <div className="flex items-center justify-between mb-4">
                    <div className="w-12 h-12 rounded-2xl bg-emerald-50 border border-emerald-200 flex items-center justify-center text-emerald-700 group-hover:scale-105 transition-transform">
                      <CalendarClock size={24} />
                    </div>
                    <span
                      className={`px-3 py-1 rounded-full text-xs font-extrabold border ${
                        todayPendingCount > 0
                          ? 'bg-amber-50 text-amber-800 border-amber-200'
                          : 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      }`}
                    >
                      {todayPendingCount > 0 ? `${todayPendingCount} para hoje` : 'Em dia'}
                    </span>
                  </div>
                  <h2 className="text-lg font-black text-[#0F172A] mb-1.5">2. Pendências de Hoje</h2>
                  <p className="text-xs text-[#64748B] leading-relaxed">
                    Veja rapidamente contas que vencem hoje, cobranças em aberto ou itens aguardando aprovação do gestor.
                  </p>
                </div>
                <div className="mt-5 pt-3 border-t border-[#F1F5F9] flex items-center justify-between text-xs font-extrabold text-emerald-700">
                  <span>Ver compromissos do dia</span>
                  <ArrowRight size={15} className="group-hover:translate-x-1 transition-transform" />
                </div>
              </Link>

              {/* Ação 3: Lançar Conta */}
              <div className="bg-white rounded-3xl p-6 border border-[#E2E8F0] hover:border-sky-300 shadow-sm transition-all flex flex-col justify-between">
                <div>
                  <div className="w-12 h-12 rounded-2xl bg-sky-50 border border-sky-200 flex items-center justify-center text-sky-700 mb-4">
                    <Wallet size={24} />
                  </div>
                  <h2 className="text-lg font-black text-[#0F172A] mb-1.5">3. Lançar Conta</h2>
                  <p className="text-xs text-[#64748B] leading-relaxed">
                    Registre uma despesa para pagamento ou gere uma cobrança PIX / boleto para receber de um cliente.
                  </p>
                </div>
                <div className="mt-5 pt-3 border-t border-[#F1F5F9] grid grid-cols-2 gap-2">
                  <Link
                    href="/dashboard/payable"
                    className="py-2 px-3 rounded-xl bg-[#F8FAFC] hover:bg-amber-50 border border-[#E2E8F0] hover:border-[#B8860B] text-center text-[11px] font-extrabold text-[#0F172A] transition-colors"
                  >
                    Conta a Pagar
                  </Link>
                  <Link
                    href="/dashboard/billing"
                    className="py-2 px-3 rounded-xl bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 text-center text-[11px] font-extrabold text-emerald-900 transition-colors"
                  >
                    Cobrar / Receber
                  </Link>
                </div>
              </div>

              {/* Ação 4: Meus Atalhos */}
              <div className="bg-white rounded-3xl p-6 border border-[#E2E8F0] shadow-sm flex flex-col justify-between">
                <div>
                  <div className="w-12 h-12 rounded-2xl bg-purple-50 border border-purple-200 flex items-center justify-center text-purple-700 mb-4">
                    <Bookmark size={24} />
                  </div>
                  <h2 className="text-lg font-black text-[#0F172A] mb-1.5">4. Meus Atalhos</h2>
                  <p className="text-xs text-[#64748B] mb-3 leading-relaxed">
                    Acesso rápido às telas mais usadas pela equipe no atendimento diário:
                  </p>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <Link
                    href="/dashboard/contacts?import=1"
                    className="inline-flex items-center gap-1.5 p-2 rounded-xl bg-[#F8FAFC] hover:bg-slate-100 border border-[#E2E8F0] text-[11px] font-bold text-[#0F172A]"
                  >
                    <FileSpreadsheet size={13} className="text-emerald-600 shrink-0" />
                    <span className="truncate">Importar Planilha</span>
                  </Link>
                  <Link
                    href="/dashboard/pdv"
                    className="inline-flex items-center gap-1.5 p-2 rounded-xl bg-[#F8FAFC] hover:bg-slate-100 border border-[#E2E8F0] text-[11px] font-bold text-[#0F172A]"
                  >
                    <Monitor size={13} className="text-[#8B6508] shrink-0" />
                    <span className="truncate">Caixa (PDV)</span>
                  </Link>
                  <Link
                    href="/dashboard/whatsapp"
                    className="inline-flex items-center gap-1.5 p-2 rounded-xl bg-[#F8FAFC] hover:bg-slate-100 border border-[#E2E8F0] text-[11px] font-bold text-[#0F172A]"
                  >
                    <MessageSquare size={13} className="text-emerald-600 shrink-0" />
                    <span className="truncate">WhatsApp</span>
                  </Link>
                  <Link
                    href="/dashboard/cooperativa"
                    className="inline-flex items-center gap-1.5 p-2 rounded-xl bg-[#F8FAFC] hover:bg-slate-100 border border-[#E2E8F0] text-[11px] font-bold text-[#0F172A]"
                  >
                    <Users2 size={13} className="text-[#8B6508] shrink-0" />
                    <span className="truncate">Sócios</span>
                  </Link>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* CAMADA 2: VISÃO DO GESTOR (CONTROLE EXECUTIVO, AUDITORIA, IA E VERTICAIS) */}
        {viewLayer === 'MANAGER' && (
          <div data-testid="manager-executive-dashboard" className="space-y-6">
            {/* Atalhos Executivos do Gestor em linguagem clara */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <Link
                href="/dashboard/payable"
                className="flex items-center justify-between p-4 rounded-2xl bg-white hover:bg-amber-50/40 border border-[#E2E8F0] hover:border-[#D4AF37] transition-all group shadow-sm"
              >
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-amber-50 border border-amber-200 flex items-center justify-center text-amber-800">
                    <ShieldCheck size={18} />
                  </div>
                  <div>
                    <p className="text-xs font-extrabold text-[#0F172A]">
                      Aguardando aprovação do gestor ({pendingApprovalCount})
                    </p>
                    <p className="text-[11px] text-[#64748B]">Contas a pagar acima de R$ 5.000,00</p>
                  </div>
                </div>
                <ArrowUpRight size={16} className="text-slate-400 group-hover:text-amber-700" />
              </Link>

              <Link
                href="/dashboard/cooperativa"
                className="flex items-center justify-between p-4 rounded-2xl bg-white hover:bg-slate-50 border border-[#E2E8F0] hover:border-slate-300 transition-all group shadow-sm"
              >
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-center text-emerald-700">
                    <Landmark size={18} />
                  </div>
                  <div>
                    <p className="text-xs font-extrabold text-[#0F172A]">Conciliação Bancária & Open Finance</p>
                    <p className="text-[11px] text-[#64748B]">Extratos automáticos, PIX e cotas</p>
                  </div>
                </div>
                <ArrowUpRight size={16} className="text-slate-400 group-hover:text-emerald-700" />
              </Link>

              <Link
                href="/dashboard/audit"
                className="flex items-center justify-between p-4 rounded-2xl bg-white hover:bg-slate-50 border border-[#E2E8F0] hover:border-slate-300 transition-all group shadow-sm"
              >
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-slate-100 border border-slate-200 flex items-center justify-center text-[#0F172A]">
                    <Crown size={18} className="text-[#B8860B]" />
                  </div>
                  <div>
                    <p className="text-xs font-extrabold text-[#0F172A]">Histórico de Auditoria & Segurança</p>
                    <p className="text-[11px] text-[#64748B]">Registro protegido de ações da equipe</p>
                  </div>
                </div>
                <ArrowUpRight size={16} className="text-slate-400 group-hover:text-[#0F172A]" />
              </Link>
            </div>

            {/* Banner: WhatsApp conectado + IA Própria OrBrick */}
            <div className="bg-gradient-to-r from-emerald-900 via-[#0F172A] to-[#0F172A] rounded-3xl p-6 lg:p-7 border border-emerald-500/40 shadow-md relative overflow-hidden text-white">
              <div className="flex flex-col lg:flex-row items-start lg:items-center justify-between gap-6 relative z-10">
                <div className="flex items-start gap-4">
                  <div className="w-14 h-14 rounded-2xl bg-emerald-500/20 border border-emerald-400/40 flex items-center justify-center shrink-0 text-emerald-300 shadow-sm">
                    <QrCode size={28} />
                  </div>
                  <div>
                    <div className="inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full bg-emerald-500/20 border border-emerald-400/30 text-emerald-300 text-[10px] font-extrabold uppercase tracking-widest mb-2">
                      <Smartphone size={12} /> IA Própria Integrada • Economia de Tempo e Ferramentas
                    </div>
                    <h2 className="text-xl lg:text-2xl font-black text-white tracking-tight mb-1">
                      Conecte o WhatsApp da empresa e deixe a OrBrick IA adiantar o atendimento
                    </h2>
                    <p className="text-slate-300 text-xs lg:text-sm max-w-3xl leading-relaxed">
                      Escaneie o QR Code do seu WhatsApp e envie as <strong className="text-amber-300">regras e documentos da empresa</strong>. A IA responde dúvidas, envia 2ª via de PIX e transfere para sua equipe quando necessário.
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-3 shrink-0 w-full lg:w-auto">
                  <Link
                    href="/dashboard/whatsapp?tab=CHANNELS"
                    className="flex-1 lg:flex-initial inline-flex items-center justify-center gap-2 px-5 py-3.5 rounded-2xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-extrabold text-xs uppercase tracking-wider transition-all shadow-lg"
                  >
                    <QrCode size={16} />
                    Conectar WhatsApp
                  </Link>
                  <Link
                    href="/dashboard/whatsapp"
                    className="flex-1 lg:flex-initial inline-flex items-center justify-center gap-2 px-4 py-3.5 rounded-2xl bg-white/10 hover:bg-white/15 border border-white/20 text-white font-bold text-xs uppercase tracking-wider transition-all"
                  >
                    <Bot size={15} className="text-amber-300" />
                    Regras e Atendimento IA
                  </Link>
                </div>
              </div>
            </div>

            {/* Grade de Módulos de Negócio */}
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
              {segments.map((segment) => {
                const isActive = segment.status === 'active';
                const Icon = segment.icon;

                return (
                  <Link
                    key={segment.id}
                    href={isActive ? segment.href : '#'}
                    className={`relative flex flex-col p-7 rounded-3xl border transition-all duration-300 overflow-hidden group ${
                      isActive
                        ? 'bg-white border-[#D4AF37]/70 hover:-translate-y-1 shadow-sm hover:shadow-md'
                        : 'bg-white/75 border-[#E2E8F0] opacity-80 cursor-not-allowed'
                    }`}
                  >
                    {isActive && (
                      <div className="absolute top-0 inset-x-0 h-1.5 bg-gradient-to-r from-[#9A6F0B] via-[#D4AF37] to-[#059669]" />
                    )}

                    <div className="flex justify-between items-start mb-8 relative z-10">
                      <div
                        className={`w-13 h-13 p-3.5 rounded-2xl flex items-center justify-center border shadow-sm ${
                          isActive
                            ? 'bg-gradient-to-br from-[#F1F5F9] to-[#F5E6B8] border-slate-300 text-[#8B6508]'
                            : 'bg-[#F1F5F9] border-[#E2E8F0] text-[#64748B]'
                        }`}
                      >
                        <Icon size={26} />
                      </div>

                      {!isActive ? (
                        <span className="flex items-center gap-1.5 px-3 py-1 bg-[#F1F5F9] border border-[#E2E8F0] rounded-full text-[11px] font-bold text-[#64748B]">
                          <Lock size={12} />
                          Frente Futura
                        </span>
                      ) : (
                        <span className="flex items-center gap-1.5 px-3 py-1 bg-emerald-50 border border-emerald-200 rounded-full text-[11px] font-extrabold text-emerald-800">
                          <span className="w-2 h-2 rounded-full bg-emerald-600 animate-pulse" />
                          Ativo na Nuvem
                        </span>
                      )}
                    </div>

                    <div className="relative z-10 mt-auto">
                      <h3 className={`text-xl font-black mb-2 ${isActive ? 'text-[#0F172A]' : 'text-[#475569]'}`}>
                        {segment.title}
                      </h3>
                      <p className="text-xs text-[#64748B] leading-relaxed mb-5">{segment.description}</p>

                      <div
                        className={`flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider ${
                          isActive
                            ? 'text-[#8B6508] group-hover:translate-x-1.5 transition-transform duration-300'
                            : 'text-[#94A3B8]'
                        }`}
                      >
                        {isActive ? 'Abrir Módulo' : 'Planejado para Expansão'}
                        {isActive && <ArrowRight size={15} className="text-[#B8860B]" />}
                      </div>
                    </div>
                  </Link>
                );
              })}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
