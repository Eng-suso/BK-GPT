import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { HttpError } from "@/lib/http";
import { i18n } from "@/lib/i18n";

import { parityReading } from "./comparisonView";
import type { Comparison } from "./eventLogTypes";

const http = vi.fn();
vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (path: string) => http(path) };
});

// Hanno le loro chiamate e le loro prove (SegmentTimes.test.tsx, LogDiagnostics.test.tsx).
vi.mock("./LogDiagnostics", () => ({ LogDiagnostics: () => null }));
vi.mock("./SegmentTimes", () => ({ SegmentTimes: () => null }));

const { ComparisonStep } = await import("./ComparisonStep");

const DAY = 86_400;
const BASE: Comparison = {
  cases: 100, concluded: 95, closed_by: ["Paga"], other_endings: [{ activity: "Annulla", cases: 5 }], steps: ["Ordine", "Sblocca", "Paga"], columns: ["Fornitore", "Area"],
  repeats: [{ activity: "Sblocca", cases: 8, extra: 11 }], repeated_cases: 8,
  transition: null, groups: [], other_groups: 0, effect: null, parity: null,
};

/** Risponde come il backend: solo cio' che la domanda chiede. */
function answer(path: string): Comparison {
  const query = new URL(path, "http://x").searchParams;
  const group = query.get("group_by");
  const step = query.get("step");
  const closing = query.getAll("closed_by");
  return {
    ...BASE,
    ...(closing.length ? { closed_by: closing, ...(closing.length > 1 ? { concluded: 100, other_endings: [] } : {}) } : {}),
    transition: query.get("first") && query.get("then") ? { spread: { cases: 90, typical: 4 * DAY, average: 9 * DAY, p90: 20 * DAY }, unfinished: 5, overlapping: 2 } : null,
    groups: group ? [{ value: "Rossi", duration: { cases: 40, typical: 50 * DAY, average: 60 * DAY, p90: 90 * DAY }, transition: null, repeated_share: 0.1, step_share: step ? 0.75 : null }] : [],
    other_groups: group ? 3 : 0,
    effect: step ? { cases_with: 30, cases_without: 65, typical: 21 * DAY, average: 26 * DAY, average_margin: 4 * DAY } : null,
    parity: step && group ? { groups: 2, cases_with: 28, cases_without: 50, typical: -DAY, average: 3 * DAY, average_margin: 5 * DAY } : null,
  };
}

function renderStep() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onNext = vi.fn();
  render(<QueryClientProvider client={client}><ComparisonStep eventLogId="elog_1" mappedAt="2026-12-22T10:00:00Z" onNext={onNext} /></QueryClientProvider>);
  return { onNext };
}

