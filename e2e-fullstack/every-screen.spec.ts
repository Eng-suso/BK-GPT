import { expect, test, type Page } from '@playwright/test';

/**
 * Ogni schermata, sul backend vero, si apre senza rompersi.
 *
 * Nasce da un giro a mano su tutte le pagine con frontend, backend e Postgres
 * accesi: il picker degli allegati chiedeva `GET /projects/` e
 * `GET /projects//sources` a ogni apertura della chat, e nessuna spec lo
 * vedeva, perche' le spec di `e2e/` rispondono a qualunque indirizzo. Qui il
 * backend e' quello vero e ogni pagina deve passare tre controlli:
 *
 * - nessun errore JavaScript (eccezione non gestita o `console.error`);
 * - nessuna risposta 5xx dal backend;
 * - nessuna chiamata API con un pezzo di indirizzo vuoto (`//` o `/` finale),
 *   cioe' un id che non c'era ancora.
 *
 * Le schede (`role=tab`) si cliccano una per una: cambiano vista senza
 * scrivere niente, quindi la prova resta ripetibile sullo stesso workspace.
 */

const PROJECT = '/projects/riorganizzazione-ciclo-passivo';
const PROCESS = `${PROJECT}/processes/ciclo-passivo`;

const SCREENS = [
  '/home',
  '/consultant',
  '/clients',
  '/clients/esaote-s-p-a',
  '/projects',
  PROJECT,
  PROCESS,
  `${PROJECT}/processes/approvazione-fatture`,
  `${PROCESS}/simulation`,
  `${PROCESS}/simulation/scenario`,
  `${PROCESS}/simulation/compare`,
  `${PROCESS}/handover`,
  `${PROCESS}/handover/dashboard`,
  '/models',
  '/archive',
  '/settings',
];

type Problems = string[];

function watch(page: Page, backend: string): Problems {
  const problems: Problems = [];
  page.on('pageerror', (error) => problems.push(`eccezione: ${error.message}`));
  page.on('console', (message) => {
    if (message.type() === 'error') problems.push(`console.error: ${message.text()}`);
  });
  page.on('request', (request) => {
    if (!request.url().startsWith(backend)) return;
    const path = new URL(request.url()).pathname;
    if (path.includes('//') || (path.length > 1 && path.endsWith('/'))) {
      problems.push(`id vuoto: ${request.method()} ${path}`);
    }
  });
  page.on('response', (response) => {
    if (response.url().startsWith(backend) && response.status() >= 500) {
      problems.push(`${response.status()}: ${response.request().method()} ${new URL(response.url()).pathname}`);
    }
  });
  return problems;
}

async function settle(page: Page) {
  await page.waitForLoadState('networkidle');
  // Le schermate pesanti arrivano a richiesta: non si guarda uno scheletro.
  await expect(page.locator('main [aria-busy="true"]')).toHaveCount(0);
}

const BACKEND = `http://127.0.0.1:${process.env.DELIR_E2E_BACKEND_PORT ?? 8010}`;

for (const screen of SCREENS) {
  test(`${screen} si apre e le sue schede funzionano`, async ({ page }) => {
    const problems = watch(page, BACKEND);

    await page.goto(screen);
    await settle(page);
    // Una rotta sbagliata qui sarebbe un falso verde: la pagina "non esiste"
    // si apre senza errori.
    await expect(page.getByText('Questa pagina non esiste')).toHaveCount(0);
    expect(problems, `all'apertura di ${screen}`).toEqual([]);

    const tabs = page.getByRole('tab').filter({ visible: true });
    const count = await tabs.count();
    for (let index = 0; index < count; index += 1) {
      const tab = tabs.nth(index);
      if (!(await tab.isVisible()) || !(await tab.isEnabled())) continue;
      const name = (await tab.textContent())?.trim() || `scheda ${index + 1}`;
      await tab.click();
      await settle(page);
      expect(problems, `dopo la scheda "${name}" di ${screen}`).toEqual([]);
    }
  });
}
