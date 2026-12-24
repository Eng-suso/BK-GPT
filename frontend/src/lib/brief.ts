/**
 * Una voce del progetto letta in un colpo d'occhio.
 *
 * I record scritti prima della misura (`backend/workspace_services/brief_writing.py`)
 * portano piu' azioni in un paragrafo solo. Qui il testo si divide in voci e di
 * ognuna si mostra l'inizio; il resto resta a un clic, mai buttato.
 */
export type BriefItem = { title: string; detail: string | null };

const TITLE_CHARS = 110;

/** Toglie il segno d'elenco ("- ", "2. "), non un numero che fa parte della voce ("12 fatture"). */
function clean(value: string): string {
  return value.replace(/\s+/gu, " ").replace(/^\s*(?:[-•*]+|\d+[.)])\s+/u, "").trim();
}

function capital(value: string): string {
  return value.charAt(0).toLocaleUpperCase() + value.slice(1);
}

/** Divide un testo in azioni: per riga, poi per punto e virgola, poi per frase. */
export function briefParts(text: string): string[] {
  const lines = text.split(/\n+/u).map(clean).filter(Boolean);
  if (lines.length !== 1 || lines[0].length <= TITLE_CHARS) return lines;
  const clauses = lines[0].split(/;\s+/u);
  const parts = clauses.length > 1 ? clauses : lines[0].split(/(?<=[.!?])\s+(?=\p{Lu})/u);
  return parts.map(clean).filter(Boolean).map(capital);
}

export function toBrief(value: string): BriefItem {
  const text = clean(value);
  if (text.length <= TITLE_CHARS) return { title: text, detail: null };
  // "Titolo: spiegazione" si legge gia' da solo fino ai due punti.
  const colon = text.indexOf(":");
  if (colon > 12 && colon <= TITLE_CHARS) return { title: text.slice(0, colon), detail: text };
  const cut = text.lastIndexOf(" ", TITLE_CHARS);
  return { title: `${text.slice(0, cut > 40 ? cut : TITLE_CHARS).replace(/[,.;:(]+$/u, "")}…`, detail: text };
}

/** La prima azione, per le righe che hanno posto per una sola. */
export function firstBrief(text: string): string {
  const [first] = briefParts(text);
  return first ? toBrief(first).title : "";
}
