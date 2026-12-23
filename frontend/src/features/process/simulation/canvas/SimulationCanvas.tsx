import React from "react";
import { useTranslation } from "react-i18next";
import { DeliRCanvas as Viewer, DeliRCanvas as NavigatedViewer } from "../../canvas-engine/DeliRCanvas";
import { Maximize2, Minus, Plus } from "lucide-react";

import "diagram-js/assets/diagram-js.css";
import "@/features/process/canvas-engine/canvas.css";

import { Button } from "@/ui/button";
import { cn } from "@/lib/utils";
import { CanvasSheetBar } from "../../components/CanvasSheetBar";
import { isPhase, type PhaseCandidate } from "../../bpmn/provenance";
import { useViewerSheets } from "../../canvas-engine/useViewerSheets";
import { useDiagramNavigation } from "./useDiagramNavigation";

import {
  svc,
  type BpmnCanvas,
  type BpmnElementRegistry,
  type BpmnOverlays,
  type BpmnViewer,
} from "./bpmnViewer";

/** One node's simulation annotation: marker classes + an optional badge. */
export type NodeDecoration = {
  elementId: string;
  markers?: string[];
  /** Small HTML pill rendered above the node (already escaped by the caller). */
  badge?: string;
  badgeTone?: "neutral" | "warning" | "danger";
  /** Lift the pill higher, clear of the replay's queue dots above the node. */
  badgeAbove?: boolean;
};

const SELECTED_MARKER = "sim-node-selected";

type SimulationCanvasProps = {
  bpmnXml: string | null | undefined;
  decorations?: NodeDecoration[];
  selectedElementId?: string | null;
  onSelectElement?: (elementId: string | null) => void;
  /** Called once the viewer has imported the diagram — lets a token layer grab
   *  `elementRegistry` / `canvas`. Called again with null on teardown. */
  onViewerReady?: (viewer: BpmnViewer | null) => void;
  /** Extra controls rendered on the left of the toolbar. */
  toolbarStart?: React.ReactNode;
  className?: string;
  sharedCanvas?: boolean;
};

