import type { Project, ProjectProcess } from "@/contracts/workspace";
import type { StatusTone } from "@/components/status";

export type { Project, ProjectProcess };

/** Tabs on the project detail page — every entry has a working backend. */
export type ProjectTab = {
  id: string;
  labelKey: string;
};

export const PROJECT_TABS: ProjectTab[] = [
  { id: "overview", labelKey: "detail.tabs.overview" },
  { id: "chat", labelKey: "detail.tabs.chat" },
  { id: "processes", labelKey: "detail.tabs.processes" },
  { id: "architecture", labelKey: "architecture.tab" },
  { id: "sources", labelKey: "detail.tabs.sources" },
  { id: "objects", labelKey: "objectModel.tab" },
  { id: "decisions", labelKey: "detail.tabs.decisions" },
];

export const PROJECT_TAB_IDS = PROJECT_TABS.map((tab) => tab.id);

const PROJECT_STATUS_TONE: Record<Project["status"], StatusTone> = {
  "In corso": "ok",
  "A rischio": "warning",
  "In pausa": "pending",
  Completato: "neutral",
  Bozza: "neutral",
};

/**
 * Determines the visual tone associated with a project status.
 *
 * @param status - The project status to map
 * @returns The status tone associated with `status`
 */
export function projectStatusTone(status: Project["status"]): StatusTone {
  return PROJECT_STATUS_TONE[status];
}

/** Sort order for the status column — most urgent first. */
const PROJECT_STATUS_RANK: Record<Project["status"], number> = {
  "A rischio": 0,
  "In corso": 1,
  "In pausa": 2,
  Bozza: 3,
  Completato: 4,
};

/**
 * Determines the sorting priority for a project status.
 *
 * @param status - The project status to rank
 * @returns The configured status rank, or `99` for an unrecognized status
 */
export function projectStatusRank(status: Project["status"]): number {
  return PROJECT_STATUS_RANK[status] ?? 99;
}

// Gli stati arrivano dal backend (`backend/workspace_defaults.py`): sono valori, restano in italiano anche in inglese.
const PROCESS_STATUS_TONE: Record<ProjectProcess["status"], StatusTone> = {
  "In corso": "ok",
  "Da validare": "pending",
  Validato: "ok",
  Bozza: "neutral",
};

export function processStatusTone(status: ProjectProcess["status"]): StatusTone {
  return PROCESS_STATUS_TONE[status] ?? "neutral";
}
