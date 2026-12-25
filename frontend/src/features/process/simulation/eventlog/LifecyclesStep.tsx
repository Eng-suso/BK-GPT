import React from "react";
import { ArrowLeft } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { InlineNotice } from "@/components/feedback";
import { ROUTES } from "@/app/routes";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";

import { ReviewCanvas } from "../../review/ReviewCanvas";
import type { ReviewNode } from "../../review/reviewModel";
import { formatCount, formatPercent } from "../simulationResults";
import { useSimulationSection } from "../useSimulationSection";
import { DRAWING_DETAILS, type DrawingDetail, type EventLog, type LifecycleActivity, type LifecycleDrawing, type LifecycleType, type LogObject } from "./eventLogTypes";
import { useLang } from "./useLang";
import { useCreateProcessFromLog, useLifecycleDrawing, useLifecycles } from "./useEventLogImport";
import "../../review/review.css";

const KEY = "simulation.eventLog.lifecycles";
const DRAWING = "simulation.eventLog.drawing";
const NAME_LENGTH = 200;
type Open = (type: string, activity?: string) => void;

/** Un ciclo di vita per ogni oggetto del log, e le attività condivise da cui si passa dall'uno all'altro. */
export function LifecyclesStep({ log, objects, onNext }: { log: EventLog; /** Gli oggetti riconosciuti dall'analisi. */ objects: LogObject[]; onNext: () => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const found = useLifecycles(log.id, log.mapped_at);
  const [shown, setShown] = React.useState<{ type: string; activity: string | null } | null>(null);
  const heading = React.useRef<HTMLHeadingElement>(null);
  const open: Open = (type, activity) => setShown({ type, activity: activity ?? null });
  // Il pulsante premuto non c'è più: il fuoco va al titolo di ciò che si è aperto.
  const where = shown?.type ?? null;
  const before = React.useRef(where);
  React.useEffect(() => {
    if (before.current !== where) heading.current?.focus();
    before.current = where;
  }, [where]);

  const type = found.data?.types.find((one) => one.name === shown?.type);
  // In un log che dichiara i suoi oggetti, quelli aggiunti da una colonna non possono fare da caso.
  const fromColumns = objects.filter((one) => one.events > 0 && !found.data?.types.some((type) => type.name === one.name)).map((one) => `«${one.name}»`);
  return (
    <section className="sim-eventlog-step" aria-label={t("simulation.eventLog.step.lifecycles")} aria-busy={found.isFetching || undefined}>
      {found.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.failed`)}
          action={<Button size="sm" variant="outline" onClick={() => void found.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(found.error, t(`${KEY}.failed`))}
        </InlineNotice>
      )}
      {found.isPending && <div role="status"><p className="sim-eventlog-hint">{t(`${KEY}.loading`)}</p><Skeleton className="h-24 w-full" /></div>}
      {found.data && shown && type && (
        <LifecycleView
          key={type.name} log={log} type={type} activities={found.data.activities} selected={shown.activity} heading={heading}
          onSelect={(activity) => setShown({ type: type.name, activity })} onOpen={open} onBack={() => setShown(null)}
        />
      )}
      {found.data && !type && (
        <>
          <p className="sim-eventlog-hint">{t(`${KEY}.intro`)}</p>
          <TypeTable types={found.data.types} heading={heading} onOpen={open} />
          {fromColumns.length > 0 && <p className="sim-eventlog-hint">{t(`${KEY}.fromColumns`, { names: fromColumns.join(", ") })}</p>}
          <SharedActivities types={found.data.types} activities={found.data.activities} onOpen={open} />
        </>
      )}
      <div className="sim-eventlog-actions"><Button size="sm" onClick={onNext}>{t("simulation.eventLog.next")}</Button></div>
    </section>
  );
}

function TypeTable({ types, heading, onOpen }: { types: LifecycleType[]; heading: React.RefObject<HTMLHeadingElement | null>; onOpen: Open }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  return (
    <>
      <h4 id="lifecycles-types" ref={heading} tabIndex={-1} className="sim-eventlog-title">{t(`${KEY}.types`)}</h4>
      <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-labelledby="lifecycles-types">
        <table className="sim-gap-table">
          <thead><tr>{(["type", "objects", "events", "activities", "model"] as const).map((name) => <th key={name} scope="col">{t(`${KEY}.column.${name}`)}</th>)}</tr></thead>
          <tbody>
            {types.map((one) => (
              <tr key={one.name}>
                <th scope="row">{one.name}{one.is_case && <small>{t("simulation.eventLog.objects.case")}</small>}</th>
                <td>{formatCount(one.objects, lang)}</td>
                <td>{formatCount(one.events, lang)}</td>
                <td>{formatCount(one.activities, lang)}</td>
                <td><Button size="sm" variant="outline" aria-label={t(`${KEY}.openLabel`, { name: one.name })} onClick={() => onOpen(one.name)}>{t(`${KEY}.open`)}</Button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function SharedActivities({ types, activities, onOpen }: { types: LifecycleType[]; activities: LifecycleActivity[]; onOpen: Open }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const shared = activities.filter((one) => one.together > 0);
  const alone = activities.length - shared.length;
  return (
    <>
      <h4 id="lifecycles-shared" className="sim-eventlog-title">{t(`${KEY}.shared`)}</h4>
      {shared.length === 0 ? <p className="sim-eventlog-hint">{t(`${KEY}.noShared`)}</p> : (
        <>
          <p className="sim-eventlog-hint">{t(`${KEY}.sharedHint`)}</p>
          <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-labelledby="lifecycles-shared">
            <table className="sim-gap-table sim-lifecycle-shared">
              <thead><tr>{(["activity", "sharedEvents", "touches"] as const).map((name) => <th key={name} scope="col">{t(`${KEY}.column.${name}`)}</th>)}</tr></thead>
              <tbody>
                {shared.map((one) => (
                  <tr key={one.name}>
                    <th scope="row">{one.name}</th>
                    <td>{formatCount(one.together, lang)}{one.together < one.events && <small>{t(`${KEY}.of`, { total: formatCount(one.events, lang) })}</small>}</td>
                    <td><Touches activity={one} order={types.map((type) => type.name)} onOpen={onOpen} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {alone > 0 && <p className="sim-eventlog-hint">{t(`${KEY}.alone`, { count: alone })}</p>}
        </>
      )}
    </>
  );
}

/** Gli oggetti di un'attività con quanti ne riguarda un evento; ognuno apre il suo ciclo di vita su quell'attività. */
function Touches({ activity, order, without, onOpen }: { activity: LifecycleActivity; order: string[]; without?: string; onOpen: Open }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const touches = activity.touches.filter((one) => one.object_type !== without).sort((a, b) => order.indexOf(a.object_type) - order.indexOf(b.object_type));
  return (
    <ul className="sim-lifecycle-touches">
      {touches.map((one) => {
        const many = one.most > 1 ? t(`${KEY}.upTo`, { count: one.most, value: formatCount(one.most, lang) }) : t(`${KEY}.one`);
        return (
          <li key={one.object_type}>
            <button type="button" aria-label={t(`${KEY}.goTo`, { name: one.object_type, activity: activity.name, many })} onClick={() => onOpen(one.object_type, activity.name)}>
              <strong>{one.object_type}</strong> {many}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function LifecycleView({ log, type, activities, selected, heading, onSelect, onOpen, onBack }: {
  log: EventLog; type: LifecycleType; activities: LifecycleActivity[]; selected: string | null; heading: React.RefObject<HTMLHeadingElement | null>;
  onSelect: (activity: string | null) => void; onOpen: Open; onBack: () => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const [detail, setDetail] = React.useState<DrawingDetail>("balanced");
  const drawing = useLifecycleDrawing(log.id, log.mapped_at, type.name, detail);
  return (
    <>
      <div><Button size="sm" variant="ghost" onClick={onBack}><ArrowLeft aria-hidden className="size-4" />{t(`${KEY}.back`)}</Button></div>
      <h4 ref={heading} tabIndex={-1} className="sim-eventlog-title">{t(`${KEY}.title`, { name: type.name })}</h4>
      {Object.entries(type.mixed).map(([name, count]) => (
        <InlineNotice key={name} tone="warning" title={t(`${KEY}.mixed`, { count, value: formatCount(count, lang), type: type.name, name })}>
          {t("simulation.eventLog.objects.mixedHint")}
        </InlineNotice>
      ))}
      <label className="sim-field">
        <span>{t(`${DRAWING}.detail.label`)}</span>
        <select value={detail} onChange={(event) => setDetail(event.target.value as DrawingDetail)}>
          {DRAWING_DETAILS.map((level) => <option key={level} value={level}>{t(`${DRAWING}.detail.${level}`)}</option>)}
        </select>
      </label>
      {drawing.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.drawingFailed`)}
          action={<Button size="sm" variant="outline" onClick={() => void drawing.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(drawing.error, t(`${KEY}.drawingFailed`))}
        </InlineNotice>
      )}
      {drawing.isPending && <div role="status"><p className="sim-eventlog-hint">{t(`${KEY}.drawing`)}</p><Skeleton className="h-64 w-full" /></div>}
      {drawing.data && <LifecycleModel drawing={drawing.data} activities={activities} selected={selected} onSelect={onSelect} onOpen={onOpen} />}
      {drawing.data && <LifecycleProcess log={log} type={type} detail={detail} />}
    </>
  );
}

