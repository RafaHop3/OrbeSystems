import type { MetadataRoute } from 'next';

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: 'Orbe INHO — Sistema 100% na Nuvem',
    short_name: 'Orbe INHO',
    description:
      'Sistema de gestão empresarial, financeiro, cooperativismo, PDV e inteligência Orbe IA 100% na nuvem (sem instalar programas locais).',
    start_url: '/dashboard',
    scope: '/',
    display: 'standalone',
    background_color: '#F8FAFC',
    theme_color: '#9A6F0B',
    orientation: 'any',
    icons: [
      {
        src: '/icon-192.png',
        sizes: '192x192',
        type: 'image/png',
        purpose: 'any',
      },
      {
        src: '/icon-512.png',
        sizes: '512x512',
        type: 'image/png',
        purpose: 'any',
      },
      {
        src: '/icon.svg',
        sizes: 'any',
        type: 'image/svg+xml',
        purpose: 'any',
      },
    ],
  };
}
