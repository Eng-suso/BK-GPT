type Difference = { typical: number; average: number };
type Outcome = "stays" | "shrinks" | "changes";

/** Se a parita' di gruppo resta meno di meta' della differenza, il passo da solo non la spiega. */
const KEPT = 0.5;

function outcome(before: number, after: number): Outcome {
  if (Math.abs(after) < Math.abs(before) * KEPT) return "shrinks";
  return before * after > 0 || (before === 0 && after === 0) ? "stays" : "changes";
}

/**
 * Che cosa succede alla differenza confrontando solo casi dello stesso gruppo: resta, si
 * riduce, o cambia verso. Mediana e media devono essere d'accordo: se non lo sono si
 * dice, non se ne sceglie una.
 */
export function parityReading(effect: Difference, parity: Difference): Outcome | "mixed" {
  const typical = outcome(effect.typical, parity.typical);
  return typical === outcome(effect.average, parity.average) ? typical : "mixed";
}

/** Se il margine arriva allo zero la differenza media puo' essere un caso. */
export function crossesZero(effect: { average: number; average_margin: number }): boolean {
  return Math.abs(effect.average) <= effect.average_margin;
}
