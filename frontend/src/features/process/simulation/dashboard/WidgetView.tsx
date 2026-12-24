import React from "react";
import { useTranslation } from "react-i18next";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { CircleCheck, TriangleAlert } from "lucide-react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Dot, Line, LineChart, Pie, PieChart, RadialBar, RadialBarChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { SimulationSummary } from "../simulationTypes";
import type { ReplayEngine, ReplayFrame } from "../replay/replayEngine";
import { WIDGET_COLORS, formatMetric } from "./dashboardFormatting";
import { interpolateText } from "./dashboardExpressions";
import { hasSignal, isNothingToShow, resolveWidgetData, widgetGoal, type DashboardPoint, type DashboardWidget } from "./dashboardModel";
import { METRIC_CATALOG } from "./metricCatalog";
import { tickLabel, timeLabel, timeTicks, valueScale, valueTicks } from "./chartScale";

const OTHERS = "var(--color-text-muted)";
const BARS = 5;

/** More than four slices cannot be told apart: the smallest become one. */
function slicesOf(points: DashboardPoint[], colors: string[], others: string) {
  const own = points.length > colors.length ? points.slice(0, colors.length - 1) : points;
  const rest = points.slice(own.length);
  return [...own.map((point, index) => ({ ...point, fill: colors[index] })),
    ...(rest.length ? [{ label: others, value: rest.reduce((sum, point) => sum + point.value, 0), fill: OTHERS }] : [])];
}

