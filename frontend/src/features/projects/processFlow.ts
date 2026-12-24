import type { ProjectProcess } from "@/contracts/workspace";
import { useProcessBoundaries } from "./processHandoffs";
import { usePassages } from "./processLinks";

/** I passaggi fra questi processi: dai disegni, dagli event log e dalle decisioni del consulente. */
export function useProcessFlow(clientId: string, processes: ProjectProcess[]) {
  const { boundaries, busy, failed } = useProcessBoundaries(processes);
  const { query: links, ...found } = usePassages(clientId, processes, boundaries);
  return { ...found, processes, boundaries, links, busy, failed };
}

export type ProcessFlow = ReturnType<typeof useProcessFlow>;
