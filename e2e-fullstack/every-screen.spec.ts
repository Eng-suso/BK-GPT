import { expect, test, type Page } from '@playwright/test';

/**
 * Ogni schermata, sul backend vero, si apre senza rompersi.
 *
 * Nasce da un giro a mano su tutte le pagine con frontend, backend e Postgres
 * accesi: il picker degli allegati chiedeva `GET /projects/` e
 * `GET /projects//sources` a ogni apertura della chat, e nessuna spec lo
 * vedeva, perche' le spec di `e2e/` rispondono a qualunque indirizzo. Qui il
 * backend e' quello vero e ogni pagina deve:
 *
 * - mostrare il titolo del record seminato (non un "non trovato" pulito);
 * - non avere errori JavaScript (eccezione non gestita o `console.error`);
 * - non ricevere 5xx dal backend;
 * - non chiamare API con un pezzo di indirizzo vuoto (`//` o `/` finale),
 *   cioe' con un id che non c'era ancora;
 * - non mostrare chiavi di traduzione al posto del testo.
 *
 * Le schede (`role=tab`) si visitano tutte per nome, anche quelle che
 * compaiono solo dopo un clic: cambiano vista senza scrivere niente, quindi la
 * prova resta ripetibile sullo stesso workspace.
 */

const PROJECT = '/projects/riorganizzazione-ciclo-passivo';
const PROCESS = `${PROJECT}/processes/ciclo-passivo`;

// Cosa compare solo se la pagina e' arrivata davvero: di norma il titolo del
// record seminato.
type Anchor = [path: string, name: string, role?: 'heading' | 'textbox'];
const SCREENS: Anchor[] = [
  ['/home', 'Home'],
  // Il titolo e' quello dell'ultima conversazione aperta (la spec della chat
  // ne crea una prima di questa): la chat si riconosce dal compositore.
  ['/consultant', 'Scrivi un messaggio…', 'textbox'],
  ['/clients', 'Clienti'],
  ['/clients/esaote-s-p-a', 'Esaote S.p.A.'],
  ['/projects', 'Progetti'],
  [PROJECT, 'Riorganizzazione ciclo passivo'],
  [PROCESS, 'Ciclo passivo'],
  [`${PROJECT}/processes/approvazione-fatture`, 'Approvazione fatture'],
  [`${PROCESS}/simulation`, 'Studio di simulazione'],
  [`${PROCESS}/simulation/scenario`, 'Configura scenario'],
  [`${PROCESS}/simulation/compare`, 'Confronto'],
  [`${PROCESS}/handover`, 'Pronto per la consegna?'],
  [`${PROCESS}/handover/dashboard`, 'Come funziona il processo'],
  ['/models', 'Modelli'],
  ['/archive', 'Archivio'],
  ['/settings', 'Impostazioni'],
];

// `simulation.unified.tool.null`: una chiave i18n con almeno tre pezzi.
const RAW_KEY = /^[a-z][a-zA-Z]*(\.[a-zA-Z0-9]+){2,}$/;

const BACKEND = `http://127.0.0.1:${process.env.DELIR_E2E_BACKEND_PORT ?? 8010}`;

/** Il percorso di una chiamata al backend, `null` per tutto il resto. */
function backendPath(url: string): string | null {
  return url.startsWith(BACKEND) ? new URL(url).pathname : null;
}

function watch(page: Page): string[] {
  const problems: string[] = [];
  page.on('pageerror', (error) => problems.push(`eccezione: ${error.message}`));
  page.on('console', (message) => {
    if (message.type() === 'error') problems.push(`console.error: ${message.text()}`);
  });
  page.on('request', (request) => {
    const path = backendPath(request.url());
    if (path && (path.includes('//') || (path.length > 1 && path.endsWith('/')))) {
      problems.push(`id vuoto: ${request.method()} ${path}`);
    }
  });
  page.on('response', (response) => {
    const path = backendPath(response.url());
    if (path && response.status() >= 500) {
      problems.push(`${response.status()}: ${response.request().method()} ${path}`);
    }
  });
  return problems;
}

async function rawKeys(page: Page): Promise<string[]> {
  return page.evaluate((source) => {
    const pattern = new RegExp(source);
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const found: string[] = [];
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const text = node.textContent?.trim() ?? '';
      if (pattern.test(text)) found.push(text);
    }
    return found;
  }, RAW_KEY.source);
}

async function check(page: Page, problems: string[], where: string) {
  await page.waitForLoadState('networkidle');
  // Le schermate pesanti arrivano a richiesta: non si guarda uno scheletro.
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0);
  expect(problems, where).toEqual([]);
  expect(await rawKeys(page), `chiavi di traduzione ${where}`).toEqual([]);
}

// La prossima scheda visibile non ancora visitata, riconosciuta dal testo che
// si legge (`innerText`, non il nome accessibile che puo' avere un'etichetta
// corta nascosta in piu').
async function nextTab(page: Page, visited: Set<string>) {
  const tabs = page.getByRole('tab');
  // Un solo giro nel browser per leggerle tutte; '' = nascosta o disattivata.
  const labels = await tabs.evaluateAll((elements) =>
    elements.map((element) => {
      const shown = element.getClientRects().length > 0 && getComputedStyle(element).visibility !== 'hidden';
      const off = element.hasAttribute('disabled') || element.getAttribute('aria-disabled') === 'true';
      return shown && !off ? (element as HTMLElement).innerText.trim() : '';
    }),
  );
  const index = labels.findIndex((label) => label && !visited.has(label));
  return index < 0 ? null : { tab: tabs.nth(index), label: labels[index] };
}

for (const [path, name, role = 'heading'] of SCREENS) {
  test(`${path} si apre e le sue schede funzionano`, async ({ page }) => {
    const problems = watch(page);

    await page.goto(path);
    await expect(page.getByRole(role, { name, exact: true }).first()).toBeVisible();
    await check(page, problems, `all'apertura di ${path}`);

    // Per nome e non per posizione: una scheda puo' farne comparire altre
    // (la Review del processo ha le sue), e vanno visitate anche quelle.
    const visited = new Set<string>();
    let next;
    while ((next = await nextTab(page, visited))) {
      visited.add(next.label);
      await next.tab.click();
      await check(page, problems, `dopo la scheda "${next.label}" di ${path}`);
    }
  });
}
