/** Il server ha rifiutato una richiesta: chi tiene il cancello d'ingresso verifica se si e' fuori. */

type Listener = () => void;
let listener: Listener | null = null;
let leaving = false;

export function onRequestRejected(next: Listener): () => void {
  listener = next;
  return () => { if (listener === next) listener = null; };
}

export function requestRejected(): void {
  if (!leaving) listener?.();
}

/** Mentre si esce apposta i rifiuti sono attesi: non sono una sessione finita da sola. */
export async function whileLeaving(exit: () => Promise<void>): Promise<void> {
  leaving = true;
  try { await exit(); }
  finally { leaving = false; }
}

export type EndReason = "idle" | "expired";
const REASON_KEY = "delir:session-end";

/** Da dire alla prossima apertura della pagina, dopo la ricarica. */
export function rememberEndReason(reason: EndReason): void {
  try { window.sessionStorage.setItem(REASON_KEY, reason); } catch { /* Si rientra senza spiegazione. */ }
}

export function readEndReason(): EndReason | null {
  try {
    const reason = window.sessionStorage.getItem(REASON_KEY);
    return reason === "idle" || reason === "expired" ? reason : null;
  } catch { return null; }
}

export function forgetEndReason(): void {
  try { window.sessionStorage.removeItem(REASON_KEY); } catch { /* Niente da togliere. */ }
}
