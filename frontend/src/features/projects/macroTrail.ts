import { useEffect } from "react";

import { ROUTES } from "@/app/routes";
import { useClientProcessesQuery, useMacroProcessesQuery } from "./api";
import { keepPlace } from "./macroPlace";
import { processesInside } from "./macroProcesses";

/** Da quale macroprocesso si e' entrati in questo processo, e gli altri che contiene. Un indirizzo vecchio non ne ha. */
export function useMacroTrail(clientId: string, macroId: string | null, processId: string) {
  const macros = useMacroProcessesQuery(clientId, Boolean(macroId));
  const all = useClientProcessesQuery(clientId, Boolean(macroId));
  const found = macros.data?.find(one => one.id === macroId) ?? null;
  const processes = found && all.data ? processesInside(macros.data!, found, all.data) : [];
  const macro = processes.some(one => one.id === processId) ? found : null;
  const id = macro?.id;
  useEffect(() => {
    // Anche il tasto Indietro del browser ritrova l'ultimo processo aperto.
    if (id) keepPlace(id, { processId });
  }, [id, processId]);
  return {
    macro,
    processes,
    pending: Boolean(macroId) && (macros.isPending || all.isPending),
    back: macro ? `${ROUTES.clients.macroProcess(clientId, macro.id)}?${new URLSearchParams({ process: processId })}` : "",
  };
}
