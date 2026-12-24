import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { i18n } from "@/lib/i18n";

import type { Timings } from "./eventLogTypes";

const http = vi.fn();
vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (path: string) => http(path) };
});

const { SegmentTimes } = await import("./SegmentTimes");

const DAY = 86_400;
const STEPS = ["Apre", "Assegna", "Risolve", "Ritira"];

function answer(path: string): Timings {
  const query = new URL(path, "http://x").searchParams;
  const segments = query.getAll("group_by").length > 0;
  return {
    cases: 100, closed_by: ["Risolve"], cancelled_by: query.getAll("cancelled_by"),
    populations: query.get("cancelled_by") ? { concluded: 80, cancelled: 12, open: 8 } : { concluded: 80, cancelled: 0, open: 20 },
    steps: STEPS, columns: ["Sede", "Canale"],
    pairs: query.getAll("first").map((first, index) => ({
      first, then: query.getAll("then")[index]!, spread: { cases: 80, typical: 2 * DAY, average: 5 * DAY, p90: 9 * DAY }, unfinished: 20, overlapping: 0,
      segments: segments ? [{ value: "Roma", cases: 60, spread: { cases: 55, typical: DAY, average: 3 * DAY, p90: 6 * DAY }, measured: 55 }, { value: "Bari", cases: 20, spread: null, measured: 4 }] : [],
    })),
    other_segments: 0, unassigned: segments ? 3 : 0,
  };
}

describe("SegmentTimes", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("it");
    http.mockReset();
    http.mockImplementation((path: string) => Promise.resolve(answer(path)));
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <SegmentTimes eventLogId="elog_1" mappedAt="2026-12-24T10:00:00Z" closedBy={["Risolve"]} />
      </QueryClientProvider>,
    );
  });

  it("measures several intervals on the chosen population, segment by segment", async () => {
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Attività iniziale"), "Apre");
    await user.selectOptions(screen.getByLabelText("Attività finale"), "Assegna");
    await user.click(screen.getByRole("button", { name: "Aggiungi intervallo" }));
    // La fine del primo e' l'inizio del secondo.
    expect(screen.getByLabelText("Attività iniziale")).toHaveValue("Assegna");
    await user.selectOptions(screen.getByLabelText("Attività finale"), "Risolve");
    await user.click(screen.getByRole("button", { name: "Aggiungi intervallo" }));
    await user.selectOptions(screen.getByLabelText("Popolazione"), "Casi conclusi");
    await user.selectOptions(screen.getByLabelText("Segmentazione"), "Sede");

    const table = within(await screen.findByRole("region", { name: "Assegna → Risolve" }));
    expect(await table.findByRole("row", { name: /Roma/ })).toHaveTextContent("Roma55 casi3g1g6g");
    expect(table.getByRole("row", { name: /Bari/ })).toHaveTextContent("Meno di 10 tempi misurati");
    expect(http).toHaveBeenLastCalledWith(expect.stringContaining("first=Apre&then=Assegna&first=Assegna&then=Risolve&population=concluded&closed_by=Risolve&group_by=Sede"));

    expect(table.getByRole("row", { name: /^Casi conclusi/ })).toHaveTextContent("80 casi");
    await user.click(screen.getByRole("button", { name: "Rimuovi Apre → Assegna" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Apre → Assegna" })).toBeNull());
  });

  it("separates cancelled cases once the consultant says what cancels", async () => {
    const user = userEvent.setup();
    const cancelling = await screen.findByLabelText("Attività di annullamento");
    expect(within(cancelling).queryByRole("option", { name: "Risolve" })).toBeNull();
    await user.selectOptions(cancelling, "Ritira");
    expect(await screen.findByText("12")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Attività di annullamento"), "Nessuna");
    await waitFor(() => expect(screen.queryByText("12")).toBeNull());
  });
});
