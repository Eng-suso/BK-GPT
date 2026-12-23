/**
 * Un computer lasciato aperto: dopo un'ora senza attivita' la sessione si chiude.
 *
 * L'ultima attivita' sta in `localStorage`, cosi' due schede si vedono: chi lavora
 * in una non viene chiuso dall'altra, e una scheda riaperta il giorno dopo sa che
 * e' passato troppo tempo. Si confrontano le ore, non i timer: un portatile che
 * dorme ferma i timer.
 */

const KEY = "delir:last-activity";
export const IDLE_MS = 60 * 60_000;
/** Quanto prima si chiede "sei ancora qui?". */
export const WARNING_MS = 2 * 60_000;
const WRITE_EVERY_MS = 15_000;
const CHECK_EVERY_MS = 5_000;
const ACTIVITY = ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"] as const;

let last = 0;

function record(now: number): void {
  last = now;
  try { window.localStorage.setItem(KEY, String(now)); } catch { /* Vale la memoria. */ }
}

function idleFor(): number {
  let stored = 0;
  try { stored = Number(window.localStorage.getItem(KEY)) || 0; } catch { /* Vale la memoria. */ }
  const latest = Math.max(last, stored);
  const now = Date.now();
  // Mai vista un'attivita' (primo accesso su questo browser), o l'orologio e' stato
  // spostato indietro: si parte da adesso.
  if (latest === 0 || latest > now) {
    record(now);
    return 0;
  }
  return now - latest;
}

/** La persona c'e', o sta facendo qualcosa che non passa dal mouse (una registrazione). */
export function noteActivity(): void {
  const now = Date.now();
  if (Math.abs(now - last) >= WRITE_EVERY_MS) record(now);
}

export function isIdle(): boolean {
  return idleFor() >= IDLE_MS;
}

type IdleState = "active" | "warning" | "idle";

/** Avvisa a ogni cambio di stato. Restituisce la funzione che smette di guardare. */
export function watchIdle(onChange: (state: IdleState) => void): () => void {
  let current: IdleState = "active";
  function check(): void {
    const quiet = idleFor();
    const next = quiet >= IDLE_MS ? "idle" : quiet >= IDLE_MS - WARNING_MS ? "warning" : "active";
    if (next === current) return;
    current = next;
    onChange(next);
  }
  function active(): void {
    // Prima si guarda da quanto manca: il primo tocco dopo una notte non riapre niente,
    // e con l'avviso a schermo decide il pulsante, non il mouse che passa.
    check();
    if (current === "active") noteActivity();
  }
  if (!isIdle()) noteActivity();
  for (const name of ACTIVITY) window.addEventListener(name, active, { passive: true });
  document.addEventListener("visibilitychange", check);
  const timer = window.setInterval(check, CHECK_EVERY_MS);
  check();
  return () => {
    for (const name of ACTIVITY) window.removeEventListener(name, active);
    document.removeEventListener("visibilitychange", check);
    window.clearInterval(timer);
  };
}
