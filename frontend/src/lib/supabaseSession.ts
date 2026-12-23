import type { SupabaseClient } from "@supabase/supabase-js";

import type { AuthConfig } from "./authConfig";
import { http, HttpError } from "./http";
import { clearSessionCredentials, setAccessToken } from "./security";
import { whileLeaving } from "./sessionEnd";

const STORAGE_KEY = "delir:supabase-session";
/** Uscire non aspetta una rete che non risponde. */
const SIGN_OUT_TIMEOUT_MS = 5_000;

let client: Promise<SupabaseClient> | null = null;

/**
 * Il client Supabase, creato una volta dalla configurazione letta a runtime.
 *
 * Solo autenticazione: DeliR non legge dati da Supabase. La sessione sta in
 * `sessionStorage` (come il token condiviso prima): chiusa la scheda, si
 * rientra. Ogni login e ogni refresh aggiornano il token in memoria che
 * `authHeaders` manda al backend.
 *
 * La libreria si carica solo qui, con `import()`: gli ambienti col token
 * condiviso non la scaricano, e il bundle d'ingresso resta nel suo budget.
 */
async function supabaseAuth(config: AuthConfig): Promise<SupabaseClient["auth"]> {
  client ??= import("@supabase/supabase-js").then(({ createClient }) => {
    const created = createClient(config.supabaseUrl, config.supabasePublishableKey, {
      auth: {
        storage: window.sessionStorage,
        storageKey: STORAGE_KEY,
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: false,
      },
    });
    created.auth.onAuthStateChange((_event, session) => {
      setAccessToken(session?.access_token ?? null);
    });
    return created;
  });
  return (await client).auth;
}

/**
 * Recupera la sessione gia' aperta in questa scheda, se c'e'.
 *
 * Lancia se Supabase non risponde: non sapere non e' una sessione finita.
 */
export async function restoreSupabaseSession(config: AuthConfig): Promise<boolean> {
  const { data, error } = await (await supabaseAuth(config)).getSession();
  if (error?.name === "AuthRetryableFetchError") throw error;
  setAccessToken(data.session?.access_token ?? null);
  return Boolean(data.session);
}

export type SignInResult = "ok" | "invalid" | "unavailable";

export async function signInWithSupabase(
  config: AuthConfig,
  email: string,
  password: string,
): Promise<SignInResult> {
  try {
    const auth = await supabaseAuth(config);
    const { data, error } = await auth.signInWithPassword({ email, password });
    if (error) {
      // 400/422 = credenziali rifiutate. Rete giu' (status 0) o 5xx non sono
      // colpa di chi scrive la password, e non vanno presentati cosi'.
      return error.status === 400 || error.status === 422 ? "invalid" : "unavailable";
    }
    if (!data.session) return "invalid";
    setAccessToken(data.session.access_token);
    return "ok";
  } catch {
    return "unavailable";
  }
}

/**
 * Chiude la sessione su DeliR e in Supabase, e la dimentica in questa scheda.
 *
 * Da qui si esce sempre, anche senza rete. Uscire da tutti i dispositivi invece
 * vale solo se il server lo conferma: se non risponde si resta dentro e l'errore
 * arriva a chi chiama, invece di far credere chiuse sessioni ancora aperte.
 */
export function signOutOfSupabase(everywhere = false): Promise<void> {
  return whileLeaving(async () => {
    try {
      await inTime(async (signal) => {
        // Un token scaduto (portatile appena riaperto) si rinnova prima di usarlo per uscire.
        if (client) await (await client).auth.getSession();
        await http("/v1/auth/sign-out", { method: "POST", body: { everywhere }, signal });
      });
    } catch (cause) {
      // 401: la sessione era gia' chiusa, ma le altre no.
      if (everywhere) throw cause;
      if (!(cause instanceof HttpError)) console.warn("[session] server sign-out failed", cause);
    }
    try {
      await inTime(async () => {
        if (client) await (await client).auth.signOut({ scope: everywhere ? "global" : "local" });
      });
    } catch (cause) {
      console.warn("[session] supabase sign-out failed", cause);
    } finally {
      clearSessionCredentials();
      try { window.sessionStorage.removeItem(STORAGE_KEY); } catch { /* Niente da togliere. */ }
    }
  });
}

/** Il passo, o un errore se non finisce in tempo: la libreria Supabase riprova da sola a lungo. */
function inTime(step: (signal: AbortSignal) => Promise<void>): Promise<void> {
  const signal = AbortSignal.timeout(SIGN_OUT_TIMEOUT_MS);
  return new Promise((resolve, reject) => {
    signal.addEventListener("abort", () => reject(new Error("sign-out timed out")));
    step(signal).then(resolve, reject);
  });
}
