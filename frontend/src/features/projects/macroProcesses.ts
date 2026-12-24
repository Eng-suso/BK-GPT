import { ROUTES } from "@/app/routes";
import type { MacroProcess, ProjectProcess } from "@/contracts/workspace";
import { withoutDivided } from "@/features/process/split/splitPlan";

import type { MacroProcessChange } from "./api";

export type MacroDraft = {
  name: string;
  owner: string;
  parentId: string | null;
  /** Il posto fra quelli con lo stesso padre, da zero. */
  position: number;
  processIds: string[];
};

/** Gli altri macroprocessi con lo stesso padre, nel loro ordine. */
export function siblingsOf(macros: MacroProcess[], parentId: string | null, macro: MacroProcess | null): MacroProcess[] {
  return macros.filter(one => one.parent_id === parentId && one.id !== macro?.id);
}

/** Chi puo' contenerlo: non se stesso, ne' quello che gia' contiene. L'elenco mette ogni padre prima dei figli. */
export function parentChoices(macros: MacroProcess[], macro: MacroProcess | null): MacroProcess[] {
  if (!macro) return macros;
  const inside = new Set([macro.id]);
  for (const one of macros) if (one.parent_id && inside.has(one.parent_id)) inside.add(one.id);
  return macros.filter(one => !inside.has(one.id));
}

/**
 * Solo cio' che il consulente ha cambiato: il resto potrebbe averlo cambiato qualcun altro nel frattempo.
 * `macros` e' l'elenco letto all'apertura, lo stesso su cui il consulente ha scelto il posto.
 */
export function macroChange(draft: MacroDraft, macro: MacroProcess | null, macros: MacroProcess[]): MacroProcessChange {
  const whole = { name: draft.name.trim(), owner: draft.owner.trim(), parent_id: draft.parentId, position: draft.position, process_ids: draft.processIds };
  if (!macro) return whole;
  const place = macros.filter(one => one.parent_id === macro.parent_id).findIndex(one => one.id === macro.id);
  const moved = draft.parentId !== macro.parent_id;
  return {
    ...(whole.name !== macro.name && { name: whole.name }),
    ...(whole.owner !== macro.owner && { owner: whole.owner }),
    ...(moved && { parent_id: whole.parent_id }),
    ...((moved || whole.position !== place) && { position: whole.position }),
    ...(JSON.stringify(whole.process_ids) !== JSON.stringify(macro.process_ids) && { process_ids: whole.process_ids, previous_process_ids: macro.process_ids }),
  };
}

/** Da quello piu' grande fino a chi contiene questo, escluso. */
export function macrosAbove(macros: MacroProcess[], macro: MacroProcess): MacroProcess[] {
  const above: MacroProcess[] = [];
  let next = macros.find(one => one.id === macro.parent_id);
  while (next && !above.includes(next)) {
    above.unshift(next);
    const parentId = next.parent_id;
    next = macros.find(one => one.id === parentId);
  }
  return above;
}

/** I processi di un macroprocesso nell'ordine in cui si lavora: i suoi, poi quelli dei macroprocessi che contiene. */
export function processesInside(macros: MacroProcess[], macro: MacroProcess, processes: ProjectProcess[]): ProjectProcess[] {
  const byId = new Map(withoutDivided(processes).map(process => [process.id, process]));
  const outside = new Set(parentChoices(macros, macro).map(one => one.id));
  const ids = new Set(macros.filter(one => !outside.has(one.id)).flatMap(one => one.process_ids));
  return [...ids].flatMap(id => byId.get(id) ?? []);
}

/** Il disegno di un processo, aperto da un macroprocesso: da li' si torna e si passa agli altri. */
export function flowInside(macroId: string, process: ProjectProcess, view = "canvas"): string {
  return `${ROUTES.projects.process(process.projectId, process.id)}?${new URLSearchParams({ view, macro: macroId })}`;
}
