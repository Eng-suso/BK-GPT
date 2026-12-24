import { describe, expect, it } from "vitest";

import { applyAlternative, confirmParameter, confirmParameters, confirmableKeys, editParameter, parameterRows, prefillDraft, readParameter } from "./parameterReview";
import { parseScenarioDraft, scenarioResourceIssues, scenarioToInput, seedDraftFromTemplate, DEFAULT_SCENARIO, type ScenarioDraft } from "./simulationScenario";
import type { ParameterProposal, ParameterReason, ScenarioTemplate } from "./simulationTypes";

const template: ScenarioTemplate = {
  tasks: [{ element_id: "T_check", name: "Verifica fattura", type: "task" }, { element_id: "T_pay", name: "Paga", type: "task" }],
  resources: [{ id: "buyer", name: "Ufficio acquisti", kind: "lane", bpmn_id: "L1", pool_name: null, parent_name: null, task_ids: ["T_check", "T_pay"] }],
  gateways: [{ element_id: "G1", name: "Conforme?", type: "exclusiveGateway", branches: [
    { flow_id: "F_yes", flow_name: "Sì", target_name: "Paga" }, { flow_id: "F_no", flow_name: "No", target_name: "Verifica" }] }],
} as ScenarioTemplate;

const alternative = (value: number, claim = 1, reasons: ParameterReason[] = []) => ({
  value, claim_id: claim, statement: "s", quote: "q", quote_verified: true, source_id: "s1", source_name: "intervista.docx", reasons });
const proposal = (kind: ParameterProposal["kind"], target: string | null, value: number, claim = 1, parent: string | null = null): ParameterProposal =>
  ({ kind, target_id: target, parent_id: parent, alternatives: [alternative(value, claim)], suggested: 0 });

const all = [
  proposal("arrival", null, 52), proposal("duration", "T_check", 20, 2), proposal("headcount", "buyer", 3, 3), proposal("hourly_cost", "buyer", 32, 4),
  proposal("branch", "F_yes", 80, 5, "G1"), proposal("branch", "F_no", 20, 5, "G1"),
];
const empty = () => seedDraftFromTemplate(structuredClone(DEFAULT_SCENARIO), template);
const row = (draft: ScenarioDraft, key: string, proposals = all, measured: Map<string, { seconds: number }> | null = null) =>
  parameterRows({ draft, template, proposals, measured }).find((r) => r.key === key)!;

