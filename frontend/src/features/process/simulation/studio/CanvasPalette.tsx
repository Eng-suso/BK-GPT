import React from "react";
import { useTranslation } from "react-i18next";
import { Workflow, X } from "lucide-react";
import { Surface } from "@/ui/surface";
import { Button } from "@/ui/button";
import { METRIC_CATALOG, METRIC_GROUPS } from "../dashboard/metricCatalog";
import { METRIC_ICONS, VIEW_ICONS } from "../dashboard/viewIcons";

import { PALETTE_DRAG_TYPE, type PaletteItem } from "./canvasPaletteModel";

export function CanvasPalette({ onAdd, onClose, full }: { onAdd: (item: PaletteItem) => void; onClose: () => void; full: boolean }): React.JSX.Element {
  const { t } = useTranslation("process");
  const root = React.useRef<HTMLElement>(null);
  React.useEffect(() => { root.current?.querySelector<HTMLButtonElement>("button")?.focus({ preventScroll: true }); }, []);
  const tile = (item: PaletteItem, title: string, hint: string, key: string) => {
    const Icon = item.metric ? METRIC_ICONS[item.metric] : VIEW_ICONS[item.kind];
    return <Button key={key} variant="outline" type="button" className="sim-palette-item" disabled={full} draggable={!full} data-palette-kind={item.kind} data-palette-metric={item.metric} onClick={() => onAdd(item)} onDragStart={event => { event.dataTransfer.setData(PALETTE_DRAG_TYPE, JSON.stringify(item)); event.dataTransfer.effectAllowed = "copy"; }}>
      <span className={`sim-palette-icon ${item.note ? "is-note" : ""}`}><Icon aria-hidden className="size-5" /></span><span><strong>{title}</strong><small>{hint}</small></span>
    </Button>;
  };
  return <Surface asChild variant="chrome"><aside ref={root} className="sim-canvas-palette" aria-label={t("simulation.studio.libraryTitle")} onKeyDown={event => { if (event.key === "Escape") { event.preventDefault(); onClose(); } }}>
    <header><div><span className="sim-palette-brand"><Workflow aria-hidden className="size-3.5" />DeliR · Studio</span><h3>{t("simulation.studio.libraryTitle")}</h3></div><Button size="icon" variant="ghost" aria-label={t("simulation.authoring.closeLibrary")} onClick={onClose}><X aria-hidden className="size-4" /></Button></header>
    <p className="sim-palette-hint">{t("simulation.authoring.addHint")}</p>
    <div className="sim-palette-content" tabIndex={0}>
      {METRIC_GROUPS.map(group => <section key={group.id} aria-label={t(`simulation.studio.group.${group.id}`)}><h4>{t(`simulation.studio.group.${group.id}`)}</h4>
        {group.metrics.map(metric => tile({ kind: METRIC_CATALOG[metric].views[0], metric }, t(`simulation.studio.question.${metric}`), `${t(`simulation.studio.term.${metric}`)} · ${t(`simulation.studio.hint.${metric}`)}`, metric))}</section>)}
      <section aria-label={t("simulation.authoring.notes")}><h4>{t("simulation.authoring.notes")}</h4>{tile({ kind: "text", note: true }, t("simulation.authoring.note"), t("simulation.authoring.noteHint"), "note")}{tile({ kind: "text" }, t("simulation.studio.kind.text"), t("simulation.studio.kindHint.text"), "text")}</section>
    </div>
    <footer role="status">{t(full ? "simulation.authoring.full" : "simulation.authoring.libraryFooter")}</footer>
  </aside></Surface>;
}
