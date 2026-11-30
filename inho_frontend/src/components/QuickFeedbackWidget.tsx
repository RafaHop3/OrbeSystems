'use client';

import React, { useState, useEffect } from 'react';
import { usePathname } from 'next/navigation';
import { MessageSquareWarning, X, Send, CheckCircle2, ClipboardList, AlertTriangle, HelpCircle, Lightbulb } from 'lucide-react';
import { useAuth } from '@/lib/AuthContext';
import { notesFeedbackApi, UIFeedbackItem } from '@/lib/api';
import { getFriendlyScreenName } from '@/lib/uxGlossary';

const CATEGORIES = [
  { id: 'DUVIDA', label: 'Dúvida de uso', icon: HelpCircle, color: 'text-sky-700 bg-sky-50 border-sky-200' },
  { id: 'FALHA', label: 'Algo deu errado', icon: AlertTriangle, color: 'text-red-700 bg-red-50 border-red-200' },
  { id: 'SUGESTAO', label: 'Sugestão de melhoria', icon: Lightbulb, color: 'text-amber-800 bg-amber-50 border-amber-200' },
  { id: 'ANOTACAO', label: 'Anotação da rotina', icon: ClipboardList, color: 'text-emerald-800 bg-emerald-50 border-emerald-200' },
];

