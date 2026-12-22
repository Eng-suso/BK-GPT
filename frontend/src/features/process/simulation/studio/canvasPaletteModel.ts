import { KINDS, METRICS, type Metric, type WidgetKind } from "../dashboard/dashboardModel";

export const PALETTE_DRAG_TYPE = "application/delir-canvas-element";
export type PaletteItem = { kind: WidgetKind; metric?: Metric; note?: boolean };

// Only known catalog entries can cross the drag boundary.
export function parsePaletteItem(raw: string): PaletteItem | null {
  try {
    const value: unknown = JSON.parse(raw);
    if (!value || typeof value !== "object") return null;
    const item = value as Record<string, unknown>;
    if (!KINDS.includes(item.kind as WidgetKind)) return null;
    if (item.metric !== undefined && !METRICS.includes(item.metric as Metric)) return null;
    if (item.note !== undefined && (item.note !== true || item.kind !== "text")) return null;
    return { kind: item.kind as WidgetKind, metric: item.metric as Metric | undefined, note: item.note as true | undefined };
  } catch { return null; }
}
