import { useId, useState } from "react";
import { Plus } from "lucide-react";
import { useTranslation } from "react-i18next";

import { ErrorState } from "@/components/feedback";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";
import { useClientProcessesQuery, useMacroProcessesQuery } from "../api";
import { MacroProcessDialog } from "./MacroProcessDialog";
import { MacroProcessLinks } from "./MacroProcessLinks";
import "./ProjectProcessArchitecture.css";

/** I macroprocessi di un'azienda, dalla sua pagina: ognuno apre la propria. */
export function ClientMacroProcesses({ clientId }: { clientId: string }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const title = useId();
  const macros = useMacroProcessesQuery(clientId);
  const processes = useClientProcessesQuery(clientId);
  const [creating, setCreating] = useState(false);
  const ready = macros.data && processes.data;
  return (
    <section aria-labelledby={title} className="flex min-w-0 flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={title} className="text-sm font-semibold text-foreground">{t("architecture.macros")}</h2>
        {ready ? <Button variant="outline" size="sm" onClick={() => setCreating(true)}><Plus aria-hidden />{t("architecture.macro.new")}</Button> : null}
      </div>
      {!ready && (macros.isError || processes.isError) ? <ErrorState description={t("macroPage.listError")} onRetry={() => { void macros.refetch(); void processes.refetch(); }} />
        : !ready ? <Skeleton className="h-14 w-full" />
        : macros.data.length ? <MacroProcessLinks macros={macros.data} shown={macros.data} processes={processes.data} label={t("architecture.macros")} />
        : <p className="text-xs text-muted-foreground">{t("macroPage.noneYet")}</p>}
      {creating && ready ? <MacroProcessDialog clientId={clientId} macro={null} macros={macros.data} processes={processes.data} onClose={() => setCreating(false)} /> : null}
    </section>
  );
}
