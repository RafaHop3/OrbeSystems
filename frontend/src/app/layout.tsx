import type { Metadata } from 'next';
import './globals.css';
import "@/shaders/threeui.css";
import AnalyticsTracker from '@/components/AnalyticsTracker';
import dynamic from 'next/dynamic';

const MouseAtomTrail = dynamic(() => import('@/components/MouseAtomTrail'), { ssr: false });
import LgpdBanner from '@/components/LgpdBanner';
import WhatsappButton from '@/components/WhatsappButton';

const OrbeAssistant = dynamic(() => import('@/components/OrbeAssistant'), { ssr: false });

export const metadata: Metadata = {
  metadataBase: new URL('https://orbesystems.com.br'),
  title: 'INHO ERP | Sistema de Gestão SaaS, Integração PDV para Smart POS, Nota Fiscal & Cobrança WhatsApp | Orbe Systems',
  description:
    'Aumente a eficiência da sua empresa e elimine o trabalho manual com o INHO ERP (100% SaaS em nuvem). Frente de Caixa (PDV) com integração via software para Stripe Terminal (Smart POS — hardware adquirido à parte), Emissão de Nota Fiscal (NFS-e), Balança pesável EAN-13, Régua de Cobrança Automática via WhatsApp com PIX e Orbe Assistant AI com Execução Assistida (Alt+A).',
  keywords: [
    'sistema erp para empresas',
    'software de gestao empresarial saas',
    'pdv frente de caixa integracao smart pos',
    'integracao stripe terminal pdv',
    'emissor de nota fiscal integrado',
    'emissao de nfse municipal',
    'sistema para supermercados e mercados',
    'sistema para comercio e varejo',
    'cobranca automatica whatsapp com pix',
    'como diminuir inadimplencia',
    'fechamento de caixa com inteligencia artificial',
    'balanca pesavel ean 13 plu',
    'orbe ai',
    'inho erp',
    'sistema para cooperativas agropecuarias',
    'open finance empresas conciliacao',
    'alçada dual control financeiro',
    'orbe systems'
  ],
  icons: {
    icon: '/favicon.ico',
  },
  openGraph: {
    title: 'INHO ERP | Gestão Empresarial 100% SaaS com IA e Automação Operacional',
    description: 'Automatize sua empresa com software em nuvem: PDV integrado a leitores Stripe Terminal (Smart POS), NFS-e, Cobrança Automática no WhatsApp com PIX e Orbe Assistant AI (RBAC).',
    url: 'https://orbesystems.com.br',
    siteName: 'Orbe Systems',
    type: 'website',
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const jsonLd = {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "SoftwareApplication",
        "name": "INHO ERP",
        "applicationCategory": "BusinessApplication",
        "operatingSystem": "Web, Cloud (100% SaaS)",
        "offers": [
          {
            "@type": "Offer",
            "price": "290.00",
            "priceCurrency": "BRL",
            "name": "INHO Essencial",
            "url": "https://orbesystems.com.br/assinar"
          },
          {
            "@type": "Offer",
            "price": "590.00",
            "priceCurrency": "BRL",
            "name": "INHO Pro + OrBrick-IA",
            "url": "https://orbesystems.com.br/assinar"
          },
          {
            "@type": "Offer",
            "price": "990.00",
            "priceCurrency": "BRL",
            "name": "Enterprise & Corporativo",
            "url": "https://orbesystems.com.br/assinar"
          }
        ],
        "description": "Sistema ERP 100% SaaS para comércios, mercados e cooperativas com PDV compatível via software com leitores Stripe Terminal (Smart POS — equipamento adquirido separadamente), módulo de NFS-e, Cobrança Automática via WhatsApp e Orbe Assistant AI com Execução Assistida respeitando RBAC."
      },
      {
        "@type": "Organization",
        "name": "The Orbe Systems",
        "url": "https://orbesystems.com.br",
        "logo": "https://orbesystems.com.br/favicon.ico",
        "contactPoint": {
          "@type": "ContactPoint",
          "telephone": "+55-51-98159-8760",
          "contactType": "customer service",
          "availableLanguage": "Portuguese"
        }
      }
    ]
  };

  return (
    <html lang="pt-BR">
      <head>
        <link rel="dns-prefetch" href="https://api.orbesystems.com.br" />
        <link rel="dns-prefetch" href="https://inho-api.orbesystems.com.br" />
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
        />
      </head>
      <body className="bg-[#050508] text-white antialiased selection:bg-purple-500 selection:text-white">
        <AnalyticsTracker />
        <MouseAtomTrail />
        <LgpdBanner />
        {children}
        <WhatsappButton />
        <OrbeAssistant />
      </body>
    </html>
  );
}
