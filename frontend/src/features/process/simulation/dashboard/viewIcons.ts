import { Activity, CircleCheckBig, Euro, Hammer, Hourglass, Layers, ListOrdered, Repeat, Timer, TrendingUp, UsersRound, ChartArea, ChartBar, ChartColumn, ChartLine, ChartPie, CircleDot, Gauge, Hash, Table2, Type } from "lucide-react";

export const VIEW_ICONS = { line: ChartLine, area: ChartArea, bar: ChartBar, column: ChartColumn, pie: ChartPie, donut: CircleDot, gauge: Gauge, radial: Activity, kpi: Hash, table: Table2, text: Type };

/** The list of questions is scanned by icon: each metric has its own. */
export const METRIC_ICONS = { cycle: Timer, throughput: TrendingUp, completed: CircleCheckBig, active: Layers, queued: Hourglass, activityQueued: ListOrdered, activityActive: Hammer, activityDone: Repeat, resourceBusy: UsersRound, cost: Euro };
