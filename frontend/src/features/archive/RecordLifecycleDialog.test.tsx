import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/lib/i18n";
import { HttpError } from "@/lib/http";

const http = vi.fn();

// La spunta di Radix misura il proprio box: jsdom non ha ResizeObserver.
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  },
);

vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (path: string, options?: unknown) => http(path, options) };
});

const { RecordLifecycleDialog } = await import("./RecordLifecycleDialog");

const TARGETS = [
  { kind: "project" as const, id: "p1", name: "Ciclo ordini" },
  { kind: "project" as const, id: "p2", name: "Ciclo passivo" },
];

function impact(id: string, sources: number) {
  return { id, name: id, projects: 1, processes: 2, sources, decisions: 0 };
}

function renderDialog(onDone = vi.fn(), onOpenChange = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <RecordLifecycleDialog
        targets={TARGETS}
        action="delete"
        onOpenChange={onOpenChange}
        onDone={onDone}
      />
    </QueryClientProvider>,
  );
  return { onDone, onOpenChange };
}

afterEach(() => http.mockReset());

describe("RecordLifecycleDialog on several records", () => {
  it("sums the impact the backend counts for each record", async () => {
    http.mockImplementation((path: string) =>
      Promise.resolve(path.includes("p1") ? impact("p1", 3) : impact("p2", 4)),
    );
    renderDialog();

    expect(screen.getByText("Elimina 2 progetti")).toBeVisible();
    expect(screen.getByText("Ciclo passivo")).toBeVisible();
    const sources = await screen.findByText("Fonti");
    expect(sources.nextElementSibling).toHaveTextContent("7");
  });

  it("keeps delete off until the consultant ticks the confirmation", async () => {
    const user = userEvent.setup();
    http.mockImplementation((path: string, options?: { method?: string }) =>
      Promise.resolve(options?.method === "DELETE" ? impact(path, 0) : impact("p", 1)),
    );
    const { onDone, onOpenChange } = renderDialog();

    const submit = screen.getByRole("button", { name: "Elimina definitivamente" });
    expect(submit).toBeDisabled();

    await user.click(screen.getByRole("checkbox"));
    await waitFor(() => expect(submit).toBeEnabled());
    await user.click(submit);

    await waitFor(() => expect(onDone).toHaveBeenCalledWith(["p1", "p2"]));
    expect(onOpenChange).toHaveBeenCalledWith(false);
    const deletes = http.mock.calls.filter(([, options]) => options?.method === "DELETE");
    expect(deletes.map(([path]) => path)).toEqual([
      "/v1/workspace/projects/p1",
      "/v1/workspace/projects/p2",
    ]);
  });

  it("reports which records failed and keeps the others done", async () => {
    const user = userEvent.setup();
    http.mockImplementation((path: string, options?: { method?: string }) => {
      if (options?.method === "DELETE" && path.endsWith("p2")) {
        return Promise.reject(new HttpError(500, "boom", { detail: "Grafo non raggiungibile." }));
      }
      return Promise.resolve(impact("p", 1));
    });
    const { onDone, onOpenChange } = renderDialog();

    await user.click(screen.getByRole("checkbox"));
    const submit = screen.getByRole("button", { name: "Elimina definitivamente" });
    await waitFor(() => expect(submit).toBeEnabled());
    await user.click(submit);

    expect(
      await screen.findByText(/1 su 2 non riusciti\. Ciclo passivo: Grafo non raggiungibile/),
    ).toBeVisible();
    expect(onDone).toHaveBeenCalledWith(["p1"]);
    expect(onOpenChange).not.toHaveBeenCalledWith(false);
  });
});
