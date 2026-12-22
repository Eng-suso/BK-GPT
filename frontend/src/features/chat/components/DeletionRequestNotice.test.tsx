import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { HttpError } from "@/lib/http";
import { i18n } from "@/lib/i18n";
import type { DeletionRequest } from "../api";

const fetchDeletionRequest = vi.fn<(threadId: string) => Promise<DeletionRequest | null>>();
const confirmDeletionRequest = vi.fn();
const cancelDeletionRequest = vi.fn();

vi.mock("../api", async () => ({
  ...(await vi.importActual<typeof import("../api")>("../api")),
  fetchDeletionRequest: (threadId: string) => fetchDeletionRequest(threadId),
  confirmDeletionRequest: (...args: unknown[]) => confirmDeletionRequest(...args),
  cancelDeletionRequest: (...args: unknown[]) => cancelDeletionRequest(...args),
}));

const { DeletionRequestNotice } = await import("./DeletionRequestNotice");
const { useDeletionRequest } = await import("../hooks/useDeletionRequest");

const REQUEST: DeletionRequest = {
  id: "r1",
  kind: "delete_evidence",
  items: ["Laura (2026-12-01)", "Paolo (2026-12-02)"],
};
const toast = vi.fn();

function Harness({ busy = false }: { busy?: boolean }) {
  return <DeletionRequestNotice deletion={useDeletionRequest("t1", busy, toast)} />;
}

function show(busy = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = (value: boolean) => (
    <QueryClientProvider client={client}><Harness busy={value} /></QueryClientProvider>
  );
  const { rerender } = render(view(busy));
  return (value: boolean) => rerender(view(value));
}

beforeEach(async () => {
  await i18n.changeLanguage("it");
  fetchDeletionRequest.mockResolvedValue(REQUEST);
});
afterEach(() => vi.clearAllMocks());

describe("DeletionRequestNotice", () => {
  it("lists what would go and deletes only when the person confirms", async () => {
    confirmDeletionRequest.mockResolvedValue({ status: "deleted", deleted: 2, total: 2 });
    show();
    expect(await screen.findByText("Eliminare queste 2 interviste o note?")).toBeInTheDocument();
    expect(screen.getAllByRole("listitem").map((item) => item.textContent)).toEqual(REQUEST.items);
    expect(screen.getByText(/Si eliminano per sempre testo, riassunto, voce tra le fonti/)).toBeInTheDocument();
    expect(confirmDeletionRequest).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Elimina per sempre" }));

    expect(confirmDeletionRequest).toHaveBeenCalledWith("t1", "r1");
    await waitFor(() => expect(toast).toHaveBeenCalledWith("Eliminati: 2."));
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
  });

  it("keeps everything when the person says no", async () => {
    cancelDeletionRequest.mockResolvedValue(undefined);
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Non eliminare" }));
    expect(confirmDeletionRequest).not.toHaveBeenCalled();
    await waitFor(() => expect(toast).toHaveBeenCalledWith("Non ho eliminato niente."));
  });

  it("shows the new list when the old one is refused", async () => {
    confirmDeletionRequest.mockRejectedValue(new HttpError(409, "gone", null));
    show();
    const button = await screen.findByRole("button", { name: "Elimina per sempre" });
    fetchDeletionRequest.mockResolvedValue({ ...REQUEST, id: "r2", items: ["Laura (2026-12-01)"] });
    await userEvent.click(button);
    expect(await screen.findByText("Eliminare questa intervista o nota?")).toBeInTheDocument();
    expect(toast).toHaveBeenCalledWith(expect.stringContaining("niente è stato eliminato"));
  });

  it("reads the request again when the turn ends", async () => {
    const rerender = show(true);
    expect(fetchDeletionRequest).not.toHaveBeenCalled();
    rerender(false);
    expect(await screen.findByRole("list")).toBeInTheDocument();
  });

  it("says so when it cannot read whether something is waiting", async () => {
    fetchDeletionRequest.mockRejectedValue(new Error("offline"));
    show();
    expect(await screen.findByRole("button", { name: "Riprova" })).toBeInTheDocument();
  });
});
