import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { useClientProcessesQuery } from "@/features/projects/api";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";

import { useSimulationSection } from "../useSimulationSection";
import { isObjectLog, logName, type EventLog } from "./eventLogTypes";
import { useProjectEventLogs, useShareEventLog } from "./useEventLogImport";

const KEY = "simulation.eventLog.project";

/** I log degli altri processi del progetto: lo stesso file si analizza anche qui, da un altro punto di vista. */
export function ProjectLogs({ own, onUsed }: { own: EventLog[]; onUsed: (log: EventLog) => void }): React.JSX.Element | null {
  const { t } = useTranslation("process");
  const { projectId, processId, project } = useSimulationSection();
  const logs = useProjectEventLogs(projectId);
  const share = useShareEventLog(processId);
  const seen = new Set(own.map((log) => log.content_hash));
  // Lo stesso file in due processi si propone una volta; un tratto ricavato da un altro log non e' un file del progetto.
  const others = (logs.data ?? []).filter((log) => log.process_id !== processId && !log.origin && !seen.has(log.content_hash) && seen.add(log.content_hash));
  const processes = useClientProcessesQuery(project.clientId, others.length > 0);
  if (logs.isError) {
    return (
      <InlineNotice tone="warning" title={t(`${KEY}.loadFailed`)} action={<Button size="sm" variant="outline" onClick={() => void logs.refetch()}>{t("simulation.eventLog.retry")}</Button>} />
    );
  }
  if (others.length === 0) return null;
  const processName = (id: string) => processes.data?.find((process) => process.id === id)?.name;
  return (
    <section className="sim-eventlog-form" aria-labelledby="eventlog-project">
      <h3 id="eventlog-project" className="sim-eventlog-title">{t(`${KEY}.title`)}</h3>
      <p className="sim-eventlog-hint">{t(`${KEY}.hint`)}</p>
      {share.isError && <InlineNotice tone="error" title={t(`${KEY}.failed`)}>{httpErrorMessage(share.error, t(`${KEY}.failed`))}</InlineNotice>}
      <ul className="sim-eventlog-list" aria-labelledby="eventlog-project">
        {others.map((log) => (
          <li key={log.id}>
            <div className="sim-eventlog-item">
              <strong>{logName(log)}</strong>
              <span>{[processName(log.process_id), t(`simulation.eventLog.${isObjectLog(log) ? "objectLog." : ""}rows`, { count: log.row_count })].filter(Boolean).join(" · ")}</span>
            </div>
            <Button size="sm" variant="outline" aria-label={t(`${KEY}.useNamed`, { name: logName(log) })} disabled={share.isPending} onClick={() => share.mutate(log.id, { onSuccess: onUsed })}>
              {t(`${KEY}.use`)}
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
