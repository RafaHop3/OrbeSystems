import Link from 'next/link';
import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Termos de Uso e Licenciamento SaaS | INHO ERP by Orbe Systems',
  description: 'Condições gerais de licenciamento 100% SaaS, governança de planos, limites operacionais e responsabilidades fiscais.',
};

export default function InhoTermosPage() {
  return (
    <main className="min-h-screen bg-[#F8FAFC] text-[#0F172A] px-6 py-16">
      <article className="max-w-3xl mx-auto bg-white border border-slate-200 rounded-3xl p-8 md:p-10 shadow-sm space-y-6 text-sm sm:text-base leading-relaxed">
        <Link href="/" className="text-[#8B6508] font-bold text-sm hover:underline">← Voltar ao Portal INHO</Link>
        <h1 className="text-3xl font-black tracking-tight">Termos de Uso e Licenciamento 100% SaaS</h1>
        <p className="text-slate-500 text-xs">
          Aplicável aos planos INHO Essencial, INHO Pro + OrBrick-IA, Enterprise &amp; Corporativo e Contratos Customizados.
        </p>

        <section className="space-y-2">
          <h2 className="text-lg font-extrabold">1. Escopo Estritamente SaaS (Software em Nuvem)</h2>
          <p>
            Todos os planos do INHO ERP referem-se exclusivamente ao licenciamento de software em nuvem. Equipamentos físicos como terminais Smart POS (ex.: BBPOS WisePOS E / Stripe Terminal), balanças, leitores de código de barras e impressoras não integram a mensalidade e devem ser adquiridos separadamente pelo contratante junto aos fabricantes ou provedores homologados.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-lg font-extrabold">2. Governança de Planos, Cotas e Alçada Dual-Control</h2>
          <p>
            Cada nó corporativo opera conforme o limite de operadores, módulos habilitados e franquia mensal de inferências de IA previstos no plano contratado. Operações financeiras sensíveis acima de R$ 5.000,00 permanecem protegidas por trava determinística de dupla aprovação (Dual-Control) e registro auditável SHA-256.
          </p>
        </section>

        <section className="space-y-2">
          <h2 className="text-lg font-extrabold">3. Emissão Fiscal e Integrações Bancárias</h2>
          <p>
            A emissão de NFS-e exige certificado digital válido da empresa contratante e compatibilidade com o webservice municipal. Conexões Open Finance operam mediante consentimento explícito e conectores/webhooks parceiros homologados.
          </p>
        </section>

        <div className="pt-4 flex flex-wrap gap-4 text-xs font-bold text-[#8B6508]">
          <Link href="/privacidade" className="hover:underline">Política de Privacidade</Link>
          <Link href="/dpo" className="hover:underline">Canal DPO (LGPD Art. 41)</Link>
        </div>
      </article>
    </main>
  );
}