describe("ComparisonStep", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("it");
    http.mockReset();
    http.mockImplementation((path: string) => Promise.resolve(answer(path)));
  });

  it("shows median and average of the time between two chosen steps", async () => {
    const user = userEvent.setup();
    renderStep();
    await user.selectOptions(await screen.findByLabelText("Da"), "Ordine");
    await user.selectOptions(screen.getByLabelText("A"), "Paga");

    expect(await screen.findByText("4g")).toBeInTheDocument();
    expect(screen.getByText("9g")).toBeInTheDocument();
    expect(screen.getByText(/5 casi hanno il primo passo ma non il secondo/)).toBeInTheDocument();
    expect(screen.getByText(/In 2 casi il secondo passo finisce mentre il primo è ancora in corso/)).toBeInTheDocument();
  });

  it("lets the consultant count another way the process ends", async () => {
    const user = userEvent.setup();
    renderStep();
    await user.click(await screen.findByRole("button", { name: "«Annulla» è un finale" }));
    expect(await screen.findByText(/100 casi conclusi su 100/)).toBeInTheDocument();
    expect(http).toHaveBeenLastCalledWith(expect.stringContaining("closed_by=Paga&closed_by=Annulla"));

    await user.click(screen.getByRole("button", { name: "Togli il finale «Annulla»" }));
    expect(await screen.findByText(/95 casi conclusi su 100/)).toBeInTheDocument();
  });

  it("says when the weight of a step comes from the group and not from the step", async () => {
    const user = userEvent.setup();
    renderStep();
    await user.selectOptions(await screen.findByLabelText("Passo"), "Sblocca");
    expect(await screen.findByText("21g in più")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("A parità di"), "Fornitore");
    expect(await screen.findByText("A parità di «Fornitore» più di metà della differenza sparisce: il passo da solo non la spiega.")).toBeInTheDocument();
    expect(screen.getByText("1g in meno")).toBeInTheDocument();
    expect(screen.getByText("± 5g")).toBeInTheDocument();
    expect(screen.getByText(/può essere un caso/)).toBeInTheDocument();
    const groups = within(screen.getByRole("region", { name: "Gruppi di casi a confronto" }));
    expect(groups.getByRole("row", { name: /Rossi/ })).toHaveTextContent("75%");
    expect(screen.getByText(/3 altri gruppi non compaiono/)).toBeInTheDocument();
  });

  it("compares within the same value of two columns together", async () => {
    const user = userEvent.setup();
    renderStep();
    await user.selectOptions(await screen.findByLabelText("Passo"), "Sblocca");
    await user.selectOptions(screen.getByLabelText("A parità di"), "Fornitore");
    await user.selectOptions(screen.getAllByLabelText("Insieme a")[0]!, "Area");

    expect(await screen.findByRole("columnheader", { name: "Fornitore · Area" })).toBeInTheDocument();
    expect(screen.getByText(/^A parità di «Fornitore · Area»/)).toBeInTheDocument();
    expect(http).toHaveBeenLastCalledWith(expect.stringContaining("group_by=Fornitore&group_by=Area"));

    await user.click(screen.getAllByRole("button", { name: "Togli «Area»" })[0]!);
    expect(await screen.findByRole("columnheader", { name: "Fornitore" })).toBeInTheDocument();
  });

  it("keeps the labels of the answer on screen until the new numbers arrive", async () => {
    const user = userEvent.setup();
    renderStep();
    await user.selectOptions(await screen.findByLabelText("Dividi i casi per"), "Fornitore");
    await screen.findByRole("columnheader", { name: "Fornitore" });

    http.mockReturnValueOnce(new Promise(() => {}));
    await user.selectOptions(screen.getByLabelText("Passo"), "Sblocca");
    expect(screen.queryByText(/Servono almeno 10 casi/)).toBeNull();
    expect(screen.queryByRole("columnheader", { name: "Con il passo" })).toBeNull();
  });

  it("lists repeated steps and lets the consultant go on", async () => {
    const { onNext } = renderStep();
    expect(await screen.findByText("8 casi su 100 (8%) ripetono almeno un passo.")).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "Sblocca 8 11" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Avanti" }));
    expect(onNext).toHaveBeenCalled();
  });

  it("explains a failure and tries again", async () => {
    http.mockRejectedValueOnce(new HttpError(500, "errore"));
    renderStep();
    await userEvent.click(await screen.findByRole("button", { name: "Riprova" }));
    expect(await screen.findByLabelText("Passo")).toBeInTheDocument();
  });
});

describe("parityReading", () => {
  it("concludes only when median and average agree", () => {
    const effect = { typical: 20, average: 20 };
    expect(parityReading(effect, { typical: 0, average: 5 })).toBe("shrinks");
    expect(parityReading(effect, { typical: 18, average: 15 })).toBe("stays");
    expect(parityReading(effect, { typical: 0, average: 15 })).toBe("mixed");
    expect(parityReading(effect, { typical: -20, average: -20 })).toBe("changes");
    expect(parityReading({ typical: 0, average: 0 }, { typical: 9, average: 9 })).toBe("changes");
  });
});
