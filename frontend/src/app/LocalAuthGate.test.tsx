import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";

import { i18n } from "@/lib/i18n";
import type { AuthConfig } from "@/lib/authConfig";
import { authHeaders, clearSessionCredentials, setAccessToken, websocketAuthMessage } from "@/lib/security";
import { HttpError } from "@/lib/http";
import { IDLE_MS, WARNING_MS } from "@/lib/idle";
import { requestRejected } from "@/lib/sessionEnd";
import { LocalAuthGate } from "./LocalAuthGate";

const fetchIdentity = vi.fn();
vi.mock("@/features/identity/api", () => ({ fetchIdentity: () => fetchIdentity() }));

const fetchAuthConfig = vi.fn<() => Promise<AuthConfig>>();
vi.mock("@/lib/authConfig", () => ({ fetchAuthConfig: () => fetchAuthConfig() }));

const restoreSupabaseSession = vi.fn<() => Promise<boolean>>();
const signInWithSupabase = vi.fn<(config: AuthConfig, email: string, password: string) => Promise<string>>();
const signOutOfSupabase = vi.fn<() => Promise<void>>();
vi.mock("@/lib/supabaseSession", () => ({
  restoreSupabaseSession: () => restoreSupabaseSession(),
  signInWithSupabase: (config: AuthConfig, email: string, password: string) => signInWithSupabase(config, email, password),
  signOutOfSupabase: () => signOutOfSupabase(),
}));

const TOKEN: AuthConfig = { provider: "token", supabaseUrl: "", supabasePublishableKey: "" };
const SUPABASE: AuthConfig = {
  provider: "supabase",
  supabaseUrl: "http://127.0.0.1:54321",
  supabasePublishableKey: "sb_publishable_test",
};

afterEach(() => {
  vi.unstubAllEnvs();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.localStorage.clear();
  window.sessionStorage.clear();
  clearSessionCredentials();
  delete (window as Window & { DELIR_API_TOKEN?: string }).DELIR_API_TOKEN;
  delete (window as Window & { DELIR_TENANT_ID?: string }).DELIR_TENANT_ID;
  for (const mock of [fetchIdentity, fetchAuthConfig, restoreSupabaseSession, signInWithSupabase, signOutOfSupabase]) {
    mock.mockReset();
  }
});

function mount() {
  return render(<I18nextProvider i18n={i18n}><LocalAuthGate><p>Workspace pronto</p></LocalAuthGate></I18nextProvider>);
}

