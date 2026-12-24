import React from "react";
import { useTranslation } from "react-i18next";

import { Checkbox } from "@/ui/checkbox";

import { Clock } from "./ArrivalBandsPanel";
import type { TaskDraft } from "./simulationScenario";
import { WEEKDAYS } from "./simulationTypes";
import { NEW_BATCH, batchValid, withDay, type BatchDraft } from "./taskBatch";

const KEY = "simulation.config.batch";

/** CORE-M7: i giorni e l'ora in cui l'attività parte; chi è pronto prima attende il lotto. */
export function TaskBatch({ elementId, taskName, task, onChange }: {
  elementId: string;
  taskName: string;
  task: TaskDraft;
  onChange: (next: TaskDraft) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const issueId = React.useId();
  const batch = task.batch;
  const set = (next: BatchDraft | undefined) => onChange({ ...task, batch: next });
  const invalid = !batchValid(batch);
  return (
    <div className="mt-3 grid gap-2 border-t border-border pt-3" data-task-batch={elementId}>
      <label className="flex items-center gap-2 text-xs font-medium text-foreground">
        <Checkbox checked={batch !== undefined} aria-label={`${t(`${KEY}.toggle`)} · ${taskName}`}
          onCheckedChange={(checked) => set(checked === true ? NEW_BATCH : undefined)} />
        {t(`${KEY}.toggle`)}
      </label>
      {batch && (
        <>
          <p className="text-xs text-muted-foreground">{t(`${KEY}.hint`)}</p>
          <div role="group" aria-label={`${t(`${KEY}.days`)} · ${taskName}`} aria-describedby={invalid ? issueId : undefined} className="flex flex-wrap gap-x-3 gap-y-1">
            {WEEKDAYS.map((day) => (
              <label key={day} className="flex items-center gap-1.5 text-xs text-foreground">
                <Checkbox checked={batch.days.includes(day)} aria-label={t(`simulation.config.weekday.${day}`)}
                  onCheckedChange={(checked) => set(withDay(batch, day, checked === true))} />
                {t(`simulation.config.weekdayShort.${day}`)}
              </label>
            ))}
          </div>
          <Clock label={`${t(`${KEY}.time`)} · ${taskName}`} text={t(`${KEY}.time`)} value={batch.time} invalid={batch.time === ""}
            describedBy={invalid ? issueId : undefined} onChange={(time) => set({ ...batch, time })} />
          {invalid && <p id={issueId} role="alert" className="text-xs font-medium text-destructive">{t(`${KEY}.issue`)}</p>}
        </>
      )}
    </div>
  );
}
