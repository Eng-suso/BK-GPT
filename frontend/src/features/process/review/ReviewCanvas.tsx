import React from "react";
import { DeliRCanvas as NavigatedViewer } from "../canvas-engine/DeliRCanvas";
import { Maximize2, Minus, Plus } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Surface } from "@/ui/surface";
import { Button } from "@/ui/button";
import { InlineNotice } from "@/components/feedback/InlineNotice";
import type { BpmnViewer } from "../simulation/canvas/bpmnViewer";
import { fitCanvas } from "../bpmn/viewport";
import { readCanvasElements } from "../bpmn/elements";
import { CanvasSheetBar } from "../components/CanvasSheetBar";
import { useViewerSheets } from "../canvas-engine/useViewerSheets";
import type { ReviewNode } from "./reviewModel";

import "diagram-js/assets/diagram-js.css";
import "@/features/process/canvas-engine/canvas.css";

type CanvasService = {
  zoom: (scale?: number | "fit-viewport") => number;
  resized: () => void;
  addMarker: (id: string, marker: string) => void;
  removeMarker: (id: string, marker: string) => void;
};
type Registry = { getGraphics: (id: string) => SVGElement | undefined; get: (id: string) => unknown };

/** Read-only viewer: reviewing cannot dispatch modeling commands or save XML. */
export function ReviewCanvas({ xml, nodes, selected, upstream, downstream, documents, focusImpact, onSelect, renderAgent, comparison }: {
  xml: string; nodes: ReviewNode[]; selected: ReviewNode | null; upstream: string[]; downstream: string[]; documents: string[];
  focusImpact: boolean; onSelect: (id: string) => void; renderAgent?: (anchor: { left: number; top: number } | null) => React.ReactNode;
  comparison?: { ids: string[]; tone: "before" | "after"; focused?: string };
}) {
  const { t } = useTranslation("process");
  const host = React.useRef<HTMLDivElement>(null);
  const viewer = React.useRef<BpmnViewer | null>(null);
  const selectedRef = React.useRef(selected?.id);
  const selectRef = React.useRef(onSelect);
  const nodesRef = React.useRef(nodes);
  const [ready, setReady] = React.useState(false);
  const [error, setError] = React.useState(false);
  const [retry, setRetry] = React.useState(0);
  const [anchor, setAnchor] = React.useState<{ left: number; top: number } | null>(null);
  React.useLayoutEffect(() => { selectedRef.current = selected?.id; selectRef.current = onSelect; nodesRef.current = nodes; });

  const measure = React.useCallback(() => {
    const id = selectedRef.current;
    const graphic = id ? (viewer.current?.get("elementRegistry") as Registry | undefined)?.getGraphics(id) : undefined;
    const box = graphic?.getBoundingClientRect();
    const frame = host.current?.getBoundingClientRect();
    if (!box || !frame || box.right < frame.left || box.left > frame.right || box.bottom < frame.top || box.top > frame.bottom) { setAnchor(null); return; }
    const width = Math.min(196, frame.width - 24);
    const left = Math.max(12, Math.min(frame.width - width - 12, box.right - frame.left + 16));
    const preferred = box.top - frame.top - 84;
    const top = Math.max(12, Math.min(frame.height - 100, preferred >= 12 ? preferred : box.bottom - frame.top + 12));
    setAnchor({ left, top });
  }, []);

  const { sheets, refresh, openSheet, reveal, listen } = useViewerSheets({
    getViewer: () => viewer.current,
    onLeave: () => { setReady(false); setAnchor(null); },
    onOpened: () => {
      if (!viewer.current) return;
      readCanvasElements(viewer.current);
      fitCanvas(viewer.current); setReady(true); measure();
    },
    onError: () => setError(true),
  });

  React.useEffect(() => {
    if (!host.current) return;
    let mounted = true;
    setReady(false); setError(false); setAnchor(null);
    const tokens = getComputedStyle(host.current);
    const instance = new NavigatedViewer({ container: host.current,  }) as BpmnViewer;
    viewer.current = instance;
    const canvas = instance.get("canvas") as CanvasService;
    listen(instance);
    instance.on("element.click", (event: unknown) => {
      const id = (event as { element?: { id?: string } }).element?.id;
      if (id && nodesRef.current.some(node => node.id === id)) selectRef.current(id);
    });
    instance.on("canvas.viewbox.changed", measure);
    const observer = new ResizeObserver(() => { canvas.resized(); measure(); });
    observer.observe(host.current);
    // TextRenderer measures once during import. Load the actual UI font first;
    // replacing a fallback afterwards leaves incorrect wraps on phone browsers.
    const font = `${tokens.getPropertyValue("--font-size-300").trim()} ${tokens.getPropertyValue("--font-family-geist").trim()}`;
    void document.fonts.load(font).then(() => {
      if (mounted) return instance.importXML(xml);
    }).then(() => {
      if (!mounted) return;
      refresh();
      readCanvasElements(instance);
      fitCanvas(instance); setReady(true); measure();
    }).catch(() => { if (mounted) setError(true); });
    return () => { mounted = false; observer.disconnect(); instance.destroy(); if (viewer.current === instance) viewer.current = null; };
  }, [xml, retry, measure, refresh, listen]);

  // Chi sceglie un passo dall'elenco lo vede, anche quando sta dentro una fase.
  const shownId = comparison?.focused ?? selected?.id ?? null;
  React.useEffect(() => { if (ready) reveal(shownId); }, [ready, shownId, reveal]);

  React.useLayoutEffect(() => {
    if (!ready || !viewer.current) return;
    const canvas = viewer.current.get("canvas") as CanvasService;
    const registry = viewer.current.get("elementRegistry") as Registry;
    const marks: Array<[string[], string]> = [[selected ? [selected.id] : [], "review-selected"], [focusImpact ? upstream : [], "review-upstream"], [focusImpact ? downstream : [], "review-downstream"], [focusImpact ? documents : [], "review-document"]];
    if (comparison) {
      marks.push([comparison.ids, `review-proposal-${comparison.tone}`]);
      if (comparison.focused) marks.push([[comparison.focused], "review-proposal-focus"]);
    }
    for (const [ids, marker] of marks) for (const id of ids) if (registry.get(id)) canvas.addMarker(id, marker);
    measure();
    return () => { for (const [ids, marker] of marks) for (const id of ids) if (registry.get(id)) canvas.removeMarker(id, marker); };
  }, [selected, upstream, downstream, documents, focusImpact, ready, measure, comparison]);

  const zoom = (delta: number) => { const canvas = viewer.current?.get("canvas") as CanvasService | undefined; if (canvas) canvas.zoom(Math.min(3, Math.max(0.2, canvas.zoom() + delta))); };
  return <div className="review-canvas-stage delir-canvas--colours">
    <CanvasSheetBar sheets={sheets} disabled={!ready} onOpen={(sheet) => void openSheet(sheet)} />
    <div ref={host} className="review-canvas" role="region" aria-label={t("review.canvasLabel")} />
    {error && <div className="review-canvas-error"><InlineNotice tone="error" title={t("review.diagramError")} action={<Button size="sm" variant="outline" onClick={() => setRetry(value => value + 1)}>{t("review.retry")}</Button>} /></div>}
    {ready && renderAgent?.(anchor)}
    <Surface variant="floating" className="review-canvas-controls" role="group" aria-label={t("canvas.zoomGroup")}>
      <Button variant="ghost" size="sm" disabled={!ready} onClick={() => { if (viewer.current) fitCanvas(viewer.current); }}><Maximize2 aria-hidden />{t("canvas.fit")}</Button>
      <Button variant="ghost" size="icon" disabled={!ready} aria-label={t("canvas.zoomOut")} onClick={() => zoom(-0.2)}><Minus aria-hidden /></Button>
      <Button variant="ghost" size="icon" disabled={!ready} aria-label={t("canvas.zoomIn")} onClick={() => zoom(0.2)}><Plus aria-hidden /></Button>
    </Surface>
  </div>;
}
