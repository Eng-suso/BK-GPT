import { expect, test, type Page, type Route } from "@playwright/test";

import { primaryNav } from "./fixtures/primaryNav";

/**
 * Chiudere un incarico, riaprirlo, eliminarlo.
 *
 * Il backend e' finto ma tiene lo stato come quello vero: archiviare toglie il
 * cliente dall'elenco operativo e lo fa comparire in Archivio, ripristinare lo
 * riporta indietro, eliminare lo perde. Senza stato, i test non direbbero
 * niente sul fatto che le due liste siano davvero due facce dello stesso record.
 */

const API = "http://127.0.0.1:8000";

type ClientRow = {
  id: string;
  name: string;
  sector: string;
  status: string;
  projects: number;
  next_activity: string;
  owner: string;
  contact: string;
  processes: string[];
  documents: string[];
  archived_at: string | null;
  archive_reason: string | null;
};

function client(overrides: Partial<ClientRow> = {}): ClientRow {
  return {
    id: "esaote",
    name: "Esaote",
    sector: "Medicale",
    status: "Attivo",
    projects: 2,
    next_activity: "Validare l'AS-IS",
    owner: "Marco Bianchi",
    contact: "laura@esaote.example",
    processes: [],
    documents: [],
    archived_at: null,
    archive_reason: null,
    ...overrides,
  };
}

async function fixture(page: Page) {
  const state = { clients: [client()], deleted: [] as string[] };

  await page.addInitScript(() =>
    Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" }),
  );

  await page.route(`${API}/**`, async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();

    if (path === "/v1/workspace/clients" && method === "GET") {
      return route.fulfill({
        json: state.clients.filter((row) => row.archived_at === null),
      });
    }

    if (path === "/v1/workspace/archive" && method === "GET") {
      return route.fulfill({
        json: {
          clients: state.clients.filter((row) => row.archived_at !== null),
          projects: [],
          processes: [],
        },
      });
    }

    const impact = path.match(/^\/v1\/workspace\/clients\/([^/]+)\/impact$/);
    if (impact && method === "GET") {
      return route.fulfill({
        json: {
          id: impact[1],
          name: "Esaote",
          projects: 2,
          processes: 3,
          sources: 4,
          decisions: 1,
        },
      });
    }

    const archive = path.match(/^\/v1\/workspace\/clients\/([^/]+)\/archive$/);
    if (archive && method === "POST") {
      const body = request.postDataJSON() as { reason: string | null };
      const row = state.clients.find((item) => item.id === archive[1])!;
      row.archived_at = "2026-09-07T10:00:00Z";
      row.archive_reason = body.reason;
      return route.fulfill({ json: row });
    }

    const restore = path.match(/^\/v1\/workspace\/clients\/([^/]+)\/restore$/);
    if (restore && method === "POST") {
      const row = state.clients.find((item) => item.id === restore[1])!;
      row.archived_at = null;
      row.archive_reason = null;
      return route.fulfill({ json: row });
    }

    const remove = path.match(/^\/v1\/workspace\/clients\/([^/]+)$/);
    if (remove && method === "DELETE") {
      state.clients = state.clients.filter((item) => item.id !== remove[1]);
      state.deleted.push(remove[1]);
      return route.fulfill({
        json: {
          id: remove[1],
          name: "Esaote",
          projects: 2,
          processes: 3,
          sources: 4,
          decisions: 1,
        },
      });
    }

    if (path === "/v1/workspace/projects") return route.fulfill({ json: [] });

    return route.fulfill({ status: 200, json: null });
  });

  return state;
}

async function openRowMenu(page: Page, name: string) {
  await page.getByRole("button", { name: `Altre azioni: ${name}` }).click();
}

type ProcessRow = {
  id: string;
  project_id: string;
  bpmn_model_id: string;
  name: string;
  stage: string;
  status: string;
  owner: string;
  readiness: number;
  archived_at: string | null;
  archive_reason: string | null;
};

/**
 * Un progetto con due processi aperti, servito dalla scheda di dettaglio.
 *
 * Come il fixture cliente, tiene stato: archiviare un processo lo toglie da
 * `process_items`, che e' esattamente cio' che fa il backend vero
 * (`workspace_database` filtra gli `archived_at` non nulli).
 */
function projectRow(id: string, processes: ProcessRow[]) {
  return {
    id,
    client_id: "esaote",
    client: "Esaote",
    name: id === "p-1" ? "Mappatura acquisti" : "Ciclo vendite",
    objective: "Ricostruire l'AS-IS",
    phase: "Discovery",
    status: "In corso",
    progress: 30,
    processes: id === "p-1" ? processes.length : 0,
    next_step: "Interviste Operations",
    milestones: [],
    open_issues: [],
    deliverables: [],
    archived_at: null,
    archive_reason: null,
    process_items: id === "p-1" ? processes : [],
  };
}