async function signIn(email: string, password: string) {
  fireEvent.change(await screen.findByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Entra" }));
}

describe("LocalAuthGate", () => {
  it("mostra l'app direttamente quando DEV non richiede credenziali", async () => {
    fetchAuthConfig.mockResolvedValue({ ...TOKEN, provider: "local" });
    mount();
    expect(await screen.findByText("Workspace pronto")).toBeInTheDocument();
  });

  it("in DEV un backend che non risponde non blocca l'app", async () => {
    fetchAuthConfig.mockRejectedValue(new TypeError("Failed to fetch"));
    mount();
    expect(await screen.findByText("Workspace pronto")).toBeInTheDocument();
  });

  it("fuori da DEV un backend che non risponde e' detto, non aggirato", async () => {
    vi.stubEnv("DEV", false);
    fetchAuthConfig.mockRejectedValue(new TypeError("Failed to fetch"));
    mount();
    expect(await screen.findByRole("alert")).toHaveTextContent("Il backend non risponde");
    expect(screen.queryByText("Workspace pronto")).not.toBeInTheDocument();
  });

  it("chiede tenant e token per lo stack protetto e li usa solo dopo la verifica", async () => {
    vi.stubEnv("DEV", false);
    fetchAuthConfig.mockResolvedValue(TOKEN);
    (window as Window & { DELIR_API_TOKEN?: string }).DELIR_API_TOKEN = "stale-token";
    (window as Window & { DELIR_TENANT_ID?: string }).DELIR_TENANT_ID = "stale-tenant";
    fetchIdentity.mockRejectedValueOnce(new HttpError(403, "forbidden"));
    fetchIdentity.mockResolvedValueOnce({ tenantId: "prod_sim" });
    mount();
    fireEvent.change(await screen.findByLabelText("Tenant"), { target: { value: "prod_sim" } });
    fireEvent.change(screen.getByLabelText("Token API"), { target: { value: "synthetic-token" } });
    fireEvent.click(screen.getByRole("button", { name: "Entra" }));
    await waitFor(() => expect(screen.getByText("Workspace pronto")).toBeInTheDocument());
    expect(authHeaders().get("Authorization")).toBe("Bearer synthetic-token");
    expect(authHeaders().get("X-DeliR-Tenant-ID")).toBe("prod_sim");
    expect(JSON.parse(websocketAuthMessage())).toEqual({
      type: "auth", tenant_id: "prod_sim", api_token: "synthetic-token",
    });
    expect(window.sessionStorage.getItem("delir:session-api-token")).toBe("synthetic-token");
  });

  describe("con Supabase", () => {
    it("chiede email e password anche in DEV, senza campo token", async () => {
      fetchAuthConfig.mockResolvedValue(SUPABASE);
      restoreSupabaseSession.mockResolvedValue(false);
      mount();
      expect(await screen.findByLabelText("Email")).toBeInTheDocument();
      expect(screen.getByLabelText("Password")).toHaveAttribute("type", "password");
      expect(screen.queryByLabelText("Token API")).not.toBeInTheDocument();
      // Lo spazio di lavoro e' l'account: non lo sceglie la persona.
      expect(screen.queryByLabelText("Tenant")).not.toBeInTheDocument();
      expect(screen.queryByText("Workspace pronto")).not.toBeInTheDocument();
    });

    it("entra con la sessione e manda al backend il suo access token", async () => {
      fetchAuthConfig.mockResolvedValue(SUPABASE);
      restoreSupabaseSession.mockResolvedValue(false);
      signInWithSupabase.mockImplementation(async () => {
        setAccessToken("jwt-della-sessione");
        return "ok";
      });
      fetchIdentity.mockResolvedValue({ tenantId: "pilot" });
      mount();
      await signIn("consulente@delir.test", "password-di-prova-123");

      await waitFor(() => expect(screen.getByText("Workspace pronto")).toBeInTheDocument());
      expect(signInWithSupabase).toHaveBeenCalledWith(SUPABASE, "consulente@delir.test", "password-di-prova-123");
      expect(authHeaders().get("Authorization")).toBe("Bearer jwt-della-sessione");
      // L'access token non finisce nello slot del token condiviso.
      expect(window.sessionStorage.getItem("delir:session-api-token")).toBeNull();
    });

    it("dice che le credenziali sono sbagliate senza dire quale", async () => {
      fetchAuthConfig.mockResolvedValue(SUPABASE);
      restoreSupabaseSession.mockResolvedValue(false);
      signInWithSupabase.mockResolvedValue("invalid");
      mount();
      await signIn("consulente@delir.test", "sbagliata-sbagliata");

      expect(await screen.findByRole("alert")).toHaveTextContent("Email o password non validi.");
      expect(fetchIdentity).not.toHaveBeenCalled();
    });

    it("se l'ambiente rifiuta l'account, esce dalla sessione appena aperta", async () => {
      fetchAuthConfig.mockResolvedValue(SUPABASE);
      restoreSupabaseSession.mockResolvedValue(false);
      signInWithSupabase.mockResolvedValue("ok");
      signOutOfSupabase.mockResolvedValue();
      fetchIdentity.mockRejectedValue(new HttpError(403, "forbidden"));
      mount();
      await signIn("consulente@delir.test", "password-di-prova-123");

      expect(await screen.findByRole("alert")).toHaveTextContent("non accetta il tuo account");
      expect(signOutOfSupabase).toHaveBeenCalledOnce();
      expect(screen.queryByText("Workspace pronto")).not.toBeInTheDocument();
    });

    it("una sessione gia' aperta nella scheda entra senza chiedere niente", async () => {
      fetchAuthConfig.mockResolvedValue(SUPABASE);
      restoreSupabaseSession.mockResolvedValue(true);
      fetchIdentity.mockResolvedValue({ tenantId: "pilot" });
      mount();
      expect(await screen.findByText("Workspace pronto")).toBeInTheDocument();
      expect(screen.queryByLabelText("Email")).not.toBeInTheDocument();
    });

    describe("la sessione finisce", () => {
      const reload = vi.fn();

      async function enter() {
        reload.mockReset();
        vi.stubGlobal("location", { ...window.location, reload });
        fetchAuthConfig.mockResolvedValue(SUPABASE);
        restoreSupabaseSession.mockResolvedValue(true);
        signOutOfSupabase.mockResolvedValue();
        fetchIdentity.mockResolvedValue({ callerId: "anna" });
        mount();
        await vi.waitFor(() => expect(screen.getByText("Workspace pronto")).toBeInTheDocument());
      }

      it("dopo quasi un'ora chiede se ci sei, e chi risponde continua", async () => {
        vi.useFakeTimers();
        await enter();
        await act(() => vi.advanceTimersByTimeAsync(IDLE_MS - WARNING_MS + 5_000));
        fireEvent.click(screen.getByRole("button", { name: "Continua a lavorare" }));
        await act(() => vi.advanceTimersByTimeAsync(WARNING_MS + 5_000));
        expect(screen.getByText("Workspace pronto")).toBeInTheDocument();
        expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
        expect(signOutOfSupabase).not.toHaveBeenCalled();
      });

      it("senza risposta esce, toglie i dati dalla pagina e poi dice perche'", async () => {
        vi.useFakeTimers();
        await enter();
        await act(() => vi.advanceTimersByTimeAsync(IDLE_MS + 5_000));
        expect(screen.queryByText("Workspace pronto")).not.toBeInTheDocument();
        expect(signOutOfSupabase).toHaveBeenCalledOnce();
        expect(reload).toHaveBeenCalledOnce();
        cleanup();
        restoreSupabaseSession.mockResolvedValue(false);
        mount();
        await act(() => vi.advanceTimersByTimeAsync(0));
        expect(screen.getByRole("status")).toHaveTextContent("dopo un'ora senza attività");
      });

      it("il computer che si risveglia non torna attivo col primo tocco", async () => {
        vi.useFakeTimers();
        await enter();
        vi.setSystemTime(Date.now() + 8 * 60 * 60_000);
        await act(async () => { fireEvent.pointerDown(window); });
        expect(signOutOfSupabase).toHaveBeenCalledOnce();
      });

      it("una scheda riaperta il giorno dopo chiede di rientrare", async () => {
        window.localStorage.setItem("delir:last-activity", String(Date.now()));
        vi.setSystemTime(Date.now() + 24 * 60 * 60_000);
        fetchAuthConfig.mockResolvedValue(SUPABASE);
        restoreSupabaseSession.mockResolvedValue(true);
        signOutOfSupabase.mockResolvedValue();
        mount();
        expect(await screen.findByLabelText("Email")).toBeInTheDocument();
        expect(signOutOfSupabase).toHaveBeenCalledOnce();
        expect(fetchIdentity).not.toHaveBeenCalled();
      });

      it("chiusa da un altro dispositivo, si torna all'accesso", async () => {
        await enter();
        fetchIdentity.mockRejectedValue(new HttpError(401, "unauthorized"));
        act(() => requestRejected());
        await waitFor(() => expect(reload).toHaveBeenCalledOnce());
        expect(window.sessionStorage.getItem("delir:session-end")).toBe("expired");
      });

      it.each([
        ["il token si rinnova", () => fetchIdentity.mockResolvedValue({ callerId: "anna" })],
        ["il server non risponde", () => fetchIdentity.mockRejectedValue(new TypeError("Failed to fetch"))],
      ])("un rifiuto solo non butta fuori se %s", async (_name, prepare) => {
        await enter();
        fetchIdentity.mockClear();
        prepare();
        await act(async () => { requestRejected(); });
        await waitFor(() => expect(fetchIdentity).toHaveBeenCalledOnce());
        expect(screen.getByText("Workspace pronto")).toBeInTheDocument();
        expect(reload).not.toHaveBeenCalled();
      });

      it("chi rientra ritrova il suo disegno, un'altra persona no", async () => {
        window.localStorage.setItem("workspace:bpmn-draft:7", "<xml/>");
        await enter();
        cleanup();
        await enter();
        expect(window.localStorage.getItem("workspace:bpmn-draft:7")).not.toBeNull();
        cleanup();
        fetchIdentity.mockResolvedValue({ callerId: "bruno" });
        mount();
        await waitFor(() => expect(window.localStorage.getItem("workspace:bpmn-draft:7")).toBeNull());
      });
    });
  });
});