function fitCanvas(viewer: BpmnViewer): void {
  try {
    const canvas = svc<BpmnCanvas>(viewer, "canvas");
    canvas?.resized?.();
    canvas?.zoom("fit-viewport");
  } catch {
    /* not imported yet */
  }
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function SimulationCanvas({
  bpmnXml,
  decorations = [],
  selectedElementId,
  onSelectElement,
  onViewerReady,
  toolbarStart,
  className,
  sharedCanvas = false,
}: SimulationCanvasProps): React.JSX.Element {
  const { t } = useTranslation("process");
  const containerRef = React.useRef<HTMLDivElement | null>(null);
  const viewerRef = React.useRef<BpmnViewer | null>(null);
  const badgeIdsRef = React.useRef<string[]>([]);
  const markedRef = React.useRef<string[]>([]);
  const onSelectRef = React.useRef(onSelectElement);
  const onReadyRef = React.useRef(onViewerReady);
  const [ready, setReady] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    onSelectRef.current = onSelectElement;
    onReadyRef.current = onViewerReady;
  });

  useDiagramNavigation(containerRef, viewerRef, sharedCanvas && ready);

  const { sheets, refresh: refreshSheets, openSheet, reveal, listen } = useViewerSheets({
    getViewer: () => viewerRef.current,
    // Changing sheet clears overlays and tokens, exactly like an import.
    onLeave: () => { onReadyRef.current?.(null); setReady(false); },
    onOpened: () => {
      const viewer = viewerRef.current;
      if (!viewer) return;
      fitCanvas(viewer);
      setReady(true);
      onReadyRef.current?.(viewer);
    },
    onError: (err) => setError(err instanceof Error ? err.message : t("simulation.diagram.loadError")),
  });

  // -- viewer lifecycle ------------------------------------------------
  React.useEffect(() => {
    if (!containerRef.current) return;
    const ViewerClass = sharedCanvas ? Viewer : NavigatedViewer;
    const viewer = new ViewerClass({
      container: containerRef.current,
      navigation: !sharedCanvas,
    }) as unknown as BpmnViewer;
    viewerRef.current = viewer;

    listen(viewer);
    viewer.on("element.click", (event: unknown) => {
      const el = (event as { element?: PhaseCandidate & { id?: string; type?: string } }).element;
      // A phase is a way of reading the diagram, not a step with its own numbers.
      if (!el?.id || el.type === "bpmn:Process" || el.type === "label" || isPhase(el)) {
        onSelectRef.current?.(null);
        return;
      }
      onSelectRef.current?.(el.id);
    });

    return () => {
      onReadyRef.current?.(null);
      viewer.destroy();
      viewerRef.current = null;
      setReady(false);
    };
  }, [sharedCanvas, listen]);

  // -- import ------------------------------------------------------
  React.useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || !bpmnXml) return;
    let cancelled = false;
    // Imports clear diagram overlays, including analytics portals.
    onReadyRef.current?.(null);

    setReady(false);
    setError(null);
    viewer
      .importXML(bpmnXml)
      .then(() => {
        if (cancelled) return;
        refreshSheets();
        fitCanvas(viewer);
        window.requestAnimationFrame(() => !cancelled && fitCanvas(viewer));
        window.setTimeout(() => !cancelled && fitCanvas(viewer), 150);
        setReady(true);
        onReadyRef.current?.(viewer);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : t("simulation.diagram.loadError"));
      });

    return () => {
      cancelled = true;
    };
  }, [bpmnXml, t, refreshSheets]);

  // -- keep fitted on resize ----------------------------------------
  React.useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const observer = new ResizeObserver(() => {
      const viewer = viewerRef.current;
      if (viewer && ready) window.requestAnimationFrame(() => svc<BpmnCanvas>(viewer, "canvas")?.resized?.());
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [ready]);

  // -- decorations (markers + badges) ------------------------------
  React.useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || !ready) return;

    const overlays = svc<BpmnOverlays>(viewer, "overlays");
    const canvas = svc<BpmnCanvas>(viewer, "canvas");
    const registry = svc<BpmnElementRegistry>(viewer, "elementRegistry");
    if (!overlays || !canvas || !registry) return;

    for (const id of badgeIdsRef.current) overlays.remove(id);
    badgeIdsRef.current = [];
    for (const id of markedRef.current) {
      const el = registry.get(id);
      if (!el) continue;
      // markers are re-applied below; strip the full known set first
      for (const marker of KNOWN_MARKERS) {
        try {
          canvas.removeMarker(id, marker);
        } catch {
          /* element gone */
        }
      }
    }
    markedRef.current = [];

    let badgeIndex = 0;
    const phases = new Map<string, Set<string>>();
    for (const item of decorations) {
      if (!registry.get(item.elementId)) {
        const phase = viewer.shownAs(item.elementId);
        if (phase) phases.set(phase, new Set([...(phases.get(phase) ?? []), ...(item.markers ?? [])]));
        continue;
      }
      for (const marker of item.markers ?? []) canvas.addMarker(item.elementId, marker);
      markedRef.current.push(item.elementId);

      if (item.badge) {
        badgeIdsRef.current.push(overlays.add(item.elementId, {
          position: { top: (badgeIndex % 2 === 0 ? -12 : -30) - (item.badgeAbove ? 24 : 0), left: -4 },
          scale: { min: 1 },
          html: `<div class="sim-badge${
            item.badgeTone && item.badgeTone !== "neutral"
              ? ` is-${item.badgeTone}`
              : ""
          }">${escapeHtml(item.badge)}</div>`,
        }));
        badgeIndex += 1;
      }
    }
    // A closed phase shows the worst of what happens inside it, so the
    // overview still says where to look. Numbers stay on the steps they measure.
    for (const [phase, inside] of phases) {
      for (const scale of WORST_LAST) {
        const worst = scale.filter((marker) => inside.has(marker)).at(-1);
        if (worst) canvas.addMarker(phase, worst);
      }
      markedRef.current.push(phase);
    }
  }, [decorations, ready]);

  // -- selection highlight ---------------------------------------
  React.useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer || !ready) return;
    reveal(selectedElementId ?? null);
    if (!selectedElementId) return;
    const canvas = svc<BpmnCanvas>(viewer, "canvas");
    const registry = svc<BpmnElementRegistry>(viewer, "elementRegistry");
    if (!canvas || !registry?.get(selectedElementId)) return;
    if (!sharedCanvas) canvas.scrollToElement?.(selectedElementId);
    canvas.addMarker(selectedElementId, SELECTED_MARKER);
    return () => {
      try {
        canvas.removeMarker(selectedElementId, SELECTED_MARKER);
      } catch {
        /* ignore */
      }
    };
  }, [selectedElementId, ready, sharedCanvas, reveal]);

  function nudgeZoom(factor: number): void {
    const canvas = svc<BpmnCanvas>(viewerRef.current, "canvas");
    if (!canvas) return;
    const current = canvas.zoom() || 1;
    canvas.zoom(Math.max(0.2, Math.min(4, current * factor)));
  }

  return (
    <div className={cn("simulation-bpmn-view relative flex min-h-0 flex-col", className)}>
      {(!sharedCanvas || toolbarStart) && <div className="flex flex-wrap items-center gap-1.5 border-b border-border px-2.5 py-2">
        {toolbarStart}
        <div hidden={sharedCanvas} className="ml-auto flex items-center gap-1">
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className="size-8 p-0 text-muted-foreground"
            onClick={() => nudgeZoom(1 / 1.2)}
            disabled={!ready}
            aria-label={t("simulation.diagram.zoomOut")}
          >
            <Minus aria-hidden className="size-3.5" />
          </Button>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className="size-8 p-0 text-muted-foreground"
            onClick={() => nudgeZoom(1.2)}
            disabled={!ready}
            aria-label={t("simulation.diagram.zoomIn")}
          >
            <Plus aria-hidden className="size-3.5" />
          </Button>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className="size-8 p-0 text-muted-foreground"
            onClick={() => viewerRef.current && fitCanvas(viewerRef.current)}
            disabled={!ready}
            aria-label={t("simulation.diagram.fit")}
          >
            <Maximize2 aria-hidden className="size-3.5" />
          </Button>
        </div>
      </div>}

      <CanvasSheetBar sheets={sheets} disabled={!ready} onOpen={(sheet) => { onSelectElement?.(null); void openSheet(sheet); }} />
      <div ref={containerRef} tabIndex={sharedCanvas ? 0 : undefined} role={sharedCanvas ? "region" : undefined} aria-label={sharedCanvas ? t("simulation.diagram.title") : undefined} className="min-h-0 w-full flex-1 overflow-hidden bg-card" />

      {!bpmnXml && <p role="status" className="absolute inset-0 flex items-center justify-center bg-card text-sm text-muted-foreground">{t("simulation.diagram.noModel")}</p>}
      {error && (
        <p
          role="alert"
          className="absolute inset-x-2 bottom-2 rounded-md border border-destructive/30 bg-destructive/5 px-2.5 py-1.5 text-xs font-medium text-destructive"
        >
          {error}
        </p>
      )}
    </div>
  );
}

/** Markers that grade a step, each scale from the mildest to the most severe. */
const WORST_LAST = [
  ["sim-heat-0", "sim-heat-1", "sim-heat-2", "sim-heat-3", "sim-heat-4"],
  ["sim-pressure-building", "sim-pressure-high", "sim-pressure-saturated"],
  ["sim-node-bottleneck"],
];

const KNOWN_MARKERS = [
  "sim-heat-0",
  "sim-heat-1",
  "sim-heat-2",
  "sim-heat-3",
  "sim-heat-4",
  "sim-node-bottleneck",
  "sim-pressure-building",
  "sim-pressure-high",
  "sim-pressure-saturated",
  "sim-delta-better",
  "sim-delta-worse",
  "sim-delta-neutral",
  "sim-fidelity-close",
  "sim-fidelity-calibrate",
  "sim-fidelity-far",
  "sim-scenario-changed",
  "sim-trust-calibrate",
  "sim-trust-weak",
  "sim-trust-partial",
  "sim-trust-solid",
  "sim-trust-validated",
  "sim-flow-1",
  "sim-flow-2",
  "sim-flow-3",
  "sim-flow-4",
];
