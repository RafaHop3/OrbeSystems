'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useAuth } from '@/lib/AuthContext';
import {
  techServicesApi,
  type ServiceContract,
  type ServiceProject,
  type ServiceTicket,
  type TechServicesMetrics,
} from '@/lib/api';
import { useIdempotentKey } from '@/hooks/useIdempotentKey';
import { Server, FileSignature, LifeBuoy, LayoutDashboard, AlertTriangle, Plus, Receipt, Loader2 } from 'lucide-react';

type Tab = 'PAINEL' | 'CONTRATOS' | 'PROJETOS' | 'CHAMADOS';

const brl = (v: number) => new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(v || 0);

const MEI_COLORS: Record<string, string> = {
  SAFE_GREEN: 'bg-emerald-500',
  WARNING_AMBER: 'bg-amber-500',
  CRITICAL_RED: 'bg-red-500',
};

export default function TechServicesPage() {
  const { user } = useAuth();
  const role = (user?.role || '').toLowerCase();
  const canWrite = role !== 'viewer';

  const [tab, setTab] = useState<Tab>('PAINEL');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [metrics, setMetrics] = useState<TechServicesMetrics | null>(null);
  const [contracts, setContracts] = useState<ServiceContract[]>([]);
  const [projects, setProjects] = useState<ServiceProject[]>([]);
  const [tickets, setTickets] = useState<ServiceTicket[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [notice, setNotice] = useState('');
  const contractIdem = useIdempotentKey('tech-contract-create');

  const [cForm, setCForm] = useState({ client_name: '', service_plan_name: '', mrr: '', billing_day: '10', contact_email: '', contact_phone: '' });
  const [pForm, setPForm] = useState({ contract_id: '', project_name: '', production_url: '', repo_or_stack: '' });
  const [tForm, setTForm] = useState({ contract_id: '', title: '', priority: 'MEDIUM' });

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [m, c, p, t] = await Promise.all([
        techServicesApi.metrics(),
        techServicesApi.listContracts(),
        techServicesApi.listProjects(),
        techServicesApi.listTickets(),
      ]);
      setMetrics(m);
      setContracts(c);
      setProjects(p);
      setTickets(t);
    } catch (e: any) {
      setError(e?.message || 'Não foi possível carregar o módulo Tech & Serviços.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const firstContract = contracts[0]?.id || '';
  const pendingContract = useMemo(() => pForm.contract_id || firstContract, [pForm.contract_id, firstContract]);

  async function createContract(e: React.FormEvent) {
    e.preventDefault();
    setNotice('');
    try {
      await contractIdem.executeIdempotent((key) =>
        techServicesApi.createContract(
          {
            client_name: cForm.client_name.trim(),
            service_plan_name: cForm.service_plan_name.trim(),
            mrr_cents: Math.round(parseFloat(cForm.mrr.replace(',', '.') || '0') * 100),
            billing_day: parseInt(cForm.billing_day || '10', 10),
            contact_email: cForm.contact_email.trim() || undefined,
            contact_phone: cForm.contact_phone.replace(/\D/g, '') || undefined,
          },
          key
        )
      );
      setCForm({ client_name: '', service_plan_name: '', mrr: '', billing_day: '10', contact_email: '', contact_phone: '' });
      await load();
    } catch (err: any) {
      setNotice(err?.message || 'Erro ao criar contrato.');
    }
  }

  async function generateInvoice(c: ServiceContract) {
    setBusyId(c.id);
    setNotice('');
    try {
      const r = await techServicesApi.generateInvoice(c.id);
      setNotice(`Fatura PIX de ${brl(r.amount_brl)} gerada para ${c.client_name} (vence ${new Date(r.due_date).toLocaleDateString('pt-BR')}). Veja em Receber.`);
    } catch (err: any) {
      setNotice(err?.message || 'Erro ao gerar fatura.');
    } finally {
      setBusyId(null);
    }
  }

  async function createProject(e: React.FormEvent) {
    e.preventDefault();
    setNotice('');
    try {
      await techServicesApi.createProject({
        contract_id: pendingContract,
        project_name: pForm.project_name.trim(),
        production_url: pForm.production_url.trim() || undefined,
        repo_or_stack: pForm.repo_or_stack.trim() || undefined,
      });
      setPForm({ contract_id: '', project_name: '', production_url: '', repo_or_stack: '' });
      await load();
    } catch (err: any) {
      setNotice(err?.message || 'Erro ao criar projeto.');
    }
  }

  async function createTicket(e: React.FormEvent) {
    e.preventDefault();
    setNotice('');
    try {
      await techServicesApi.createTicket({
        contract_id: tForm.contract_id || firstContract,
        title: tForm.title.trim(),
        priority: tForm.priority,
      });
      setTForm({ contract_id: '', title: '', priority: 'MEDIUM' });
      await load();
    } catch (err: any) {
      setNotice(err?.message || 'Erro ao abrir chamado.');
    }
  }

  async function resolveTicket(t: ServiceTicket) {
    setBusyId(t.id);
    try {
      await techServicesApi.updateTicket(t.id, { status: 'RESOLVED' });
      await load();
    } catch (err: any) {
      setNotice(err?.message || 'Erro ao resolver chamado.');
    } finally {
      setBusyId(null);
    }
  }

  const tabs: Array<{ id: Tab; label: string; icon: any }> = [
    { id: 'PAINEL', label: 'Painel', icon: LayoutDashboard },
    { id: 'CONTRATOS', label: 'Contratos & MRR', icon: FileSignature },
    { id: 'PROJETOS', label: 'Projetos', icon: Server },
    { id: 'CHAMADOS', label: 'Chamados & SLA', icon: LifeBuoy },
  ];

  const inputCls = 'bg-white border border-[#E2E8F0] rounded-xl px-3 py-2 text-xs text-[#0F172A] w-full';

  return (
    <div className="flex-1 overflow-y-auto min-h-full bg-[#F8FAFC]">
      <main className="max-w-[1400px] mx-auto p-5 lg:p-8 space-y-6" data-testid="tech-services-page">
        <div>
          <h1 className="text-2xl font-black text-[#0F172A]">INHO Tech &amp; Serviços B2B</h1>
          <p className="text-xs text-[#64748B] mt-1">Contratos recorrentes, projetos, chamados com SLA e o termômetro do teto anual do MEI.</p>
        </div>

        <div className="inline-flex p-1 rounded-2xl bg-[#F1F5F9] border border-[#E2E8F0] flex-wrap">
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-extrabold ${
                tab === t.id ? 'bg-white shadow-sm border border-slate-200 text-[#0F172A]' : 'text-[#64748B]'
              }`}
            >
              <t.icon size={13} /> {t.label}
            </button>
          ))}
        </div>

        {notice && <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs font-semibold">{notice}</div>}
        {error && <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-800 text-xs font-semibold">{error}</div>}
        {loading && (
          <div className="flex items-center gap-2 text-xs text-[#64748B]">
            <Loader2 className="animate-spin" size={16} /> Carregando...
          </div>
        )}

        {!loading && !error && tab === 'PAINEL' && metrics && (
          <div className="space-y-5">
            <div className="grid grid-cols-2 xl:grid-cols-4 gap-4">
              {[
                { l: 'MRR', v: brl(metrics.financial.mrr_brl) },
                { l: 'ARR projetado', v: brl(metrics.financial.arr_projected_brl) },
                { l: 'Inadimplência', v: `${brl(metrics.financial.overdue_brl)} (${metrics.financial.delinquency_rate_pct}%)` },
                { l: `Meta de ${metrics.client_goal.target} clientes`, v: `${metrics.client_goal.current}/${metrics.client_goal.target} (${metrics.client_goal.progress_pct}%)` },
              ].map((k) => (
                <div key={k.l} className="bg-white rounded-2xl border border-[#E2E8F0] p-4">
                  <div className="text-[10px] uppercase font-bold text-[#64748B]">{k.l}</div>
                  <div className="text-lg font-black text-[#0F172A] mt-1">{k.v}</div>
                </div>
              ))}
            </div>

            <div className="bg-white rounded-2xl border border-[#E2E8F0] p-5" data-testid="mei-thermometer">
              <div className="flex items-center justify-between text-xs font-bold text-[#0F172A]">
                <span>Termômetro do teto MEI ({brl(metrics.mei_thermometer.annual_ceiling_brl)}/ano)</span>
                <span>{metrics.mei_thermometer.usage_pct}%</span>
              </div>
              <div className="h-3 rounded-full bg-[#F1F5F9] mt-2 overflow-hidden">
                <div
                  className={`h-full ${MEI_COLORS[metrics.mei_thermometer.alert_level] || 'bg-emerald-500'}`}
                  style={{ width: `${Math.min(100, metrics.mei_thermometer.usage_pct)}%` }}
                />
              </div>
              <p className="text-[11px] text-[#475569] mt-2">
                {metrics.mei_thermometer.alert_message} Projeção do ano: {brl(metrics.mei_thermometer.projected_annual_brl)} · Margem: {brl(metrics.mei_thermometer.headroom_brl)}.
              </p>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="bg-white rounded-2xl border border-[#E2E8F0] p-5 text-xs">
                <div className="font-extrabold text-[#0F172A] mb-2">Chamados &amp; SLA</div>
                <div>Abertos: <b>{metrics.sla_overview.open_tickets}</b> · SLA estourado: <b>{metrics.sla_overview.breached_sla_count}</b> · Dentro do SLA: <b>{metrics.sla_overview.within_sla_pct}%</b></div>
              </div>
              <div className="bg-white rounded-2xl border border-[#E2E8F0] p-5 text-xs">
                <div className="font-extrabold text-[#0F172A] mb-2 flex items-center gap-1.5"><AlertTriangle size={13} className="text-amber-600" /> Vencimentos (domínio / SSL / certificado A1)</div>
                {metrics.expiring_assets.length === 0 ? (
                  <div className="text-[#64748B]">Nenhum vencimento próximo.</div>
                ) : (
                  <ul className="space-y-1">
                    {metrics.expiring_assets.slice(0, 6).map((a, i) => (
                      <li key={i}>{a.label} — {a.client_name}: <b>{a.days_left} dia(s)</b></li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </div>
        )}

        {!loading && !error && tab === 'CONTRATOS' && (
          <div className="space-y-4">
            {canWrite && (
              <form onSubmit={createContract} className="bg-white rounded-2xl border border-[#E2E8F0] p-4 grid grid-cols-1 md:grid-cols-6 gap-2 items-end">
                <input className={`${inputCls} md:col-span-2`} required placeholder="Cliente" value={cForm.client_name} onChange={(e) => setCForm({ ...cForm, client_name: e.target.value })} />
                <input className={`${inputCls} md:col-span-2`} required placeholder="Plano / serviço" value={cForm.service_plan_name} onChange={(e) => setCForm({ ...cForm, service_plan_name: e.target.value })} />
                <input className={inputCls} required placeholder="Mensalidade R$" value={cForm.mrr} onChange={(e) => setCForm({ ...cForm, mrr: e.target.value })} />
                <button className="inline-flex items-center justify-center gap-1 px-3 py-2 rounded-xl bg-[#B8860B] text-white text-xs font-extrabold"><Plus size={13} /> Contrato</button>
              </form>
            )}
            <div className="bg-white rounded-2xl border border-[#E2E8F0] overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-[#F1F5F9] text-[#64748B] uppercase">
                  <tr><th className="p-3">Cliente</th><th className="p-3">Plano</th><th className="p-3">MRR</th><th className="p-3">Status</th><th className="p-3">Próx. valor</th><th className="p-3 text-right">Ações</th></tr>
                </thead>
                <tbody>
                  {contracts.map((c) => (
                    <tr key={c.id} className="border-t border-[#F1F5F9]">
                      <td className="p-3 font-bold">{c.client_name}</td>
                      <td className="p-3">{c.service_plan_name}</td>
                      <td className="p-3">{brl(c.mrr_brl)}</td>
                      <td className="p-3">{c.status}</td>
                      <td className="p-3">{c.planned_mrr_brl != null ? brl(c.planned_mrr_brl) : '—'}</td>
                      <td className="p-3 text-right">
                        {canWrite && (
                          <button
                            type="button"
                            disabled={busyId === c.id}
                            onClick={() => generateInvoice(c)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-[#E2E8F0] font-bold hover:border-[#B8860B] disabled:opacity-50"
                          >
                            <Receipt size={12} /> Gerar fatura PIX
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {contracts.length === 0 && <tr><td colSpan={6} className="p-6 text-center text-[#64748B]">Nenhum contrato cadastrado.</td></tr>}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {!loading && !error && tab === 'PROJETOS' && (
          <div className="space-y-4">
            {canWrite && contracts.length > 0 && (
              <form onSubmit={createProject} className="bg-white rounded-2xl border border-[#E2E8F0] p-4 grid grid-cols-1 md:grid-cols-5 gap-2 items-end">
                <select className={inputCls} value={pendingContract} onChange={(e) => setPForm({ ...pForm, contract_id: e.target.value })}>
                  {contracts.map((c) => <option key={c.id} value={c.id}>{c.client_name}</option>)}
                </select>
                <input className={inputCls} required placeholder="Nome do projeto" value={pForm.project_name} onChange={(e) => setPForm({ ...pForm, project_name: e.target.value })} />
                <input className={inputCls} placeholder="URL de produção" value={pForm.production_url} onChange={(e) => setPForm({ ...pForm, production_url: e.target.value })} />
                <input className={inputCls} placeholder="Stack / repositório" value={pForm.repo_or_stack} onChange={(e) => setPForm({ ...pForm, repo_or_stack: e.target.value })} />
                <button className="inline-flex items-center justify-center gap-1 px-3 py-2 rounded-xl bg-[#B8860B] text-white text-xs font-extrabold"><Plus size={13} /> Projeto</button>
              </form>
            )}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {projects.map((p) => (
                <div key={p.id} className="bg-white rounded-2xl border border-[#E2E8F0] p-4 text-xs">
                  <div className="font-extrabold text-[#0F172A]">{p.project_name} <span className="text-[#64748B] font-semibold">· {p.client_name}</span></div>
                  <div className="text-[#64748B] mt-0.5">{p.stage} · {p.environment_type}{p.production_url ? ` · ${p.production_url}` : ''}</div>
                  <div className="h-2 rounded-full bg-[#F1F5F9] mt-2 overflow-hidden"><div className="h-full bg-emerald-500" style={{ width: `${p.progress_pct}%` }} /></div>
                  <div className="mt-1 text-[#475569]">Checklist {p.checklist_done}/{p.checklist_total}</div>
                </div>
              ))}
              {projects.length === 0 && <div className="text-xs text-[#64748B]">Nenhum projeto cadastrado.</div>}
            </div>
          </div>
        )}

        {!loading && !error && tab === 'CHAMADOS' && (
          <div className="space-y-4">
            {canWrite && contracts.length > 0 && (
              <form onSubmit={createTicket} className="bg-white rounded-2xl border border-[#E2E8F0] p-4 grid grid-cols-1 md:grid-cols-4 gap-2 items-end">
                <select className={inputCls} value={tForm.contract_id || firstContract} onChange={(e) => setTForm({ ...tForm, contract_id: e.target.value })}>
                  {contracts.map((c) => <option key={c.id} value={c.id}>{c.client_name}</option>)}
                </select>
                <input className={inputCls} required minLength={3} placeholder="Assunto do chamado" value={tForm.title} onChange={(e) => setTForm({ ...tForm, title: e.target.value })} />
                <select className={inputCls} value={tForm.priority} onChange={(e) => setTForm({ ...tForm, priority: e.target.value })}>
                  <option value="LOW">Baixa</option><option value="MEDIUM">Média</option><option value="HIGH">Alta</option><option value="URGENT">Urgente</option>
                </select>
                <button className="inline-flex items-center justify-center gap-1 px-3 py-2 rounded-xl bg-[#B8860B] text-white text-xs font-extrabold"><Plus size={13} /> Chamado</button>
              </form>
            )}
            <div className="bg-white rounded-2xl border border-[#E2E8F0] overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-[#F1F5F9] text-[#64748B] uppercase">
                  <tr><th className="p-3">Protocolo</th><th className="p-3">Cliente</th><th className="p-3">Assunto</th><th className="p-3">Prioridade</th><th className="p-3">SLA</th><th className="p-3">Status</th><th className="p-3 text-right">Ação</th></tr>
                </thead>
                <tbody>
                  {tickets.map((t) => (
                    <tr key={t.id} className="border-t border-[#F1F5F9]">
                      <td className="p-3 font-mono">{t.protocol}</td>
                      <td className="p-3">{t.client_name}</td>
                      <td className="p-3 font-bold">{t.title}</td>
                      <td className="p-3">{t.priority}</td>
                      <td className={`p-3 font-bold ${t.sla_breached ? 'text-red-600' : 'text-emerald-700'}`}>
                        {t.status === 'RESOLVED' || t.status === 'CLOSED' ? 'Encerrado' : t.sla_breached ? 'Estourado' : `${t.sla_remaining_hours}h`}
                      </td>
                      <td className="p-3">{t.status}</td>
                      <td className="p-3 text-right">
                        {canWrite && t.status !== 'RESOLVED' && t.status !== 'CLOSED' && (
                          <button type="button" disabled={busyId === t.id} onClick={() => resolveTicket(t)} className="px-2.5 py-1.5 rounded-lg border border-[#E2E8F0] font-bold hover:border-emerald-500 disabled:opacity-50">Resolver</button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {tickets.length === 0 && <tr><td colSpan={7} className="p-6 text-center text-[#64748B]">Nenhum chamado.</td></tr>}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