describe("simulazione precompilata dalle interviste", () => {
  it("inserisce ogni valore dove c'è il predefinito e ne ricorda la fonte", () => {
    const draft = prefillDraft(empty(), all);

    expect(draft.arrivalIntervalMinutes).toBe(52);
    expect(draft.tasks.T_check).toMatchObject({ meanMinutes: 20, claims: [{ claimId: 2, label: "intervista.docx" }] });
    expect(draft.resources[0]).toMatchObject({ amount: 3, costPerHour: 32, parametersConfirmed: false });
    expect(draft.gateways.G1).toEqual({ F_yes: 80, F_no: 20 });
    expect(row(draft, "duration:T_check")).toMatchObject({ status: "review", origin: "interview" });
    expect(row(draft, "duration:T_pay")).toMatchObject({ status: "missing", origin: "default" });
  });

  it("non scrive mai sopra un valore del consulente, nemmeno riaprendo", () => {
    const mine = { ...empty(), tasks: { ...empty().tasks, T_check: { ...empty().tasks.T_check, meanMinutes: 45 } } };
    expect(prefillDraft(mine, all).tasks.T_check.meanMinutes).toBe(45);

    const edited = editParameter(prefillDraft(empty(), all), "duration:T_check", 15);
    // 15 è anche il predefinito: resta una scelta del consulente.
    expect(prefillDraft(edited, all)).toBe(edited);
    expect(readParameter(edited, "duration:T_check")).toBe(15);
  });

  it("il valore proposto si ripristina dopo una modifica", () => {
    const edited = editParameter(prefillDraft(empty(), all), "duration:T_check", 45);
    expect(row(edited, "duration:T_check")).toMatchObject({ status: "confirmed", origin: "manual", restorable: 20 });

    const back = editParameter(edited, "duration:T_check", 20);
    expect(row(back, "duration:T_check")).toMatchObject({ origin: "interview", restorable: null });
  });

  it("una proposta da scegliere non entra da sola; scelta, è confermata", () => {
    const disputed: ParameterProposal = { ...proposal("duration", "T_check", 20), alternatives: [alternative(20, 1, ["conflict"]), alternative(45, 2, ["conflict"])], suggested: null };
    const draft = prefillDraft(empty(), [disputed]);
    expect(row(draft, "duration:T_check", [disputed])).toMatchObject({ value: 15, status: "review", reasons: ["conflict"] });
    expect(confirmableKeys(parameterRows({ draft, template, proposals: [disputed], measured: null }))).toEqual([]);

    const chosen = applyAlternative(draft, "duration:T_check", disputed.alternatives[1], true);
    expect(row(chosen, "duration:T_check", [disputed])).toMatchObject({ value: 45, status: "confirmed", origin: "interview" });
  });

  it("«Conferma tutti» rende i ruoli pronti per la simulazione", () => {
    const draft = prefillDraft(empty(), all);
    expect(scenarioResourceIssues(draft).ready).toBe(false);

    const done = confirmParameters(draft, confirmableKeys(parameterRows({ draft, template, proposals: all, measured: null })));
    expect(scenarioResourceIssues(done).ready).toBe(true);
    expect(parameterRows({ draft: done, template, proposals: all, measured: null }).filter((r) => r.status === "review")).toEqual([]);
  });

  it("un ruolo è pronto solo con persone e costo confermati, anche se predefiniti o scritti a mano", () => {
    let draft = confirmParameter(empty(), "headcount:buyer");
    expect(scenarioResourceIssues(draft).ready).toBe(false);
    expect(row(draft, "headcount:buyer", []).status).toBe("confirmed");

    draft = editParameter(draft, "hourly_cost:buyer", 28);
    // Scritto dal consulente: è già deciso, senza un altro clic.
    expect(row(draft, "hourly_cost:buyer", [])).toMatchObject({ status: "confirmed", origin: "manual" });
    expect(scenarioResourceIssues(draft).ready).toBe(true);
  });

  it("cambiare un ruolo letto nell'intervista lo decide, e la proposta resta ripristinabile", () => {
    const draft = editParameter(prefillDraft(empty(), all), "headcount:buyer", 4);
    expect(row(draft, "headcount:buyer")).toMatchObject({ value: 4, status: "confirmed", origin: "manual", restorable: 3 });
    expect(scenarioResourceIssues(confirmParameter(draft, "hourly_cost:buyer")).ready).toBe(true);
    // Un valore impossibile non conferma niente.
    expect(row(editParameter(draft, "headcount:buyer", 0), "headcount:buyer").status).toBe("review");
    expect(row(editParameter(draft, "headcount:buyer", 3), "headcount:buyer")).toMatchObject({ status: "review", origin: "interview" });
  });

  it("con due rami l'altro è ciò che resta", () => {
    expect(editParameter(empty(), "branch:G1/F_yes", 70).gateways.G1).toEqual({ F_yes: 70, F_no: 30 });
  });

  it("il valore misurato nel log si affianca al dichiarato e si può usare", () => {
    const measured = new Map([["T_check", { seconds: 1800 }]]);
    const draft = prefillDraft(empty(), all);
    expect(row(draft, "duration:T_check", all, measured)).toMatchObject({ value: 20, measured: 30, origin: "interview" });
    expect(row(editParameter(draft, "duration:T_check", 30), "duration:T_check", all, measured)).toMatchObject({ origin: "log", restorable: 20 });
  });

  it("l'origine resta dopo il salvataggio e non cambia la richiesta di simulazione", () => {
    const draft = confirmParameters(prefillDraft(empty(), all), ["headcount:buyer", "hourly_cost:buyer"]);
    const saved = parseScenarioDraft(JSON.parse(JSON.stringify(draft)));
    expect(saved.parameterOrigins).toEqual(draft.parameterOrigins);
    const plain = { ...draft, parameterOrigins: undefined };
    expect(scenarioToInput(draft, "m")).toEqual(scenarioToInput(plain, "m"));
    expect(parseScenarioDraft({ parameterOrigins: { a: null, b: { value: "x" }, c: { value: 1 } } }).parameterOrigins).toEqual({ c: { value: 1 } });
  });

  it("seme casuale: precompilare due volte dà la stessa bozza e nessun valore scritto a mano cambia", () => {
    const seed = Math.floor(Math.random() * 2 ** 31);
    let state = seed;
    const next = (n: number) => { state = (state * 1103515245 + 12345) % 2147483648; return Math.floor((state / 2147483648) * n); };
    const keys = ["arrival", "duration:T_check", "duration:T_pay", "headcount:buyer", "hourly_cost:buyer", "branch:G1/F_yes"];
    for (let i = 0; i < 200; i += 1) {
      let draft = empty();
      const mine = new Map<string, number>();
      for (const key of keys) if (next(2)) { const value = 61 + next(30); draft = editParameter(draft, key, value); mine.set(key, value); }
      const filled = prefillDraft(draft, all);
      for (const [key, value] of mine) expect(readParameter(filled, key), `seme ${seed}, ${key}`).toBe(value);
      expect(prefillDraft(filled, all), `seme ${seed}`).toBe(filled);
    }
  });
});