function LifecycleModel({ drawing, activities, selected, onSelect, onOpen }: {
  drawing: LifecycleDrawing; activities: LifecycleActivity[]; selected: string | null; onSelect: (activity: string | null) => void; onOpen: Open;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const byName = React.useMemo(() => new Map(activities.map((one) => [one.name, one])), [activities]);
  const isShared = React.useCallback((name: string) => (byName.get(name)?.touches.length ?? 0) > 1, [byName]);
  const nodes = React.useMemo<ReviewNode[]>(() => drawing.steps.flatMap(({ activity, element_id: id }) => (
    id ? [{ id, name: activity, type: "task", owner: "", refs: [], notes: "" }] : []
  )), [drawing.steps]);
  const shared = React.useMemo(() => drawing.steps.flatMap(({ activity, element_id: id }) => (id && isShared(activity) ? [id] : [])), [drawing.steps, isShared]);
  const excluded = drawing.steps.filter((step) => !step.element_id).length;
  return (
    <>
      <div className="sim-lifecycle-canvas">
        <ReviewCanvas
          xml={drawing.bpmn_xml} nodes={nodes} selected={nodes.find((node) => node.name === selected) ?? null} upstream={NONE} downstream={NONE} documents={shared}
          focusImpact onSelect={(id) => onSelect(nodes.find((node) => node.id === id)?.name ?? null)}
        />
      </div>
      <p className="sim-eventlog-hint">{t(`${KEY}.legend`)}{excluded > 0 && <> {t(`${KEY}.excluded`, { count: excluded })}</>}</p>
      <div className="sim-comparison-scroll" role="group" tabIndex={0} aria-label={t(`${KEY}.steps`)}>
        <table className="sim-gap-table sim-lifecycle-shared">
          <thead><tr>{(["activity", "having", "sharedWith"] as const).map((name) => <th key={name} scope="col">{t(`${KEY}.column.${name}`)}</th>)}</tr></thead>
          <tbody>
            {drawing.steps.map((step) => {
              const activity = byName.get(step.activity);
              return (
                <tr key={step.activity} data-selected={step.activity === selected || undefined}>
                  <th scope="row">
                    {step.element_id
                      ? <button type="button" className="sim-lifecycle-step" aria-pressed={step.activity === selected} onClick={() => onSelect(step.activity === selected ? null : step.activity)}>{step.activity}</button>
                      : <>{step.activity}<small>{t(`${KEY}.outside`)}</small></>}
                  </th>
                  <td>{formatCount(step.objects, lang)}<small>{formatPercent(step.objects / drawing.objects)}</small></td>
                  <td>{activity && isShared(step.activity) ? <Touches activity={activity} order={[]} without={drawing.object_type} onOpen={onOpen} /> : "–"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
/** Sempre lo stesso elenco: uno nuovo a ogni disegno farebbe rimarcare il canvas. */
const NONE: string[] = [];

/** Il ciclo di vita come processo del progetto: il consulente lo corregge come gli altri. */
function LifecycleProcess({ log, type, detail }: { log: EventLog; type: LifecycleType; detail: DrawingDetail }): React.JSX.Element {
  const { t } = useTranslation("process");
  const { projectId, process } = useSimulationSection();
  const create = useCreateProcessFromLog(log.id);
  const suffix = ` – ${type.name}`.slice(0, NAME_LENGTH / 2);
  const name = process.name.slice(0, NAME_LENGTH - suffix.length) + suffix;
  return (
    <>
      {type.processes.length > 0 ? type.processes.map((one) => (
        <Link key={one.id} className="sim-drawing-link" to={`${ROUTES.projects.process(projectId, one.id)}?view=canvas`}>{t(`${DRAWING}.openLabel`, { name: one.name })}</Link>
      )) : (
        <div>
          <p className="sim-eventlog-hint">{t(`${KEY}.createHint`)}</p>
          <Button size="sm" variant="outline" disabled={create.isPending} onClick={() => create.mutate({ name, object_type: type.name, detail })}>{t(`${DRAWING}.create`)}</Button>
        </div>
      )}
      <div aria-live="polite">{create.isPending && <InlineNotice title={t(`${DRAWING}.creating`, { name })}>{t(`${DRAWING}.creatingHint`)}</InlineNotice>}</div>
      {create.isError && (
        <InlineNotice tone="error" title={t(`${DRAWING}.createFailed`, { name })}>{httpErrorMessage(create.error, t(`${DRAWING}.createFailed`, { name }))}</InlineNotice>
      )}
    </>
  );
}
