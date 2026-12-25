/** Le schermate che ogni prova CORE attraversa: progetto nuovo, caricamento, mapping. Tutto dall'interfaccia. */

export const flat = (texts) => texts.map((text) => text.replace(/\s+/g, " ").trim());

/** Crea cliente, progetto e processo; restituisce l'indirizzo del processo. */
export async function newProcess(page, app, name, process) {
  const dialog = page.getByRole("dialog");
  await page.goto(`${app}/clients`);
  await page.getByRole("button", { name: "Nuovo cliente" }).first().click();
  await dialog.getByLabel(/Ragione sociale/).fill(name);
  await dialog.getByRole("button", { name: "Crea cliente" }).click();
  await dialog.waitFor({ state: "hidden" });
  await page.goto(`${app}/projects`);
  await page.getByRole("button", { name: "Nuovo progetto" }).first().click();
  await dialog.getByLabel(/Nome progetto/).fill(`${name}, progetto`);
  await dialog.getByRole("combobox", { name: /Cliente/ }).click();
  await page.getByRole("option", { name: new RegExp(name) }).click();
  await dialog.getByRole("button", { name: "Crea progetto" }).click();
  await dialog.waitFor({ state: "hidden" });
  await page.getByPlaceholder("Cerca progetti").fill(name);
  await page.getByText(`${name}, progetto`, { exact: true }).first().click();
  await page.getByRole("button", { name: "Nuovo processo" }).first().click();
  await dialog.getByLabel(/Nome processo/).fill(process);
  await dialog.getByRole("button", { name: "Crea processo" }).click();
  await dialog.waitFor({ state: "hidden" });
  await page.getByRole("button", { name: "Apri processo" }).first().click();
  await page.waitForURL(/\/processes\//);
  return page.url().split("?")[0];
}

/**
 * Carica il file e restituisce cio' che DeliR ha riconosciuto; il mapping resta da confermare.
 * Di un log a oggetti si sceglie qui da quale tipo di oggetto guardarlo.
 */
export async function uploadLog(page, dock, file, timeout, object) {
  const [chooser] = await Promise.all([page.waitForEvent("filechooser"), dock.getByRole("button", { name: "Carica event log" }).first().click()]);
  await chooser.setFiles(file);
  if (object) {
    await dock.getByRole("radio", { name: object, exact: true }).check({ timeout });
    return { objects: flat(await dock.getByRole("row").filter({ has: page.getByRole("radio") }).allInnerTexts()) };
  }
  await dock.getByRole("button", { name: "Avanti" }).waitFor({ timeout });
  const listed = async (group) => flat(await dock.getByRole("group", { name: group, exact: true }).getByRole("listitem").allInnerTexts());
  // Con inizio e fine le date sono due; con una sola colonna e' «Timestamp».
  const chosen = async (label) => ((await dock.getByLabel(label).count()) ? dock.getByLabel(label).first().inputValue() : null);
  return {
    case: await listed("Identificativo del caso"), activity: await listed("Attività"),
    start: await chosen(/^Inizio/), timestamp: (await chosen(/^Timestamp/)) ?? (await chosen(/^Fine/)), resource: await chosen(/^Risorsa/),
  };
}

export async function applyMapping(dock, results, timeout, object) {
  if (object) await dock.getByRole("button", { name: "Avvia analisi" }).click();
  else {
    await dock.getByRole("button", { name: "Avanti" }).click();
    await dock.getByRole("button", { name: "Applica il mapping" }).click();
  }
  await results.waitFor({ timeout });
}
