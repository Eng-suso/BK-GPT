import React from "react";
import { useTranslation } from "react-i18next";

import { latestMappedLog, realProcessingByElement } from "./eventlog/realVsSimulated";
import { useEventLogAnalysis, useEventLogs, useMeasuredParameters } from "./eventlog/useEventLogImport";
import { sourceConflicts, type SourceConflict } from "./sourceConflicts";
import type { ScenarioDraft } from "./simulationScenario";
import type { ScenarioTemplate, SimulationClaims } from "./simulationTypes";
import { useSimulationSection } from "./useSimulationSection";

export type RealProcessing = { byElement: Map<string, { seconds: number }> | null; logName: string };

/** La lavorazione media per elemento nel log mappato piu' recente del processo, se c'e'. */
export function useRealProcessing(): RealProcessing {
  const { processId } = useSimulationSection();
  const logs = useEventLogs(processId);
  const log = latestMappedLog(logs.data);
  const analysis = useEventLogAnalysis(log ?? null);
  const summary = analysis.data?.summary ?? null;
  const measured = useMeasuredParameters(processId).data;
  return React.useMemo(
    () => {
      if (!summary) return { byElement: null, logName: log?.name ?? "" };
      const byElement = new Map<string, { seconds: number }>(realProcessingByElement(summary));
      // Lo stesso numero della «Revisione parametri»: in ore di lavoro, non dell'orologio.
      for (const m of measured?.parameters ?? []) if (m.kind === "duration" && m.target_id) byElement.set(m.target_id, { seconds: m.value * 60 });
      return { byElement, logName: log?.name ?? "" };
    },
    [summary, measured, log?.name],
  );
}

/** SIM-17: i disaccordi fra pannello, file del cliente e log mappato piu' recente. */
export function useSourceConflicts(template: ScenarioTemplate | null, draft: ScenarioDraft, claims: SimulationClaims | null): SourceConflict[] {
  const { t } = useTranslation("process");
  const real = useRealProcessing();
  return React.useMemo(() => sourceConflicts({
    template,
    draft,
    claims,
    realProcessing: real.byElement,
    logName: real.logName,
    panelLabel: t("simulation.sourceConflicts.panel"),
  }), [template, draft, claims, real, t]);
}
