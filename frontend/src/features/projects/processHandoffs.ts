import { useQueries } from "@tanstack/react-query";
import type { ProjectProcess } from "@/contracts/workspace";
import { bpmnKeys, fetchBpmnModel } from "@/features/process/api";
import { boundaryKey, readProcessBoundaries, type ProcessBoundary } from "@/features/process/bpmn/processBoundaries";

export type Boundaries = { process: ProjectProcess; ports: ProcessBoundary[] | null }[];

export function useProcessBoundaries(processes: ProjectProcess[]) {
  const models = useQueries({
    queries: processes.map(process => ({
      queryKey: bpmnKeys.model(process.bpmnModelId),
      queryFn: () => fetchBpmnModel(process.bpmnModelId),
      enabled: Boolean(process.bpmnModelId),
    })),
  });
  return {
    boundaries: processes.map((process, index) => ({ process, ports: readProcessBoundaries(models[index]?.data?.xml) })),
    busy: models.some(model => model.isPending && model.fetchStatus === "fetching"),
    failed: models.some(model => model.isError),
  };
}

export function matchProcessBoundaries(boundaries: Boundaries) {
  const index = new Map<string, Map<string, ProjectProcess>>();
  for (const { process, ports } of boundaries) {
    for (const port of ports ?? []) {
      const key = port.direction + ":" + boundaryKey(port.label);
      const group = index.get(key) ?? new Map<string, ProjectProcess>();
      group.set(process.id, process);
      index.set(key, group);
    }
  }
  return (processId: string, port: ProcessBoundary): ProjectProcess[] => {
    const direction = port.direction === "input" ? "output" : "input";
    const group = index.get(direction + ":" + boundaryKey(port.label));
    return group ? [...group.values()].filter(process => process.id !== processId) : [];
  };
}

export type Handoff = { from: string; to: string; label: string };

export function processHandoffs(boundaries: Boundaries): Handoff[] {
  const match = matchProcessBoundaries(boundaries);
  const unique = new Map<string, Handoff>();
  for (const { process, ports } of boundaries) {
    for (const port of ports ?? []) {
      if (port.direction !== "output") continue;
      for (const target of match(process.id, port)) {
        const key = JSON.stringify([process.id, target.id, boundaryKey(port.label)]);
        unique.set(key, { from: process.id, to: target.id, label: port.label });
      }
    }
  }
  return [...unique.values()];
}
