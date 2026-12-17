'use client';

import { useEffect, useState, useMemo } from 'react';
import {
  Crown,
  Building2,
  ShieldCheck,
  Users,
  Activity,
  Plus,
  X,
  Command,
  ChevronDown,
  ChevronUp,
  Cpu,
  KeyRound,
  Trash2,
  RefreshCw,
} from 'lucide-react';

interface InhoOperatorItem {
  id: string;
  email: string;
  full_name: string;
  role: string;
  subscription_status: string;
  is_active: boolean;
  is_verified: boolean;
  created_at?: string;
}

interface InhoNodeItem {
  id: string;
  short_id: string;
  owner_user_id: string;
  name: string;
  cnpj?: string | null;
  category: string;
  plan_tier: string;
  billing_cycle: string;
  vertical_type: string;
  max_operators: number;
  operators_count: number;
  ai_rag_enabled: boolean;
  ai_rag_max_chunks: number;
  cbm_predictive_enabled: boolean;
  cooperativa_module_enabled: boolean;
  turismo_module_enabled: boolean;
  pdv_terminal_enabled: boolean;
  tech_services_module_enabled?: boolean;
  infinitepay_module_enabled?: boolean;
  monthly_ai_quota: number;
  monthly_ai_used: number;
  ai_tier_profile: string;
  subscription_status: string;
  created_at?: string;
  operators: InhoOperatorItem[];
}

type PlanFilter =
  | 'ALL'
  | 'INHO_ESSENCIAL'
  | 'INHO_PRO_IA'
  | 'INHO_COOPERATIVA_OURO'
  | 'INHO_PILOTO_CUSTOM'
  | 'PAUSED';

const PLAN_LABELS: Record<string, { label: string; color: string }> = {
  INHO_ESSENCIAL: {
    label: 'Essencial R$ 290',
    color: 'border-cyan-500/40 bg-cyan-500/10 text-cyan-300',
  },
  INHO_PRO_IA: {
    label: 'Pro + IA R$ 590',
    color: 'border-purple-500/40 bg-purple-500/10 text-purple-300',
  },
  INHO_COOPERATIVA_OURO: {
    label: 'Enterprise / Coop R$ 990',
    color: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  },
  INHO_ENTERPRISE: {
    label: 'Enterprise / Coop R$ 990',
    color: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  },
  INHO_PILOTO_CUSTOM: {
    label: 'Piloto Custom',
    color: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300',
  },
};

const VERTICAL_LABELS: Record<string, string> = {
  COOPERATIVISMO: 'Cooperativismo',
  VAREJO_PDV: 'Varejo / PDV',
  TURISMO: 'Turismo & Milhas',
  SERVICOS_B2B: 'Serviços B2B',
  TECH_SAAS_B2B: 'Tech & SaaS B2B',
};

const ROLE_BADGE_MAP: Record<string, { label: string; cls: string }> = {
  super_admin: {
    label: 'super_admin (orbe)',
    cls: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  },
  admin: {
    label: 'admin do nó',
    cls: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300',
  },
  operator: {
    label: 'operador',
    cls: 'border-cyan-500/40 bg-cyan-500/10 text-cyan-300',
  },
  viewer: {
    label: 'visualizador',
    cls: 'border-slate-500/40 bg-slate-500/10 text-slate-300',
  },
};

function normalizeRole(role?: string | null): string {
  const r = (role || 'operator').trim().toLowerCase();
  if (r === 'superadmin' || r === 'super_admin' || r === 'master' || r === 'master admin') return 'super_admin';
  if (r === 'admin' || r === 'admin_tenant' || r.includes('assinante')) return 'admin';
  if (r === 'viewer' || r === 'visualizador') return 'viewer';
  return 'operator';
}

