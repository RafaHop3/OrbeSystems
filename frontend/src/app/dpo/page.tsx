import Link from 'next/link';
import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Canal do Encarregado de Proteção de Dados (DPO — Art. 41 LGPD) | Orbe Systems',
  description: 'Canal oficial de atendimento aos titulares de dados e à ANPD nos termos do Art. 41 da Lei nº 13.709/2018 (LGPD).',
};

export default function DpoPage() {
  return (
    <main className="min-h-screen bg-[#030305] text-slate-200 px-6 py-24" data-testid="dpo-lgpd-page">
      <article className="max-w-3xl mx-auto space-y-6 leading-relaxed text-sm sm:text-base">
        <Link href="/" className="text-neon-cyan text-sm hover:underline">← Voltar ao início</Link>
        <h1 className="text-3xl font-bold text-white">Canal do Encarregado pelo Tratamento de Dados Pessoais (DPO — Art. 41 LGPD)</h1>
        <p className="text-slate-400 text-xs">
          Publicação oficial em estrita conformidade com o Art. 41, § 1º da Lei Geral de Proteção de Dados Pessoais (Lei nº 13.709/2018).
        </p>

        <section className="p-5 rounded-xl border border-cyan-500/30 bg-cyan-500/5 space-y-2">
          <h2 className="text-lg font-semibold text-white">Identificação e Contato Direto do Encarregado (DPO)</h2>
          <p><strong>Organização Responsável:</strong> Orbe Systems &amp; Ecossistema INHO ERP</p>
          <p><strong>Coordenação / Encarregado (DPO):</strong> Governança &amp; Proteção de Dados Orbe Systems (Coord. Rafael Machado)</p>
          <p>
            <strong>E-mail Oficial DPO / ANPD:</strong>{' '}
            <a className="text-neon-cyan hover:underline font-mono" href="mailto:dpo@orbesystems.com.br">
              dpo@orbesystems.com.br
            </a>{' '}
            (alternativo:{' '}
            <a className="text-neon-cyan hover:underline font-mono" href="mailto:contato@orbesystems.com.br">
              contato@orbesystems.com.br
            </a>)
          </p>
          <p><strong>Prazo Legal de Resposta (Art. 18 e Art. 19 LGPD):</strong> Confirmação imediata em formato simplificado ou declaração completa em até 15 (quinze) dias.</p>
        </section>

        <section className="space-y-2">
          <h2 className="text-xl font-semibold text-white">1. Direitos dos Titulares Atendidos neste Canal (Art. 18 LGPD)</h2>
          <ul className="list-disc pl-6 space-y-1">
            <li>Confirmação da existência de tratamento e acesso integral aos dados pessoais;</li>
            <li>Correção de dados incompletos, inexatos ou desatualizados;</li>
            <li>Anonimização, bloqueio, portabilidade ou eliminação de dados desnecessários (Direito ao Esquecimento);</li>
            <li>Revogação de consentimento e revisão de decisões automatizadas.</li>
          </ul>
        </section>

        <section className="space-y-2">
          <h2 className="text-xl font-semibold text-white">2. Governança de Inteligência Artificial e Anonimização Determinística</h2>
          <p>
            O ecossistema Orbe Systems &amp; INHO ERP opera com arquitetura <strong>Hub-and-Spoke</strong> e camada determinística de higienização de dados (<em>LGPD PII Scrubber</em>). Dados pessoais identificáveis (CPF, CNPJ, contas bancárias, chaves PIX e atas societárias) são isolados por <code>business_id</code> sob PostgreSQL Row-Level Security (RLS) e criptografia AES-256 MultiFernet, sendo proibido o envio de PII bruta a rotas gratuitas externas de treinamento.
          </p>
        </section>

        <div className="pt-4 flex flex-wrap gap-4 text-xs">
          <Link href="/privacidade" className="text-neon-cyan hover:underline">Política de Privacidade</Link>
          <Link href="/termos" className="text-neon-cyan hover:underline">Termos de Uso</Link>
          <Link href="/remover-dados" className="text-neon-cyan hover:underline">Solicitação Automatizada de Remoção</Link>
        </div>
      </article>
    </main>
  );
}
