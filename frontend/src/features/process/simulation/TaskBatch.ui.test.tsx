import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import "@/lib/i18n";

import { SimulationConfigRail } from "./SimulationConfigRail";
import { DEFAULT_SCENARIO, scenarioParameterIssues, scenarioToInput, type ScenarioDraft } from "./simulationScenario";
import type { ScenarioTemplate } from "./simulationTypes";

const TEMPLATE = {
  resources: [],
  standard_calendar: { id: "std", name: "Standard", periods: [{ from_day: "MONDAY", to_day: "FRIDAY", begin: "09:00", end: "17:00" }] },
  tasks: [{ element_id: "T1", name: "Approva", type: "userTask" }],
  gateways: [],
} as unknown as ScenarioTemplate;
const READY: ScenarioDraft = {
  ...structuredClone(DEFAULT_SCENARIO),
  resources: [{ id: "r1", name: "Ufficio", costPerHour: 30, amount: 2, parametersConfirmed: true }],
  tasks: { T1: { meanMinutes: 20, distribution: "norm", resourceId: "r1" } },
};

function Harness() {
  const [draft, setDraft] = React.useState(READY);
  return (
    <>
      <SimulationConfigRail template={TEMPLATE} templateLoading={false} draft={draft} onDraftChange={setDraft}
        isRunning={false} error={null} onRun={() => undefined} focusElementId={null} />
      <output data-testid="draft">{JSON.stringify(draft)}</output>
    </>
  );
}

const current = (): ScenarioDraft => JSON.parse(screen.getByTestId("draft").textContent ?? "{}");

describe("esecuzione a lotti nel pannello (CORE-M7)", () => {
  it("manda i giorni, nell'ordine della settimana, e l'ora; senza giorni blocca il run", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const block = within(document.querySelector('[data-task-batch="T1"]') as HTMLElement);

    await user.click(block.getByRole("checkbox", { name: "Esecuzione a lotti · Approva" }));
    await user.click(block.getByRole("checkbox", { name: "Martedì" }));
    expect((scenarioToInput(current(), null).tasks ?? [])[0]?.batch).toEqual({ days: ["TUESDAY", "FRIDAY"], time: "09:00" });

    await user.click(block.getByRole("checkbox", { name: "Martedì" }));
    await user.click(block.getByRole("checkbox", { name: "Venerdì" }));
    expect(block.getByRole("alert")).toHaveTextContent("Indicare almeno un giorno e un'ora.");
    expect(scenarioParameterIssues(current())).toMatchObject(scenarioParameterIssues({ ...READY, tasks: { T1: { ...READY.tasks.T1!, batch: { days: [], time: "09:00" } } } }));
    expect(scenarioParameterIssues(current())).not.toEqual(scenarioParameterIssues(READY));
  });
});
