import { test, expect } from '@playwright/test';

const MOCK_JWT = [
  Buffer.from(JSON.stringify({ alg: 'HS256', typ: 'JWT' })).toString('base64url'),
  Buffer.from(
    JSON.stringify({
      sub: '00000000-0000-0000-0000-000000000001',
      email: 'rafael@orbesystems.com.br',
      role: 'admin',
      exp: 1999999999,
    })
  ).toString('base64url'),
  'mocksignature',
].join('.');

test.describe('OrbeJobs — Redirecionamento Oficial INHO -> Portal Orbe Systems & SEC-01', () => {
  test('E2E-ORBEJOBS-01: /dashboard/orbejobs redireciona com segurança para orbesystems.com.br/orbejobs sem vazamento de marcas', async ({ page }) => {
    let redirectedToPortal = false;

    await page.route('**/api/v1/auth/refresh', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ access_token: MOCK_JWT, token_type: 'bearer' }),
      })
    );

    await page.route('**/api/v1/users/me', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: '00000000-0000-0000-0000-000000000001',
          email: 'rafael@orbesystems.com.br',
          full_name: 'Rafael Machado',
          role: 'admin',
          business_id: 'biz-01',
        }),
      })
    );

    await page.route('https://www.orbesystems.com.br/orbejobs**', (route) => {
      redirectedToPortal = true;
      return route.fulfill({
        status: 200,
        contentType: 'text/html; charset=utf-8',
        body: '<!doctype html><html><body><h1>OrbeJobs Official Portal</h1></body></html>',
      });
    });

    await page.goto('/login', { waitUntil: 'domcontentloaded' });
    await page.evaluate((tok) => {
      localStorage.setItem('token', tok);
      localStorage.setItem('inho_access_token', tok);
      localStorage.setItem('@inho:biz', 'biz-01');
    }, MOCK_JWT);

    await page.goto('/dashboard/orbejobs', { waitUntil: 'networkidle' });
    await expect.poll(() => redirectedToPortal || page.url().includes('orbesystems.com.br/orbejobs')).toBeTruthy();

    const html = (await page.content()).toLowerCase();
    expect(html).not.toContain('google gemini');
    expect(html).not.toContain('gemini 1.5 flash');
  });
});
