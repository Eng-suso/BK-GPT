type Difference = { typical: number; average: number };

/** Se a parita' di gruppo resta meno di meta' della differenza, veniva soprattutto dal gruppo. */
const KEPT = 0.5;

/**
 * Che cosa cambia confrontando solo casi dello stesso gruppo. Mediana e media devono
 * essere d'accordo: se non lo sono si dice, non se ne sceglie una.
 */
export function parityReading(effect: Difference, parity: Difference): "group" | "stays" | "mixed" {
  const stays = (key: keyof Difference) => effect[key] !== 0 && parity[key] / effect[key] >= KEPT;
  if (stays("typical") && stays("average")) return "stays";
  return stays("typical") || stays("average") ? "mixed" : "group";
}

