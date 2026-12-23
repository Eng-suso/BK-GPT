import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import "@/lib/i18n";

import { ScenarioEffects } from "./ScenarioEffects";
import { arrivalShift, type RuleEffectStatus } from "./scenarioEffects";
import type { ScenarioDelta } from "./scenarioWorkspace";

const answers: { rules: unknown; downstream: unknown } = { rules: { rules: [] }, downstream: { processes: [] } };
vi.mock("@/lib/http", () => ({ http: async (url: string) => (url.includes("downstream") ? answers.downstream : answers.rules) }));

const rule = (id: string, step: string, status: RuleEffectStatus, violated = 0) => ({
  id, text: "", rule: { kind: "must_happen", step, other: null, within_days: null, times: null, when: status === "condition" ? { column: "Importo", operator: "at_least", value: null, number: 5 } : null },
  status, today_violated: 0, today_cases: 100, proposed_violated: violated, proposed_cases: 100,
});
const single = (delta: number) => ({ kind: "single", delta, direction: delta < 0 ? "better" : "worse" }) as ScenarioDelta;
const show = (cycle: ScenarioDelta | null) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ScenarioEffects bpmnModelId="m" scenarioId={2} todayRunId={1} runId={3} cycle={cycle} />
  </QueryClientProvider>,
);

beforeEach(() => Object.assign(answers, { rules: { rules: [] }, downstream: { processes: [] } }));

describe("ScenarioEffects (M7)", () => {
  it("puts a broken rule first and never calls an unknown one respected", async () => {
    // Nell'ordine del server: le peggiori prima (`drawing_effects.STATUSES`).
    answers.rules = { rules: [rule("c", "Approva", "broken", 30), rule("b", "Fattura", "condition", 4), rule("a", "Ricevi", "kept")] };
    show(single(-60));
    await screen.findByText("Violata dalla proposta");
    const lines = [...document.querySelectorAll("[data-status]")].map((line) => line.getAttribute("data-status"));
    expect(lines).toEqual(["broken", "condition", "kept"]);
    expect(screen.getByText("Da verificare")).toBeInTheDocument();
    expect(screen.getByText(/la simulazione non conosce quel dato/)).toBeInTheDocument();
    expect(screen.getByText("Un’altra regola resta rispettata")).toBeInTheDocument();
  });

  it("says there is nothing to check instead of staying silent", async () => {
    show(null);
    expect(await screen.findByText(/Nessuna regola salvata/)).toBeInTheDocument();
    expect(await screen.findByText(/non mostrano altri processi/)).toBeInTheDocument();
  });

  it("shows the failure, never an empty list", async () => {
    answers.rules = [];
    show(null);
    expect(await screen.findByText("Regole e processi a valle non si sono caricati.")).toBeInTheDocument();
    expect(screen.queryByText(/Nessuna regola salvata/)).not.toBeInTheDocument();
  });

  it("moves only the cases that start after this process", async () => {
    const process = { from_name: "Acquisti", steps: 1, linked: 100, wait: null };
    answers.downstream = { processes: [{ ...process, process_id: "p", name: "Pagamenti", after: 80 }, { ...process, process_id: "s", name: "Solleciti", after: 0 }] };
    show(single(3600));
    expect(await screen.findByText("I casi arrivano in media 1h dopo.")).toBeInTheDocument();
    expect(screen.getByText(/Nessuno spostamento: i suoi casi cominciano prima/)).toBeInTheDocument();
    expect(screen.getByText(/l’attesa fra un processo e l’altro resta quella di oggi/)).toBeInTheDocument();
  });
});

it("an unclear difference is not a shift", () => {
  const interval = (verdict: string) => ({ kind: "interval", method: "welch", value: { verdict, delta: -500 } }) as unknown as ScenarioDelta;
  expect([arrivalShift(null), arrivalShift(interval("unclear")), arrivalShift(interval("better")), arrivalShift(single(0))]).toEqual([null, null, -500, null]);
});
