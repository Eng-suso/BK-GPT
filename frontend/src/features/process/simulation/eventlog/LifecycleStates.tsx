import React from "react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { Button } from "@/ui/button";

import { formatCount } from "../simulationResults";
import { LIFECYCLE_PHASES, type LifecyclePhase, type LifecycleState, type LifecycleValue } from "./eventLogTypes";
import { useLang } from "./useLang";

const KEY = "simulation.eventLog.lifecycle";

/** I passaggi trovati nel log e il significato di ognuno: da qui dipendono attesa, lavorazione e che cosa si esclude. */
export function LifecycleStates({ states, chosen, pending, onApply }: {
  states: LifecycleState[];
  chosen: LifecycleValue[];
  pending: boolean;
  onApply: (values: LifecycleValue[]) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const [edited, setEdited] = React.useState<Record<string, LifecyclePhase>>({});
  const unknown = states.filter((state) => state.phase === null).length;
  const changes = Object.entries(edited).map(([value, phase]) => ({ value, phase }));
  return (
    <details className="sim-eventlog-advanced" open={unknown > 0}>
      <summary>{t(`${KEY}.title`)}</summary>
      <p className="sim-eventlog-hint">{t(`${KEY}.hint`)}</p>
      {unknown > 0 && <InlineNotice tone="warning" title={t(`${KEY}.unknown`, { count: unknown })} />}
      <div className="sim-comparison-scroll">
        <table className="sim-gap-table">
          <thead>
            <tr>{(["value", "meaning", "rows"] as const).map((name) => <th key={name} scope="col">{t(`${KEY}.column.${name}`)}</th>)}</tr>
          </thead>
          <tbody>
            {states.map((state) => (
              <tr key={state.value}>
                <th scope="row">{state.value || t(`${KEY}.empty`)}</th>
                <td>
                  <select
                    aria-label={t(`${KEY}.meaningOf`, { value: state.value || t(`${KEY}.empty`) })}
                    value={edited[state.value] ?? state.phase ?? ""}
                    onChange={(event) => setEdited({ ...edited, [state.value]: event.target.value as LifecyclePhase })}
                  >
                    {state.phase === null && <option value="" disabled>{t(`${KEY}.unassigned`)}</option>}
                    {LIFECYCLE_PHASES.map((phase) => <option key={phase} value={phase}>{t(`${KEY}.phase.${phase}`)}</option>)}
                  </select>
                </td>
                <td>{formatCount(state.rows, lang)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="sim-eventlog-actions">
        <Button size="sm" variant="outline" disabled={pending || changes.length === 0} onClick={() => onApply([...chosen.filter((one) => !(one.value in edited)), ...changes])}>
          {pending ? t("simulation.eventLog.applying") : t(`${KEY}.apply`)}
        </Button>
      </div>
    </details>
  );
}
