import React from "react";
import { MoveDiagonal2, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/ui/button";
import { Surface } from "@/ui/surface";
import { WorkspaceGlobalTools } from "@/components/shell/WorkspaceChrome";

type Slot = React.ReactNode;

/** Context identifies the document; commands and analytical content belong below it.
 * `section` names where the user is inside `title` ("Consegna"): it never
 * truncates, the title gives way first. */
export function WorkspaceContextBar({ title, section, navigation, primaryActions, actions, className }: { title: string; section?: string; navigation?: Slot; primaryActions?: Slot; actions?: Slot; className?: string }): React.JSX.Element {
  return <header data-workspace-layer="context" className={cn("ui-workspace-context flex min-w-0 shrink-0 items-center gap-3 border-b border-border", className)}>
    {navigation}<h1 title={section ? `${title} · ${section}` : title} className={cn("flex min-w-0 text-base font-semibold tracking-tight whitespace-nowrap", primaryActions ? "max-w-[min(24vw,320px)]" : "flex-1")}><span className="min-w-0 truncate">{title}</span>{section && <span className="shrink-0">&nbsp;· {section}</span>}</h1>
    {primaryActions && <div data-workspace-layer="primary-navigation" className="min-w-0">{primaryActions}</div>}
    <div className="ml-auto flex min-w-0 shrink-0 items-center gap-2">{actions}<WorkspaceGlobalTools /></div>
  </header>;
}

/** A labelled command group, without implying toolbar arrow-key behavior. */
export function WorkspaceCommandBar({ label, children, className, material = "toolbar" }: { label: string; children: Slot; className?: string; material?: "toolbar" | "floating" }): React.JSX.Element {
  return <Surface asChild variant={material}><div data-workspace-layer="commands" role="group" aria-label={label} className={cn("flex shrink-0 flex-wrap items-center gap-2 border-b border-border px-3 py-1.5", className)}>{children}</div></Surface>;
}

/** The stage owns available height. Inspectors and playback never stack above it. */
export function CanvasWorkspaceShell({ label, commands, children, inspector, playback, resizeLabel, resizeHint, className, bodyClassName, stageClassName }: { label: string; commands?: Slot; children: Slot; inspector?: Slot; playback?: Slot; resizeLabel?: string; resizeHint?: string; className?: string; bodyClassName?: string; stageClassName?: string }): React.JSX.Element {
  const body = React.useRef<HTMLDivElement>(null);
  const stage = React.useRef<HTMLDivElement>(null);
  const [available, setAvailable] = React.useState({ width: 0, height: 0 });
  const [size, setSize] = React.useState<{ width: number; height: number } | null>(null);
  const gesture = React.useRef<{ x: number; y: number; width: number; height: number } | null>(null);
  React.useLayoutEffect(() => {
    const element = body.current;
    if (!element) return;
    const observer = new ResizeObserver(() => {
      const panel = element.querySelector<HTMLElement>('[data-workspace-layer="inspector"]');
      const panelWidth = panel?.offsetWidth ?? 0;
      setAvailable({ width: Math.max(1, element.clientWidth - panelWidth - (panelWidth ? Number.parseFloat(getComputedStyle(element).columnGap) || 0 : 0)), height: element.clientHeight });
    });
    observer.observe(element);
    const panel = element.querySelector<HTMLElement>('[data-workspace-layer="inspector"]');
    if (panel) observer.observe(panel);
    return () => observer.disconnect();
  }, []);
  const clamp = (next: { width: number; height: number }) => ({ width: Math.max(Math.min(480, available.width), Math.min(available.width, next.width)), height: Math.max(Math.min(280, available.height), Math.min(available.height, next.height)) });
  const current = size ? clamp(size) : available;
  return <section data-workspace-layer="workspace" aria-label={label} className={cn("ui-scrollbar flex h-full min-h-0 min-w-0 flex-col gap-[var(--layout-pane-gap)]", className)}>
    <h2 className="sr-only">{label}</h2>{commands}<div ref={body} data-workspace-layer="body" className={cn("flex min-h-0 min-w-0 flex-1 gap-[var(--layout-pane-gap)]", bodyClassName)}>
      <div ref={stage} data-workspace-layer="stage" className={cn("ui-workspace-stage relative flex min-h-0 min-w-0 flex-1 flex-col", stageClassName)} style={size ? { flex: `0 0 ${current.width}px`, height: current.height, alignSelf: "flex-start" } : undefined}>{children}
        {resizeLabel && <CanvasResizeHandle className="ui-workspace-stage-resize max-[899px]:hidden" label={resizeLabel} hint={resizeHint} aria-description={`${Math.round(current.width)} × ${Math.round(current.height)} px`} onPointerDown={event => {
          if (event.button !== 0 || !stage.current) return;
          const rect = stage.current.getBoundingClientRect();
          gesture.current = { x: event.clientX, y: event.clientY, width: rect.width, height: rect.height };
          event.preventDefault(); event.currentTarget.setPointerCapture(event.pointerId);
        }} onPointerMove={event => { const start = gesture.current; if (start) setSize(clamp({ width: start.width + event.clientX - start.x, height: start.height + event.clientY - start.y })); }} onPointerUp={() => { gesture.current = null; }} onPointerCancel={() => { gesture.current = null; }} onKeyDown={event => {
          const steps: Record<string, [number, number]> = { ArrowLeft: [-20, 0], ArrowRight: [20, 0], ArrowUp: [0, -20], ArrowDown: [0, 20] };
          const step = steps[event.key];
          if (step) { event.preventDefault(); setSize(clamp({ width: current.width + step[0], height: current.height + step[1] })); }
          if (event.key === "Home") { event.preventDefault(); setSize(null); }
        }} />}
      </div>{inspector}
    </div>{playback && <Surface asChild variant="toolbar"><div data-workspace-layer="playback" className="shrink-0">{playback}</div></Surface>}
  </section>;
}

export const WorkspaceInspector = React.forwardRef<HTMLElement, { label: string; title: string; scope?: string; closeLabel: string; onClose: () => void; children: Slot; headerActions?: Slot; footer?: Slot; hidden?: boolean; resizeLabel?: string; initialWidth?: number; minimumStageWidth?: number; maximumWidth?: number; minimumWidth?: number; purpose?: "inspect" | "edit"; className?: string; bodyClassName?: string }>(({ label, title, scope, closeLabel, onClose, children, headerActions, footer, hidden, resizeLabel, initialWidth = 400, minimumStageWidth = 492, maximumWidth = 760, minimumWidth = 320, purpose = "inspect", className, bodyClassName }, forwardedRef) => {
  const element = React.useRef<HTMLElement | null>(null);
  const [width, setWidth] = React.useState<number | null>(null);
  const [maximum, setMaximum] = React.useState(760);
  const setRef = React.useCallback((node: HTMLElement | null) => {
    element.current = node;
    if (typeof forwardedRef === "function") forwardedRef(node); else if (forwardedRef) forwardedRef.current = node;
  }, [forwardedRef]);
  React.useLayoutEffect(() => {
    const parent = element.current?.parentElement;
    if (!parent) return;
    const observer = new ResizeObserver(() => setMaximum(Math.max(320, Math.min(maximumWidth, parent.clientWidth - minimumStageWidth))));
    observer.observe(parent);
    return () => observer.disconnect();
  }, [minimumStageWidth, maximumWidth]);
  const minimum = Math.min(minimumWidth, maximum);
  const current = Math.max(minimum, Math.min(maximum, width ?? initialWidth));
  return <Surface asChild variant="workspace"><aside ref={setRef} hidden={hidden} aria-label={label} data-workspace-layer="inspector" data-purpose={purpose} style={resizeLabel ? { "--workspace-inspector-width": `${current}px` } as React.CSSProperties : undefined} className={cn("ui-workspace-inspector relative flex min-h-0 shrink-0 flex-col overflow-hidden", className)} onKeyDown={event => { if (event.key === "Escape" && !event.defaultPrevented) { event.stopPropagation(); onClose(); } }}>
    {resizeLabel && <WorkspaceResizeSeparator label={resizeLabel} value={current} minimum={minimum} maximum={maximum} onResize={setWidth} />}
    <header className={cn("flex shrink-0 items-center justify-between gap-3 border-b border-border", purpose === "edit" ? "min-h-[88px] px-6 py-5" : "px-4 py-3")}><div className="min-w-0">{scope && <p className="text-xs text-muted-foreground">{scope}</p>}<h2 data-dock-title tabIndex={-1} className={cn("font-semibold outline-none", purpose === "edit" ? "text-lg" : "text-sm")}>{title}</h2></div><div className="flex shrink-0 items-center gap-1">{headerActions}<Button size="icon" variant="ghost" onClick={onClose} aria-label={closeLabel}><X aria-hidden className="size-4" /></Button></div></header>
    <div className={cn("ui-scrollbar min-h-0 flex-1 overflow-auto p-4", bodyClassName)}>{children}</div>
    {footer && <footer data-workspace-layer="inspector-footer" className="shrink-0 border-t border-border p-4">{footer}</footer>}
  </aside></Surface>;
});
WorkspaceInspector.displayName = "WorkspaceInspector";

/** A keyboard-accessible splitter, with a quiet visual rail and a stable hit area. */
export function WorkspaceResizeSeparator({ label, value, minimum, maximum, onResize, edge = "start" }: { label: string; value: number; minimum: number; maximum: number; onResize: (value: number) => void; edge?: "start" | "end" }): React.JSX.Element {
  const gesture = React.useRef<{ x: number; value: number } | null>(null);
  const change = (next: number) => onResize(Math.max(minimum, Math.min(maximum, next)));
  return <div role="separator" tabIndex={0} data-edge={edge} aria-label={label} aria-orientation="vertical" aria-valuemin={minimum} aria-valuemax={maximum} aria-valuenow={value} aria-valuetext={`${Math.round(value)} px`} className="ui-workspace-splitter" onPointerDown={event => {
    if (event.button !== 0) return;
    event.preventDefault(); gesture.current = { x: event.clientX, value }; event.currentTarget.setPointerCapture(event.pointerId);
  }} onPointerMove={event => { const start = gesture.current; if (start) change(start.value + (start.x - event.clientX) * (edge === "start" ? 1 : -1)); }} onPointerUp={() => { gesture.current = null; }} onPointerCancel={() => { gesture.current = null; }} onLostPointerCapture={() => { gesture.current = null; }} onKeyDown={event => {
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") { event.preventDefault(); change(value + (event.key === "ArrowLeft" ? 20 : -20) * (edge === "start" ? 1 : -1)); }
    if (event.key === "Home" || event.key === "End") { event.preventDefault(); change(event.key === "Home" ? minimum : maximum); }
  }}><span aria-hidden /></div>;
}

/** Native disclosure keeps secondary data mounted and accessible when requested. */
export function WorkspaceDisclosure({ label, children, className, contentClassName, keepOpenOnPlayback = false }: { label: string; children: Slot; className?: string; contentClassName?: string; keepOpenOnPlayback?: boolean }): React.JSX.Element {
  const ref = React.useRef<HTMLDetailsElement>(null);
  const [expanded, setExpanded] = React.useState(false);
  const contentId = React.useId();
  const content = React.useRef<HTMLDivElement>(null);
  const alignmentRef = React.useRef(0);
  const [alignment, setAlignment] = React.useState<{ x: number; width?: number }>({ x: 0 });
  React.useLayoutEffect(() => {
    if (!expanded || !ref.current || !content.current) return;
    const workspace = ref.current.closest('[data-workspace-layer="workspace"]');
    const measure = () => {
      if (!content.current) return;
      const boundary = workspace?.getBoundingClientRect();
      const left = Math.max(8, (boundary?.left ?? 0) + 8);
      const right = Math.min(window.innerWidth - 8, (boundary?.right ?? window.innerWidth) - 8);
      const width = Math.max(1, right - left);
      const rect = content.current.getBoundingClientRect();
      const naturalRight = rect.right - alignmentRef.current;
      const actualWidth = Math.min(rect.width, width);
      const x = Math.max(left - naturalRight + actualWidth, Math.min(0, right - naturalRight));
      alignmentRef.current = x;
      setAlignment(previous => previous.x === x && previous.width === width ? previous : { x, width });
    };
    const observer = new ResizeObserver(measure);
    observer.observe(content.current);
    if (workspace) observer.observe(workspace);
    measure();
    return () => observer.disconnect();
  }, [expanded]);
  React.useEffect(() => {
    const closeOutside = (event: PointerEvent) => {
      const disclosure = ref.current;
      const target = event.target;
      if (!disclosure?.open || !(target instanceof Node) || disclosure.contains(target)) return;
      if (keepOpenOnPlayback && target instanceof Element && target.closest('[data-workspace-layer="playback"]')
        && target.closest('[data-workspace-layer="workspace"]') === disclosure.closest('[data-workspace-layer="workspace"]')) return;
      disclosure.open = false;
    };
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, [keepOpenOnPlayback]);
  return <details ref={ref} onToggle={event => {
    setExpanded(event.currentTarget.open);
    if (!event.currentTarget.open) return;
    const workspace = event.currentTarget.closest('[data-workspace-layer="workspace"]');
    workspace?.querySelectorAll<HTMLDetailsElement>('[data-workspace-layer="disclosure"][open]').forEach(other => { if (other !== event.currentTarget) other.open = false; });
  }} data-workspace-layer="disclosure" className={cn("relative shrink-0", className)} onKeyDown={event => {
    if (event.key === "Escape" && ref.current?.open) { event.stopPropagation(); ref.current.open = false; ref.current.querySelector("summary")?.focus(); }
  }}><Button asChild size="sm" variant="ghost"><summary role="button" aria-expanded={expanded} aria-controls={contentId} className="list-none [&::-webkit-details-marker]:hidden">{label}</summary></Button>
    <Surface asChild variant="floating"><div ref={content} id={contentId} role="region" aria-label={label} style={{ maxWidth: alignment.width, transform: `translateX(${alignment.x}px)` }} className={cn("absolute right-0 top-full z-30 mt-2 [details:not([open])_&]:hidden max-h-[70vh] w-80 max-w-[calc(100vw-2rem)] overflow-auto p-4", contentClassName)}>{children}</div></Surface>
  </details>;
}

/** Quiet corner affordance; geometry and persistence remain with the canvas owner. */
export function CanvasResizeHandle({ label, hint, className, ...props }: Omit<React.ComponentProps<typeof Button>, "children" | "aria-label" | "variant" | "size"> & { label: string; hint?: string }): React.JSX.Element {
  return <Button variant="ghost" size="icon" type="button" data-slot="canvas-resize-handle" aria-label={label} title={hint} className={cn("ui-canvas-resize", className)} {...props}><MoveDiagonal2 aria-hidden className="size-3.5" /></Button>;
}
