/** Il server ha rifiutato una richiesta: chi tiene il cancello d'ingresso verifica se si e' fuori. */

type Listener = () => void;
let listener: Listener | null = null;

export function onRequestRejected(next: Listener): () => void {
  listener = next;
  return () => { if (listener === next) listener = null; };
}

export function requestRejected(): void {
  listener?.();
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
