'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import {
  CheckCircle2,
  Circle,
  KeyRound,
  Smartphone,
  UserPlus,
  Receipt,
  Sparkles,
  ChevronDown,
  ChevronUp,
  ExternalLink,
} from 'lucide-react';

interface FirstStepsChecklistProps {
  userId?: string;
  hasContacts?: boolean;
  hasTransactions?: boolean;
  onOpenPasswordModal?: () => void;
  onTriggerTutorIA?: () => void;
}

interface ChecklistState {
  passwordChanged: boolean;
  mfaConfigured: boolean;
  firstContact: boolean;
  firstTransaction: boolean;
  testedAi: boolean;
  collapsed: boolean;
}

const DEFAULT_STATE: ChecklistState = {
  passwordChanged: false,
  mfaConfigured: true, // Primeiro login já orienta o código no celular; link permanece sempre acessível
  firstContact: false,
  firstTransaction: false,
  testedAi: false,
  collapsed: false,
};

export default function FirstStepsChecklist({
  userId = 'default',
  hasContacts = false,
  hasTransactions = false,
  onOpenPasswordModal,
  onTriggerTutorIA,
}: FirstStepsChecklistProps) {
  const storageKey = `@inho:first_steps_v1:${userId}`;
  const [state, setState] = useState<ChecklistState>(DEFAULT_STATE);
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    try {
      const raw = localStorage.getItem(storageKey);
      if (raw) {
        const parsed = JSON.parse(raw);
        setState((prev) => ({ ...prev, ...parsed }));
      }
    } catch {
      // ignore storage parse issues
    }
    setHydrated(true);
  }, [storageKey]);

  useEffect(() => {
    if (!hydrated) return;
    setState((prev) => {
      const next = {
        ...prev,
        firstContact: prev.firstContact || hasContacts,
        firstTransaction: prev.firstTransaction || hasTransactions,
      };
      try {
        localStorage.setItem(storageKey, JSON.stringify(next));
      } catch {
        // ignore storage quota
      }
      return next;
    });
  }, [hasContacts, hasTransactions, hydrated, storageKey]);

  const updateStep = (patch: Partial<ChecklistState>) => {
    setState((prev) => {
      const next = { ...prev, ...patch };
      try {
        localStorage.setItem(storageKey, JSON.stringify(next));
      } catch {
        // ignore
      }
      return next;
    });
  };

  const steps = [
    {
      id: 'passwordChanged' as const,
      done: state.passwordChanged,
      icon: KeyRound,
      title: '1. Definir sua senha pessoal',
      description: 'Troque a senha provisória por uma senha só sua quando quiser.',
      ctaLabel: 'Trocar senha',
      onAction: () => {
        updateStep({ passwordChanged: true });
        onOpenPasswordModal?.();
      },
    },
    {
      id: 'mfaConfigured' as const,
      done: state.mfaConfigured,
      icon: Smartphone,
      title: '2. Código de segurança no celular',
      description: 'Veja como funciona o código de 6 dígitos que protege sua conta.',
      ctaLabel: 'Ver guia ilustrado',
      href: '/tutorial-authenticator',
    },
    {
      id: 'firstContact' as const,
      done: state.firstContact,
      icon: UserPlus,
      title: '3. Fazer o primeiro cadastro',
      description: 'Cadastre um cliente, fornecedor ou sócio com busca automática de CEP/CNPJ.',
      ctaLabel: 'Novo cadastro',
      href: '/dashboard/contacts?new=1',
    },
    {
      id: 'firstTransaction' as const,
      done: state.firstTransaction,
      icon: Receipt,
      title: '4. Registrar o primeiro lançamento',
      description: 'Lance uma conta a pagar ou uma cobrança PIX em poucos cliques.',
      ctaLabel: 'Lançar conta',
      href: '/dashboard/payable',
    },
    {
      id: 'testedAi' as const,
      done: state.testedAi,
      icon: Sparkles,
      title: '5. Testar a Orbe IA Tutora',
      description: 'Clique para a IA explicar passo a passo como usar qualquer tela.',
      ctaLabel: 'Testar IA agora',
      onAction: () => {
        updateStep({ testedAi: true });
        onTriggerTutorIA?.();
      },
    },
  ];

  const completedCount = steps.filter((s) => s.done).length;
  const pct = Math.round((completedCount / steps.length) * 100);

  return (
    <div
      data-testid="first-steps-checklist"
      className="bg-white rounded-3xl border border-[#E2E8F0] shadow-sm overflow-hidden"
    >
      <div className="px-6 py-4 flex flex-wrap items-center justify-between gap-4 bg-gradient-to-r from-[#F8FAFC] via-white to-amber-50/40 border-b border-[#E2E8F0]">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-2xl bg-amber-50 border border-amber-200 flex items-center justify-center text-[#8B6508] font-black text-xs">
            {completedCount}/5
          </div>
          <div>
            <h2 className="text-sm sm:text-base font-extrabold text-[#0F172A]">
              Primeiros 5 Passos no Orbe INHO (Auto-Treinamento Guiado)
            </h2>
            <p className="text-xs text-[#64748B]">
              Sistema 100% na nuvem (sem instalar programas). Siga no seu ritmo do básico ao dia a dia.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3 ml-auto">
          <div className="w-28 sm:w-36 bg-slate-200 rounded-full h-2 overflow-hidden">
            <div
              className="h-full bg-gradient-to-r from-[#9A6F0B] to-emerald-600 transition-all duration-500"
              style={{ width: `${pct}%` }}
            />
          </div>
          <span className="text-xs font-extrabold text-[#0F172A]">{pct}%</span>
          <button
            type="button"
            onClick={() => updateStep({ collapsed: !state.collapsed })}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-[#F1F5F9] hover:bg-slate-200 text-xs font-bold text-[#475569]"
          >
            {state.collapsed ? (
              <>
                Mostrar <ChevronDown size={14} />
              </>
            ) : (
              <>
                Recolher <ChevronUp size={14} />
              </>
            )}
          </button>
        </div>
      </div>

      {!state.collapsed && (
        <div className="p-5 grid grid-cols-1 md:grid-cols-5 gap-3">
          {steps.map((step) => {
            const Icon = step.icon;
            return (
              <div
                key={step.id}
                className={`flex flex-col justify-between p-4 rounded-2xl border transition-all ${
                  step.done
                    ? 'bg-emerald-50/50 border-emerald-200'
                    : 'bg-[#F8FAFC] border-[#E2E8F0] hover:border-[#D4AF37]'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between mb-2">
                    <div
                      className={`w-8 h-8 rounded-xl flex items-center justify-center ${
                        step.done
                          ? 'bg-emerald-100 text-emerald-700'
                          : 'bg-white border border-slate-200 text-[#8B6508]'
                      }`}
                    >
                      <Icon size={16} />
                    </div>
                    <button
                      type="button"
                      onClick={() => updateStep({ [step.id]: !step.done })}
                      title={step.done ? 'Marcar como pendente' : 'Marcar passo como concluído'}
                      className="text-emerald-600 hover:scale-110 transition-transform"
                    >
                      {step.done ? (
                        <CheckCircle2 size={18} className="text-emerald-600" />
                      ) : (
                        <Circle size={18} className="text-slate-400" />
                      )}
                    </button>
                  </div>
                  <h3 className="text-xs font-extrabold text-[#0F172A] mb-1">{step.title}</h3>
                  <p className="text-[11px] text-[#64748B] leading-relaxed mb-3">{step.description}</p>
                </div>

                {step.href ? (
                  <Link
                    href={step.href}
                    onClick={() => updateStep({ [step.id]: true })}
                    className="inline-flex items-center justify-center gap-1.5 w-full py-2 px-3 rounded-xl bg-white hover:bg-amber-50 border border-[#E2E8F0] hover:border-[#B8860B] text-[11px] font-extrabold text-[#0F172A] transition-colors"
                  >
                    <span>{step.ctaLabel}</span>
                    <ExternalLink size={11} className="text-[#B8860B]" />
                  </Link>
                ) : (
                  <button
                    type="button"
                    onClick={step.onAction}
                    className="inline-flex items-center justify-center gap-1.5 w-full py-2 px-3 rounded-xl bg-white hover:bg-amber-50 border border-[#E2E8F0] hover:border-[#B8860B] text-[11px] font-extrabold text-[#0F172A] transition-colors"
                  >
                    <span>{step.ctaLabel}</span>
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
