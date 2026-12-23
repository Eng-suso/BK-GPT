import { expect, test, type Page } from '@playwright/test';

import { BACKEND_PORT, CONSULTANT, OUTSIDER, SHARED_TOKEN, TENANT } from './supabase';

/**
 * Il login per persona, da cima a fondo: nessuna `page.route`, il token che il
 * backend verifica e' quello che Supabase ha firmato.
 */

const CLIENTE = 'Esaote S.p.A.';

async function signIn(page: Page, email: string, password: string) {
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Entra' }).click();
}

function supabaseSession(page: Page) {
  return page.evaluate(() => sessionStorage.getItem('delir:supabase-session'));
}

test.describe('Login Supabase', () => {
  test('senza sessione il workspace non viene nemmeno chiesto', async ({ page }) => {
    const workspaceCalls: string[] = [];
    page.on('request', (request) => {
      if (request.url().includes('/v1/workspace')) workspaceCalls.push(request.url());
    });

    await page.goto('/clients');

    await expect(page.getByLabel('Email')).toBeVisible();
    await expect(page.getByLabel('Token API')).toHaveCount(0);
    // Lo spazio di lavoro e' l'account: non si sceglie al login.
    await expect(page.getByLabel('Tenant')).toHaveCount(0);
    expect(workspaceCalls).toEqual([]);
  });

  test('una password sbagliata non apre niente', async ({ page }) => {
    await page.goto('/clients');
    await signIn(page, CONSULTANT.email, 'password-sbagliata-000');

    await expect(page.getByRole('alert')).toHaveText('Email o password non validi.');
    await expect(page.getByLabel('Email')).toBeVisible();
  });

  test('con le credenziali giuste la persona entra nel suo account', async ({ page }) => {
    const authorizations: string[] = [];
    page.on('request', (request) => {
      const value = request.headers().authorization;
      if (request.url().includes('/v1/workspace') && value) authorizations.push(value);
    });

    await page.goto('/clients');
    await signIn(page, CONSULTANT.email, CONSULTANT.password);

    await expect(page.getByRole('heading', { name: 'Clienti', level: 1 })).toBeVisible();
    // Il cliente seminato nello spazio condiviso non e' suo: non lo vede.
    await expect(page.getByText(CLIENTE)).toHaveCount(0);
    // Al backend arriva il JWT firmato da Supabase, non un token condiviso.
    expect(authorizations.length).toBeGreaterThan(0);
    expect(authorizations.every((value) => /^Bearer [\w-]+\.[\w-]+\.[\w-]+$/.test(value))).toBe(true);

    await page.getByRole('button', { name: /Spazio di lavoro/ }).click();
    // L'account si chiama con l'email della persona, non con il suo id tecnico.
    await expect(page.getByRole('menu').getByText(CONSULTANT.email)).toBeVisible();
    await expect(page.getByRole('menuitem', { name: 'Esci', exact: true })).toBeVisible();
    await expect(page.getByText('Accesso personale').first()).toBeVisible();

    // Niente in localStorage: la sessione vive solo in questa scheda.
    const local = await page.evaluate(() => JSON.stringify({ ...localStorage }));
    expect(local).not.toContain('access_token');
    expect(await supabaseSession(page)).not.toBeNull();
  });

  test('la sessione resta al reload e finisce con Esci', async ({ page }) => {
    await page.goto('/clients');
    await signIn(page, CONSULTANT.email, CONSULTANT.password);
    await expect(page.getByRole('heading', { name: 'Clienti', level: 1 })).toBeVisible();

    await page.reload();
    await expect(page.getByRole('heading', { name: 'Clienti', level: 1 })).toBeVisible();
    await expect(page.getByLabel('Email')).toHaveCount(0);

    await page.getByRole('button', { name: /Spazio di lavoro/ }).click();
    await page.getByRole('menuitem', { name: 'Esci', exact: true }).click();
    await expect(page.getByLabel('Email')).toBeVisible();
    expect(await supabaseSession(page)).toBeNull();
  });

  test('dopo Esci il token copiato non apre piu niente', async ({ page, request }) => {
    await page.goto('/clients');
    await signIn(page, CONSULTANT.email, CONSULTANT.password);
    await expect(page.getByRole('heading', { name: 'Clienti', level: 1 })).toBeVisible();
    const copied = JSON.parse((await supabaseSession(page)) ?? '{}') as { access_token: string };
    const me = () => request.get(`http://127.0.0.1:${BACKEND_PORT}/v1/auth/me`, {
      headers: { Authorization: `Bearer ${copied.access_token}` },
    });
    expect((await me()).status()).toBe(200);

    await page.getByRole('button', { name: /Spazio di lavoro/ }).click();
    await page.getByRole('menuitem', { name: 'Esci', exact: true }).click();
    await expect(page.getByLabel('Email')).toBeVisible();
    expect((await me()).status()).toBe(401);
  });

  test('uscire da tutti i dispositivi chiude anche gli altri', async ({ page, browser }) => {
    const other = await (await browser.newContext()).newPage();
    for (const device of [other, page]) {
      await device.goto('/clients');
      await signIn(device, CONSULTANT.email, CONSULTANT.password);
      await expect(device.getByRole('heading', { name: 'Clienti', level: 1 })).toBeVisible();
    }

    await page.getByRole('button', { name: /Spazio di lavoro/ }).click();
    await page.getByRole('menuitem', { name: 'Esci da tutti i dispositivi' }).click();
    await expect(page.getByLabel('Email')).toBeVisible();

    await other.reload();
    await expect(other.getByRole('status')).toContainText('La sessione è finita');
    await expect(other.getByLabel('Email')).toBeVisible();
    expect(await supabaseSession(other)).toBeNull();
    // E si rientra.
    await signIn(other, CONSULTANT.email, CONSULTANT.password);
    await expect(other.getByRole('heading', { name: 'Clienti', level: 1 })).toBeVisible();
    await other.context().close();
  });

  test('una persona fuori dalle email ammesse chiude la sessione appena aperta', async ({ page }) => {
    await page.goto('/clients');
    await signIn(page, OUTSIDER.email, OUTSIDER.password);

    await expect(page.getByRole('alert')).toContainText('non accetta il tuo account');
    await expect(page.getByLabel('Email')).toBeVisible();
    expect(await supabaseSession(page)).toBeNull();
  });

  test('il token condiviso del pilota non apre piu il backend', async ({ request }) => {
    const response = await request.get(`http://127.0.0.1:${BACKEND_PORT}/v1/auth/me`, {
      headers: { Authorization: `Bearer ${SHARED_TOKEN}`, 'X-DeliR-Tenant-ID': TENANT },
    });

    expect(response.status()).toBe(401);
  });
});
