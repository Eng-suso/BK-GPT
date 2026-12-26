import { expect, test, type Page, type TestInfo } from "@playwright/test";

const api = "http://127.0.0.1:8000";
const projectId = "acquisti";

const source = {
  id: "procedura", project_id: projectId, client_id: null, process_id: "ordini", name: "procedura-acquisti.docx", type: "Word",
  meta: "", roles: ["process_evidence"], retention: "persistent", scopes: [], status: "approved", byte_size: 24_000,
  acquisition_status: "done", claims_status: "done", reconcile_status: "done", reconcile_error: null,
};
const claim = (id: number, over: object) => ({
  claim_id: id, source_id: "procedura", source_name: "procedura-acquisti.docx", process_name: "Ordini",
  statement: "Il direttore finanziario approva gli ordini sopra i 30.000 euro.", anchor_ref: "§2",
  quote: "Gli ordini sopra i 30.000 euro li approva il direttore finanziario.", quote_verified: true, ...over,
});
const divergence = {
  id: 7, kind: "divergence", divergence_type: "incompatible", divergence_label: "Incompatibili", declared_type: "incompatible",
  reasons: [], explanation: "Le soglie di approvazione sono diverse.", claim: claim(1, {}),
  other: claim(2, {
    source_id: "pagamenti", source_name: "registro-pagamenti-amministrazione-2026.xlsx", process_name: "Pagamenti fornitori",
    statement: "Il direttore finanziario approva solo oltre 50.000 euro.", anchor_ref: "Note!B7", quote: "sopra 50.000 firma il CFO",
  }),
};

/** Il backend della prova: tiene la decisione, e rifiuta la prima se `refuse`. */
async function open(page: Page, info: TestInfo, refuse = false) {
  const calls: { method: string; path: string; body: unknown }[] = [];
  let decision: object | null = null;
  await page.addInitScript(() => {
    Object.assign(window, { DELIR_API_BASE: "http://127.0.0.1:8000" });
    localStorage.setItem("delir-language", "it");
  });
  await page.route(`${api}/**`, async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/decision")) {
      calls.push({ method: request.method(), path, body: request.postDataJSON() });
      if (refuse) {
        refuse = false;
        return route.fulfill({ status: 404, json: { error: { code: "not_found", message: "Divergenza non trovata: il confronto è stato rifatto. Riapri la fonte." } } });
      }
      decision = request.method() === "PUT" ? { ...request.postDataJSON(), decided_at: "2026-12-25T10:00:00Z" } : null;
      return route.fulfill({ status: 204 });
    }
    if (path === "/v1/workspace/sources/procedura/relations") return route.fulfill({ json: [{ ...divergence, decision }] });
    if (path === `/v1/workspace/projects/${projectId}/sources`) return route.fulfill({ json: [source] });
    if (path === `/v1/workspace/projects/${projectId}`) return route.fulfill({ json: {
      id: projectId, name: "Acquisti", client_id: "demo", client: "Azienda demo", status: "In corso", phase: "AS-IS", progress: 50, processes: 1,
      objective: "", next_step: "", process_items: [], milestones: [], open_issues: [], deliverables: [],
    } });
    return route.fulfill({ json: [] });
  });
  if (info.project.name === "chromium") await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto(`/projects/${projectId}?tab=sources`);
  await page.getByRole("button", { name: /procedura-acquisti\.docx/ }).first().click({ timeout: 40_000 });
  const card = page.getByRole("dialog", { name: /procedura-acquisti\.docx/ });
  await expect(card.getByText("Divergenze (1)")).toBeVisible();
  return { card, calls };
}

const PATH = "/v1/workspace/sources/procedura/relations/7/decision";

test("the consultant says which version holds, changes it and takes it back", async ({ page }, info) => {
  const { card, calls } = await open(page, info);
  await expect(card.getByText("Processo: Pagamenti fornitori")).toBeVisible();
  await card.getByRole("button", { name: /Indica la versione valida/ }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("divergenza-aperta.png"), animations: "disabled" });

  await card.getByRole("button", { name: /Indica la versione valida/ }).click();
  const dialog = page.getByRole("dialog", { name: "Versione valida" });
  await dialog.getByRole("button", { name: "Salva modifiche" }).click();
  await expect(dialog.getByText("Seleziona una versione.")).toBeVisible();
  // Da tastiera, come da mouse.
  await dialog.getByRole("radio", { name: /Questo file/ }).focus();
  await page.keyboard.press("ArrowDown");
  await expect(dialog.getByRole("radio", { name: /registro-pagamenti/ })).toBeChecked();
  await dialog.getByLabel("Nota").fill("Confermato dal responsabile amministrativo");
  await page.screenshot({ path: info.outputPath("scelta.png"), animations: "disabled" });
  await dialog.getByRole("button", { name: "Salva modifiche" }).click();
  await expect(dialog).toBeHidden();
  await expect(card.getByText("Confermato dal responsabile amministrativo")).toBeVisible();
  await card.getByRole("button", { name: /Modifica: / }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("divergenza-decisa.png"), animations: "disabled" });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);

  await card.getByRole("button", { name: /Modifica: / }).click();
  await dialog.getByRole("radio", { name: /Entrambe/ }).check();
  await dialog.getByRole("button", { name: "Salva modifiche" }).click();
  await expect(card.getByText("Entrambe, in casi diversi")).toBeVisible();

  await card.getByRole("button", { name: /Modifica: / }).click();
  await dialog.getByRole("button", { name: "Annulla la scelta" }).click();
  await expect(card.getByRole("button", { name: /Indica la versione valida/ })).toBeVisible();
  const note = "Confermato dal responsabile amministrativo";
  expect(calls).toEqual([
    { method: "PUT", path: PATH, body: { holds: "other", note } },
    { method: "PUT", path: PATH, body: { holds: "both", note } },
    { method: "DELETE", path: PATH, body: null },
  ]);
});

test("a refused decision keeps the dialog open and says why", async ({ page }, info) => {
  const { card } = await open(page, info, true);
  await card.getByRole("button", { name: /Indica la versione valida/ }).click();
  const dialog = page.getByRole("dialog", { name: "Versione valida" });
  await dialog.getByRole("radio", { name: /Questo file/ }).check();
  await dialog.getByLabel("Nota").fill("Da non perdere");
  await dialog.getByRole("button", { name: "Salva modifiche" }).click();
  await expect(dialog.getByText(/Riapri la fonte/)).toBeVisible();
  await expect(dialog.getByLabel("Nota")).toHaveValue("Da non perdere");
  await dialog.getByRole("button", { name: "Salva modifiche" }).click();
  await expect(dialog).toBeHidden();
});
