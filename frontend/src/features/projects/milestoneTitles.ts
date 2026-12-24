import type { Milestone } from "@/contracts/workspace";

export const blankMilestone = (title: string): Milestone => ({ title, status: "planned", completedAt: null });

/** Una tappa rinominata resta raggiunta: lo stato segue la riga, non il testo. */
export function followTitles(current: Milestone[], titles: string[]): Milestone[] {
  if (titles.length === current.length) return titles.map((title, index) => ({ ...current[index], title }));
  // Una riga aggiunta o tolta: prima di lei le righe coincidono, dopo scorrono di uno.
  const changed = titles.findIndex((title, index) => title !== current[index]?.title);
  const at = changed === -1 ? Math.min(titles.length, current.length) : changed;
  return titles.length > current.length
    ? [...current.slice(0, at), blankMilestone(titles[at]), ...current.slice(at)]
    : [...current.slice(0, at), ...current.slice(at + 1)];
}
