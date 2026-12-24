import React from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { InlineNotice } from "@/components/feedback";
import { ROUTES } from "@/app/routes";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";

import { formatCount } from "../simulationResults";
import { useSimulationSection } from "../useSimulationSection";
import { DRAWING_DETAILS, type DrawingDetail, type EventLog, type EventLogSplit, type SplitGroup } from "./eventLogTypes";
import { useLang } from "./useLang";
import { useCreateProcessFromLog, useEventLogSplit } from "./useEventLogImport";

const KEY = "simulation.eventLog.drawing";
/** Oltre, "Crea tutti" riempirebbe il progetto con un clic: si sceglie un gruppo alla volta. */
const MAX_AT_ONCE = 10;
const NAME_LENGTH = 200;
/** La prima colonna e le due che il backend accetta in piu' (schemas.eventlog.MAX_MORE_COLUMNS). */
const MAX_COLUMNS = 3;

/**
 * Il disegno ricavato dai dati: un gruppo di casi per ogni valore di una o piu' colonne (o tutti
 * insieme), e per ogni gruppo un processo nuovo con il suo BPMN e le sue righe del file.
 */
export function DrawingStep({ log, onNext }: { log: EventLog; onNext: () => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const { process } = useSimulationSection();
  const [columns, setColumns] = React.useState<string[]>([]);
  const [detail, setDetail] = React.useState<DrawingDetail>("balanced");
  const split = useEventLogSplit(log.id, log.mapped_at, columns, detail);
  const create = useCreateProcessFromLog(log.id);
  const [progress, setProgress] = React.useState<{ name: string; done: number; total: number } | null>(null);
  const [failed, setFailed] = React.useState<{ name: string; error: unknown } | null>(null);
  const [finished, setFinished] = React.useState(false);
  const result = split.data ?? null;
  // Mentre arriva la risposta a una scelta nuova la tabella e' ancora quella di prima: non si crea da li'.
  const busy = progress !== null || split.isPlaceholderData;
  const missing = result?.groups.filter((group) => group.processes.length === 0) ?? [];

  // Se il nome e' troppo lungo si accorcia quello del processo: il gruppo distingue l'uno dall'altro.
  const nameOf = (group: SplitGroup) => {
    const which = ` – ${group.value ?? t(`${KEY}.all`)}`.slice(0, NAME_LENGTH / 2);
    return process.name.slice(0, NAME_LENGTH - which.length) + which;
  };
  // Togliendo una colonna si tolgono anche quelle dopo.
  const chooseColumn = (index: number, name: string) => {
    setColumns([...columns.slice(0, index), ...(name ? [name, ...columns.slice(index + 1).filter((other) => other !== name)] : [])]);
    setFinished(false);
  };
  const createAll = async (groups: SplitGroup[], from: EventLogSplit) => {
    const [column = null, ...also] = columns;
    setFailed(null);
    setFinished(false);
    for (const [index, group] of groups.entries()) {
      const name = nameOf(group);
      setProgress({ name, done: index + 1, total: groups.length });
      try {
        await create.mutateAsync({ name, column, ...(also.length ? { also } : {}), value: group.value, detail: from.detail });
      } catch (error) {
        setFailed({ name, error });
        setProgress(null);
        return;
      }
    }
    setProgress(null);
    setFinished(true);
  };

  return (
    <section className="sim-eventlog-step" aria-label={t("simulation.eventLog.step.drawings")} aria-busy={split.isFetching || undefined}>
      <p className="sim-eventlog-hint">{t(`${KEY}.intro`)}</p>
      <div className="sim-drawing-choices">
        {[...columns, ""].slice(0, MAX_COLUMNS).map((chosen, index) => {
          const options = result?.columns.filter(({ name }) => name === chosen || !columns.includes(name)) ?? [];
          if (index > 0 && options.length === 0) return null;
          return (
            <label key={index} className="sim-field">
              <span>{t(`${KEY}.${index === 0 ? "splitBy" : "alsoBy"}`)}</span>
              <select value={chosen} disabled={!result || progress !== null} onChange={(event) => chooseColumn(index, event.target.value)}>
                <option value="">{t(`${KEY}.${index === 0 ? "noSplit" : "noMore"}`)}</option>
                {options.map(({ name, groups }) => <option key={name} value={name}>{t(`${KEY}.option`, { name, count: groups })}</option>)}
              </select>
            </label>
          );
        })}
        <label className="sim-field">
          <span>{t(`${KEY}.detail.label`)}</span>
          <select value={detail} disabled={progress !== null} onChange={(event) => { setDetail(event.target.value as DrawingDetail); setFinished(false); }}>
            {DRAWING_DETAILS.map((level) => <option key={level} value={level}>{t(`${KEY}.detail.${level}`)}</option>)}
          </select>
        </label>
      </div>
      <p className="sim-eventlog-hint">{t(`${KEY}.detail.hint.${detail}`)}</p>
      {result?.columns.length === 0 && <p className="sim-eventlog-hint">{t(`${KEY}.noColumns`)}</p>}

      {split.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.failed`)}
          action={<Button size="sm" variant="outline" onClick={() => void split.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(split.error, t(`${KEY}.failed`))}
        </InlineNotice>
      )}
      {!result && !split.isError && <Skeleton className="h-24 w-full" />}
      {result && !split.isError && (
        <>
          <GroupTable result={result} busy={busy} onCreate={(group) => void createAll([group], result)} />
          <GroupNotes result={result} />
          {missing.length > 1 && missing.length <= MAX_AT_ONCE && (
            <div><Button size="sm" variant="outline" disabled={busy} onClick={() => void createAll(missing, result)}>{t(`${KEY}.createAll`, { count: missing.length })}</Button></div>
          )}
        </>
      )}
      <div aria-live="polite">
        {progress && (
          <InlineNotice title={t(progress.total > 1 ? `${KEY}.creatingOf` : `${KEY}.creating`, progress)}>{t(`${KEY}.creatingHint`)}</InlineNotice>
        )}
        {finished && <InlineNotice title={t(`${KEY}.created`)} />}
      </div>
      {failed && (
        <InlineNotice tone="error" title={t(`${KEY}.createFailed`, { name: failed.name })}>
          {httpErrorMessage(failed.error, t(`${KEY}.createFailed`, { name: failed.name }))}
        </InlineNotice>
      )}
      <div className="sim-eventlog-actions"><Button size="sm" onClick={onNext}>{t("simulation.eventLog.next")}</Button></div>
    </section>
  );
}

function GroupTable({ result, busy, onCreate }: { result: EventLogSplit; busy: boolean; onCreate: (group: SplitGroup) => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const { projectId } = useSimulationSection();
  return (
    <div className="sim-comparison-scroll" role="region" aria-label={t(`${KEY}.table`)} tabIndex={0}>
      <table className="sim-gap-table">
        <thead>
          <tr>
            <th scope="col">{result.column ?? t(`${KEY}.group`)}</th>
            <th scope="col">{t(`${KEY}.cases`)}</th>
            <th scope="col">{t(`${KEY}.steps`)}</th>
            <th scope="col">{t(`${KEY}.process`)}</th>
          </tr>
        </thead>
        <tbody>
          {result.groups.map((group) => {
            const name = group.value ?? t(`${KEY}.all`);
            return (
              <tr key={name}>
                <th scope="row">{name}</th>
                <td>{formatCount(group.cases, lang)}</td>
                <td>
                  {formatCount(group.steps.length, lang)}
                  {group.left_out.length > 0 && <small>{t(`${KEY}.leftOut`, { count: group.left_out.length })}</small>}
                </td>
                <td>
                  {group.processes.map((drawn) => (
                    <Link key={drawn.id} className="sim-drawing-link" aria-label={t(`${KEY}.openLabel`, { name: drawn.name })} to={`${ROUTES.projects.process(projectId, drawn.id)}?view=canvas`}>
                      {group.processes.length > 1 ? drawn.name : t(`${KEY}.open`)}
                    </Link>
                  ))}
                  {group.processes.length === 0 && (
                    <Button size="sm" variant="outline" disabled={busy} aria-label={t(`${KEY}.createLabel`, { group: name })} onClick={() => onCreate(group)}>
                      {t(`${KEY}.create`)}
                    </Button>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function GroupNotes({ result }: { result: EventLogSplit }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  return (
    <>
      {(result.other_groups > 0 || result.ungrouped_cases > 0) && (
        <p className="sim-eventlog-hint">
          {result.other_groups > 0 && t(`${KEY}.others`, { count: result.other_groups, value: formatCount(result.other_groups, lang) })}{" "}
          {result.ungrouped_cases > 0 && t(`${KEY}.ungrouped`, { count: result.ungrouped_cases, value: formatCount(result.ungrouped_cases, lang), column: result.column })}
        </p>
      )}
      <details className="sim-validation-details">
        <summary>{t(`${KEY}.stepList`)}</summary>
        {result.groups.map((group) => (
          <div key={group.value ?? ""} className="sim-drawing-steps">
            <strong>{group.value ?? t(`${KEY}.all`)}</strong>
            <p><span>{t(`${KEY}.inside`)}:</span> {group.steps.join(", ")}</p>
            {group.left_out.length > 0 && (
              <p>
                <span>{t(`${KEY}.outside`)}:</span>{" "}
                {group.left_out.map(({ activity, cases }) => t(`${KEY}.outsideStep`, { activity, cases: formatCount(cases, lang) })).join(", ")}
              </p>
            )}
          </div>
        ))}
        <p className="sim-eventlog-hint">{t(`${KEY}.outsideNote`)} {t(`${KEY}.method`)}</p>
      </details>
    </>
  );
}
