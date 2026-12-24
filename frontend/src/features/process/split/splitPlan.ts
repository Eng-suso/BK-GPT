import type { ProjectProcess } from "@/contracts/workspace";
import type { SplitGroup, SplitState } from "./api";

type Phase = SplitState["phases"][number];

/** I gruppi da cui parte il consulente: la sua scelta se vale ancora, poi la proposta, poi una fase ciascuno. */
export function startingGroups({ phases, proposal, decision }: Pick<SplitState, "phases" | "proposal" | "decision">): SplitGroup[] {
  const all = phases.map(phase => phase.id).join("\n");
  const whole = (groups: SplitGroup[]) => groups.flatMap(group => group.phase_ids).join("\n") === all;
  const decided = (decision?.processes ?? []).map(({ name, unit, phase_ids }) => ({ name, unit, phase_ids }));
  if (decided.length && whole(decided)) return decided;
  if (proposal.length) return proposal;
  return phases.map(phase => ({ name: phase.name, unit: phase.unit, phase_ids: [phase.id] }));
}

/** Il processo in questa posizione e il successivo diventano uno, con il nome e l'unità del primo. */
export function joinNext(groups: SplitGroup[], at: number): SplitGroup[] {
  const next = groups[at + 1];
  if (!next) return groups;
  return [...groups.slice(0, at), { ...groups[at], phase_ids: [...groups[at].phase_ids, ...next.phase_ids] }, ...groups.slice(at + 2)];
}

/** Da questa fase in poi comincia un processo nuovo, che prende il nome e l'unità della fase. */
export function divideBefore(groups: SplitGroup[], at: number, phaseId: string, phases: Phase[]): SplitGroup[] {
  const group = groups[at];
  const cut = group.phase_ids.indexOf(phaseId);
  if (cut < 1) return groups;
  const named = (id: string) => phases.find(phase => phase.id === id);
  const first = { ...group, phase_ids: group.phase_ids.slice(0, cut) };
  const second = { name: named(phaseId)?.name ?? "", unit: named(phaseId)?.unit ?? "", phase_ids: group.phase_ids.slice(cut) };
  // Il gruppo portava il nome di una fase che ora sta dall'altra parte.
  if (second.phase_ids.some(id => named(id)?.name === group.name)) first.name = named(first.phase_ids[0])?.name ?? group.name;
  return [...groups.slice(0, at), first, second, ...groups.slice(at + 1)];
}

const plain = (name: string) => name.trim().replace(/\s+/g, " ").toLocaleLowerCase();

/** Che cosa impedisce di salvare, con il nome del messaggio. */
export function problemOf(groups: SplitGroup[]): "few" | "blank" | "twin" | null {
  if (groups.length < 2) return "few";
  if (groups.some(group => !group.name.trim())) return "blank";
  return new Set(groups.map(group => plain(group.name))).size < groups.length ? "twin" : null;
}

/** I processi già nati che la nuova scelta non prevede più, o i cui passaggi nel frattempo sono cambiati. */
export function archivedBy(decision: SplitState["decision"], groups: SplitGroup[]): string[] {
  const kept = new Set(groups.map(group => group.phase_ids.join("\n")));
  return (decision?.processes ?? []).filter(process => process.outdated || !kept.has(process.phase_ids.join("\n"))).map(process => process.name);
}

export type SplitFamily = { origin: ProjectProcess; parts: ProjectProcess[] };

/** Il processo di partenza e quelli nati da lui, visti da uno qualunque di loro. */
export function familyOf(processes: ProjectProcess[], processId: string): SplitFamily | null {
  const divided = processes.filter(process => process.split?.choice === "separate");
  const origin = divided.find(process => process.id === processId) ?? divided.find(process => process.split?.processIds.includes(processId));
  if (!origin) return null;
  const parts = (origin.split?.processIds ?? []).flatMap(id => processes.find(process => process.id === id) ?? []);
  return parts.length ? { origin, parts } : null;
}

/** Sulle mappe un processo diviso lo rappresentano i suoi processi: mostrarlo accanto conterebbe il lavoro due volte. */
export function withoutDivided(processes: ProjectProcess[]): ProjectProcess[] {
  const divided = new Set(processes.filter(process => familyOf(processes, process.id)?.origin === process).map(process => process.id));
  return divided.size ? processes.filter(process => !divided.has(process.id)) : processes;
}
