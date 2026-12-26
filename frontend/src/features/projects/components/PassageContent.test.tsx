import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ProjectProcess } from "@/contracts/workspace";
import { i18n } from "@/lib/i18n";
import type { HandoffContent } from "../handoffContents";

const http = vi.fn();
vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (...call: unknown[]) => http(...call) };
});
const { PassageContent } = await import("./PassageContent");

const process = (id: string, name: string) => ({ id, name }) as ProjectProcess;
const content: HandoffContent = {
  from_process_id: "sales", to_process_id: "plan", what: "<b>Ordine</b> confermato", channel: "Email", wait_minutes: 960, incomplete_percent: 0, note: "", updated_at: "2026-12-25",
};
const PATH = "/v1/workspace/clients/acme/handoff-contents/sales/plan";

function show(saved?: HandoffContent) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><PassageContent clientId="acme" from={process("sales", "Commerciale")} to={process("plan", "Pianificazione")} content={saved} /></QueryClientProvider>);
  return userEvent.setup();
}

beforeEach(async () => { http.mockReset(); await i18n.changeLanguage("it"); });

describe("PassageContent", () => {
  it("reads as text what was written, with only the facts that are known", () => {
    show(content);
    expect(screen.getByText("<b>Ordine</b> confermato")).toBeVisible();
    expect(screen.getByText("16h")).toBeVisible();
    expect(screen.getByText("0%")).toBeVisible();
    expect(screen.queryByText("Note")).toBeNull();
  });

  it("does not send what the server would refuse, then sends the corrected values", async () => {
    http.mockResolvedValue(undefined);
    const user = show();
    await user.click(screen.getByRole("button", { name: "Descrivi il passaggio: Commerciale → Pianificazione" }));
    await user.click(screen.getByRole("button", { name: "Salva modifiche" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Indicare l’informazione trasferita.");
    expect(screen.getByLabelText(/Informazione trasferita/)).toHaveAttribute("aria-invalid", "true");
    await user.type(screen.getByLabelText(/Informazione trasferita/), "Ordine");
    await user.type(screen.getByLabelText("Attesa tipica"), "due");
    await user.click(screen.getByRole("button", { name: "Salva modifiche" }));
    expect(screen.getByRole("alert")).toHaveTextContent("L’attesa deve essere un numero");
    expect(http).not.toHaveBeenCalled();
    await user.clear(screen.getByLabelText("Attesa tipica"));
    await user.type(screen.getByLabelText("Attesa tipica"), "1,5");
    await user.type(screen.getByLabelText("Passaggi incompleti (%)"), "30");
    await user.click(screen.getByRole("button", { name: "Salva modifiche" }));
    await waitFor(() => expect(http).toHaveBeenCalledWith(PATH, { method: "PUT", body: { what: "Ordine", channel: "", wait_minutes: 90, incomplete_percent: 30, note: "" } }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("keeps the window and the text open when saving fails", async () => {
    http.mockRejectedValue(new Error("rete"));
    const user = show(content);
    await user.click(screen.getByRole("button", { name: /Modifica/ }));
    await user.click(screen.getByRole("button", { name: "Salva modifiche" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("rete");
    expect(screen.getByLabelText(/Informazione trasferita/)).toHaveValue(content.what);
  });

  it("removes the description", async () => {
    http.mockResolvedValue(undefined);
    const user = show(content);
    await user.click(screen.getByRole("button", { name: /Modifica/ }));
    await user.click(screen.getByRole("button", { name: "Rimuovi descrizione" }));
    await waitFor(() => expect(http).toHaveBeenCalledWith(PATH, { method: "DELETE" }));
  });
});
