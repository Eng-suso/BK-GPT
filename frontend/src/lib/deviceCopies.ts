/**
 * Le copie di lavoro che il browser tiene su questo computer: il disegno di un
 * processo non ancora salvato e i dati dello scenario (che stanno anche sul server).
 * Chi esce non le lascia li'. Se la sessione scade restano, per ritrovarle al
 * rientro; ma se rientra un'altra persona si cancellano.
 */

const DRAFTS = "workspace:bpmn-draft:";
const COPIES = [DRAFTS, "delir-sim-scenario:"];
const OWNER_KEY = "delir:copies-of";

function keys(prefixes: string[]): string[] {
  try {
    return Object.keys(window.localStorage).filter((key) => prefixes.some((p) => key.startsWith(p)));
  } catch {
    return [];
  }
}

/** C'e' un disegno modificato e mai salvato, che uscendo si perde? */
export function hasUnsavedDrafts(): boolean {
  return keys([DRAFTS]).length > 0;
}

export function forgetDeviceCopies(): void {
  for (const key of keys(COPIES)) window.localStorage.removeItem(key);
}

/** Chi e' entrato adesso: le copie di un'altra persona non sono sue. */
export function claimDeviceCopies(personId: string): void {
  try {
    const owner = window.localStorage.getItem(OWNER_KEY);
    if (owner !== null && owner !== personId) forgetDeviceCopies();
    window.localStorage.setItem(OWNER_KEY, personId);
  } catch { /* Senza archivio non ci sono copie. */ }
}
