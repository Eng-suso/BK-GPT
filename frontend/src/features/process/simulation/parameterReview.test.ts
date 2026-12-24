import { describe, expect, it } from "vitest";

import type { MeasuredParameter } from "./eventlog/eventLogTypes";
import { applyAlternative, applyMeasured, applyMeasuredRows, measurableRows, prefillMeasured, confirmParameter, confirmParameters, confirmableKeys, editParameter, parameterRows, prefillDraft, readParameter } from "./parameterReview";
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
const row = (draft: ScenarioDraft, key: string, proposals = all, measured: MeasuredParameter[] = []) =>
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
    expect(confirmableKeys(parameterRows({ draft, template, proposals: [disputed], measured: [] }))).toEqual([]);

    const chosen = applyAlternative(draft, "duration:T_check", disputed.alternatives[1], true);
    expect(row(chosen, "duration:T_check", [disputed])).toMatchObject({ value: 45, status: "confirmed", origin: "interview" });
  });

  it("«Conferma tutti» rende i ruoli pronti per la simulazione", () => {
    const draft = prefillDraft(empty(), all);
    expect(scenarioResourceIssues(draft).ready).toBe(false);

    const done = confirmParameters(draft, confirmableKeys(parameterRows({ draft, template, proposals: all, measured: [] })));
    expect(scenarioResourceIssues(done).ready).toBe(true);
    expect(parameterRows({ draft: done, template, proposals: all, measured: [] }).filter((r) => r.status === "review")).toEqual([]);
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

  const log = { id: "elog_1", name: "fatture.csv" };
  const real = (kind: MeasuredParameter["kind"], target: string | null, value: number, extra: Partial<MeasuredParameter> = {}): MeasuredParameter =>
    ({ kind, target_id: target, parent_id: null, value, observations: 40, reasons: [], ...extra });

  it("il valore misurato si affianca al dichiarato, si usa con una scelta e si può tornare indietro", () => {
    const measured = [real("duration", "T_check", 30)];
    const draft = prefillDraft(empty(), all);
    // 20 dichiarati contro 30 misurati: oltre il 25%, «Conferma tutti» non lo tocca.
    const rows = parameterRows({ draft, template, proposals: all, measured });
    expect(rows.find((r) => r.key === "duration:T_check")).toMatchObject({ value: 20, gap: 0.5, origin: "interview", reasons: ["measured_gap"] });
    expect(confirmableKeys(rows)).not.toContain("duration:T_check");

    const used = applyMeasured(draft, "duration:T_check", measured[0], log, true);
    const after = row(used, "duration:T_check", all, measured);
    expect(after).toMatchObject({ value: 30, status: "confirmed", origin: "log", gap: null });
    expect(after.alternatives.map((a) => a.value)).toEqual([20]);
  });

  it("il log riempie solo ciò che nessuno ha detto o scritto", () => {
    const measured = [real("arrival", null, 60), real("duration", "T_check", 30), real("duration", "T_pay", 8), real("headcount", "buyer", 2),
      real("branch", "F_yes", 71.5, { parent_id: "G1" }), real("branch", "F_no", 28.5, { parent_id: "G1" })];
    const spoken = prefillDraft(empty(), [proposal("duration", "T_check", 20, 2)]);
    const draft = prefillMeasured(editParameter(spoken, "arrival", 45), measured, log);

    expect(draft.arrivalIntervalMinutes).toBe(45);
    expect(draft.tasks.T_check.meanMinutes).toBe(20);
    expect(draft.tasks.T_pay.meanMinutes).toBe(8);
    expect(draft.resources[0]).toMatchObject({ amount: 2, parametersConfirmed: false });
    expect(draft.gateways.G1).toEqual({ F_yes: 71.5, F_no: 28.5 });
    expect(row(draft, "duration:T_pay", [], measured)).toMatchObject({ origin: "log", status: "review" });
    expect(prefillMeasured(draft, measured, log)).toBe(draft);
  });

  it("un valore con una riserva si mostra ma non entra da solo", () => {
    const few = [real("duration", "T_pay", 8, { observations: 3, reasons: ["few_cases"] })];
    const draft = empty();
    expect(prefillMeasured(draft, few, log)).toBe(draft);
    expect(row(draft, "duration:T_pay", [], few)).toMatchObject({ status: "missing", measured: few[0] });
    expect(measurableRows(parameterRows({ draft, template, proposals: [], measured: few }))).toEqual([]);
  });

  it("un log nuovo aggiorna i valori non confermati di quello prima, mai quelli decisi", () => {
    const first = prefillMeasured(empty(), [real("duration", "T_check", 30), real("duration", "T_pay", 8), real("arrival", null, 60)], log);
    const decidedDraft = editParameter(confirmParameter(first, "duration:T_check"), "arrival", 50);
    const next = prefillMeasured(decidedDraft, [real("duration", "T_check", 33), real("duration", "T_pay", 9), real("arrival", null, 70)], { id: "elog_2", name: "nuovo.csv" });
    expect([next.tasks.T_check.meanMinutes, next.tasks.T_pay.meanMinutes, next.arrivalIntervalMinutes]).toEqual([30, 9, 50]);
  });

  it("un log nuovo non tocca un ruolo confermato altrove né una decisione confermata a metà", () => {
    const shares = (yes: number) => [real("branch", "F_yes", yes, { parent_id: "G1" }), real("branch", "F_no", 100 - yes, { parent_id: "G1" })];
    const first = prefillMeasured(empty(), [real("headcount", "buyer", 2), ...shares(70)], log);
    const settled = confirmParameter({ ...first, resources: first.resources.map((r) => ({ ...r, parametersConfirmed: true })) }, "branch:G1/F_yes");
    const measured = [real("headcount", "buyer", 5), ...shares(40)];
    expect(prefillMeasured(settled, measured, { id: "elog_2", name: "nuovo.csv" })).toBe(settled);
    expect(measurableRows(parameterRows({ draft: settled, template, proposals: [], measured }))).toEqual([]);
  });

  it("«Usa valori misurati» sceglie tutte le righe aperte insieme e lascia stare le decise", () => {
    const measured = [real("duration", "T_check", 30), real("duration", "T_pay", 8), real("headcount", "buyer", 2)];
    const draft = confirmParameter(prefillDraft(empty(), all), "duration:T_check");
    const done = applyMeasuredRows(draft, measurableRows(parameterRows({ draft, template, proposals: all, measured })), log);
    expect(done.tasks.T_check.meanMinutes).toBe(20);
    expect(row(done, "duration:T_pay", all, measured)).toMatchObject({ value: 8, status: "confirmed", origin: "log" });
    expect(row(done, "headcount:buyer", all, measured)).toMatchObject({ value: 2, status: "confirmed" });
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
