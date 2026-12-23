import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { I18nextProvider } from "react-i18next";
import { render, screen } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { setupUser } from "@/test/user";

import { i18n } from "@/lib/i18n";

const http = vi.fn<(path: string) => Promise<unknown>>();

vi.mock("@/lib/http", () => ({ http: (path: string) => http(path) }));

const signOutOfSupabase = vi.fn<(everywhere?: boolean) => Promise<void>>();
vi.mock("@/lib/supabaseSession", () => ({ signOutOfSupabase: (everywhere?: boolean) => signOutOfSupabase(everywhere) }));

const { AccountMenu } = await import("./AccountMenu");

type ApiIdentity = {
  tenant_id: string;
  auth_mode: string;
  auth_enabled: boolean;
  is_admin: boolean;
  caller_id: string;
  has_user_identity: boolean;
  allowed_tenants: string[];
  email?: string | null;
};

function identity(overrides: Partial<ApiIdentity> = {}): ApiIdentity {
  return {
    tenant_id: "studio-frascheri",
    auth_mode: "bearer",
    auth_enabled: true,
    is_admin: false,
    caller_id: "api-client",
    has_user_identity: false,
    allowed_tenants: [],
    ...overrides,
  };
}

function renderMenu() {
  const onOpenSettings = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <I18nextProvider i18n={i18n}>
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    </I18nextProvider>
  );
  render(<AccountMenu onOpenSettings={onOpenSettings} />, { wrapper });
  return { onOpenSettings };
}

