import type { LinkSide, LogComparison, ObjectModel, QuantityCheck, Removed } from "./api";

export type CheckedSide = LinkSide & { objectName: string; otherName: string; checks: (QuantityCheck & { log: LogComparison })[] };

/** Un legame ha due versi: si mostrano quelli dichiarati, scelti o visti nei dati; se nessuno lo è, il primo. */
export function checkedLinks(model: ObjectModel, logs: LogComparison[]): CheckedSide[][] {
  const names = new Map(model.objects.map((one) => [one.key, one.name]));
  const checksOf = (side: LinkSide) =>
    logs.flatMap((log) => log.checks.filter((one) => one.object === side.object && one.other === side.other).map((one) => ({ ...one, log })));
  return model.links.map((sides) =>
    sides.map((side) => ({ ...side, objectName: names.get(side.object) ?? side.object, otherName: names.get(side.other) ?? side.other, checks: checksOf(side) })),
  );
}

/** Le relazioni da guardare per prime: contrasti con i dati, poi fonti discordanti. */
export function urgency(sides: CheckedSide[]): number {
  if (sides.some((side) => side.checks.some((check) => check.finding === "broken"))) return 0;
  return sides.some((side) => side.disputed) ? 1 : 2;
}

export const capital = (name: string): string => name.charAt(0).toLocaleUpperCase() + name.slice(1);

/** Un elemento tolto, detto con le sue parti: «ordine – fattura». */
export const removedName = ({ fact }: Removed): string => [fact.object, fact.name ?? fact.detail].filter(Boolean).join(" – ");
