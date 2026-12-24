import { LINKED, TO_CHECK, type DocumentKind, type DocumentPair, type Documents, type Finding } from "./documentsApi";

export const MIN_KINDS = 2;
export const MAX_KINDS = 4;

export const isComplete = (kinds: DocumentKind[]) => kinds.length >= MIN_KINDS && kinds.every((kind) => kind.step);

export const kindsOf = (documents: Documents): DocumentKind[] =>
  documents.kinds.map((kind) => ({ step: kind.step, cancelledBy: kind.cancelled_by ?? "" }));

/** I passi ancora liberi: un passo e' un documento solo, o il suo annullamento. */
export function freeSteps(steps: string[], kinds: DocumentKind[], keep: string): string[] {
  const taken = new Set(kinds.flatMap((kind) => [kind.step, kind.cancelledBy]));
  return steps.filter((step) => step === keep || !taken.has(step));
}

function casesWith(pair: DocumentPair, finding: Finding): number {
  if (finding === "early") return pair.early_cases;
  if (finding === "repeated") return pair.repeated_cases;
  if (finding === "over" || finding === "under" || finding === "ahead") return pair.balance?.[finding] ?? 0;
  return pair.outcomes.find((item) => item.outcome === finding)?.cases ?? 0;
}

export type FoundCases = { finding: Finding; cases: number };

/** Che cosa non torna fra due documenti, prima cio' che puo' costare di piu'. */
export const toCheck = (pair: DocumentPair): FoundCases[] =>
  TO_CHECK.map((finding) => ({ finding, cases: casesWith(pair, finding) })).filter((item) => item.cases > 0);

export const waiting = (pair: DocumentPair): FoundCases | null => {
  const cases = casesWith(pair, "recent");
  return cases ? { finding: "recent", cases } : null;
};

/** Quanti documenti hanno il loro successivo, e con quale prova. */
export function matched(pair: DocumentPair): { total: number; proofs: { proof: (typeof LINKED)[number]; documents: number }[] } {
  const proofs = LINKED.map((proof) => ({ proof, documents: pair.outcomes.find((item) => item.outcome === proof)?.firsts ?? 0 })).filter((item) => item.documents > 0);
  return { total: proofs.reduce((sum, item) => sum + item.documents, 0), proofs };
}
