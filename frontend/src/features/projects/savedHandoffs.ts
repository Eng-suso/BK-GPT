import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";

import { http } from "@/lib/http";
import { projectKeys } from "./api";

/** Un collegamento salvato: nato dalla suddivisione di un processo, o deciso dal consulente. */
const savedHandoffSchema = z.object({
  from_process_id: z.string(),
  to_process_id: z.string(),
  state: z.enum(["suggested", "confirmed", "rejected"]),
  origin: z.enum(["split", "name", "consultant"]),
  /** Il lavoro torna a un processo che viene prima: un respinto, una correzione. */
  goes_back: z.boolean(),
  /** Gli eventi su cui poggiava una conferma e che i disegni non hanno piu': e' di nuovo da confermare. */
  missing_events: z.array(z.string()),
});
export type SavedHandoff = z.infer<typeof savedHandoffSchema>;
/** `"undo"` toglie la decisione: il collegamento torna da verificare. */
export type HandoffDecision = "confirmed" | "rejected" | "undo";

const path = (clientId: string, ...pair: string[]) =>
  ["/v1/workspace/clients", encodeURIComponent(clientId), "process-handoffs", ...pair.map(encodeURIComponent)].join("/");

export function useSavedHandoffs(clientId: string) {
  return useQuery({
    queryKey: [...projectKeys.clientProcesses(clientId), "handoffs"],
    enabled: Boolean(clientId),
    queryFn: async () => z.array(savedHandoffSchema).parse(await http<unknown>(path(clientId))),
    // Un disegno cambiato altrove puo' riaprire una conferma.
    staleTime: 0,
    retry: false,
  });
}

export function useDecideHandoff(clientId: string, from: string, to: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (decision: HandoffDecision) => decision === "undo"
      ? http<void>(path(clientId, from, to), { method: "DELETE" })
      : http<void>(path(clientId, from, to), { method: "PUT", body: { state: decision } }),
    // Una conferma toglie anche «non sono collegati» dai dati: si rileggono tutti e due.
    onSuccess: () => {
      const key = projectKeys.clientProcesses(clientId);
      void client.invalidateQueries({ queryKey: [...key, "links"] });
      return client.invalidateQueries({ queryKey: [...key, "handoffs"] });
    },
  });
}
