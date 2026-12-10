import Link from 'next/link';
import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Política de Privacidade e LGPD | INHO ERP by Orbe Systems',
  description: 'Diretrizes de proteção de dados pessoais, isolamento Multi-Tenant UUID/RLS e conformidade com a Lei nº 13.709/2018 (LGPD).',
};

export default function InhoPrivacidadePage() {
  return (
    <main className="min-h-screen bg-[#F8FAFC] text-[#0F172A] px-6 py-16">
      <article className="max-w-3xl mx-auto bg-white border border-slate-200 rounded-3xl p-8 md:p-10 shadow-sm space-y-6 text-sm sm:text-base leading-relaxed">
        <Link href="/" className="text-[#8B6508] font-bold text-sm hover:underline">← Voltar ao Portal INHO</Link>
        <h1 className="text-3xl font-black tracking-tight">Política de Privacidade e Proteção de Dados (LGPD)</h1>
        <p className="text-slate-500 text-xs">
          Em conformidade com a Lei Geral de Proteção de Dados Pessoais (Lei nº 13.709/2018) e o Marco Civil da Internet (Lei nº 12.965/2014).
        </p>

        <section className="space-y-2">
          <h2 className="text-lg font-extrabold">1. Papel como Operadora e Isolamento Multi-Tenant</h2>
          <p>
            No ecossistema INHO ERP, a empresa ou cooperativa contratante atua como <strong>Controladora</strong> dos registros societários, financeiros e cadastrais inseridos em seu nó corporativo (<code>business_id</code>), enquanto a Orbe Systems atua como <strong>Operadora</strong> tecnológica, assegurando isolamento lateral estrito via PostgreSQL Row-Level Security (RLS RESTRICTIVE) e criptografia AES-256 MultiFernet em repouso.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-lg font-extrabold">2. Inteligência Artificial Segura e Scrubber LGPD</h2>
          <p>
            Toda interação com o assistente OrBrick-IA e o Orbe Core Brain passa por higienização determinística prévia (<em>PII Scrubber</em>), mascarando CPF, CNPJ, e-mails, telefones, contas bancárias e valores financeiros. É estritamente proibido o envio de dados pessoais identificáveis (PII) para treinamento em rotas externas gratuitas.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-lg font-extrabold">3. Direitos dos Titulares (Art. 18) e Encarregado DPO (Art. 41)</h2>
          <p>
            Solicitações de acesso, retificação, portabilidade ou eliminação podem ser registradas diretamente com a instituição contratante ou pelo nosso <Link href="/dpo" className="text-[#8B6508] font-bold underline">Canal Oficial do Encarregado (DPO)</Link> em <a href="mailto:dpo@orbesystems.com.br" className="text-[#8B6508] underline">dpo@orbesystems.com.br</a>.
          </p>
        </section>
      </article>
    </main>
  );
}
