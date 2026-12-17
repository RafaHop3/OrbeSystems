'use client';

import React, { Suspense } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Clock, ShieldCheck, ArrowRight } from 'lucide-react';

function RetornoContent() {
  const sp = useSearchParams();
  const orderNsu = sp.get('order_nsu') || '';
  const txNsu = sp.get('transaction_nsu') || '';
  const capture = sp.get('capture_method') || '';

  return (
    <div className="min-h-screen bg-[#F8FAFC] flex items-center justify-center p-6" data-testid="payment-return-page">
      <div className="max-w-md w-full bg-white rounded-3xl border border-[#E2E8F0] shadow-sm p-7 space-y-4 text-center">
        <div className="w-12 h-12 rounded-2xl bg-amber-50 border border-amber-200 flex items-center justify-center mx-auto text-[#8B6508]">
          <Clock size={24} />
        </div>
        <h1 className="text-xl font-black text-[#0F172A]">Pagamento em confirmação</h1>
        <p className="text-xs text-[#475569] leading-relaxed">
          Recebemos o retorno do checkout. O servidor do INHO confirma a liquidação diretamente junto à operadora antes de baixar a fatura e emitir o comprovante.
        </p>
        {(orderNsu || txNsu) && (
          <div className="rounded-2xl bg-[#F8FAFC] border border-[#E2E8F0] p-3 text-[11px] text-left font-mono text-[#334155] space-y-1">
            {orderNsu && <div>Pedido: <b>{orderNsu}</b></div>}
            {txNsu && <div>Transação: <b>{txNsu}</b></div>}
            {capture && <div>Meio: <b>{capture}</b></div>}
          </div>
        )}
        <div className="flex items-center justify-center gap-1.5 text-[11px] text-emerald-800 font-semibold">
          <ShieldCheck size={14} /> Verificação automática servidor-a-servidor
        </div>
        <Link
          href="/dashboard/billing"
          className="inline-flex items-center justify-center gap-1.5 w-full py-2.5 rounded-xl bg-[#0F172A] text-white text-xs font-extrabold"
        >
          Voltar para Cobranças <ArrowRight size={14} />
        </Link>
      </div>
    </div>
  );
}

export default function PagamentoRetornoPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-[#F8FAFC]" />}>
      <RetornoContent />
    </Suspense>
  );
}
