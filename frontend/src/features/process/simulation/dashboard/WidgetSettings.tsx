import React from "react";
import { useTranslation } from "react-i18next";
import { ToggleGroup } from "radix-ui";

import type { ReplayEngine } from "../replay/replayEngine";
import type { DashboardWidget, Metric, WidgetKind } from "./dashboardModel";
import { UNITS, goalPatch, widgetData, widgetGoal } from "./dashboardModel";
import { METRIC_CATALOG, METRIC_GROUPS, viewAfterMetricChange, viewsFor } from "./metricCatalog";
import { valueScale } from "./chartScale";
import { VIEW_ICONS } from "./viewIcons";

/** The three choices that matter: the question, how to read it, the goal. */
export function WidgetSettings({ widget, engine, onChange }: { widget: DashboardWidget; engine: ReplayEngine; onChange: (patch: Partial<DashboardWidget>) => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const info = METRIC_CATALOG[widget.metric];
  const goal = widgetGoal(widget);
  const byActivity = widget.metric.startsWith("activity");
  // The unit comes from the whole run, so a typed goal never changes meaning while it plays.
  const { peak } = widgetData(engine, engine.getFrame(), widget.metric);
  const scale = valueScale(UNITS[widget.metric], peak);
  const unit = t(`simulation.studio.axis.${scale.unit}`);
  const id = React.useId();
  return <div className="sim-inspector-fields sim-widget-choices">
    <label className="sim-field"><span>{t("simulation.studio.ask")}</span>
      <select aria-label={t("simulation.studio.ask")} value={widget.metric} onChange={(event) => { const metric = event.target.value as Metric; onChange({ metric, kind: viewAfterMetricChange(metric, widget.kind), ...goalPatch(null), ...(metric.startsWith("activity") ? {} : { activityId: "", followFilter: true }) }); }}>
        {METRIC_GROUPS.map((group) => <optgroup key={group.id} label={t(`simulation.studio.group.${group.id}`)}>{group.metrics.map((metric) => <option key={metric} value={metric}>{t(`simulation.studio.question.${metric}`)}</option>)}</optgroup>)}
      </select>
      <span className="sim-help"><strong className="sim-term">{t(`simulation.studio.term.${widget.metric}`)}</strong>{` · ${t(`simulation.studio.hint.${widget.metric}`)}`}</span></label>
    {byActivity && <label className="sim-field"><span>{t("simulation.studio.whichActivity")}</span>
      <select aria-label={t("simulation.studio.whichActivity")} value={widget.activityId || (widget.followFilter ? "" : "all")} onChange={(event) => onChange(event.target.value === "all" ? { activityId: "", followFilter: false } : { activityId: event.target.value, followFilter: true })}>
        <option value="">{t("simulation.studio.activityFromDiagram")}</option><option value="all">{t("simulation.studio.allActivities")}</option>
        {Object.entries(engine.payload.elements).map(([key, item]) => <option key={key} value={key}>{item.name}</option>)}
      </select></label>}
    {widget.kind !== "text" && <div className="sim-field"><span id={`${id}-view`}>{t("simulation.studio.showAs")}</span>
      <ToggleGroup.Root type="single" className="sim-view-choice" aria-labelledby={`${id}-view`} value={widget.kind} onValueChange={(kind) => { if (kind) onChange({ kind: kind as WidgetKind }); }}>
        {viewsFor(widget.metric, widget.kind).filter((kind) => kind !== "gauge" || info.better).map((kind) => { const Icon = VIEW_ICONS[kind]; return <ToggleGroup.Item key={kind} value={kind}><Icon aria-hidden className="size-4" />{t(`simulation.studio.view.${kind}`)}</ToggleGroup.Item>; })}
      </ToggleGroup.Root></div>}
    {widget.kind !== "text" && info.better && <label className="sim-field"><span>{t(`simulation.studio.goal.${info.better === "low" ? "atMost" : "atLeast"}`)}</span>
      <span className="sim-goal-input"><input key={`${widget.metric}-${scale.unit}-${widget.kind === "gauge"}`} type="number" min="0" step="any" inputMode="decimal" aria-label={t("simulation.studio.goal.label")} aria-describedby={`${id}-goal`} placeholder={t("simulation.studio.goal.none")} defaultValue={goal === null ? "" : Number((goal * scale.factor).toPrecision(6))}
        onChange={(event) => { const value = Number(event.target.value); onChange(goalPatch(event.target.value.trim() && Number.isFinite(value) && value > 0 ? value / scale.factor : null)); }} /><span>{unit}</span></span>
      <span id={`${id}-goal`} className="sim-help">{t("simulation.studio.goal.help")}</span></label>}
  </div>;
}