export default function InhoPanel({ currentUserRole }: { currentUserRole?: string }) {
  const [activeTab, setActiveTab] = useState<'nodes' | 'internal'>('nodes');
  const [planFilter, setPlanFilter] = useState<PlanFilter>('ALL');

  const [nodes, setNodes] = useState<InhoNodeItem[]>([]);
  const [internalAdmins, setInternalAdmins] = useState<InhoOperatorItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [expandedNodes, setExpandedNodes] = useState<Record<string, boolean>>({});
  const [savingNodeId, setSavingNodeId] = useState<string | null>(null);

  // Novo Nó Corporativo
  const [showCreateNode, setShowCreateNode] = useState(false);
  const [creatingNode, setCreatingNode] = useState(false);
  const [nodeForm, setNodeForm] = useState({
    business_name: '',
    cnpj: '',
    plan_tier: 'INHO_ESSENCIAL',
    billing_cycle: 'MONTHLY',
    vertical_type: 'SERVICOS_B2B',
    admin_full_name: '',
    admin_email: '',
    admin_password: '',
  });

  // Novo Operador dentro de um Nó ou SuperAdmin
  const [addMemberTargetBiz, setAddMemberTargetBiz] = useState<string | null>(null);
  const [memberForm, setMemberForm] = useState({
    full_name: '',
    email: '',
    password: '',
    role: 'operator',
  });
  const [creatingMember, setCreatingMember] = useState(false);

  // Reset de Senha
  const [passwordTarget, setPasswordTarget] = useState<string | null>(null);
  const [newPassword, setNewPassword] = useState('');
  const [updatingPassword, setUpdatingPassword] = useState(false);

  const API_URL = '/api/proxy/api/admin/inho';

  const getOrbeToken = () => {
    if (typeof window === 'undefined') return null;
    return localStorage.getItem('orbe_admin_token') || localStorage.getItem('orbe_token');
  };

  const fetchGovernanceTopology = async () => {
    const token = getOrbeToken();
    if (!token) {
      setError('MASTER ORBE TOKEN NÃO ENCONTRADO. FAÇA LOGIN NOVAMENTE NO PAINEL.');
      setLoading(false);
      return;
    }

    try {
      setLoading(true);
      const res = await fetch(`${API_URL}/nodes`, {
        headers: { Authorization: `Bearer ${token}` },
      });

      if (!res.ok) {
        if (res.status === 401 || res.status === 403) {
          throw new Error('Acesso NATIVO Negado (Privilégios Insuficientes no Orbe Hub)');
        }
        throw new Error(`Master DB Error: ${res.status}`);
      }

      const data = await res.json();
      setNodes(Array.isArray(data.nodes) ? data.nodes : []);
      setInternalAdmins(Array.isArray(data.internal_admins) ? data.internal_admins : []);
      setError(null);
    } catch (err: any) {
      setError(err.message || 'Falha ao sincronizar topologia de nós INHO.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchGovernanceTopology();
  }, []);

  const filteredNodes = useMemo(() => {
    return nodes.filter((n) => {
      if (planFilter === 'ALL') return true;
      if (planFilter === 'PAUSED') return n.subscription_status !== 'active';
      if (planFilter === 'INHO_COOPERATIVA_OURO') {
        return n.plan_tier === 'INHO_COOPERATIVA_OURO' || n.plan_tier === 'INHO_ENTERPRISE';
      }
      return n.plan_tier === planFilter;
    });
  }, [nodes, planFilter]);

  const handlePatchEntitlements = async (
    businessId: string,
    patch: Record<string, any>,
    applyTierDefaults = false
  ) => {
    const token = getOrbeToken();
    if (!token) return;
    setSavingNodeId(businessId);
    try {
      const res = await fetch(`${API_URL}/nodes/${businessId}/entitlements`, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ ...patch, apply_tier_defaults: applyTierDefaults }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Falha ao atualizar governança do nó.');
      }
      await fetchGovernanceTopology();
      setFeedback('GOVERNANÇA DO NÓ ATUALIZADA E AUDITADA COM SUCESSO.');
    } catch (err: any) {
      setFeedback(err.message || 'Erro ao atualizar entitlements.');
    } finally {
      setSavingNodeId(null);
    }
  };

  const handleCreateNode = async () => {
    if (!nodeForm.business_name || !nodeForm.admin_email || !nodeForm.admin_password) {
      setFeedback('PREENCHA RAZÃO SOCIAL, E-MAIL DO ADMIN E SENHA INICIAL.');
      return;
    }
    const token = getOrbeToken();
    if (!token) return;
    setCreatingNode(true);
    try {
      const res = await fetch(`${API_URL}/nodes`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(nodeForm),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Falha ao criar nó corporativo.');
      }
      setShowCreateNode(false);
      setNodeForm({
        business_name: '',
        cnpj: '',
        plan_tier: 'INHO_ESSENCIAL',
        billing_cycle: 'MONTHLY',
        vertical_type: 'SERVICOS_B2B',
        admin_full_name: '',
        admin_email: '',
        admin_password: '',
      });
      await fetchGovernanceTopology();
      setFeedback('NOVO NÓ CORPORATIVO + ADMIN PROVISIONADOS COM SUCESSO.');
    } catch (err: any) {
      setFeedback(err.message);
    } finally {
      setCreatingNode(false);
    }
  };

  const handleCreateMember = async (businessId: string | null, defaultRole: string) => {
    if (!memberForm.email || !memberForm.password || !memberForm.full_name) {
      setFeedback('PREENCHA NOME, E-MAIL E SENHA INICIAL.');
      return;
    }
    const token = getOrbeToken();
    if (!token) return;
    setCreatingMember(true);
    try {
      const res = await fetch(`${API_URL}/users`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          email: memberForm.email,
          full_name: memberForm.full_name,
          password: memberForm.password,
          role: businessId ? memberForm.role.toLowerCase() : defaultRole,
          business_id: businessId || undefined,
          is_active: true,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Falha ao adicionar membro.');
      }
      setAddMemberTargetBiz(null);
      setMemberForm({ full_name: '', email: '', password: '', role: 'operator' });
      await fetchGovernanceTopology();
      setFeedback('CREDENCIAIS CRIADAS E VINCULADAS COM SUCESSO.');
    } catch (err: any) {
      setFeedback(err.message);
    } finally {
      setCreatingMember(false);
    }
  };

  const handleRoleChange = async (userId: string, newRole: string) => {
    const token = getOrbeToken();
    if (!token) return;
    try {
      const res = await fetch(`${API_URL}/users/${userId}`, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ role: newRole.toLowerCase() }),
      });
      if (!res.ok) throw new Error('Falha ao normalizar role no banco.');
      await fetchGovernanceTopology();
    } catch (err: any) {
      setFeedback(err.message || 'Erro ao atualizar perfil.');
    }
  };

  const handlePasswordChange = async (userId: string) => {
    if (!newPassword || newPassword.length < 6) {
      setFeedback('A NOVA SENHA DEVE TER NO MÍNIMO 6 CARACTERES.');
      return;
    }
    const token = getOrbeToken();
    if (!token) return;
    setUpdatingPassword(true);
    try {
      const res = await fetch(`${API_URL}/users/${userId}`, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ password: newPassword, subscription_status: 'active' }),
      });
      if (!res.ok) throw new Error('Falha ao redefinir senha.');
      setPasswordTarget(null);
      setNewPassword('');
      await fetchGovernanceTopology();
      setFeedback('SENHA REDEFINIDA E CONTA GARANTIDA ATIVA (NATIVO).');
    } catch (err: any) {
      setFeedback(err.message || 'Erro ao modificar senha.');
    } finally {
      setUpdatingPassword(false);
    }
  };

  const handleDeleteUser = async (userId: string) => {
    const token = getOrbeToken();
    if (!token) return;
    try {
      const res = await fetch(`${API_URL}/users/${userId}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Bloqueado por integridade de auditoria.');
      }
      await fetchGovernanceTopology();
      setFeedback('CREDENCIAIS REMOVIDAS.');
    } catch (err: any) {
      setFeedback(err.message);
    }
  };

  if (error) {
    return (
      <div className="border border-green-500/30 bg-green-500/5 p-5">
        <div className="p-4 bg-red-500/10 border border-red-500/30 text-red-400 text-xs font-mono uppercase">
          ERROR_CODE: {error}
        </div>
      </div>
    );
  }

  const isSuper = !currentUserRole || currentUserRole.toLowerCase().includes('super') || currentUserRole.toLowerCase() === 'admin';

  return (
    <div className="border border-green-500/30 bg-green-500/5 p-5 space-y-5" data-testid="inho-native-admin">
      {/* Header */}
      <div className="border-b border-green-500/20 pb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-green-400 text-xs font-bold uppercase tracking-widest">
          <Command size={15} className="text-green-500" />
          <span>INHO NATIVE ADMIN · GOVERNANÇA DE NÓS & FEATURE GATES</span>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={fetchGovernanceTopology}
            className="flex items-center gap-1 text-[10px] text-green-400/80 hover:text-green-300 px-2.5 py-1 border border-green-500/20 bg-black/40"
          >
            <RefreshCw size={11} /> ATUALIZAR
          </button>
          {isSuper && activeTab === 'nodes' && (
            <button
              onClick={() => setShowCreateNode(!showCreateNode)}
              className="flex items-center gap-1 text-[10px] bg-green-500/15 text-green-300 px-3 py-1 border border-green-500/40 hover:bg-green-500/25 font-bold uppercase"
            >
              {showCreateNode ? <X size={11} /> : <Plus size={11} />}
              {showCreateNode ? 'Cancelar' : 'Novo Nó Corporativo'}
            </button>
          )}
        </div>
      </div>

      {/* Tabs Segregadas (Manual 49 §2.2) */}
      <div className="flex flex-wrap items-center gap-2 border-b border-green-500/15 pb-3">
        <button
          onClick={() => setActiveTab('nodes')}
          data-testid="tab-inho-nodes"
          className={`flex items-center gap-2 px-3.5 py-1.5 text-[11px] font-bold uppercase tracking-wider border transition-all ${
            activeTab === 'nodes'
              ? 'border-green-400 bg-green-500/20 text-green-300'
              : 'border-green-500/20 bg-black/40 text-green-500/60 hover:text-green-300'
          }`}
        >
          <Building2 size={13} />
          Nós / Empresas (Tenants)
          <span className="px-1.5 py-0.5 text-[9px] bg-black/60 border border-green-500/30 rounded">
            {nodes.length}
          </span>
        </button>

        <button
          onClick={() => setActiveTab('internal')}
          data-testid="tab-orbe-internal"
          className={`flex items-center gap-2 px-3.5 py-1.5 text-[11px] font-bold uppercase tracking-wider border transition-all ${
            activeTab === 'internal'
              ? 'border-amber-400 bg-amber-500/20 text-amber-300'
              : 'border-green-500/20 bg-black/40 text-green-500/60 hover:text-amber-300'
          }`}
        >
          <Crown size={13} />
          Equipe Interna Orbe (Super Admins)
          <span className="px-1.5 py-0.5 text-[9px] bg-black/60 border border-amber-500/30 rounded">
            {internalAdmins.length}
          </span>
        </button>
      </div>

      {/* Feedback Banner */}
      {feedback && (
        <div className="flex items-center justify-between p-3 border border-amber-500/40 bg-amber-500/10">
          <span className="text-amber-300 text-[10px] uppercase font-mono tracking-wider">{feedback}</span>
          <button onClick={() => setFeedback(null)} className="text-amber-400/70 hover:text-amber-200">
            <X size={13} />
          </button>
        </div>
      )}

      {loading ? (
        <div className="flex items-center gap-3 text-green-400/70 text-xs p-5 border border-green-500/20 bg-black/50">
          <Activity size={14} className="animate-spin" /> CARREGANDO TOPOLOGIA MULTI-TENANT INHO...
        </div>
      ) : activeTab === 'nodes' ? (
        <div className="space-y-4">
          {/* Formulário Atômico de Novo Nó Corporativo */}
          {showCreateNode && (
            <div className="border border-green-500/40 bg-black/70 p-4 space-y-3">
              <div className="text-[10px] font-bold uppercase tracking-widest text-green-400">
                Provisionamento Atômico de Nó Corporativo + Administrador Tenant
              </div>
              <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
                <input
                  type="text"
                  placeholder="RAZÃO SOCIAL / NOME FANTASIA (ex: COOHRREIOS BR)"
                  value={nodeForm.business_name}
                  onChange={(e) => setNodeForm({ ...nodeForm, business_name: e.target.value })}
                  className="bg-black border border-green-500/30 text-green-300 text-[11px] p-2 focus:outline-none focus:border-green-400"
                />
                <input
                  type="text"
                  placeholder="CNPJ (OPCIONAL)"
                  value={nodeForm.cnpj}
                  onChange={(e) => setNodeForm({ ...nodeForm, cnpj: e.target.value })}
                  className="bg-black border border-green-500/30 text-green-300 text-[11px] p-2 focus:outline-none focus:border-green-400"
                />
                <select
                  value={nodeForm.plan_tier}
                  onChange={(e) => setNodeForm({ ...nodeForm, plan_tier: e.target.value })}
                  className="bg-black border border-green-500/30 text-green-300 text-[11px] p-2"
                >
                  <option value="INHO_ESSENCIAL">INHO Essencial (R$ 290)</option>
                  <option value="INHO_PRO_IA">INHO Pro + IA (R$ 590)</option>
                  <option value="INHO_COOPERATIVA_OURO">Enterprise / Coop Ouro (R$ 990)</option>
                  <option value="INHO_PILOTO_CUSTOM">Piloto / Contrato Custom</option>
                </select>
                <select
                  value={nodeForm.vertical_type}
                  onChange={(e) => setNodeForm({ ...nodeForm, vertical_type: e.target.value })}
                  className="bg-black border border-green-500/30 text-green-300 text-[11px] p-2"
                >
                  <option value="SERVICOS_B2B">Vertical: Serviços B2B</option>
                  <option value="TECH_SAAS_B2B">Vertical: Tech &amp; SaaS B2B</option>
                  <option value="COOPERATIVISMO">Vertical: Cooperativismo</option>
                  <option value="VAREJO_PDV">Vertical: Varejo / PDV Mercados</option>
                  <option value="TURISMO">Vertical: Turismo & Milhas</option>
                </select>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
                <input
                  type="text"
                  placeholder="NOME DO GESTOR RESPONSÁVEL"
                  value={nodeForm.admin_full_name}
                  onChange={(e) => setNodeForm({ ...nodeForm, admin_full_name: e.target.value })}
                  className="bg-black border border-green-500/30 text-green-300 text-[11px] p-2"
                />
                <input
                  type="email"
                  placeholder="E-MAIL DO ADMIN DO NÓ"
                  value={nodeForm.admin_email}
                  onChange={(e) => setNodeForm({ ...nodeForm, admin_email: e.target.value })}
                  className="bg-black border border-green-500/30 text-green-300 text-[11px] p-2"
                />
                <input
                  type="password"
                  placeholder="SENHA INICIAL (MÍN. 6 CARACT.)"
                  value={nodeForm.admin_password}
                  onChange={(e) => setNodeForm({ ...nodeForm, admin_password: e.target.value })}
                  className="bg-black border border-green-500/30 text-green-300 text-[11px] p-2"
                />
                <button
                  onClick={handleCreateNode}
                  disabled={creatingNode}
                  className="bg-green-500 text-black font-bold text-[11px] uppercase tracking-wider hover:bg-green-400 transition-all p-2 disabled:opacity-50"
                >
                  {creatingNode ? 'PROVISIONANDO...' : 'CRIAR NÓ + ADMIN'}
                </button>
              </div>
            </div>
          )}

          {/* Barra Superior de Filtros Rápidos */}
          <div className="flex flex-wrap items-center gap-2" data-testid="inho-plan-filters">
            {[
              { id: 'ALL', label: 'Todos' },
              { id: 'INHO_ESSENCIAL', label: 'Essencial R$ 290' },
              { id: 'INHO_PRO_IA', label: 'Pro + IA R$ 590' },
              { id: 'INHO_COOPERATIVA_OURO', label: 'Enterprise / Coop R$ 990' },
              { id: 'INHO_PILOTO_CUSTOM', label: 'Piloto Custom' },
              { id: 'PAUSED', label: 'Inadimplentes / Pausados' },
            ].map((f) => (
              <button
                key={f.id}
                onClick={() => setPlanFilter(f.id as PlanFilter)}
                className={`px-2.5 py-1 text-[10px] font-mono uppercase border transition-all ${
                  planFilter === f.id
                    ? 'border-green-400 bg-green-500/20 text-green-200 font-bold'
                    : 'border-green-500/20 bg-black/40 text-green-500/70 hover:text-green-300'
                }`}
              >
                [{f.label}]
              </button>
            ))}
          </div>

          {/* Cards Hierárquicos de Nós Corporativos */}
          <div className="space-y-3">
            {filteredNodes.length === 0 ? (
              <div className="p-6 text-center text-xs text-green-500/50 border border-green-500/20 bg-black/30 font-mono">
                NENHUM NÓ ENCONTRADO NESTE FILTRO.
              </div>
            ) : (
              filteredNodes.map((node) => {
                const planMeta = PLAN_LABELS[node.plan_tier] || {
                  label: node.plan_tier,
                  color: 'border-green-500/30 bg-green-500/10 text-green-300',
                };
                const isExpanded = Boolean(expandedNodes[node.id]);
                const isSaving = savingNodeId === node.id;
                const isPaused = node.subscription_status !== 'active';

                const moduleToggles = [
                  { key: 'ai_rag_enabled', label: 'RAG', val: node.ai_rag_enabled },
                  { key: 'cbm_predictive_enabled', label: 'CBM', val: node.cbm_predictive_enabled },
                  { key: 'cooperativa_module_enabled', label: 'Cooperativismo', val: node.cooperativa_module_enabled },
                  { key: 'turismo_module_enabled', label: 'Turismo', val: node.turismo_module_enabled },
                  { key: 'pdv_terminal_enabled', label: 'Smart POS', val: node.pdv_terminal_enabled },
                  { key: 'tech_services_module_enabled', label: 'Tech B2B', val: Boolean(node.tech_services_module_enabled) },
                  { key: 'infinitepay_module_enabled', label: 'InfinitePay', val: Boolean(node.infinitepay_module_enabled) },
                ];

                return (
                  <div
                    key={node.id}
                    className={`border ${
                      isPaused ? 'border-red-500/40 bg-red-950/10' : 'border-green-500/25 bg-black/50'
                    } p-4 space-y-3 transition-all`}
                  >
                    {/* Linha 1: Identificação do Nó + Seletores de Plano/Vertical/Status */}
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-bold text-green-200 tracking-wide">
                            {node.name}
                          </span>
                          <span className="text-[10px] font-mono px-1.5 py-0.5 bg-black border border-green-500/20 text-green-500/70">
                            #{node.short_id}
                          </span>
                          <span className={`text-[10px] font-bold uppercase px-2 py-0.5 border ${planMeta.color}`}>
                            {planMeta.label}
                          </span>
                          <span className="text-[10px] uppercase px-2 py-0.5 border border-slate-600/50 bg-slate-800/60 text-slate-300">
                            {VERTICAL_LABELS[node.vertical_type] || node.vertical_type}
                          </span>
                          {isPaused && (
                            <span className="text-[10px] font-bold uppercase px-2 py-0.5 border border-red-500/50 bg-red-500/20 text-red-300">
                              PAUSADO / INADIMPLENTE
                            </span>
                          )}
                        </div>
                        {node.cnpj && (
                          <div className="text-[10px] font-mono text-green-500/60">CNPJ: {node.cnpj}</div>
                        )}
                      </div>

                      {/* Seletores rápidos de governança */}
                      {isSuper && (
                        <div className="flex flex-wrap items-center gap-2">
                          <select
                            aria-label="Classe de Plano"
                            disabled={isSaving}
                            value={node.plan_tier}
                            onChange={(e) =>
                              handlePatchEntitlements(
                                node.id,
                                { plan_tier: e.target.value },
                                e.target.value !== 'INHO_PILOTO_CUSTOM'
                              )
                            }
                            className="bg-black border border-green-500/30 text-green-300 text-[10px] px-2 py-1 uppercase"
                          >
                            <option value="INHO_ESSENCIAL">Plano: Essencial R$ 290</option>
                            <option value="INHO_PRO_IA">Plano: Pro + IA R$ 590</option>
                            <option value="INHO_COOPERATIVA_OURO">Plano: Enterprise / Coop R$ 990</option>
                            <option value="INHO_PILOTO_CUSTOM">Plano: Piloto Custom</option>
                          </select>

                          <select
                            aria-label="Vertical de Mercado"
                            disabled={isSaving}
                            value={node.vertical_type}
                            onChange={(e) =>
                              handlePatchEntitlements(node.id, { vertical_type: e.target.value })
                            }
                            className="bg-black border border-green-500/30 text-green-300 text-[10px] px-2 py-1 uppercase"
                          >
                            <option value="SERVICOS_B2B">Serviços B2B</option>
                            <option value="TECH_SAAS_B2B">Tech &amp; SaaS B2B</option>
                            <option value="COOPERATIVISMO">Cooperativismo</option>
                            <option value="VAREJO_PDV">Varejo / PDV</option>
                            <option value="TURISMO">Turismo</option>
                          </select>

                          <button
                            disabled={isSaving}
                            onClick={() =>
                              handlePatchEntitlements(node.id, {
                                subscription_status: isPaused ? 'active' : 'suspended',
                              })
                            }
                            className={`px-2.5 py-1 text-[10px] font-bold uppercase border ${
                              isPaused
                                ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-300'
                                : 'border-red-500/30 bg-red-500/10 text-red-300 hover:bg-red-500/20'
                            }`}
                          >
                            {isPaused ? 'Reativar Nó' : 'Pausar Nó'}
                          </button>
                        </div>
                      )}
                    </div>

                    {/* Linha 2: Medidores de Licenças & IA + Toggles Modulares */}
                    <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 pt-2 border-t border-green-500/10 items-center">
                      <div className="lg:col-span-3 flex items-center gap-2 text-[11px] font-mono text-green-300">
                        <Users size={13} className="text-green-400 shrink-0" />
                        <span>
                          Operadores: <strong>{node.operators_count}</strong> / {node.max_operators}
                        </span>
                      </div>

                      <div className="lg:col-span-3 flex items-center gap-2 text-[11px] font-mono text-purple-300">
                        <Cpu size={13} className="text-purple-400 shrink-0" />
                        <span>
                          Consumo IA: <strong>{node.monthly_ai_used}</strong> / {node.monthly_ai_quota} msgs
                        </span>
                      </div>

                      <div className="lg:col-span-6 flex flex-wrap items-center justify-end gap-1.5">
                        {moduleToggles.map((m) => (
                          <button
                            key={m.key}
                            disabled={!isSuper || isSaving}
                            onClick={() =>
                              handlePatchEntitlements(node.id, { [m.key]: !m.val })
                            }
                            title={`Alternar módulo ${m.label} neste nó`}
                            className={`px-2 py-1 text-[10px] font-mono uppercase border transition-all ${
                              m.val
                                ? 'border-emerald-400/60 bg-emerald-500/20 text-emerald-200 font-bold'
                                : 'border-slate-700 bg-black/60 text-slate-500 hover:text-slate-300'
                            }`}
                          >
                            {m.label}: {m.val ? 'ON' : 'OFF'}
                          </button>
                        ))}
                      </div>
                    </div>

                    {/* Linha 3: Botão da Gaveta Colapsável de Operadores */}
                    <div className="pt-1 flex items-center justify-between">
                      <button
                        onClick={() =>
                          setExpandedNodes((prev) => ({ ...prev, [node.id]: !prev[node.id] }))
                        }
                        className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-green-400 hover:text-green-200"
                      >
                        {isExpanded ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                        {isExpanded
                          ? 'Ocultar credenciais vinculadas'
                          : `Ver operadores vinculados (${node.operators.length})`}
                      </button>

                      {isSuper && (
                        <button
                          onClick={() => {
                            setExpandedNodes((prev) => ({ ...prev, [node.id]: true }));
                            setAddMemberTargetBiz(addMemberTargetBiz === node.id ? null : node.id);
                          }}
                          className="text-[10px] text-cyan-300 hover:text-cyan-200 font-mono uppercase flex items-center gap-1"
                        >
                          <Plus size={11} /> + Operador neste Nó
                        </button>
                      )}
                    </div>

                    {/* Gaveta Colapsável Normalizada (.toLowerCase()) */}
                    {isExpanded && (
                      <div className="mt-2 pt-3 border-t border-green-500/15 space-y-2">
                        {addMemberTargetBiz === node.id && (
                          <div className="p-3 bg-black/80 border border-cyan-500/30 grid grid-cols-1 md:grid-cols-5 gap-2">
                            <input
                              type="text"
                              placeholder="NOME DO OPERADOR"
                              value={memberForm.full_name}
                              onChange={(e) => setMemberForm({ ...memberForm, full_name: e.target.value })}
                              className="bg-black border border-green-500/30 text-green-300 text-[10px] p-1.5"
                            />
                            <input
                              type="email"
                              placeholder="E-MAIL DE LOGIN"
                              value={memberForm.email}
                              onChange={(e) => setMemberForm({ ...memberForm, email: e.target.value })}
                              className="bg-black border border-green-500/30 text-green-300 text-[10px] p-1.5"
                            />
                            <input
                              type="password"
                              placeholder="SENHA INICIAL"
                              value={memberForm.password}
                              onChange={(e) => setMemberForm({ ...memberForm, password: e.target.value })}
                              className="bg-black border border-green-500/30 text-green-300 text-[10px] p-1.5"
                            />
                            <select
                              value={memberForm.role}
                              onChange={(e) => setMemberForm({ ...memberForm, role: e.target.value })}
                              className="bg-black border border-green-500/30 text-green-300 text-[10px] p-1.5"
                            >
                              <option value="operator">operador</option>
                              <option value="admin">admin do nó</option>
                              <option value="viewer">visualizador</option>
                            </select>
                            <button
                              disabled={creatingMember}
                              onClick={() => handleCreateMember(node.id, 'operator')}
                              className="bg-cyan-500 text-black font-bold text-[10px] uppercase p-1.5 hover:bg-cyan-400"
                            >
                              {creatingMember ? 'SALVANDO...' : 'VINCULAR AO NÓ'}
                            </button>
                          </div>
                        )}

                        {node.operators.map((op) => {
                          const normRole = normalizeRole(op.role);
                          const badge = ROLE_BADGE_MAP[normRole] || ROLE_BADGE_MAP.operator;
                          return (
                            <div
                              key={op.id}
                              className="flex flex-wrap items-center justify-between gap-2 p-2.5 bg-black/70 border border-green-500/15"
                            >
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="text-xs font-bold text-green-200">{op.full_name}</span>
                                <span className="text-[11px] font-mono text-green-400/80">{op.email}</span>
                                <span className={`text-[9px] font-mono px-2 py-0.5 border ${badge.cls}`}>
                                  {badge.label}
                                </span>
                                {!op.is_active && (
                                  <span className="text-[9px] font-mono px-1.5 py-0.5 border border-red-500/40 text-red-300">
                                    suspenso
                                  </span>
                                )}
                              </div>

                              {isSuper && (
                                <div className="flex flex-wrap items-center gap-2">
                                  <select
                                    value={normRole}
                                    onChange={(e) => handleRoleChange(op.id, e.target.value)}
                                    className="bg-black border border-green-500/30 text-green-300 text-[10px] px-2 py-1 font-mono"
                                  >
                                    <option value="admin">admin do nó</option>
                                    <option value="operator">operador</option>
                                    <option value="viewer">visualizador</option>
                                  </select>

                                  {passwordTarget === op.id ? (
                                    <div className="flex items-center gap-1">
                                      <input
                                        type="password"
                                        placeholder="Nova senha..."
                                        value={newPassword}
                                        onChange={(e) => setNewPassword(e.target.value)}
                                        className="bg-black border border-amber-500/50 text-amber-200 text-[10px] px-2 py-1 w-28"
                                      />
                                      <button
                                        disabled={updatingPassword}
                                        onClick={() => handlePasswordChange(op.id)}
                                        className="px-2 py-1 bg-amber-500 text-black text-[10px] font-bold uppercase"
                                      >
                                        OK
                                      </button>
                                      <button
                                        onClick={() => {
                                          setPasswordTarget(null);
                                          setNewPassword('');
                                        }}
                                        className="text-slate-400 hover:text-white px-1"
                                      >
                                        <X size={12} />
                                      </button>
                                    </div>
                                  ) : (
                                    <button
                                      onClick={() => setPasswordTarget(op.id)}
                                      className="flex items-center gap-1 px-2 py-1 text-[10px] border border-amber-500/30 text-amber-300 hover:bg-amber-500/15 font-mono"
                                    >
                                      <KeyRound size={11} /> Reset Senha
                                    </button>
                                  )}

                                  <button
                                    onClick={() => handleDeleteUser(op.id)}
                                    className="flex items-center gap-1 px-2 py-1 text-[10px] border border-red-500/30 text-red-400 hover:bg-red-500/15 font-mono"
                                  >
                                    <Trash2 size={11} /> Purge
                                  </button>
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>
      ) : (
        /* Aba 2: Equipe Interna Orbe (Super Admins) */
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <p className="text-[11px] text-amber-200/80 font-mono">
              Credenciais internas da holding Orbe Systems segregadas das licenças comerciais dos clientes.
            </p>
            {isSuper && (
              <button
                onClick={() => setAddMemberTargetBiz(addMemberTargetBiz === 'ORBE_INTERNAL' ? null : 'ORBE_INTERNAL')}
                className="px-3 py-1 text-[10px] font-bold uppercase border border-amber-500/40 bg-amber-500/15 text-amber-300"
              >
                + Novo Super Admin Interno
              </button>
            )}
          </div>

          {addMemberTargetBiz === 'ORBE_INTERNAL' && (
            <div className="p-3 bg-black/80 border border-amber-500/40 grid grid-cols-1 md:grid-cols-4 gap-2">
              <input
                type="text"
                placeholder="NOME COMPLETO"
                value={memberForm.full_name}
                onChange={(e) => setMemberForm({ ...memberForm, full_name: e.target.value })}
                className="bg-black border border-amber-500/30 text-amber-200 text-[10px] p-2"
              />
              <input
                type="email"
                placeholder="E-MAIL @ORBESYSTEMS.COM.BR"
                value={memberForm.email}
                onChange={(e) => setMemberForm({ ...memberForm, email: e.target.value })}
                className="bg-black border border-amber-500/30 text-amber-200 text-[10px] p-2"
              />
              <input
                type="password"
                placeholder="SENHA FORTE"
                value={memberForm.password}
                onChange={(e) => setMemberForm({ ...memberForm, password: e.target.value })}
                className="bg-black border border-amber-500/30 text-amber-200 text-[10px] p-2"
              />
              <button
                disabled={creatingMember}
                onClick={() => handleCreateMember(null, 'super_admin')}
                className="bg-amber-500 text-black font-bold text-[10px] uppercase p-2 hover:bg-amber-400"
              >
                {creatingMember ? 'SALVANDO...' : 'CRIAR SUPER ADMIN'}
              </button>
            </div>
          )}

          <div className="space-y-2">
            {internalAdmins.map((adm) => {
              const normRole = normalizeRole(adm.role);
              const badge = ROLE_BADGE_MAP[normRole] || ROLE_BADGE_MAP.super_admin;
              return (
                <div
                  key={adm.id}
                  className="flex flex-wrap items-center justify-between gap-2 p-3 bg-black/60 border border-amber-500/25"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <ShieldCheck size={14} className="text-amber-400" />
                    <span className="text-xs font-bold text-amber-100">{adm.full_name}</span>
                    <span className="text-[11px] font-mono text-amber-300/80">{adm.email}</span>
                    <span className={`text-[9px] font-mono px-2 py-0.5 border ${badge.cls}`}>
                      {badge.label}
                    </span>
                  </div>

                  {isSuper && (
                    <div className="flex items-center gap-2">
                      {passwordTarget === adm.id ? (
                        <div className="flex items-center gap-1">
                          <input
                            type="password"
                            placeholder="Nova senha..."
                            value={newPassword}
                            onChange={(e) => setNewPassword(e.target.value)}
                            className="bg-black border border-amber-500/50 text-amber-200 text-[10px] px-2 py-1 w-28"
                          />
                          <button
                            disabled={updatingPassword}
                            onClick={() => handlePasswordChange(adm.id)}
                            className="px-2 py-1 bg-amber-500 text-black text-[10px] font-bold uppercase"
                          >
                            OK
                          </button>
                          <button
                            onClick={() => {
                              setPasswordTarget(null);
                              setNewPassword('');
                            }}
                            className="text-slate-400 hover:text-white px-1"
                          >
                            <X size={12} />
                          </button>
                        </div>
                      ) : (
                        <button
                          onClick={() => setPasswordTarget(adm.id)}
                          className="flex items-center gap-1 px-2 py-1 text-[10px] border border-amber-500/30 text-amber-300 hover:bg-amber-500/15 font-mono"
                        >
                          <KeyRound size={11} /> Reset Senha
                        </button>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
