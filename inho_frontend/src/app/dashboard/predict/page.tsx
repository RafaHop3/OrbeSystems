'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { useAuth } from '@/lib/AuthContext';
import { predictApi, type PredictOverview } from '@/lib/api';
import { Activity, AlertTriangle, CheckCircle2, Loader2, RefreshCw, TrendingUp } from 'lucide-react';

const brl = (v: number) => new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(v || 0);

const LIGHT_META: Record<string, { label: string; badge: string; dot: string }> = {
  GREEN: { label: 'Saudável', badge: 'bg-emerald-50 text-emerald-800 border-emerald-200', dot: 'bg-emerald-500' },
  AMBER: { label: 'Atenção preventiva', badge: 'bg-amber-50 text-amber-800 border-amber-200', dot: 'bg-amber-500' },
  RED: { label: 'Risco elevado', badge: 'bg-red-50 text-red-800 border-red-200', dot: 'bg-red-500' },
};

export default function OrBrickPredictPage() {
  const { user } = useAuth();
  const canWrite = (user?.role || '').toLowerCase() !== 'viewer';
  const [data, setData] = useState<PredictOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [recomputing, setRecomputing] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setData(await predictApi.overview());
    } catch (e: any) {
      setError(e?.message || 'Não foi possível carregar o OrBrick Predict.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleRecompute() {
    setRecomputing(true);
    setError('');
    try {
      setData(await predictApi.recompute());
    } catch (e: any) {
      setError(e?.message || 'Erro ao recalcular projeções.');
    } finally {
      setRecomputing(false);
    }
  }

  const light = LIGHT_META[data?.overall_traffic_light || 'GREEN'] || LIGHT_META.GREEN;

  return (
    <div className="flex-1 overflow-y-auto min-h-full bg-[#F8FAFC]">
      <main className="max-w-[1400px] mx-auto p-5 lg:p-8 space-y-6" data-testid="orbrick-predict-page">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-black text-[#0F172A] flex items-center gap-2">
              <Activity size={22} className="text-[#B8860B]" /> OrBrick Predict
            </h1>
            <p className="text-xs text-[#64748B] mt-1">
              Retenção de cooperados e contratos, projeção de caixa 30/60/90 dias ponderada por risco e os 3 principais motivos (100% determinístico, anonimizado LGPD).
            </p>
          </div>
          {canWrite && (
            <button
              type="button"
              disabled={recomputing}
              onClick={handleRecompute}
              className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#0F172A] text-white text-xs font-extrabold disabled:opacity-50"
            >
              {recomputing ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}
              Atualizar sinais agora
            </button>
          )}
        </div>

        {error && <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-800 text-xs font-semibold">{error}</div>}
        {loading && (
          <div className="flex items-center gap-2 text-xs text-[#64748B]">
            <Loader2 size={16} className="animate-spin" /> Calculando sinais...
          </div>
        )}

        {!loading && !error && data && (
          <div className="space-y-5">
            {/* Semáforo geral + Top 3 motivos */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              <div className="bg-white rounded-2xl border border-[#E2E8F0] p-5 flex flex-col justify-between" data-testid="predict-traffic-light">
                <div className="text-[10px] uppercase font-bold text-[#64748B]">Semáforo Geral (30 dias)</div>
                <div className="flex items-center gap-2.5 mt-2">
                  <span className={`w-3.5 h-3.5 rounded-full ${light.dot}`} />
                  <span className={`px-3 py-1 rounded-full border text-xs font-extrabold ${light.badge}`}>
                    {data.overall_traffic_light} · {light.label}
                  </span>
                </div>
                <div className="text-xs text-[#475569] mt-3">
                  Registros em atenção (atraso ou inatividade): <b>{data.at_risk_entities_count}</b>
                </div>
              </div>

              <div className="lg:col-span-2 bg-white rounded-2xl border border-[#E2E8F0] p-5" data-testid="predict-top-reasons">
                <div className="text-[10px] uppercase font-bold text-[#64748B] mb-2">Top 3 motivos determinantes</div>
                <ol className="space-y-2 text-xs">
                  {data.top_reasons.slice(0, 3).map((r, idx) => (
                    <li key={r.reason_code} className="flex items-center justify-between p-2.5 rounded-xl bg-[#F8FAFC] border border-[#E2E8F0]">
                      <span className="font-bold text-[#0F172A] flex items-center gap-2">
                        {r.reason_code === 'OPERACAO_ESTAVEL' ? (
                          <CheckCircle2 size={14} className="text-emerald-600" />
                        ) : (
                          <AlertTriangle size={14} className="text-amber-600" />
                        )}
                        {idx + 1}. {r.label}
                      </span>
                      <span className="font-mono text-[11px] text-[#64748B]">{r.occurrences} sinal(is)</span>
                    </li>
                  ))}
                </ol>
              </div>
            </div>

            {/* Projeções 30 / 60 / 90 dias */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4" data-testid="predict-horizons-grid">
              {data.horizons.map((h) => {
                const lm = LIGHT_META[h.traffic_light] || LIGHT_META.GREEN;
                return (
                  <div key={h.horizon_days} className="bg-white rounded-2xl border border-[#E2E8F0] p-5 space-y-2 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-black text-sm text-[#0F172A] flex items-center gap-1.5">
                        <TrendingUp size={14} className="text-[#B8860B]" /> Projeção {h.horizon_days} dias
                      </span>
                      <span className={`px-2 py-0.5 rounded-full border text-[10px] font-extrabold ${lm.badge}`}>
                        {lm.label}
                      </span>
                    </div>
                    <div className="flex justify-between text-[#475569]"><span>Entradas previstas:</span><b>{brl(h.expected_inflow_brl)}</b></div>
                    <div className="flex justify-between text-[#475569]"><span>Entradas ajustadas ao risco:</span><b>{brl(h.risk_adjusted_inflow_brl)}</b></div>
                    <div className="flex justify-between text-[#475569]"><span>Saídas previstas:</span><b>{brl(h.expected_outflow_brl)}</b></div>
                    <div className="pt-2 border-t border-[#F1F5F9] flex justify-between font-extrabold text-[#0F172A]">
                      <span>Saldo projetado:</span>
                      <span className={h.net_projected_brl < 0 ? 'text-red-700' : 'text-emerald-700'}>{brl(h.net_projected_brl)}</span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