async function projectFixture(page: Page) {
  const state = {
    processes: [
      {
        id: "acquisti",
        project_id: "p-1",
        bpmn_model_id: "bm-1",
        name: "Ciclo passivo",
        stage: "Discovery",
        status: "Bozza",
        owner: "Marco Bianchi",
        readiness: 20,
        archived_at: null,
        archive_reason: null,
      },
      {
        id: "vendite",
        project_id: "p-1",
        bpmn_model_id: "bm-2",
        name: "Ordine a incasso",
        stage: "Discovery",
        status: "Bozza",
        owner: "Marco Bianchi",
        readiness: 10,
        archived_at: null,
        archive_reason: null,
      },
    ] as ProcessRow[],
    projects: ["p-1", "p-2"],
    archived: [] as { id: string; reason: string | null }[],
    deleted: [] as string[],
  };

  await page.addInitScript(() =>
    Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" }),
  );

  await page.route(`${API}/**`, async (route: Route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    const open = state.processes.filter((row) => row.archived_at === null);

    if (path === "/v1/workspace/projects" && method === "GET") {
      return route.fulfill({
        json: state.projects.map((id) => projectRow(id, open)),
      });
    }

    const projectImpact = path.match(/^\/v1\/workspace\/projects\/([^/]+)\/impact$/);
    if (projectImpact && method === "GET") {
      return route.fulfill({
        json: { id: projectImpact[1], name: projectImpact[1], projects: 1, processes: 2, sources: 4, decisions: 1 },
      });
    }

    const removed = path.match(/^\/v1\/workspace\/(projects|processes)\/([^/]+)$/);
    if (removed && method === "DELETE") {
      const id = removed[2];
      const gone = !state.projects.includes(id) && !state.processes.some((row) => row.id === id);
      state.deleted.push(id);
      state.projects = state.projects.filter((item) => item !== id);
      state.processes = state.processes.filter((row) => row.id !== id);
      return route.fulfill({
        json: { id, name: "", projects: 0, processes: 0, sources: 0, decisions: 0, already_deleted: gone },
      });
    }

    if (path === "/v1/workspace/projects/p-1" && method === "GET") {
      return route.fulfill({
        json: {
          id: "p-1",
          client_id: "esaote",
          client: "Esaote",
          name: "Mappatura acquisti",
          objective: "Ricostruire l'AS-IS",
          phase: "Discovery",
          status: "In corso",
          progress: 30,
          processes: open.length,
          next_step: "Interviste Operations",
          milestones: [],
          open_issues: [],
          deliverables: [],
          archived_at: null,
          archive_reason: null,
          process_items: open,
        },
      });
    }

    const impact = path.match(/^\/v1\/workspace\/processes\/([^/]+)\/impact$/);
    if (impact && method === "GET") {
      return route.fulfill({
        json: {
          id: impact[1],
          name: "Ciclo passivo",
          projects: 0,
          processes: 1,
          sources: 3,
          decisions: 0,
        },
      });
    }

    const archive = path.match(/^\/v1\/workspace\/processes\/([^/]+)\/archive$/);
    if (archive && method === "POST") {
      const body = request.postDataJSON() as { reason: string | null };
      const row = state.processes.find((item) => item.id === archive[1])!;
      row.archived_at = "2026-09-08T10:00:00Z";
      row.archive_reason = body.reason;
      state.archived.push({ id: archive[1], reason: body.reason });
      return route.fulfill({ json: row });
    }

    return route.fulfill({ status: 200, json: [] });
  });

  return state;
}

test("il consulente chiude un cliente e lo ritrova in Archivio", async ({ page }) => {
  await fixture(page);

  await page.goto("/clients");
  await expect(page.getByRole("cell", { name: "Esaote" }).first()).toBeVisible();

  await openRowMenu(page, "Esaote");
  await page.getByRole("menuitem", { name: "Archivia" }).click();

  // La conferma dice cosa coinvolge, contato dal backend.
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText("Cosa coinvolge")).toBeVisible();
  await expect(dialog.getByText("Progetti")).toBeVisible();
  await expect(dialog.getByText("2", { exact: true })).toBeVisible();

  await dialog
    .getByRole("textbox", { name: /motivo della chiusura/i })
    .fill("Incarico concluso a giugno");
  await dialog.getByRole("button", { name: "Archivia", exact: true }).click();

  await expect(dialog).toBeHidden();
  await expect(page.getByRole("cell", { name: "Esaote" })).toHaveCount(0);

  await (await primaryNav(page)).getByRole("button", { name: "Archivio" }).click();
  await expect(page.getByText("Esaote")).toBeVisible();
  await expect(page.getByText("Incarico concluso a giugno")).toBeVisible();
});