export function WidgetView({ widget, engine, frame, activityId, summary, unavailable = false, loading = false, onCanvas = false }: {
  widget: DashboardWidget; engine: ReplayEngine; frame: ReplayFrame; activityId: string; summary?: SimulationSummary | null; unavailable?: boolean; loading?: boolean; onCanvas?: boolean;
}): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const gradientId = React.useId().replace(/:/g, "");
  const lang = i18n.language.startsWith("it") ? "it" : "en";
  const data = resolveWidgetData(engine, frame, widget, widget.activityId || activityId, lang, summary);
  const info = METRIC_CATALOG[widget.metric];
  const goal = info.better ? widgetGoal(widget) : null;
  const top = Math.max(data.peak, goal ?? 0);
  const scale = valueScale(data.unit, top);
  const color = WIDGET_COLORS[widget.color];
  const colors = [color, ...Object.values(WIDGET_COLORS).filter((value) => value !== color)];
  const format = (value: number | null) => formatMetric(value, data.unit, lang, top);
  const durationSec = engine.payload.meta.durationSec;
  const moment = (seconds: number, detail = false) => timeLabel(engine.startMs + seconds * 1000, durationSec, lang, detail);
  const points = data.points.map((point) => ({ ...point, label: point.t === undefined ? point.label : moment(point.t, true) }));

  if (unavailable) return <div className="sim-widget-empty" role="status"><span>—</span><p>{t(loading ? "simulation.loading" : "simulation.replay.noArtifact")}</p></div>;
  if (!data.expressionValid) return <div className="sim-widget-empty"><span>—</span><p>{t("simulation.studio.invalidMetricExpression")}</p></div>;
  if (widget.kind === "text") {
    const result = interpolateText(widget.text, {
      metric: data.value === null ? Number.NaN : data.value * (data.unit === "duration" ? 1000 : 1),
      total: frame.global.activeCases + frame.global.completedCases,
      currentTime: frame.global.clockMs,
    }, lang);
    return <div className="sim-note">
      {result.valid ? <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml components={{ img: () => null }}>{result.text}</ReactMarkdown>
        : <p className="text-sm text-muted-foreground">{t(data.value === null ? "simulation.studio.noObservations" : "simulation.studio.invalidExpression")}</p>}
    </div>;
  }
  if (data.value === null) return <div className="sim-widget-empty"><span>—</span><p>{t(widget.metric === "cycle" ? "simulation.studio.nothing.cycle" : "simulation.studio.noObservations")}</p></div>;

  if (!hasSignal(engine, widget.metric) && !widget.metricExpression.trim() && widget.kind !== "table" && widget.kind !== "kpi" && isNothingToShow(widget.metric))
    return <div className="sim-widget-empty is-note"><p>{t(`simulation.studio.nothing.${widget.metric}`)}</p></div>;

  const misses = (value: number) => goal !== null && (info.better === "low" ? value > goal : value < goal);
  const missed = data.categorical ? points.filter((point) => misses(point.value)).length : Number(misses(data.value));
  const verdict = goal !== null && <p className={`sim-goal-verdict ${missed ? "is-missed" : "is-met"}`}>
    {missed ? <TriangleAlert aria-hidden className="size-3.5" /> : <CircleCheck aria-hidden className="size-3.5" />}
    <span>{t(`simulation.studio.goal.${data.categorical ? missed ? "someOver" : "allWithin" : info.better === "low" ? missed ? "over" : "within" : missed ? "below" : "reached"}`, { value: format(goal), count: missed })}</span>
  </p>;
  const percentiles = widget.metric === "cycle" && summary && !widget.metricExpression.trim() && <p className="sim-percentiles" aria-label={t("simulation.studio.percentiles")}>
    {(["p50", "p90", "p95"] as const).map((key) => <span key={key}>{key.toUpperCase()} <strong>{formatMetric(summary.cycle[key], "duration", lang)}</strong></span>)}
  </p>;
  const reading = t(`simulation.studio.reading.${summary && widget.metric === "throughput" ? "throughputFinal" : widget.metric}`);
  const leader = data.categorical && points.length > 1 ? points.reduce((best, point) => point.value > best.value ? point : best) : null;
  const headline = <div className="sim-widget-headline">
    <strong>{format(leader ? leader.value : data.value)}</strong>
    {(!onCanvas || data.categorical) && <span>{leader ? leader.value > 0 ? leader.label : t("simulation.studio.nothingNow") : data.categorical ? points[0]?.label : reading}</span>}
    {verdict}
    {percentiles}
  </div>;

  if (widget.kind === "kpi") {
    const repeatsLabel = ["active", "queued", "completed", "activityActive", "activityQueued", "activityDone", "cost"].includes(widget.metric)
      && (!widget.title || widget.title === t(`simulation.studio.metric.${widget.metric}`));
    return <div className="sim-widget-kpi"><strong>{format(data.value)}</strong>{!repeatsLabel && <p>{reading}</p>}{percentiles}{verdict}</div>;
  }
  if (widget.kind === "gauge") {
    if (goal === null) return <div className="sim-widget-empty is-note"><strong>{format(data.value)}</strong><p>{t("simulation.studio.goal.unavailable")}</p></div>;
    const ratio = Math.min(1, Math.max(0, data.value / goal));
    return <div className="sim-gauge">
      <svg viewBox="0 0 120 120" aria-hidden="true">
        <circle cx="60" cy="60" r="48" fill="none" stroke="var(--color-border-subtle)" strokeWidth="9" />
        <circle cx="60" cy="60" r="48" fill="none" stroke={color} strokeWidth="9" strokeLinecap="round" strokeDasharray={`${ratio * 302} 302`} transform="rotate(-90 60 60)" />
      </svg>
      <div><strong>{format(data.value)}</strong><span>{t("simulation.studio.target", { value: format(goal) })}</span></div>
      <progress className="sr-only" max={goal} value={Math.min(data.value, goal)} aria-label={t("simulation.studio.target", { value: format(goal) })} />
    </div>;
  }

  const table = <div className="sim-data-table"><table>
    <caption className="sr-only">{widget.title || t(`simulation.studio.metric.${widget.metric}`)}</caption>
    <thead><tr><th scope="col">{t(data.categorical ? `simulation.studio.categoryOf.${info.group === "people" ? "resource" : "activity"}` : "simulation.studio.simulatedTime")}</th><th scope="col">{t("simulation.studio.value")}</th></tr></thead>
    <tbody>{points.map((point, index) => <tr key={`${point.label}-${index}`}><th scope="row">{point.label}</th><td>{format(point.value)}</td></tr>)}</tbody>
  </table></div>;
  if (widget.kind === "table") return table;

  const details = <details className="sim-widget-data"><summary>{t("simulation.studio.viewData")}</summary><p className="sim-help">{t(`simulation.studio.method.${widget.metric}`)}</p>{table}</details>;
  const ticks = valueTicks(scale, top);
  const limit = ticks[ticks.length - 1];

  if (widget.kind === "bar") {
    const hidden = points.length - BARS;
    return <>
      {verdict && <div className="sim-widget-headline">{verdict}</div>}
      <ul className="sim-bars">{points.slice(0, BARS).map((point, index) => <li key={`${point.label}-${index}`}>
        {widget.showLabels && <span className="sim-bar-label">{point.label}</span>}<strong>{format(point.value)}</strong>
        <span className="sim-bar-track" aria-hidden><span style={{ width: `${Math.min(100, point.value / limit * 100)}%`, background: color }} />{goal !== null && <i style={{ left: `${goal / limit * 100}%` }} />}</span>
      </li>)}</ul>
      {hidden > 0 && <p className="sim-help sim-bars-more">{t("simulation.studio.moreInData", { count: hidden })}</p>}
      {details}
    </>;
  }

  const axisTick = { fill: "var(--color-text-muted)", fontSize: 12 };
  const tooltip = { contentStyle: { background: "var(--card)", borderColor: "var(--border)", borderRadius: 8, fontSize: 12 }, formatter: (value: unknown): [string, string] => [format(typeof value === "number" ? value : null), t(`simulation.studio.metric.${widget.metric}`)] };
  const axes = <>
    <CartesianGrid stroke="var(--sim-chart-grid)" vertical={false} />
    {data.categorical
      ? <XAxis dataKey="label" tick={axisTick} tickLine={false} axisLine={false} hide={!widget.showLabels} minTickGap={12} />
      : <XAxis dataKey="t" type="number" domain={[0, durationSec]} ticks={timeTicks(engine.startMs, durationSec)} tickFormatter={(value: number) => moment(value)} tick={axisTick} tickLine={false} axisLine={{ stroke: "var(--sim-chart-grid)" }} hide={!widget.showLabels} />}
    <YAxis domain={[0, limit]} ticks={ticks} tick={axisTick} tickLine={false} axisLine={false} width={44} tickFormatter={(value: number) => tickLabel(scale, value, lang)} hide={!widget.showLabels} />
    {goal !== null && <ReferenceLine y={goal} stroke="var(--color-text-muted)" strokeDasharray="5 4" />}
    <Tooltip {...tooltip} labelFormatter={(label) => data.categorical ? String(label) : moment(Number(label), true)} />
  </>;
  const chartProps = { data: points, accessibilityLayer: false, margin: { top: 8, right: 16, bottom: 0, left: 0 } };
  const circular = ["pie", "donut", "radial"].includes(widget.kind);
  const slices = circular ? slicesOf(points, colors, t("simulation.studio.others")) : [];
  const latestPoint = ({ cx, cy, index }: { cx?: number; cy?: number; index?: number }) =>
    cx !== undefined && cy !== undefined && index === points.length - 1 ? <Dot className="sim-chart-latest" cx={cx} cy={cy} r={4} fill={color} stroke="var(--card)" strokeWidth={2} /> : null;
  const lineDot = onCanvas && !data.categorical ? latestPoint : points.length === 1;
  let chart: React.ReactElement;
  if (widget.kind === "radial") {
    chart = <RadialBarChart data={slices} accessibilityLayer={false} innerRadius="20%" outerRadius="90%" startAngle={90} endAngle={-270}>
      <RadialBar dataKey="value" background isAnimationActive={false} /><Tooltip {...tooltip} />
    </RadialBarChart>;
  } else if (circular) {
    const visible = slices.filter((point) => point.value > 0);
    chart = <PieChart accessibilityLayer={false}><Pie data={visible} dataKey="value" nameKey="label" innerRadius={widget.kind === "donut" ? "62%" : 0} outerRadius="92%" stroke="var(--card)" strokeWidth={2} isAnimationActive={false}>
      {visible.map((point, index) => <Cell key={`${point.label}-${index}`} fill={point.fill} />)}
    </Pie><Tooltip {...tooltip} /></PieChart>;
  } else if (widget.kind === "column") chart = <BarChart {...chartProps}>{axes}<Bar dataKey="value" fill={color} radius={[4, 4, 0, 0]} isAnimationActive={false} maxBarSize={36} /></BarChart>;
  else if (widget.kind === "area") chart = <AreaChart {...chartProps}>
    {onCanvas && <defs><linearGradient id={gradientId} x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stopColor={color} stopOpacity={0.26} />
      <stop offset="100%" stopColor={color} stopOpacity={0.03} />
    </linearGradient></defs>}
    {axes}
    <Area dataKey="value" type="linear" fill={onCanvas ? `url(#${gradientId})` : color} fillOpacity={onCanvas ? 1 : 0.12} stroke={color} strokeWidth={2} dot={lineDot} isAnimationActive={false} />
  </AreaChart>;
  else chart = <LineChart {...chartProps}>{axes}<Line dataKey="value" type="linear" stroke={color} strokeWidth={2} dot={lineDot} isAnimationActive={false} /></LineChart>;

  return <>
    {headline}
    {!circular && widget.showLabels && (!onCanvas || scale.unit !== "count") && <p className="sim-axis-title">{t(`simulation.studio.axis.${scale.unit === "count" && widget.metric === "activityDone" ? "times" : scale.unit}`)}</p>}
    <div className="sim-widget-chart" aria-hidden="true"><ResponsiveContainer width="100%" height="100%">{chart}</ResponsiveContainer></div>
    {widget.showLabels && circular && <ul className="sim-widget-legend">
      {slices.map((point, index) => <li key={`${point.label}-${index}`}><span aria-hidden="true" style={{ background: point.fill }} /><span>{point.label}</span><strong>{format(point.value)}</strong></li>)}
    </ul>}
    {details}
  </>;
}
