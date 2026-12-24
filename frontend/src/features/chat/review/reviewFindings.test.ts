import { describe, expect, it } from "vitest";

import type { BpmnReview } from "../types";
import { namedHandoffs, reviewFindings } from "./reviewFindings";

const review = (overrides: Partial<BpmnReview>): BpmnReview => ({
  bpmn_model_id: "m",
  process_id: "p",
  source_text: "",
  bpmn_brief: "",
  readiness_score: 5,
  missing_information: [],
  created_at: "",
  updated_at: "",
  ...overrides,
});

describe("reviewFindings", () => {
  it("says each problem once, however many lists repeat it", () => {
    const message = "Non è chiaro chi riceve la merce.";
    const found = reviewFindings(
      review({
        missing_information: [message, "  non è chiaro chi riceve la  merce."],
        quality_report: { blocking_issues: [{ id: "1", message }], warnings: [{ id: "2", message }] },
      }),
    );

    expect(found).toEqual({ toFix: [message], technical: [] });
  });

  it("keeps checks on the notation apart from what the consultant reads", () => {
    const found = reviewFindings(
      review({
        missing_information: ["Soundness: split implicito", "Chi approva?"],
        open_questions: [{ question_id: "q", question: "Chi approva?" }],
        quality_report: {
          blocking_issues: [
            { id: "1", message: "Manca il responsabile del controllo.", category: "responsabilita" },
            { id: "2", message: "Esito x punta a un target non definito.", category: "structural_diagnostic" },
          ],
        },
      }),
    );

    expect(found.toFix).toEqual(["Manca il responsabile del controllo."]);
    expect(found.technical).toEqual(["Esito x punta a un target non definito.", "Soundness: split implicito"]);
  });
});

describe("namedHandoffs", () => {
  it("names roles and documents instead of showing their ids", () => {
    const [handoff] = namedHandoffs({
      actors: [
        { id: "tecnico", label: "Tecnico manutenzione", kind: "role" },
        { id: "acquisti", label: "Acquisti", kind: "team" },
      ],
      data_objects: [{ id: "modulo_richiesta", label: "Modulo di richiesta", kind: "form" }],
      handoffs: [{ id: "h", from_actor_id: "tecnico", to_actor_id: "acquisti", artifact: "modulo_richiesta" }],
    });

    expect(handoff).toMatchObject({ from: "Tecnico manutenzione", to: "Acquisti", what: "Modulo di richiesta" });
  });
});
