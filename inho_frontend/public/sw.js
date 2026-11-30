// Orbe INHO — Service Worker Zero-Trust para Atalho PWA (100% SaaS em Nuvem / Network-Only)
// Garantia Anti-Vazamento Multi-Perfil (Gestor vs. Operador no mesmo navegador):
// 1. NUNCA utiliza Cache Storage (purga eventuais caches legados no activate).
// 2. NUNCA intercepta ou armazena rotas autenticadas (/dashboard/*, /admin/*), /api/*, /auth/* ou documentos HTML.

self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  const accept = req.headers.get('accept') || '';

  // Jamais intercepta chamadas de API, autenticação ou navegação HTML autenticada (/dashboard/*, /admin/*)
  if (
    req.mode === 'navigate' ||
    accept.includes('text/html') ||
    url.pathname.startsWith('/api/') ||
    url.pathname.includes('/auth/') ||
    url.pathname.startsWith('/dashboard') ||
    url.pathname.startsWith('/admin') ||
    url.pathname.startsWith('/login') ||
    url.pathname.startsWith('/bem-vindo') ||
    url.pathname.startsWith('/onboarding')
  ) {
    return;
  }

  // Network-only puro para ativos estáticos públicos (sem Cache Storage)
  event.respondWith(fetch(req));
});
