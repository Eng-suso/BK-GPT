import type { BpmnReview, ProcessUnderstandingSummary } from "../types";

/** La categoria che il runtime dà alle verifiche sulla struttura del piano. */
const TECHNICAL_CATEGORY = "structural_diagnostic";
/** "Il piano non è ancora stato valutato": lo dice già la valutazione stessa. */
const NOT_JUDGED_CATEGORY = "quality_evaluator";

const folded = (value: string) => value.trim().replace(/\s+/g, " ").toLocaleLowerCase();

const distinct = (messages: string[], except: string[] = []) => {
  const seen = new Set(except.map(folded));
  return messages.filter((message) => {
    const key = folded(message);
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
};

export type ReviewFindings = {
  /** Cosa manca al racconto del processo, in parole di lavoro. */
  toFix: string[];
  /** Le verifiche sulla forma del disegno, per chi conosce la notazione. */
  technical: string[];
};

/**
 * Divide i rilievi fra ciò che legge il consulente e ciò che serve a chi disegna.
 *
 * La stessa frase arriva da più parti (informazioni mancanti, blocchi, avvisi):
 * qui compare una volta sola, e le domande restano nella scheda Decisioni.
 */
export function reviewFindings(review: BpmnReview): ReviewFindings {
  const issues = [
    ...(review.quality_report?.blocking_issues ?? []),
    ...(review.quality_report?.warnings ?? []),
  ].filter((item) => item.category !== NOT_JUDGED_CATEGORY);
  const isTechnical = (category?: string) => category === TECHNICAL_CATEGORY;
  const questions = [
    ...(review.open_questions ?? []).map((item) => item.question),
    ...(review.process_understanding?.unknowns ?? []).map((item) => item.question),
  ];
  const toFix = distinct(
    issues.filter((item) => !isTechnical(item.category)).map((item) => item.message),
    questions,
  );
  const technical = distinct(
    [
      ...issues.filter((item) => isTechnical(item.category)).map((item) => item.message),
      ...(review.missing_information ?? []),
    ],
    [...questions, ...toFix],
  );
  return { toFix, technical };
}

export type ReviewState = "ready" | "questions" | "check";

/** A che punto è la review: pronta, in attesa di risposte, o da controllare. */
export function reviewState(review: BpmnReview): ReviewState {
  if (review.quality_report?.approval_recommendation === "ready_to_generate") return "ready";
  return (review.open_questions ?? []).some((item) => !item.answer) ? "questions" : "check";
}

export type NamedHandoff = { from?: string; to?: string; what?: string };

/** I passaggi di mano con i nomi che il piano dà a ruoli e documenti, mai con gli id. */
export function namedHandoffs(understanding: ProcessUnderstandingSummary): NamedHandoff[] {
  const actors = new Map((understanding.actors ?? []).map((item) => [item.id, item.label]));
  const documents = new Map((understanding.data_objects ?? []).map((item) => [item.id, item.label]));
  return (understanding.handoffs ?? []).map((item) => ({
    from: actors.get(item.from_actor_id ?? ""),
    to: actors.get(item.to_actor_id ?? ""),
    what: (item.artifact && (documents.get(item.artifact) ?? item.artifact)) || item.trigger || undefined,
  }));
}
