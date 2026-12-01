'use client';

import { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { ArrowLeft, Plus, Trash2, FileText, Receipt, CheckCircle2, X, Loader2, Printer } from 'lucide-react';
import { crmApi, rechargesApi, CRMContactOut, RechargeItemIn, RechargeOut } from '@/lib/api';

const brl = (v: number | string) =>
  new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(Number(v || 0));

const STATUS: Record<string, { label: string; cls: string }> = {
  AWAITING_INVOICE: { label: 'Aguardando nota fiscal', cls: 'bg-amber-50 text-amber-800 border-amber-200' },
  INVOICED: { label: 'Nota anexada — pronta para liberar', cls: 'bg-sky-50 text-sky-800 border-sky-200' },
  RELEASED: { label: 'Liberada para cobrança (PIX)', cls: 'bg-emerald-50 text-emerald-800 border-emerald-200' },
  CANCELLED: { label: 'Cancelada', cls: 'bg-slate-100 text-slate-600 border-slate-200' },
};

const emptyItem = (): RechargeItemIn => ({
  description: '', supplier_name: '', origin_amount: 0, share_mode: 'PERCENT', share_value: 100,
  proof_filename: '', proof_file_url: '',
});

const itemCharged = (i: RechargeItemIn) =>
  i.share_mode === 'PERCENT' ? (Number(i.origin_amount) * Number(i.share_value)) / 100 : Number(i.share_value);

export default function RechargesPage() {
  const [list, setList] = useState<RechargeOut[]>([]);
  const [contacts, setContacts] = useState<CRMContactOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const [showNew, setShowNew] = useState(false);
  const [saving, setSaving] = useState(false);
  const [contactId, setContactId] = useState('');
  const [title, setTitle] = useState('');
  const [dueDate, setDueDate] = useState(new Date().toISOString().split('T')[0]);
  const [items, setItems] = useState<RechargeItemIn[]>([emptyItem()]);

  const [nfFor, setNfFor] = useState<RechargeOut | null>(null);
  const [nf, setNf] = useState({ number: '', cnpj: '', amount: '', key: '', url: '' });

  const total = useMemo(() => items.reduce((a, i) => a + (itemCharged(i) || 0), 0), [items]);
  const contactName = (id: string) => contacts.find((c) => String(c.id) === String(id))?.name || 'Cliente';

  const load = async () => {
    setLoading(true);
    try {
      const [r, c] = await Promise.all([rechargesApi.list(), crmApi.getContacts().catch(() => [])]);
      setList(Array.isArray(r) ? r : []);
      setContacts(Array.isArray(c) ? c : []);
    } catch (e: any) {
      setMsg({ type: 'err', text: e?.message || 'Não foi possível carregar as cobranças.' });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const flash = (type: 'ok' | 'err', text: string) => {
    setMsg({ type, text });
    setTimeout(() => setMsg(null), 7000);
  };

  const setItem = (idx: number, patch: Partial<RechargeItemIn>) =>
    setItems((prev) => prev.map((it, i) => (i === idx ? { ...it, ...patch } : it)));

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!contactId) return flash('err', 'Escolha o cliente / cooperativa que vai receber a cobrança.');
    setSaving(true);
    try {
      await rechargesApi.create({
        crm_contact_id: contactId,
        title: title.trim(),
        due_date: new Date(`${dueDate}T12:00:00Z`).toISOString(),
        items: items.map((i) => ({
          ...i,
          origin_amount: Number(i.origin_amount),
          share_value: Number(i.share_value),
        })),
      });
      setShowNew(false);
      setTitle('');
      setItems([emptyItem()]);
      flash('ok', 'Cobrança criada. Agora anexe a nota fiscal emitida no CNPJ do cliente para liberar.');
      await load();
    } catch (err: any) {
      flash('err', err?.message || 'Não foi possível criar a cobrança.');
    } finally {
      setSaving(false);
    }
  };

  const openNf = (r: RechargeOut) => {
    setNfFor(r);
    const c = contacts.find((x) => String(x.id) === String(r.crm_contact_id));
    setNf({ number: r.nf_number || '', cnpj: c?.document || '', amount: String(Number(r.total_amount)), key: '', url: '' });
  };

  const handleNf = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!nfFor) return;
    setSaving(true);
    try {
      await rechargesApi.attachInvoice(nfFor.id, {
        nf_number: nf.number.trim(),
        nf_tomador_cnpj: nf.cnpj,
        nf_amount: Number(nf.amount),
        nf_key: nf.key.trim() || undefined,
        nf_file_url: nf.url.trim() || undefined,
      });
      setNfFor(null);
      flash('ok', 'Nota fiscal conferida e anexada.');
      await load();
    } catch (err: any) {
      flash('err', err?.message || 'Não foi possível anexar a nota.');
    } finally {
      setSaving(false);
    }
  };

  const act = async (fn: () => Promise<unknown>, okText: string) => {
    try {
      await fn();
      flash('ok', okText);
      await load();
    } catch (err: any) {
      flash('err', err?.message || 'Não foi possível concluir a ação.');
    }
  };

  const input = 'w-full bg-[#F8FAFC] border border-[#E2E8F0] rounded-lg px-2.5 py-2 text-xs text-[#0F172A]';

  return (
    <div className="min-h-screen bg-inho-black p-6 lg:p-8">
      <div className="max-w-6xl mx-auto space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <Link href="/dashboard/billing" className="text-inho-muted hover:text-[#0F172A] bg-inho-dark p-2 rounded-xl">
              <ArrowLeft size={20} />
            </Link>
            <div>
              <h1 className="text-2xl font-bold text-[#0F172A] flex items-center gap-2">
                Cobrança de Despesas Repassadas <Receipt size={22} className="text-[#B8860B]" />
              </h1>
              <p className="text-xs text-inho-muted mt-1">
                Cobre servidores, energia e outras despesas do cliente/cooperativa com comprovante, rateio e nota fiscal no CNPJ dele.
              </p>
            </div>
          </div>
          <button
            onClick={() => setShowNew(true)}
            className="flex items-center gap-2 bg-gradient-to-r from-[#9A6F0B] via-[#C59B27] to-[#9A6F0B] text-white font-extrabold px-4 py-2.5 rounded-xl text-xs uppercase tracking-wider"
          >
            <Plus size={15} /> Nova Cobrança
          </button>
        </div>

        {msg && (
          <div className={`p-3 rounded-xl text-xs font-bold border ${msg.type === 'ok' ? 'bg-emerald-50 text-emerald-800 border-emerald-200' : 'bg-red-50 text-red-700 border-red-200'}`}>
            {msg.text}
          </div>
        )}

        <div className="bg-white rounded-2xl border border-[#E2E8F0] overflow-hidden">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#F8FAFC] text-[#475569] uppercase text-[10px] font-extrabold">
              <tr>
                <th className="px-4 py-3">Cobrança</th>
                <th className="px-4 py-3">Cliente</th>
                <th className="px-4 py-3">Vencimento</th>
                <th className="px-4 py-3">Total</th>
                <th className="px-4 py-3">Situação</th>
                <th className="px-4 py-3 text-right">Próximo passo</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {loading ? (
                <tr><td colSpan={6} className="px-4 py-10 text-center"><Loader2 className="animate-spin inline text-[#B8860B]" size={18} /></td></tr>
              ) : list.length === 0 ? (
                <tr><td colSpan={6} className="px-4 py-10 text-center text-inho-muted">Nenhuma cobrança ainda. Clique em <b>Nova Cobrança</b>.</td></tr>
              ) : (
                list.map((r) => {
                  const st = STATUS[r.status] || STATUS.AWAITING_INVOICE;
                  return (
                    <tr key={r.id}>
                      <td className="px-4 py-3 font-bold text-[#0F172A]">{r.title}{r.nf_number && <div className="font-normal text-[11px] text-inho-muted">NF {r.nf_number}</div>}</td>
                      <td className="px-4 py-3">{contactName(r.crm_contact_id)}</td>
                      <td className="px-4 py-3">{new Date(r.due_date).toLocaleDateString('pt-BR', { timeZone: 'UTC' })}</td>
                      <td className="px-4 py-3 font-bold">{brl(r.total_amount)}</td>
                      <td className="px-4 py-3"><span className={`px-2.5 py-1 rounded-full border text-[11px] font-bold ${st.cls}`}>{st.label}</span></td>
                      <td className="px-4 py-3 text-right space-x-1.5 whitespace-nowrap">
                        {(r.status === 'AWAITING_INVOICE' || r.status === 'INVOICED') && (
                          <button onClick={() => openNf(r)} className="px-2.5 py-1.5 rounded-lg bg-amber-50 border border-amber-300 text-amber-900 font-bold inline-flex items-center gap-1">
                            <FileText size={12} /> {r.status === 'INVOICED' ? 'Trocar NF' : 'Anexar NF'}
                          </button>
                        )}
                        {r.status === 'INVOICED' && (
                          <button onClick={() => act(() => rechargesApi.release(r.id), 'Cobrança liberada: fatura PIX gerada em Recebimentos.')} className="px-2.5 py-1.5 rounded-lg bg-emerald-50 border border-emerald-300 text-emerald-900 font-bold inline-flex items-center gap-1">
                            <CheckCircle2 size={12} /> Liberar
                          </button>
                        )}
                        <button onClick={() => act(() => rechargesApi.openDossier(r.id), 'Dossiê aberto em nova aba.')} className="px-2.5 py-1.5 rounded-lg bg-[#F1F5F9] border border-[#E2E8F0] font-bold inline-flex items-center gap-1">
                          <Printer size={12} /> Dossiê
                        </button>
                        {r.status !== 'RELEASED' && r.status !== 'CANCELLED' && (
                          <button onClick={() => act(() => rechargesApi.cancel(r.id), 'Cobrança cancelada.')} className="p-1.5 text-slate-400 hover:text-red-600" title="Cancelar"><Trash2 size={13} /></button>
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

      {showNew && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-sm p-4 overflow-y-auto">
          <form onSubmit={handleCreate} className="bg-white rounded-3xl border border-[#E2E8F0] shadow-2xl w-full max-w-3xl p-6 space-y-4 my-8">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3">
              <h2 className="text-base font-extrabold text-[#0F172A]">Nova Cobrança de Despesas</h2>
              <button type="button" onClick={() => setShowNew(false)}><X size={18} /></button>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="sm:col-span-2">
                <label className="text-[11px] font-bold text-[#475569] uppercase">Cliente / Cooperativa (com CNPJ) *</label>
                <select required value={contactId} onChange={(e) => setContactId(e.target.value)} className={input}>
                  <option value="">Selecione...</option>
                  {contacts.filter((c) => (c.document || '').replace(/\D/g, '').length === 14).map((c) => (
                    <option key={c.id} value={c.id}>{c.name} — {c.document}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-[11px] font-bold text-[#475569] uppercase">Vencimento *</label>
                <input type="date" required value={dueDate} onChange={(e) => setDueDate(e.target.value)} className={input} />
              </div>
              <div className="sm:col-span-3">
                <label className="text-[11px] font-bold text-[#475569] uppercase">Descrição da cobrança *</label>
                <input required minLength={2} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Ex.: Infraestrutura AWS e energia — Novembro/2026" className={input} />
              </div>
            </div>

            <div className="space-y-3">
              {items.map((it, idx) => (
                <div key={idx} className="p-3 rounded-xl bg-[#F8FAFC] border border-[#E2E8F0] grid grid-cols-2 sm:grid-cols-12 gap-2 items-end">
                  <div className="col-span-2 sm:col-span-4">
                    <label className="text-[10px] font-bold text-[#64748B] uppercase">Despesa *</label>
                    <input required value={it.description} onChange={(e) => setItem(idx, { description: e.target.value })} placeholder="Servidores AWS" className={input} />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="text-[10px] font-bold text-[#64748B] uppercase">Valor do comprovante *</label>
                    <input required type="number" step="0.01" min="0.01" value={it.origin_amount || ''} onChange={(e) => setItem(idx, { origin_amount: Number(e.target.value) })} className={input} />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="text-[10px] font-bold text-[#64748B] uppercase">Como ratear</label>
                    <select value={it.share_mode} onChange={(e) => setItem(idx, { share_mode: e.target.value as 'PERCENT' | 'FIXED' })} className={input}>
                      <option value="PERCENT">Porcentagem (%)</option>
                      <option value="FIXED">Valor fixo (R$)</option>
                    </select>
                  </div>
                  <div className="sm:col-span-2">
                    <label className="text-[10px] font-bold text-[#64748B] uppercase">{it.share_mode === 'PERCENT' ? '% da cooperativa' : 'R$ da cooperativa'}</label>
                    <input required type="number" step="0.01" min="0.01" value={it.share_value || ''} onChange={(e) => setItem(idx, { share_value: Number(e.target.value) })} className={input} />
                  </div>
                  <div className="sm:col-span-2 text-right text-xs font-extrabold text-[#0F172A]">{brl(itemCharged(it) || 0)}</div>
                  <div className="col-span-2 sm:col-span-10">
                    <label className="text-[10px] font-bold text-[#64748B] uppercase">Link do comprovante (PDF da AWS, conta de luz...) *</label>
                    <input required type="url" value={it.proof_file_url} onChange={(e) => setItem(idx, { proof_file_url: e.target.value, proof_filename: it.proof_filename || it.description })} placeholder="https://..." className={input} />
                  </div>
                  <div className="sm:col-span-2 text-right">
                    {items.length > 1 && (
                      <button type="button" onClick={() => setItems((p) => p.filter((_, i) => i !== idx))} className="text-red-600 text-[11px] font-bold inline-flex items-center gap-1"><Trash2 size={12} /> Remover</button>
                    )}
                  </div>
                </div>
              ))}
              <button type="button" onClick={() => setItems((p) => [...p, emptyItem()])} className="text-xs font-bold text-[#8B6508] inline-flex items-center gap-1"><Plus size={13} /> Adicionar outra despesa</button>
            </div>

            <div className="flex items-center justify-between pt-3 border-t border-[#E2E8F0]">
              <p className="text-sm font-extrabold text-[#0F172A]">Total a cobrar: {brl(total)}</p>
              <div className="flex gap-2">
                <button type="button" onClick={() => setShowNew(false)} className="px-4 py-2.5 rounded-xl border border-slate-200 text-xs font-bold text-slate-600">Cancelar</button>
                <button type="submit" disabled={saving} className="px-5 py-2.5 rounded-xl bg-gradient-to-r from-[#9A6F0B] via-[#C59B27] to-[#9A6F0B] text-white text-xs font-extrabold uppercase disabled:opacity-50">
                  {saving ? 'Salvando...' : 'Criar Cobrança'}
                </button>
              </div>
            </div>
          </form>
        </div>
      )}

      {nfFor && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-sm p-4">
          <form onSubmit={handleNf} className="bg-white rounded-3xl border border-[#E2E8F0] shadow-2xl w-full max-w-md p-6 space-y-3">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] pb-3">
              <h2 className="text-base font-extrabold text-[#0F172A]">Anexar Nota Fiscal</h2>
              <button type="button" onClick={() => setNfFor(null)}><X size={18} /></button>
            </div>
            <p className="text-[11px] text-[#64748B]">A nota precisa estar emitida no CNPJ do cliente e com o mesmo valor da cobrança ({brl(nfFor.total_amount)}).</p>
            <input required placeholder="Número da NF *" value={nf.number} onChange={(e) => setNf({ ...nf, number: e.target.value })} className={input} />
            <input required placeholder="CNPJ do cliente na NF *" value={nf.cnpj} onChange={(e) => setNf({ ...nf, cnpj: e.target.value })} className={input} />
            <input required type="number" step="0.01" placeholder="Valor da NF *" value={nf.amount} onChange={(e) => setNf({ ...nf, amount: e.target.value })} className={input} />
            <input placeholder="Chave de acesso (44 números) — opcional" value={nf.key} onChange={(e) => setNf({ ...nf, key: e.target.value })} className={input} />
            <input type="url" placeholder="Link do arquivo da NF (https://...) — opcional" value={nf.url} onChange={(e) => setNf({ ...nf, url: e.target.value })} className={input} />
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setNfFor(null)} className="px-4 py-2.5 rounded-xl border border-slate-200 text-xs font-bold text-slate-600">Cancelar</button>
              <button type="submit" disabled={saving} className="px-5 py-2.5 rounded-xl bg-gradient-to-r from-[#9A6F0B] via-[#C59B27] to-[#9A6F0B] text-white text-xs font-extrabold uppercase disabled:opacity-50">
                {saving ? 'Conferindo...' : 'Conferir e Anexar'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
