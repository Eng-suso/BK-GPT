import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";

import { projectKeys } from "@/features/projects/api";
import { http } from "@/lib/http";
import { bpmnKeys, fetchBpmnModel } from "../api";

const groupSchema = z.object({ name: z.string(), unit: z.string(), phase_ids: z.array(z.string()) });
const splitSchema = z.object({
  process_id: z.string(),
  name: z.string(),
  plan_version: z.number(),
  recommended: z.enum(["separate", "single"]),
  phases: z.array(z.object({ id: z.string(), name: z.string(), unit: z.string(), steps: z.number() })),
  proposal: z.array(groupSchema),
  decision: z.object({
    choice: z.enum(["separate", "single"]),
    detail: z.enum(["phases", "steps"]),
    outdated: z.boolean(),
    processes: z.array(groupSchema.extend({ process_id: z.string(), node_id: z.string(), outdated: z.boolean() })),
  }).nullable(),
  overview_xml: z.string().nullable(),
});

export type SplitGroup = z.infer<typeof groupSchema>;
export type SplitState = z.infer<typeof splitSchema>;
export type SplitChoice = {
  choice: "separate" | "single";
  detail: "phases" | "steps";
  plan_version: number;
  processes: SplitGroup[];
};

const splitKey = (processId: string) => ["workspace", "split", processId] as const;
const path = (processId: string) => `/v1/workspace/processes/${encodeURIComponent(processId)}/split`;

/** Cosa propone DeliR per questo processo, e cosa ha scelto il consulente. */
export function useProcessSplitQuery(processId: string) {
  return useQuery({
    queryKey: splitKey(processId),
    queryFn: async () => splitSchema.parse(await http<unknown>(path(processId), { cache: "no-store" })),
  });
}

export function useDecideSplitMutation(processId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (choice: SplitChoice) => splitSchema.parse(await http<unknown>(path(processId), { method: "PUT", body: choice })),
    onSuccess: async (saved) => {
      queryClient.setQueryData(splitKey(processId), saved);
      void queryClient.invalidateQueries({ queryKey: bpmnKeys.all });
      // La barra dei processi si legge dal progetto: prima che torni, i nuovi non ci sono.
      await queryClient.invalidateQueries({ queryKey: projectKeys.all });
    },
  });
}

/** Disegna il processo dal suo piano. Se la risposta si perde per strada, il disegno salvato vale lo stesso. */
export function useDrawProcessMutation(processId: string, bpmnModelId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      try {
        const result = await http<{ status?: string }>(`/v1/workspace/processes/${encodeURIComponent(processId)}/bpmn-draft`, { method: "POST" });
        if (result.status !== "drafted") throw new Error("draft");
      } catch (error) {
        if (!(await fetchBpmnModel(bpmnModelId)).xml) throw error;
      }
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: bpmnKeys.scope(bpmnModelId) }),
  });
}
