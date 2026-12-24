import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

import { i18n } from "@/lib/i18n";

import type { Diagnostics } from "./eventLogTypes";

const http = vi.fn();
vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (path: string) => http(path) };
});

const { LogDiagnostics } = await import("./LogDiagnostics");
const DAY = 86_400;

function answer(path: string): Diagnostics {
  const query = new URL(path, "http://x").searchParams;
  const segments = query.has("group_by") ? 2 : null;
  const batch = { distinct: query.has("shared_by") ? 25 : null, weekdays: [0.1, 0.1, 0, 0, 0.8, 0, 0] };
  return {
    cases: 100, concluded: 90, closed_by: ["Chiude"], shared_columns: ["Ordine di lavoro"], segment_columns: ["Zona"],
    recurrences: [
      { activity: "Chiude", executions: 100, day_only: false, batches: 10, batched_share: 0.95, batch_size: 9, batch_every: 7 * DAY, ...batch },
      { activity: "Avvisa", executions: 100, day_only: true, batches: 0, batched_share: 0, batch_size: null, batch_every: null, ...batch },
    ],
    deviations: segments ? [] : [{ kind: "repeated", activity: "Verifica", cases: 20, share: 0.222, extra: 7 * DAY, impact: 140 * DAY, segments }],
  };
}

it("ranks the deviations and shows what runs in batches, and when", async () => {
  await i18n.changeLanguage("it");
  http.mockImplementation((path: string) => Promise.resolve(answer(path)));
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <LogDiagnostics eventLogId="elog_1" mappedAt="2026-12-24T10:00:00Z" closedBy={["Chiude"]} />
    </QueryClientProvider>,
  );
  expect(await screen.findByRole("row", { name: /«Verifica» ripetuta/ })).toHaveTextContent("2022%+7g");
  const batches = within(screen.getByRole("region", { name: "Lotti e ricorrenze" }));
  expect(batches.getByRole("row", { name: /^Chiude/ })).toHaveTextContent("Chiude100 righe95%97gvenerdì80%");
  expect(batches.getByRole("row", { name: /^Avvisa/ })).toHaveTextContent("Solo data nel log: lotti non misurabili");

  await user.selectOptions(screen.getByLabelText("Documento comune a più casi"), "Ordine di lavoro");
  await waitFor(() => expect(batches.getByRole("row", { name: /^Chiude/ })).toHaveTextContent("25 esecuzioni distinte"));
  await user.selectOptions(screen.getByLabelText("A parità di"), "Zona");
  expect(await screen.findByText("Nessuno scostamento allunga la durata dei casi.")).toBeInTheDocument();
  expect(http).toHaveBeenLastCalledWith(expect.stringContaining("closed_by=Chiude&shared_by=Ordine+di+lavoro&group_by=Zona"));
});
