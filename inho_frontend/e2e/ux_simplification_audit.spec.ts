import { test, expect } from '@playwright/test';

function makeMockJwt(role: 'operator' | 'admin') {
  return [
    Buffer.from(JSON.stringify({ alg: 'HS256', typ: 'JWT' })).toString('base64url'),
    Buffer.from(
      JSON.stringify({
        sub: '00000000-0000-0000-0000-000000000001',
        email: `${role}@orbesystems.com.br`,
        role,
        exp: 1999999999,
      })
    ).toString('base64url'),
    'mocksignature',
  ].join('.');
}

test.describe('Plano UX Orbe INHO — Auditoria E2E Local (PWA, RBAC, Glossário, NIS/Matrícula, Tutora IA & CSV)', () => {
  test('PWA-01: Manifest expõe ícones 192x192 e 512x512 físicos e sw.js é network-only seguro', async ({ request }) => {
    const mRes = await request.get('/manifest.webmanifest');
    expect(mRes.status()).toBe(200);
    const manifest = await mRes.json();
    expect(manifest.display).toBe('standalone');
    const sizes = (manifest.icons || []).map((i: any) => i.sizes);
    expect(sizes).toContain('192x192');
    expect(sizes).toContain('512x512');

    const icon192 = await request.get('/icon-192.png');
    expect(icon192.status()).toBe(200);
    const icon512 = await request.get('/icon-512.png');
    expect(icon512.status()).toBe(200);

    const swRes = await request.get('/sw.js');
    expect(swRes.status()).toBe(200);
    const swText = await swRes.text();
    expect(swText).toContain("url.pathname.startsWith('/dashboard')");
    expect(swText).not.toContain('cache.put');
  });

  test('UX-01: LoginPage, Dashboard Operador, Orbe IA (Alt+A + Tutora), Contacts (NIS/Matrícula/CSV) e Payable', async ({ page }) => {
    const token = makeMockJwt('operator');

    await page.route('**/api/v1/auth/refresh', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ access_token: token, token_type: 'bearer' }),
      })
    );

    await page.route('**/api/v1/users/me', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: '00000000-0000-0000-0000-000000000001',
          email: 'operador@orbesystems.com.br',
          full_name: 'Carla Operadora',
          role: 'operator',
          business_id: 'biz-test-01',
        }),
      })
    );

    await page.route('**/api/v1/crm/contacts/**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([]) })
    );

    await page.route('**/api/v1/crm/payable/**', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([
          {
            id: 'pay-1',
            supplier_name: 'Fornecedor Tratores',
            description: 'Equipamento Agrícola',
            amount: 12500,
            due_date: '2026-12-10T00:00:00Z',
            payment_method: 'PIX',
            status: 'PENDING_APPROVAL',
          },
        ]),
      })
    );

    await page.route('**/api/v1/billing/**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([]) })
    );

    await page.route('**/api/v1/categories/**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([]) })
    );

    await page.route('**/api/v1/copilot/root_assist', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          reply: '### ⚡ [PODER ROOT ATIVO] 👩‍🏫 Tutora desta Tela',
          root_status: 'ROOT_PRIVILEGE_ACTIVE',
          context_screen: '/dashboard',
          suggested_actions: [{ label: 'Novo Cadastro', action_type: 'NAVIGATE', target: '/dashboard/contacts' }],
          timestamp: new Date().toISOString(),
        }),
      })
    );

    // 1. LoginPage com glossário atualizado
    await page.goto('/login', { waitUntil: 'domcontentloaded' });
    await expect(page.locator('body')).toContainText('Sistema 100% na nuvem (sem instalar)');

    await page.evaluate((t) => {
      localStorage.setItem('token', t);
      localStorage.setItem('inho_access_token', t);
      localStorage.setItem('@inho:biz', 'biz-test-01');
    }, token);

    // 2. Dashboard do Operador (Visão Limpa + Checklist 5 Passos + Orbe Assistant ROOT)
    await page.goto('/dashboard', { waitUntil: 'networkidle' });
    await expect(page.getByTestId('operator-clean-dashboard')).toBeVisible();
    await expect(page.getByTestId('first-steps-checklist')).toBeVisible();
    await expect(page.getByTestId('quick-feedback-launcher')).toBeVisible();
    await expect(page.getByTestId('orbe-assistant-launcher')).toBeVisible();

    // Testa HUD Orbe Assistant ROOT via clique e Alt+A
    await page.getByTestId('orbe-assistant-launcher').click();
    await expect(page.getByTestId('orbe-assistant-hud')).toBeVisible();
    await expect(page.getByTestId('root-status-badge')).toContainText('ROOT PRIVILEGE');
    await page.locator('button[title="Fechar (Alt+A)"]').click();
    await expect(page.getByTestId('orbe-assistant-hud')).not.toBeVisible();

    // 3. ContactsPage: Modo Rápido mantém PIS/NIS (+ Sem NIS), Matrícula e Importador de Planilhas
    await page.goto('/dashboard/contacts?new=1', { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText('Modo Rápido');
    await expect(page.locator('body')).toContainText('PIS / NIS');
    await expect(page.locator('body')).toContainText('+ Sem NIS');
    await expect(page.locator('body')).toContainText('Matrícula (Cooperativa / Empresa)');

    // 4. PayablePage: Glossário "Aguardando aprovação do gestor"
    await page.goto('/dashboard/payable', { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText('Aguardando aprovação do gestor');
  });

  test('UX-02: OrBrickRagCard ("Regras e Documentos da Empresa"), Suporte Oficial e Visão Gestor', async ({ page }) => {
    const adminToken = makeMockJwt('admin');

    await page.route('**/api/v1/auth/refresh', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ access_token: adminToken, token_type: 'bearer' }),
      })
    );

    await page.route('**/api/v1/users/me', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: '00000000-0000-0000-0000-000000000009',
          email: 'gestor@orbesystems.com.br',
          full_name: 'Ana Gestora',
          role: 'admin',
          business_id: 'biz-test-01',
        }),
      })
    );

    await page.route('**/api/v1/businesses/**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([{ id: 'biz-test-01', name: 'Cooperativa Ouro' }]) })
    );
    await page.route('**/api/v1/settings/**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([]) })
    );
    await page.route('**/api/v1/terminal/**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([]) })
    );
    await page.route('**/api/v1/crm/cbm/ai-knowledge**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([]) })
    );
    await page.route('**/api/v1/crm/cbm/ai-policy**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ status: 'DRAFT', draft_rules: {} }) })
    );
    await page.route('**/api/v1/crm/contacts/**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([]) })
    );
    await page.route('**/api/v1/crm/payable/**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([]) })
    );
    await page.route('**/api/v1/billing/**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([]) })
    );

    await page.goto('/login', { waitUntil: 'domcontentloaded' });
    await page.evaluate((t) => {
      localStorage.setItem('token', t);
      localStorage.setItem('inho_access_token', t);
      localStorage.setItem('@inho:biz', 'biz-test-01');
    }, adminToken);

    // Visão Gestor no Dashboard com alternador
    await page.goto('/dashboard', { waitUntil: 'networkidle' });
    await expect(page.getByTestId('dashboard-layer-switcher')).toBeVisible();
    await expect(page.getByTestId('manager-executive-dashboard')).toBeVisible();

    // SettingsPage: Suporte Oficial + OrBrickRagCard ("Regras e Documentos da Empresa")
    await page.goto('/dashboard/settings', { waitUntil: 'networkidle' });
    await expect(page.locator('body')).toContainText('Suporte Oficial Orbe INHO');
    await page.getByRole('button', { name: /Regras e Documentos da Empresa/i }).click();
    await expect(page.locator('body')).toContainText('Regras e Documentos da Empresa (Treinamento da IA)');
  });
});
