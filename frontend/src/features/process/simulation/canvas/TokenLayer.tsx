import React from "react";

import type { ReplayEngine } from "../replay/replayEngine";
import { svc, type BpmnCanvas, type BpmnElementRegistry, type BpmnViewer } from "./bpmnViewer";
import { groupAlong, locateToken, pointOnFlow, routeBetween, type TokenFlow, type TokenRoute } from "./tokenRoute";

const SVG_NS = "http://www.w3.org/2000/svg";
const LIVE_FLOW = "sim-flow-live";
const GROUP_GAP = 16;

type TokenLayerProps = {
  viewer: BpmnViewer | null;
  engine: ReplayEngine | null;
};

/** Draws only cases in transit, in the diagram's coordinate space. */
export function TokenLayer({ viewer, engine }: TokenLayerProps): null {
  React.useEffect(() => {
    if (!viewer || !engine) return;

    const canvas = svc<BpmnCanvas>(viewer, "canvas");
    const registry = svc<BpmnElementRegistry>(viewer, "elementRegistry");
    if (!canvas || !registry) return;

    let layer: SVGElement;
    try {
      layer = canvas.getLayer("sim-tokens", 800);
    } catch {
      return;
    }
    layer.classList.add("sim-token-layer");
    layer.setAttribute("aria-hidden", "true");
    const motionPreference = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const dots = new Map<string, SVGCircleElement>();
    const paths = new Map<string, TokenRoute | null>();
    let liveFlows = new Set<string>();

    const routeFor = (from: string | null, to: string | null): TokenRoute | null => {
      const key = JSON.stringify([from, to]);
      if (!paths.has(key)) paths.set(key, routeBetween(registry, from, to));
      return paths.get(key) ?? null;
    };

    const render = (): void => {
      const byFlow = new Map<string, { flow: TokenFlow; distances: number[] }>();
      for (const { at } of engine.tokensAt()) {
        if (at.kind !== "flow") continue;
        const from = at.from === null ? null : viewer.shownAs(at.from);
        const to = at.to === null ? null : viewer.shownAs(at.to);
        // A move inside a closed phase has no visible edge on this sheet.
        if (from === undefined || to === undefined || (from === to && (from !== at.from || to !== at.to))) continue;
        const route = routeFor(from, to);
        if (!route) continue;
        const { flow, distance } = locateToken(route, at.progress);
        const batch = byFlow.get(flow.id) ?? { flow, distances: [] };
        batch.distances.push(distance);
        byFlow.set(flow.id, batch);
      }

      const seen = new Set<string>();
      const reduceMotion = motionPreference?.matches;
      for (const [flowId, { flow, distances }] of byFlow) {
        const markers = reduceMotion
          ? [{ distance: flow.length / 2, count: distances.length }]
          : groupAlong(distances, GROUP_GAP);
        markers.forEach(({ distance, count }, index) => {
          const key = JSON.stringify([flowId, index]);
          let dot = dots.get(key);
          if (!dot) {
            dot = document.createElementNS(SVG_NS, "circle");
            dot.classList.add("sim-token");
            dot.dataset.flow = flowId;
            layer.appendChild(dot);
            dots.set(key, dot);
          }
          const point = pointOnFlow(flow, distance);
          dot.setAttribute("cx", String(point.x));
          dot.setAttribute("cy", String(point.y));
          dot.setAttribute("r", String(Math.min(8, 4.5 + Math.log2(count) * 0.8)));
          dot.dataset.count = String(count);
          dot.dataset.density = count >= 8 ? "dense" : count > 1 ? "group" : "single";
          seen.add(key);
        });
      }

      const active = new Set(byFlow.keys());
      for (const flow of liveFlows) if (!active.has(flow)) canvas.removeMarker(flow, LIVE_FLOW);
      for (const flow of active) if (!liveFlows.has(flow)) canvas.addMarker(flow, LIVE_FLOW);
      liveFlows = active;

      for (const [key, dot] of dots) {
        if (seen.has(key)) continue;
        dot.remove();
        dots.delete(key);
      }
    };

    const unsubscribe = engine.subscribeTick(render);
    motionPreference?.addEventListener("change", render);
    return () => {
      unsubscribe();
      motionPreference?.removeEventListener("change", render);
      for (const dot of dots.values()) dot.remove();
      for (const flow of liveFlows) canvas.removeMarker(flow, LIVE_FLOW);
    };
  }, [viewer, engine]);

  return null;
}
