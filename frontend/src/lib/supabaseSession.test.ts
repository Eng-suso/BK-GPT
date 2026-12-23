import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { authHeaders } from "./security";
import { onRequestRejected, requestRejected } from "./sessionEnd";

const http = vi.fn<(path: string, options: { body: unknown }) => Promise<void>>();
vi.mock("./http", async (original) => ({
  ...(await original<typeof import("./http")>()),
  http: (path: string, options: { body: unknown }) => http(path, options),
}));

const auth = {
  onAuthStateChange: vi.fn(),
  getSession: vi.fn(async (): Promise<unknown> => ({ data: { session: { access_token: "jwt" } } })),
  signOut: vi.fn(async () => ({ error: null })),
};
vi.mock("@supabase/supabase-js", () => ({ createClient: () => ({ auth }) }));

const { restoreSupabaseSession, signOutOfSupabase } = await import("./supabaseSession");
const CONFIG = { provider: "supabase" as const, supabaseUrl: "http://x", supabasePublishableKey: "k" };
const SAVED = "delir:supabase-session";

beforeEach(async () => {
  await restoreSupabaseSession(CONFIG);
  window.sessionStorage.setItem(SAVED, "sessione");
});
afterEach(() => vi.clearAllMocks());

describe("signOutOfSupabase", () => {
  it("chiude la sessione sul server, in Supabase e nella scheda", async () => {
    http.mockResolvedValue();
    await signOutOfSupabase();
    expect(http).toHaveBeenCalledWith("/v1/auth/sign-out", expect.objectContaining({ body: { everywhere: false } }));
    expect(auth.signOut).toHaveBeenCalledWith({ scope: "local" });
    expect(window.sessionStorage.getItem(SAVED)).toBeNull();
    expect(authHeaders().get("Authorization")).toBeNull();
  });

  it("senza rete da questa scheda si esce lo stesso", async () => {
    http.mockRejectedValue(new TypeError("Failed to fetch"));
    await signOutOfSupabase();
    expect(window.sessionStorage.getItem(SAVED)).toBeNull();
  });

  it("se Supabase non risponde si esce entro pochi secondi", async () => {
    vi.spyOn(AbortSignal, "timeout").mockImplementation(() => {
      const stop = new AbortController();
      setTimeout(() => stop.abort(), 10);
      return stop.signal;
    });
    auth.getSession.mockReturnValueOnce(new Promise(() => {}));
    auth.signOut.mockReturnValueOnce(new Promise(() => {}));
    await signOutOfSupabase();
    expect(window.sessionStorage.getItem(SAVED)).toBeNull();
    vi.restoreAllMocks();
  });

  it("mentre si esce un rifiuto in sottofondo non conta", async () => {
    const rejected = vi.fn();
    const stop = onRequestRejected(rejected);
    http.mockImplementation(async () => requestRejected());
    await signOutOfSupabase();
    expect(rejected).not.toHaveBeenCalled();
    requestRejected();
    expect(rejected).toHaveBeenCalledOnce();
    stop();
  });

  it("da tutti i dispositivi solo se il server lo conferma", async () => {
    http.mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(signOutOfSupabase(true)).rejects.toThrow();
    expect(auth.signOut).not.toHaveBeenCalled();
    expect(window.sessionStorage.getItem(SAVED)).toBe("sessione");

    http.mockResolvedValue();
    await signOutOfSupabase(true);
    expect(auth.signOut).toHaveBeenCalledWith({ scope: "global" });
  });
});

describe("restoreSupabaseSession", () => {
  it("un servizio di accesso fermo non e' una sessione finita", async () => {
    auth.getSession.mockResolvedValueOnce({
      data: { session: null },
      error: Object.assign(new Error("503"), { name: "AuthRetryableFetchError" }),
    });
    await expect(restoreSupabaseSession(CONFIG)).rejects.toThrow("503");
  });
});