beforeAll(async () => {
  await i18n.changeLanguage("it");
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("AccountMenu", () => {
  it("shows the real workspace instead of a name written in the code", async () => {
    http.mockResolvedValue(identity());
    renderMenu();

    // "Marco Bianchi" e "Gruppo DeliR" erano la prima cosa che un cliente
    // leggeva, ed erano false.
    expect(await screen.findByText("studio-frascheri", {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.queryByText(/Marco Bianchi|Gruppo DeliR/)).not.toBeInTheDocument();
  });

  it("says authentication is off when it is off", async () => {
    http.mockResolvedValue(identity({ auth_enabled: false, auth_mode: "local", tenant_id: "local" }));
    renderMenu();

    expect(
      await screen.findByText("Accesso non configurato", {}, { timeout: 5000 }),
    ).toBeInTheDocument();
  });

  it("admits it does not know who the person is, and opens the settings", async () => {
    const user = setupUser();
    http.mockResolvedValue(identity());
    const { onOpenSettings } = renderMenu();

    await user.click(await screen.findByRole("button", { name: /Spazio di lavoro/ }, { timeout: 5000 }));

    expect(await screen.findByText(/non sa ancora chi sei/)).toBeInTheDocument();
    await user.click(screen.getByRole("menuitem", { name: "Impostazioni" }));
    expect(onOpenSettings).toHaveBeenCalled();
  });

  it("does not invent a workspace when the backend cannot be read", async () => {
    http.mockRejectedValue(new Error("backend giu'"));
    renderMenu();

    expect(await screen.findByText("Non disponibile", {}, { timeout: 5000 })).toBeInTheDocument();
  });

  it("with a personal session it says so and offers to sign out", async () => {
    http.mockResolvedValue(identity({ auth_mode: "supabase", caller_id: "2b1e5c1a-0000-4000-8000-000000000001", has_user_identity: true }));
    signOutOfSupabase.mockResolvedValue();
    const reload = vi.fn();
    vi.stubGlobal("location", { ...window.location, reload });
    const user = setupUser();
    renderMenu();

    await user.click(await screen.findByRole("button", { name: /Spazio di lavoro/ }, { timeout: 5000 }));
    expect(screen.getAllByText("Accesso personale").length).toBeGreaterThan(0);
    expect(screen.queryByText(/non sa ancora chi sei/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("menuitem", { name: "Esci" }));

    expect(signOutOfSupabase).toHaveBeenCalledOnce();
    await vi.waitFor(() => expect(reload).toHaveBeenCalledOnce());
    vi.unstubAllGlobals();
  });

  describe("uscire", () => {
    const reload = vi.fn();
    const DRAFT = "workspace:bpmn-draft:7";

    async function choose(item: string) {
      http.mockResolvedValue(identity({ auth_mode: "supabase", has_user_identity: true }));
      vi.stubGlobal("location", { ...window.location, reload });
      const user = setupUser();
      renderMenu();
      await user.click(await screen.findByRole("button", { name: /Spazio di lavoro/ }, { timeout: 5000 }));
      await user.click(await screen.findByRole("menuitem", { name: item }));
      return user;
    }

    afterEach(() => {
      vi.unstubAllGlobals();
      window.localStorage.clear();
    });

    it("toglie dal computer le copie di lavoro e lascia le preferenze", async () => {
      window.localStorage.setItem("delir-sim-scenario:7", "{}");
      window.localStorage.setItem("delir-language", "it");
      signOutOfSupabase.mockResolvedValue();
      await choose("Esci");
      await vi.waitFor(() => expect(reload).toHaveBeenCalledOnce());
      expect(signOutOfSupabase).toHaveBeenCalledWith(false);
      expect(window.localStorage.getItem("delir-sim-scenario:7")).toBeNull();
      expect(window.localStorage.getItem("delir-language")).toBe("it");
    });

    it("con un disegno non salvato chiede prima, e si puo' tornare indietro", async () => {
      window.localStorage.setItem(DRAFT, "<xml/>");
      signOutOfSupabase.mockResolvedValue();
      const user = await choose("Esci");
      await user.click(await screen.findByRole("button", { name: "Torna a salvare" }));
      expect(signOutOfSupabase).not.toHaveBeenCalled();
      expect(window.localStorage.getItem(DRAFT)).not.toBeNull();
    });

    it("chi conferma esce e il disegno non resta", async () => {
      window.localStorage.setItem(DRAFT, "<xml/>");
      signOutOfSupabase.mockResolvedValue();
      const user = await choose("Esci da tutti i dispositivi");
      await user.click(await screen.findByRole("button", { name: "Esci e cancella" }));
      await vi.waitFor(() => expect(reload).toHaveBeenCalledOnce());
      expect(signOutOfSupabase).toHaveBeenCalledWith(true);
      expect(window.localStorage.getItem(DRAFT)).toBeNull();
    });

    it("se gli altri dispositivi non si chiudono resta dentro", async () => {
      signOutOfSupabase.mockRejectedValue(new TypeError("Failed to fetch"));
      await choose("Esci da tutti i dispositivi");
      await vi.waitFor(() => expect(signOutOfSupabase).toHaveBeenCalledWith(true));
      expect(reload).not.toHaveBeenCalled();
    });
  });

  it("with the shared token there is no sign-out to offer", async () => {
    http.mockResolvedValue(identity());
    const user = setupUser();
    renderMenu();

    await user.click(await screen.findByRole("button", { name: /Spazio di lavoro/ }, { timeout: 5000 }));
    expect(screen.queryByRole("menuitem", { name: "Esci" })).not.toBeInTheDocument();
  });

  it("con il login personale chiama l'account con l'email, non con il suo id tecnico", async () => {
    http.mockResolvedValue(
      identity({
        tenant_id: "acct-6f1c2b0e-0000-4000-8000-000000000001",
        auth_mode: "supabase",
        caller_id: "6f1c2b0e-0000-4000-8000-000000000001",
        has_user_identity: true,
        email: "anna@studio.it",
      }),
    );
    renderMenu();
    const user = setupUser();

    await user.click(await screen.findByRole("button", { name: /anna@studio\.it/ }));

    expect(await screen.findByText("Clienti, conversazioni e memoria di questo account sono solo tuoi.")).toBeInTheDocument();
    expect(screen.queryByText(/acct-/)).not.toBeInTheDocument();
  });
});