test("un cliente archiviato si riapre dall'Archivio", async ({ page }) => {
  const state = await fixture(page);
  state.clients[0].archived_at = "2026-09-07T10:00:00Z";
  state.clients[0].archive_reason = "Incarico concluso";

  await page.goto("/archive");
  await expect(page.getByText("Esaote")).toBeVisible();

  await page.getByRole("button", { name: "Ripristina" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Ripristina", exact: true }).click();

  await expect(dialog).toBeHidden();
  await (await primaryNav(page)).getByRole("button", { name: "Clienti" }).click();
  await expect(page.getByRole("cell", { name: "Esaote" }).first()).toBeVisible();
});

test("un processo si chiude dalla scheda del progetto", async ({ page }) => {
  // Il buco che questo test copre: archiviare e ripristinare un processo era
  // gia' nel backend e nell'Archivio, ma nel prodotto l'unico modo di chiuderne
  // uno era archiviare il progetto che lo contiene.
  const state = await projectFixture(page);

  await page.goto("/projects/p-1?tab=processes");
  await expect(page.getByText("Ciclo passivo")).toBeVisible();

  await openRowMenu(page, "Ciclo passivo");
  await page.getByRole("menuitem", { name: "Archivia" }).click();

  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText("Cosa coinvolge")).toBeVisible();
  await expect(dialog.getByText("Fonti")).toBeVisible();

  await dialog
    .getByRole("textbox", { name: /motivo della chiusura/i })
    .fill("Processo fuori perimetro");
  await dialog.getByRole("button", { name: "Archivia", exact: true }).click();

  await expect(dialog).toBeHidden();
  expect(state.archived).toEqual([
    { id: "acquisti", reason: "Processo fuori perimetro" },
  ]);
  // L'elenco operativo mostra il lavoro corrente: il processo chiuso sparisce,
  // l'altro resta.
  await expect(page.getByText("Ciclo passivo")).toHaveCount(0);
  await expect(page.getByText("Ordine a incasso")).toBeVisible();
});

test("eliminare chiede la spunta, e senza quella non elimina", async ({
  page,
}) => {
  const state = await fixture(page);

  await page.goto("/clients");
  await openRowMenu(page, "Esaote");
  await page.getByRole("menuitem", { name: "Elimina" }).click();

  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(/questa operazione non si può annullare/i)).toBeVisible();

  // Senza la spunta il pulsante resta spento: niente viene eliminato.
  const submit = dialog.getByRole("button", { name: "Elimina definitivamente" });
  await expect(submit).toBeDisabled();
  expect(state.deleted).toEqual([]);

  await dialog.getByRole("checkbox", { name: /ho capito/i }).check();
  await submit.click();

  await expect(dialog).toBeHidden();
  expect(state.deleted).toEqual(["esaote"]);
  await expect(page.getByRole("cell", { name: "Esaote" })).toHaveCount(0);
});

test("piu' processi spuntati si eliminano insieme, con l'impatto sommato", async ({
  page,
}) => {
  const state = await projectFixture(page);

  await page.goto("/projects/p-1?tab=processes");
  await page.getByRole("checkbox", { name: "Seleziona Ciclo passivo" }).check();
  await page.getByRole("checkbox", { name: "Seleziona Ordine a incasso" }).check();

  const toolbar = page.getByRole("toolbar", { name: "Azioni sui selezionati" });
  await expect(toolbar.getByText("2 selezionati")).toBeVisible();
  await toolbar.getByRole("button", { name: "Elimina" }).click();

  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("heading", { name: "Elimina 2 processi" })).toBeVisible();
  // 3 fonti per processo, contate dal backend e sommate.
  await expect(dialog.getByRole("listitem").filter({ hasText: "Fonti" })).toContainText("6");

  await dialog.getByRole("checkbox", { name: /ho capito/i }).check();
  await dialog.getByRole("button", { name: "Elimina definitivamente" }).click();

  await expect(dialog).toBeHidden();
  expect(state.deleted).toEqual(["acquisti", "vendite"]);
  await expect(page.getByText("Ciclo passivo")).toHaveCount(0);
  await expect(toolbar).toBeHidden();
});

test("dall'elenco progetti se ne eliminano piu' d'uno senza archiviarli prima", async ({
  page,
}) => {
  const state = await projectFixture(page);

  await page.goto("/projects");
  await page.getByRole("checkbox", { name: "Seleziona tutti in questa pagina" }).check();

  const toolbar = page.getByRole("toolbar", { name: "Azioni sui selezionati" });
  await expect(toolbar.getByText("2 selezionati")).toBeVisible();
  await toolbar.getByRole("button", { name: "Elimina" }).click();

  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("heading", { name: "Elimina 2 progetti" })).toBeVisible();
  await expect(dialog.getByText("Ciclo vendite")).toBeVisible();
  await expect(dialog.getByRole("listitem").filter({ hasText: "Fonti" })).toContainText("8");

  await dialog.getByRole("checkbox", { name: /ho capito/i }).check();
  await dialog.getByRole("button", { name: "Elimina definitivamente" }).click();

  await expect(dialog).toBeHidden();
  expect(state.deleted).toEqual(["p-1", "p-2"]);
  await expect(page.getByRole("cell", { name: /Mappatura acquisti/ })).toHaveCount(0);
});
