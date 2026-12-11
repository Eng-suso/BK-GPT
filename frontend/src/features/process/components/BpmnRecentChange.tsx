import { useTranslation } from "react-i18next";
import { Crosshair, Minus, Pencil, Plus, Undo2, X } from "lucide-react";

import { Surface } from "@/ui/surface";
import { Button } from "@/ui/button";

import type { CanvasChangeItem } from "../bpmn/canvasChanges";
import type { RecentCanvasChange } from "../bpmn/useBpmnCanvas";

const VISIBLE_ITEMS = 4;

/** The word a consultant uses for a BPMN element type. */
function kindKey(type: string): string {
  if (type === "participant") return "pool";
  if (type === "lane") return "role";
  if (type === "subProcess" || type === "callActivity") return "subProcess";
  if (/Task$|^task$/.test(type)) return "step";
  if (/Gateway$/.test(type)) return "decision";
  if (/Event$/.test(type)) return "event";
  if (type === "messageFlow") return "message";
  if (type === "sequenceFlow") return "connection";
  if (/^data/.test(type)) return "data";
  if (type === "textAnnotation") return "note";
  return "element";
}

type Line = { item: CanvasChangeItem; action: "added" | "changed" | "removed" };

/**
 * What the agent just changed on the canvas, said in the consultant's words,
 * with the two things one wants to do next: see it, or take it back.
 * The changed elements are highlighted on the canvas while this is open.
 */
export function BpmnRecentChange({
  change,
  onShow,
  onUndo,
  onDismiss,
}: {
  change: RecentCanvasChange;
  onShow: () => void;
  onUndo: () => void;
  onDismiss: () => void;
}) {
  const { t } = useTranslation("process");
  const { added, changed, removed } = change.changes;
  const counts = (["added", "changed", "removed"] as const)
    .map((action) => ({ action, count: change.changes[action].length }))
    .filter(({ count }) => count > 0)
    .map(({ action, count }) => t(`canvas.recentChange.count.${action}`, { count }));
  // Named elements first: "Pool UnipolSai" says more than "Collegamento".
  const lines: Line[] = [
    ...added.map((item) => ({ item, action: "added" as const })),
    ...changed.map((item) => ({ item, action: "changed" as const })),
    ...removed.map((item) => ({ item, action: "removed" as const })),
  ].sort((a, b) => Number(a.item.connection) - Number(b.item.connection));
  const visible = lines.slice(0, VISIBLE_ITEMS);
  const hidden = lines.length - visible.length;
  const canShow = [...added, ...changed].some((item) => !item.connection);
  const icon = { added: Plus, changed: Pencil, removed: Minus } as const;

  return (
    <Surface variant="floating" className="process-bpmn-change-summary" role="status" aria-live="polite">
      <div className="process-bpmn-change-summary-head">
        <p className="process-bpmn-change-summary-title">{t("canvas.recentChange.title")}</p>
        <Button size="icon-sm" variant="ghost" onClick={onDismiss} aria-label={t("canvas.recentChange.dismiss")} title={t("canvas.recentChange.dismiss")}>
          <X aria-hidden />
        </Button>
      </div>
      <p className="process-bpmn-change-summary-counts">{counts.join(" · ")}</p>
      <ul className="process-bpmn-change-summary-list">
        {visible.map(({ item, action }) => {
          const Icon = icon[action];
          const kind = t(`canvas.recentChange.kind.${kindKey(item.type)}`);
          return (
            <li key={`${action}-${item.id}`} data-action={action}>
              <Icon aria-hidden className="size-3.5" />
              <span className="sr-only">{t(`canvas.recentChange.action.${action}`)}: </span>
              <span className="process-bpmn-change-summary-kind">{kind}</span>
              {item.name && <span className="process-bpmn-change-summary-name">{item.name}</span>}
            </li>
          );
        })}
        {hidden > 0 && <li className="process-bpmn-change-summary-more">{t("canvas.recentChange.more", { count: hidden })}</li>}
      </ul>
      <div className="process-bpmn-change-summary-actions">
        {canShow && (
          <Button size="sm" variant="outline" onClick={onShow}>
            <Crosshair aria-hidden className="size-4" />
            {t("canvas.recentChange.show")}
          </Button>
        )}
        {change.previousVersionId != null && (
          <Button size="sm" variant="ghost" onClick={onUndo}>
            <Undo2 aria-hidden className="size-4" />
            {t("canvas.recentChange.undo")}
          </Button>
        )}
      </div>
    </Surface>
  );
}
