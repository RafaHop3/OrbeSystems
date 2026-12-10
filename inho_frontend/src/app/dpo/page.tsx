import Link from 'next/link';
import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Canal DPO (Encarregado LGPD Art. 41) | INHO ERP by Orbe Systems',
  description: 'Canal oficial do Encarregado pelo Tratamento de Dados Pessoais nos termos do Art. 41 da LGPD.',
};

export default function InhoDpoPage() {
  return (
    <main className="min-h-screen bg-[#F8FAFC] text-[#0F172A] px-6 py-16" data-testid="inho-dpo-page">
      <article className="max-w-3xl mx-auto bg-white border border-slate-200 rounded-3xl p-8 md:p-10 shadow-sm space-y-6 text-sm sm:text-base leading-relaxed">
        <Link href="/" className="text-[#8B6508] font-bold text-sm hover:underline">← Voltar ao Portal INHO</Link>
        <h1 className="text-3xl font-black tracking-tight">Canal do Encarregado de Proteção de Dados (DPO — Art. 41 LGPD)</h1>
        <p className="text-slate-500 text-xs">
          Canal público e permanente para atendimento aos titulares de dados pessoais e comunicações da Autoridade Nacional de Proteção de Dados (ANPD).
        </p>

        <div className="p-5 rounded-2xl bg-amber-50/70 border border-amber-200 space-y-2">
          <p><strong>Responsável / Coordenação DPO:</strong> Governança &amp; Segurança da Informação — Orbe Systems (Rafael Machado)</p>
          <p>
            <strong>Canal Direto por E-mail:</strong>{' '}
            <a href="mailto:dpo@orbesystems.com.br" className="font-mono font-bold text-[#8B6508] underline">
              dpo@orbesystems.com.br
            </a>
          </p>
          <p>
            <strong>Suporte Institucional:</strong>{' '}
            <a href="mailto:contato@orbesystems.com.br" className="font-mono text-slate-700 underline">
              contato@orbesystems.com.br
            </a>
          </p>
        </div>

        <section className="space-y-2">
          <h2 className="text-lg font-extrabold">Exercício de Direitos (Art. 18 da Lei nº 13.709/2018)</h2>
          <p>
            Titulares vinculados a empresas e cooperativas usuárias do INHO ERP podem requisitar confirmação de tratamento, correção cadastral, anonimização ou eliminação de dados desnecessários mediante validação de identidade junto à controladora ou por este canal.
          </p>
        </section>

        <div className="pt-4 flex flex-wrap gap-4 text-xs font-bold text-[#8B6508]">
          <Link href="/privacidade" className="hover:underline">Política de Privacidade</Link>
          <Link href="/termos" className="hover:underline">Termos de Uso</Link>
        </div>
      </article>
    </main>
  );
}
