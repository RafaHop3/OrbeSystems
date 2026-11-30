import type { Metadata } from 'next';
import './globals.css';
import { AuthProvider } from '@/lib/AuthContext';

export const metadata: Metadata = {
  title: {
    default: 'Orbe INHO – Sistema 100% na Nuvem',
    template: '%s | Orbe INHO',
  },
  description:
    'Plataforma de gestão empresarial, financeiro, cooperativismo, PDV e IA própria 100% na nuvem (sem instalar programas locais).',
  manifest: '/manifest.webmanifest',
  keywords: ['INHO', 'Orbe Systems', 'gestão financeira', 'ERP na nuvem', 'OrBrick IA'],
  authors: [{ name: 'Orbe Systems' }],
  openGraph: {
    type: 'website',
    locale: 'pt_BR',
    siteName: 'Orbe INHO',
    title: 'Orbe INHO – Sistema 100% na Nuvem',
    description: 'Sistema de gestão financeira, cadastros e Orbe IA 100% na nuvem (sem instalar).',
  },
  twitter: {
    card: 'summary_large_image',
    title: 'Orbe INHO – Sistema 100% na Nuvem',
  },
  robots: { index: true, follow: true },
  metadataBase: new URL(process.env.NEXT_PUBLIC_BASE_URL || 'https://inho.orbesystems.com.br'),
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR" className="scroll-smooth" data-scroll-behavior="smooth" suppressHydrationWarning>
      <head>
        <link rel="icon" href="/favicon.ico" />
        <meta name="theme-color" content="#9A6F0B" />
      </head>
      <body className="bg-inho-black text-inho-text font-sans antialiased" suppressHydrationWarning>
        <AuthProvider>{children}</AuthProvider>
        <script
          dangerouslySetInnerHTML={{
            __html: `
              if (typeof window !== 'undefined' && 'serviceWorker' in navigator) {
                window.addEventListener('load', function () {
                  navigator.serviceWorker.register('/sw.js').catch(function () {});
                });
              }
            `,
          }}
        />
      </body>
    </html>
  );
}