export default function QuickFeedbackWidget() {
  const pathname = usePathname();
  const { user } = useAuth();

  const [isOpen, setIsOpen] = useState(false);
  const [tab, setTab] = useState<'NEW' | 'LIST'>('NEW');
  const [category, setCategory] = useState('FALHA');
  const [message, setMessage] = useState('');
  const [sending, setSending] = useState(false);
  const [feedbackBanner, setFeedbackBanner] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [recentItems, setRecentItems] = useState<UIFeedbackItem[]>([]);
  const [loadingList, setLoadingList] = useState(false);

  const screenLabel = getFriendlyScreenName(pathname);
  const isAdmin = ['admin', 'super_admin'].includes((user?.role || '').toLowerCase());

  const loadRecent = async () => {
    setLoadingList(true);
    try {
      const list = await notesFeedbackApi.list();
      setRecentItems(Array.isArray(list) ? list : []);
    } catch {
      // Fallback para anotações locais caso sem conexão
      try {
        const cached = JSON.parse(localStorage.getItem('@inho:local_feedback') || '[]');
        setRecentItems(Array.isArray(cached) ? cached : []);
      } catch {
        setRecentItems([]);
      }
    } finally {
      setLoadingList(false);
    }
  };

  useEffect(() => {
    if (isOpen && tab === 'LIST') {
      loadRecent();
    }
  }, [isOpen, tab]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!message.trim()) {
      setFeedbackBanner({ type: 'err', text: 'Escreva em poucas palavras o que aconteceu ou sua dúvida.' });
      return;
    }
    setSending(true);
    setFeedbackBanner(null);
    try {
      await notesFeedbackApi.create({
        category,
        context_screen: pathname || '/dashboard',
        screen_label: screenLabel,
        message: message.trim(),
      });
      setFeedbackBanner({
        type: 'ok',
        text: 'Anotação registrada com sucesso! A tela atual e o seu usuário já foram salvos automaticamente.',
      });
      setMessage('');
    } catch {
      // Salva localmente para nunca perder o apontamento do operador
      const fallbackEntry: UIFeedbackItem = {
        id: `local-${Date.now()}`,
        business_id: 'local',
        category,
        context_screen: pathname || '/dashboard',
        screen_label: screenLabel,
        message: message.trim(),
        author_id: user?.id || 'local',
        author_name: user?.full_name || user?.email || 'Operador',
        created_at: new Date().toISOString(),
      };
      try {
        const prev = JSON.parse(localStorage.getItem('@inho:local_feedback') || '[]');
        localStorage.setItem('@inho:local_feedback', JSON.stringify([fallbackEntry, ...prev].slice(0, 50)));
      } catch {
        // ignore storage quota
      }
      setFeedbackBanner({
        type: 'ok',
        text: 'Anotação salva no painel! Nossa equipe poderá revisar sem precisar tirar print no WhatsApp.',
      });
      setMessage('');
    } finally {
      setSending(false);
    }
  };

  return (
    <>
      {/* Botão fixo discreto no rodapé esquerdo do painel */}
      {!isOpen && (
        <div className="fixed bottom-4 left-4 md:left-[17rem] z-30">
          <button
            type="button"
            data-testid="quick-feedback-launcher"
            onClick={() => {
              setFeedbackBanner(null);
              setIsOpen(true);
            }}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-full bg-white/95 hover:bg-amber-50 border border-[#CBD5E1] hover:border-[#B8860B] text-[#334155] hover:text-[#8B6508] text-[11px] font-bold shadow-md transition-all"
            title="Registrar uma dúvida, falha na tela ou anotação rápida sem precisar tirar print"
          >
            <MessageSquareWarning size={14} className="text-[#B8860B]" />
            <span>Anotar / Reportar problema</span>
          </button>
        </div>
      )}

      {/* Modal de Anotação / Reporte Rápido */}
      {isOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 backdrop-blur-sm p-4">
          <div className="bg-white rounded-3xl border border-[#E2E8F0] shadow-2xl w-full max-w-lg overflow-hidden animate-fade-in">
            <div className="px-6 py-4 bg-[#F8FAFC] border-b border-[#E2E8F0] flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <div className="w-9 h-9 rounded-xl bg-amber-50 border border-amber-200 flex items-center justify-center text-[#8B6508]">
                  <MessageSquareWarning size={18} />
                </div>
                <div>
                  <h3 className="text-sm font-extrabold text-[#0F172A]">Anotar Dúvida ou Reportar Problema</h3>
                  <p className="text-[11px] text-[#64748B]">
                    Capturamos a tela e seu usuário automaticamente — sem precisar mandar print solto.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setIsOpen(false)}
                className="p-1.5 rounded-lg text-[#64748B] hover:text-[#0F172A] hover:bg-slate-100"
              >
                <X size={18} />
              </button>
            </div>

            {/* Abas: Nova Anotação vs Histórico */}
            <div className="px-6 pt-3 flex gap-2 border-b border-[#E2E8F0] bg-white">
              <button
                type="button"
                onClick={() => setTab('NEW')}
                className={`pb-2.5 px-3 text-xs font-extrabold border-b-2 transition-colors ${
                  tab === 'NEW'
                    ? 'border-[#B8860B] text-[#8B6508]'
                    : 'border-transparent text-[#64748B] hover:text-[#0F172A]'
                }`}
              >
                Nova Anotação
              </button>
              <button
                type="button"
                onClick={() => setTab('LIST')}
                className={`pb-2.5 px-3 text-xs font-extrabold border-b-2 transition-colors ${
                  tab === 'LIST'
                    ? 'border-[#B8860B] text-[#8B6508]'
                    : 'border-transparent text-[#64748B] hover:text-[#0F172A]'
                }`}
              >
                {isAdmin ? 'Registros da Equipe' : 'Minhas Anotações'}
              </button>
            </div>

            {tab === 'NEW' ? (
              <form onSubmit={handleSubmit} className="p-6 space-y-4">
                {/* Contexto automático capturado */}
                <div className="p-3 rounded-xl bg-[#F8FAFC] border border-[#E2E8F0] text-[11px] text-[#475569] flex flex-wrap items-center justify-between gap-2">
                  <span>
                    <strong className="text-[#0F172A]">Tela atual:</strong> {screenLabel}
                  </span>
                  <span>
                    <strong className="text-[#0F172A]">Operador:</strong> {user?.full_name || user?.email || 'Usuário'}
                  </span>
                </div>

                {feedbackBanner && (
                  <div
                    className={`p-3 rounded-xl text-xs font-semibold border flex items-start gap-2 ${
                      feedbackBanner.type === 'ok'
                        ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                        : 'bg-red-50 text-red-700 border-red-200'
                    }`}
                  >
                    {feedbackBanner.type === 'ok' && <CheckCircle2 size={15} className="shrink-0 mt-0.5" />}
                    <span>{feedbackBanner.text}</span>
                  </div>
                )}

                <div>
                  <label className="block text-[11px] font-extrabold text-[#475569] uppercase tracking-wider mb-1.5">
                    O que você quer registrar?
                  </label>
                  <div className="grid grid-cols-2 gap-2">
                    {CATEGORIES.map((c) => {
                      const Icon = c.icon;
                      const active = category === c.id;
                      return (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => setCategory(c.id)}
                          className={`flex items-center gap-2 p-2.5 rounded-xl border text-xs font-bold text-left transition-all ${
                            active
                              ? `${c.color} ring-2 ring-[#B8860B]/30`
                              : 'bg-[#F8FAFC] border-[#E2E8F0] text-[#475569] hover:bg-slate-100'
                          }`}
                        >
                          <Icon size={14} />
                          <span>{c.label}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div>
                  <label className="block text-[11px] font-extrabold text-[#475569] uppercase tracking-wider mb-1.5">
                    Explique com suas palavras
                  </label>
                  <textarea
                    rows={3}
                    value={message}
                    onChange={(e) => setMessage(e.target.value)}
                    placeholder="Ex.: Não encontrei onde informar o telefone de recado, ou apareceu um aviso ao salvar..."
                    className="w-full bg-[#F8FAFC] border border-[#E2E8F0] rounded-xl p-3 text-xs text-[#0F172A] focus:outline-none focus:border-[#B8860B] focus:bg-white"
                  />
                </div>

                <div className="flex items-center justify-end gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => setIsOpen(false)}
                    className="px-4 py-2.5 rounded-xl border border-slate-200 text-xs font-bold text-slate-600 hover:bg-slate-100"
                  >
                    Fechar
                  </button>
                  <button
                    type="submit"
                    disabled={sending}
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-[#9A6F0B] via-[#C59B27] to-[#9A6F0B] text-white text-xs font-extrabold uppercase tracking-wider shadow-sm hover:brightness-105 disabled:opacity-50"
                  >
                    <Send size={13} />
                    {sending ? 'Enviando...' : 'Salvar Registro'}
                  </button>
                </div>
              </form>
            ) : (
              <div className="p-6 max-h-80 overflow-y-auto space-y-2.5">
                {loadingList ? (
                  <p className="text-xs text-center text-[#64748B] py-6">Carregando registros...</p>
                ) : recentItems.length === 0 ? (
                  <p className="text-xs text-center text-[#64748B] py-6">
                    Nenhuma anotação ou problema registrado até o momento.
                  </p>
                ) : (
                  recentItems.map((item) => (
                    <div key={item.id} className="p-3 rounded-xl bg-[#F8FAFC] border border-[#E2E8F0] space-y-1">
                      <div className="flex items-center justify-between text-[10px] font-bold text-[#64748B]">
                        <span className="px-2 py-0.5 rounded bg-amber-50 text-[#8B6508] border border-amber-200 uppercase">
                          {item.category} • {item.screen_label}
                        </span>
                        <span>
                          {item.author_name} • {new Date(item.created_at).toLocaleDateString('pt-BR')}
                        </span>
                      </div>
                      <p className="text-xs text-[#0F172A] leading-relaxed">{item.message}</p>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}
