import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { ArrowUpRight, Maximize2, Minimize2, Pencil, RotateCcw, Scan, SlidersHorizontal, ZoomIn, ZoomOut } from "lucide-react";
import { Link } from "react-router-dom";

import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/ui/dialog";
import { cn } from "@/lib/utils";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { usePanelSize } from "@/lib/usePanelSize";
import { CanvasToolButton } from "./CanvasTools";
import {
  boundsOf,
  groupKey,
  HEAD,
  itemKey,
  layoutBoard,
  minimumGroup,
  PAD,
  placeLabel,
  LANE,
  routeLink,
  type BoardLink,
  type Box,
  type Boxes,
} from "./boardLayout";
import "./Board.css";

export type BoardGroup = { id: string; label: string; tone: string; note: string; /** Una riga sotto il nome. */ detail?: string; /** La sua pagina. */ href?: string };
export type BoardItem = {
  key: string;
  id: string;
  groupId: string | null;
  title: string;
  note: string;
  tone: string;
  href?: string;
  /** Il perno della vista: si vede quale riquadro e' "questo". */
  focus?: boolean;
};

type BoardProps = {
  /** Quale lavagna: ognuna ricorda la sua altezza. */
  name: string;
  label: string;
  groups: BoardGroup[];
  items: BoardItem[];
  links: BoardLink[];
  /** Le posizioni salvate; assenti = disposizione automatica. */
  saved: Boxes | undefined;
  onLayoutChange: (boxes: Boxes) => void;
  onRenameGroup?: (group: BoardGroup, label: string) => void;
  /** La scheda di un gruppo; chi non ha ancora un posto non ne ha una. */
  onEditGroup?: (group: BoardGroup) => void;
  onRenameItem?: (item: BoardItem, label: string) => void;
  /** Un processo lasciato dentro un altro gruppo. */
  onMoveItem?: (item: BoardItem, to: BoardGroup) => void;
  onEditItem?: (item: BoardItem) => void;
  onSelectItem?: (item: BoardItem) => void;
  selectedId?: string;
  /** Quando c'e' una ricerca, i processi che non c'entrano si attenuano. */
  matches?: (item: BoardItem) => boolean;
  /** Cosa sta a sinistra dei comandi: ricerca, ambito. */
  /** Cambia quando la lavagna mostra altro: l'inquadratura riparte, il tutto schermo resta. */
  focusKey?: string;
  /** L'inquadratura da cui ripartire, per chi torna, e quella che il consulente sceglie. */
  startView?: BoardView | null;
  onViewChange?: (view: BoardView | null) => void;
  toolbar?: React.ReactNode;
  footer?: React.ReactNode;
};

export type BoardView = { x: number; y: number; zoom: number };
type View = BoardView;
type Gesture = {
  kind: "pan" | "move" | "resize";
  key: string;
  startX: number;
  startY: number;
  view: View;
  moved: boolean;
};

const MIN_HEIGHT = 280;
const MAX_HEIGHT = 900;
/** Finche' il consulente non sceglie un'altezza, il riquadro cresce col contenuto fino a qui. */
const AUTO_HEIGHT = { min: 400, max: 600 };
const MIN_ZOOM = 0.35;
const MAX_ZOOM = 1.6;
/** Sotto questa misura i nomi non si leggono: meglio scorrere che rimpicciolire. */
const READABLE_ZOOM = 0.78;
const DRAG_THRESHOLD = 4;
const STEP = 16;

const clamp = (value: number, low: number, high: number) => Math.max(low, Math.min(high, value));

function fitView(bounds: Box, size: { w: number; h: number }, readable: number): View {
  if (!size.w || !bounds.w) return { x: 16, y: 16, zoom: 1 };
  const zoom = clamp(Math.min((size.w - 32) / bounds.w, (size.h - 32) / bounds.h), readable, 1);
  const center = (room: number, used: number) => Math.max(16, (room - used * zoom) / 2);
  return { x: center(size.w, bounds.w) - bounds.x * zoom, y: center(size.h, bounds.h) - bounds.y * zoom, zoom };
}

/**
 * La lavagna dei processi: gruppi e processi che il consulente sposta,
 * ridimensiona e rinomina dove li vede.
 *
 * Nella pagina sta in un riquadro alto quanto serve (il bordo in basso si
 * trascina); "Ingrandisci" la porta a tutto schermo. Ogni gesto del mouse ha il
 * suo tasto: frecce per spostare, F2 per rinominare, Invio per scegliere.
 */
export function Board(props: BoardProps): React.JSX.Element {
  const { t } = useTranslation("common");
  const [expanded, setExpanded] = useState(false);
  const [needed, setNeeded] = useState(AUTO_HEIGHT.min);
  // Zero: nessuna altezza scelta.
  const [chosen, resize] = usePanelSize(`board-${props.name}`, 0, MIN_HEIGHT, MAX_HEIGHT);
  const height = chosen || needed;
  const start = useRef({ y: 0, height: 0 });
  // Vale per il riquadro della pagina e una volta sola: a tutto schermo lo spazio e' un altro.
  const [startView, setStartView] = useState(props.startView);
  const expand = () => { setStartView(null); setExpanded(true); };

  return (
    <>
      {expanded ? (
        <div className="board-placeholder" style={{ height: 160 }} />
      ) : (
        <>
          <BoardSurface key={props.focusKey} {...props} startView={startView} height={height} onNeeds={setNeeded} expanded={false} onToggleExpanded={expand} />
          <div
            role="separator"
            tabIndex={0}
            aria-orientation="horizontal"
            aria-label={t("board.height")}
            aria-valuenow={height}
            aria-valuemin={MIN_HEIGHT}
            aria-valuemax={MAX_HEIGHT}
            title={t("board.height")}
            className="board-height"
            onPointerDown={(event) => {
              start.current = { y: event.clientY, height };
              event.currentTarget.setPointerCapture(event.pointerId);
            }}
            onPointerMove={(event) => {
              if (event.currentTarget.hasPointerCapture(event.pointerId)) resize(start.current.height + event.clientY - start.current.y);
            }}
            onKeyDown={(event) => {
              const step = event.key === "ArrowDown" ? 40 : event.key === "ArrowUp" ? -40 : 0;
              if (!step) return;
              event.preventDefault();
              resize(height + step);
            }}
          />
        </>
      )}
      <Dialog open={expanded} onOpenChange={setExpanded}>
        <DialogContent
          showCloseButton={false}
          // Esc durante una rinomina annulla il nome, non chiude la lavagna.
          onEscapeKeyDown={(event) => {
            if ((event.target as HTMLElement).closest(".board-rename")) event.preventDefault();
          }}
          className="board-dialog flex h-[calc(100dvh-1rem)] max-h-none w-[calc(100vw-1rem)] max-w-none flex-col gap-0 overflow-hidden p-0 sm:max-w-none"
        >
          <DialogTitle className="sr-only">{props.label}</DialogTitle>
          <DialogDescription className="sr-only">{t("board.hint")}</DialogDescription>
          <BoardSurface key={props.focusKey} {...props} startView={null} onViewChange={undefined} height={null} expanded onToggleExpanded={() => setExpanded(false)} />
        </DialogContent>
      </Dialog>
    </>
  );
}

function BoardSurface({
  label,
  groups,
  items,
  links,
  saved,
  onLayoutChange,
  onRenameGroup,
  onEditGroup,
  onRenameItem,
  onMoveItem,
  onEditItem,
  onSelectItem,
  selectedId,
  matches,
  startView = null,
  onViewChange,
  toolbar,
  footer,
  height,
  onNeeds,
  expanded,
  onToggleExpanded,
}: BoardProps & { height: number | null; onNeeds?: (height: number) => void; expanded: boolean; onToggleExpanded: () => void }): React.JSX.Element {
  const { t } = useTranslation("common");
  const arrow = useId();
  const arrowOf = (tone?: string) => (tone ? `${arrow}-${tone}` : arrow);
  const frame = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [view, setView] = useState<View | null>(startView);
  useEffect(() => onViewChange?.(view), [view, onViewChange]);
  const [drag, setDrag] = useState<{ kind: "move" | "resize"; key: string; dx: number; dy: number } | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const gesture = useRef<Gesture | null>(null);
  // Col dito, dentro la pagina, trascinare scorre la pagina: si sposta a tutto schermo.
  const coarse = useMediaQuery("(pointer: coarse)");
  const movable = expanded || !coarse;

  // Prima di mostrarsi: altrimenti nasce alta il minimo e cresce dopo, spostando cio' che sta sotto.
  useLayoutEffect(() => {
    const element = frame.current;
    if (!element) return;
    setSize({ w: element.clientWidth, h: element.clientHeight });
    const observer = new ResizeObserver(([entry]) => setSize({ w: entry.contentRect.width, h: entry.contentRect.height }));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const columns = Math.max(300, Math.round((size.w || 960) / (expanded ? 1 : 0.85)));
  const rest = useMemo(
    () => layoutBoard({ groups, items, links, saved, width: columns }),
    [groups, items, links, saved, columns],
  );
  // Quanto basta per vedere tutto alla misura in cui i nomi si leggono. Aspetta la larghezza vera.
  const needs = size.w ? clamp(Math.ceil(boundsOf(Object.values(rest)).h * READABLE_ZOOM) + 48, AUTO_HEIGHT.min, AUTO_HEIGHT.max) : null;
  useLayoutEffect(() => {
    if (needs !== null) onNeeds?.(needs);
  }, [needs, onNeeds]);
  const itemOf = useMemo(() => new Map(items.map((item) => [item.key, item])), [items]);
  const groupOf = useMemo(() => new Map(groups.map((group) => [groupKey(group.id), group])), [groups]);

  /** Le posizioni con un gesto applicato: durante il trascinamento e quando finisce. */
  const applied = useCallback(
    (kind: "move" | "resize", key: string, dx: number, dy: number): Boxes => {
      const next = { ...rest };
      const box = rest[key];
      if (!box) return next;
      const members = groupOf.has(key) ? items.filter((item) => groupKey(item.groupId ?? "") === key && item.groupId !== null) : [];
      if (kind === "resize") {
        const least = minimumGroup(box, members.map((item) => rest[item.key]));
        next[key] = { ...box, w: Math.max(least.w, box.w + dx), h: Math.max(least.h, box.h + dy) };
        return next;
      }
      for (const moved of [key, ...members.map((item) => item.key)]) {
        next[moved] = { ...rest[moved], x: rest[moved].x + dx, y: rest[moved].y + dy };
      }
      return next;
    },
    [rest, groupOf, items],
  );
  const boxes = drag ? applied(drag.kind, drag.key, drag.dx, drag.dy) : rest;

  const target = useMemo(() => {
    if (drag?.kind !== "move" || !onMoveItem) return null;
    const item = itemOf.get(drag.key);
    const box = item && applied("move", drag.key, drag.dx, drag.dy)[drag.key];
    if (!item || item.groupId === null || !box) return null;
    const x = box.x + box.w / 2;
    const y = box.y + box.h / 2;
    const over = groups.find((group) => {
      const area = rest[groupKey(group.id)];
      return x >= area.x && x <= area.x + area.w && y >= area.y && y <= area.y + area.h;
    });
    // "Da definire" non e' un'area: ci si arriva togliendo la classificazione.
    return over && over.id && over.id !== item.groupId ? over : null;
  }, [drag, itemOf, groups, rest, applied, onMoveItem]);

  const shownView = view ?? fitView(boundsOf(Object.values(rest)), size, READABLE_ZOOM);

  const finish = (kind: "move" | "resize", key: string, dx: number, dy: number, into: BoardGroup | null) => {
    const next = applied(kind, key, dx, dy);
    const item = itemOf.get(key);
    // L'inquadratura si ferma: senza, la lavagna si ricentrerebbe a ogni gesto.
    setView(shownView);
    if (item && into && onMoveItem) {
      next[itemKey(into.id, item.id)] = next[key];
      delete next[key];
      onLayoutChange(next);
      onMoveItem(item, into);
      return;
    }
    if (item && item.groupId !== null) {
      // Fuori dal suo gruppo non si perde: rientra, e il gruppo gli fa posto.
      const home = next[groupKey(item.groupId)];
      const box = next[key];
      const inside = {
        ...box,
        x: clamp(box.x, home.x + PAD, home.x + home.w + PAD),
        y: clamp(box.y, home.y + HEAD, home.y + home.h + PAD),
      };
      next[key] = inside;
    }
    onLayoutChange(next);
  };

  const zoomTo = (zoom: number, at = { x: size.w / 2, y: size.h / 2 }) => {
    const next = clamp(zoom, MIN_ZOOM, MAX_ZOOM);
    const ratio = next / shownView.zoom;
    setView({ zoom: next, x: at.x - (at.x - shownView.x) * ratio, y: at.y - (at.y - shownView.y) * ratio });
  };

  // La rotella scorre la pagina; con Ctrl (o il pizzico del trackpad) ingrandisce.
  // A tutto schermo non c'e' una pagina da scorrere, quindi sposta la lavagna.
  const wheel = useRef<(event: WheelEvent) => void>(() => {});
  useEffect(() => {
    wheel.current = (event) => {
      if (!event.ctrlKey && !event.metaKey && !expanded) return;
      event.preventDefault();
      const box = frame.current!.getBoundingClientRect();
      if (event.ctrlKey || event.metaKey) {
        zoomTo(shownView.zoom * Math.exp(-event.deltaY / 300), { x: event.clientX - box.left, y: event.clientY - box.top });
      } else {
        setView({ ...shownView, x: shownView.x - event.deltaX, y: shownView.y - event.deltaY });
      }
    };
  });
  useEffect(() => {
    const element = frame.current;
    if (!element) return;
    const listen = (event: WheelEvent) => wheel.current(event);
    element.addEventListener("wheel", listen, { passive: false });
    return () => element.removeEventListener("wheel", listen);
  }, []);

  const down = (event: React.PointerEvent<HTMLDivElement>) => {
    const origin = event.target as HTMLElement;
    if (event.button !== 0 || origin.closest("[data-board-control]")) return;
    const node = origin.closest<HTMLElement>("[data-board-key]");
    const resizing = origin.closest("[data-board-resize]");
    gesture.current = {
      kind: node && movable ? (resizing ? "resize" : "move") : "pan",
      key: node?.dataset.boardKey ?? "",
      startX: event.clientX,
      startY: event.clientY,
      view: shownView,
      moved: false,
    };
  };
  const move = (event: React.PointerEvent<HTMLDivElement>) => {
    const current = gesture.current;
    if (!current) return;
    const dx = event.clientX - current.startX;
    const dy = event.clientY - current.startY;
    if (!current.moved) {
      if (Math.hypot(dx, dy) < DRAG_THRESHOLD) return;
      current.moved = true;
      // Solo ora: catturare prima ruberebbe il clic al riquadro.
      event.currentTarget.setPointerCapture(event.pointerId);
    }
    if (current.kind === "pan") setView({ ...current.view, x: current.view.x + dx, y: current.view.y + dy });
    else setDrag({ kind: current.kind, key: current.key, dx: dx / shownView.zoom, dy: dy / shownView.zoom });
  };
  const up = () => {
    if (gesture.current?.moved && drag) finish(drag.kind, drag.key, drag.dx, drag.dy, target);
    gesture.current = null;
    setDrag(null);
  };
  const cancel = () => {
    gesture.current = null;
    setDrag(null);
  };

  const arrows = (event: React.KeyboardEvent, key: string, kind: "move" | "resize", rename: boolean) => {
    if (event.key === "F2" && rename) {
      event.preventDefault();
      setRenaming(key);
      return;
    }
    const step = event.shiftKey ? STEP * 4 : STEP;
    const by = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[event.key];
    if (!by) return;
    event.preventDefault();
    finish(kind, key, by[0], by[1], null);
  };

  const active = hovered ?? items.find((item) => item.id === selectedId)?.key ?? null;
  const labels: Box[] = [];
  const bothWays = new Set(links.map((link) => `${link.from}|${link.to}`));
  const drawn = links.flatMap((link, index) => {
    const from = boxes[link.from];
    const to = boxes[link.to];
    if (!from || !to || link.from === link.to) return [];
    const others = groupOf.has(link.from) ? [] : items.flatMap((item) => (item.key === link.from || item.key === link.to ? [] : [boxes[item.key]]));
    const route = routeLink(from, to, others, bothWays.has(`${link.to}|${link.from}`) ? (link.from < link.to ? -LANE : LANE) : 0);
    const around = Object.entries(boxes).flatMap(([key, box]) => (groupOf.has(key) && itemOf.has(link.from) ? [] : [box]));
    const at = link.quiet ? null : placeLabel(route, link.label, [...labels, ...around]);
    if (at) labels.push(at);
    const related = active === null ? undefined : link.from === active || link.to === active;
    return [{ ...link, id: `${index}-${link.from}-${link.to}`, path: route.path, at, related }];
  });
  const nameOf = (key: string) => itemOf.get(key)?.title ?? groupOf.get(key)?.label ?? "";
  const place = (box: Box) => ({ transform: `translate(${box.x}px, ${box.y}px)`, width: box.w, height: box.h });

  return (
    <section aria-label={label} className={cn("board", expanded && "board--expanded")}>
      <div className="board-bar">
        <div className="board-toolbar">{toolbar}</div>
        <div role="group" aria-label={t("board.tools")} className="flex items-center">
          <CanvasToolButton label={t("board.zoomOut")} onClick={() => zoomTo(shownView.zoom / 1.2)}><ZoomOut aria-hidden /></CanvasToolButton>
          <CanvasToolButton label={t("board.zoomIn")} onClick={() => zoomTo(shownView.zoom * 1.2)}><ZoomIn aria-hidden /></CanvasToolButton>
          <CanvasToolButton label={t("board.fit")} onClick={() => setView(fitView(boundsOf(Object.values(rest)), size, MIN_ZOOM))}><Scan aria-hidden /></CanvasToolButton>
          <CanvasToolButton label={t("board.reset")} disabled={!saved || !Object.keys(saved).length} onClick={() => { onLayoutChange({}); setView(null); }}><RotateCcw aria-hidden /></CanvasToolButton>
          <CanvasToolButton label={t(expanded ? "board.shrink" : "board.expand")} onClick={onToggleExpanded}>{expanded ? <Minimize2 aria-hidden /> : <Maximize2 aria-hidden />}</CanvasToolButton>
        </div>
      </div>
      <div
        ref={frame}
        className="board-frame"
        data-panning={!movable || undefined}
        style={height === null ? undefined : { height }}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={cancel}
      >
        <div className="board-layer" style={{ transform: `translate(${shownView.x}px, ${shownView.y}px) scale(${shownView.zoom})` }}>
          {groups.map((group) => {
            const key = groupKey(group.id);
            return (
              <div key={key} role="group" aria-label={group.label} data-board-key={key} data-tone={group.tone} data-target={target?.id === group.id || undefined} className="board-group" style={place(boxes[key])}>
                <div className="board-group-head">
                  {renaming === key ? (
                    <RenameField value={group.label} label={t("board.rename", { name: group.label })} onDone={(next) => { setRenaming(null); if (next) onRenameGroup?.(group, next); }} />
                  ) : (
                    <>
                      <button type="button" className="board-group-name" aria-label={group.label} title={[group.label, group.detail].filter(Boolean).join("\n")} onDoubleClick={() => onRenameGroup && setRenaming(key)} onKeyDown={(event) => arrows(event, key, "move", Boolean(onRenameGroup))}>
                        <span className="truncate">{group.label}</span>
                        {group.detail ? <span className="board-group-detail truncate">{group.detail}</span> : null}
                      </button>
                      <span className="board-note">{group.note}</span>
                      {group.href ? <Link data-board-control draggable={false} className="board-control" to={group.href} aria-label={t("board.open", { name: group.label })} title={t("board.openShort")}><ArrowUpRight aria-hidden /></Link> : null}
                      {/* Con una scheda il nome si cambia anche li': una sola icona gli lascia posto. */}
                      {onRenameGroup && !(onEditGroup && group.id) ? (
                        <button type="button" data-board-control className="board-control" aria-label={t("board.rename", { name: group.label })} title={t("board.renameShort")} onClick={() => setRenaming(key)}><Pencil aria-hidden /></button>
                      ) : null}
                      {onEditGroup && group.id ? (
                        <button type="button" data-board-control className="board-control" aria-label={t("board.edit", { name: group.label })} title={t("board.editShort")} onClick={() => onEditGroup(group)}><SlidersHorizontal aria-hidden /></button>
                      ) : null}
                    </>
                  )}
                </div>
                {movable ? <button type="button" data-board-resize className="board-resize" aria-label={t("board.resize", { name: group.label })} title={t("board.resizeShort")} onKeyDown={(event) => arrows(event, key, "resize", false)} /> : null}
              </div>
            );
          })}
          <svg className="board-links" aria-hidden="true">
            <defs>
              {[undefined, "green", "blue", "red"].map((tone) => (
                <marker key={tone ?? ""} id={arrowOf(tone)} data-tone={tone} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0.5 L7.5,4 L0,7.5 z" /></marker>
              ))}
            </defs>
            {drawn.map((link) => <path key={link.id} className="board-link" data-related={link.related} data-tone={link.tone} d={link.path} markerEnd={`url(#${arrowOf(link.tone)})`} />)}
          </svg>
          {items.map((item) => (
            <div
              key={item.key}
              data-board-key={item.key}
              data-tone={item.tone}
              data-selected={item.id === selectedId || undefined}
              data-focus={item.focus || undefined}
              data-dimmed={(matches && !matches(item)) || undefined}
              data-dragging={drag?.key === item.key || undefined}
              className="board-item"
              style={place(boxes[item.key])}
              onPointerEnter={() => setHovered(item.key)}
              onPointerLeave={() => setHovered(null)}
            >
              {renaming === item.key ? (
                <RenameField value={item.title} label={t("board.rename", { name: item.title })} onDone={(next) => { setRenaming(null); if (next) onRenameItem?.(item, next); }} />
              ) : (
                <>
                  <button type="button" className="board-item-name" aria-label={item.title} aria-pressed={onSelectItem ? item.id === selectedId : undefined} title={item.title} onClick={() => onSelectItem?.(item)} onDoubleClick={() => onRenameItem && setRenaming(item.key)} onKeyDown={(event) => arrows(event, item.key, "move", Boolean(onRenameItem))}>
                    <span className="board-item-title">{item.title}</span>
                    <span className="board-note truncate">{item.note}</span>
                  </button>
                  <span className="board-item-actions">
                    {item.href ? <Link data-board-control draggable={false} className="board-control" to={item.href} aria-label={t("board.open", { name: item.title })} title={t("board.openShort")}><ArrowUpRight aria-hidden /></Link> : null}
                    {onEditItem ? <button type="button" data-board-control className="board-control" aria-label={t("board.edit", { name: item.title })} title={t("board.editShort")} onClick={() => onEditItem(item)}><SlidersHorizontal aria-hidden /></button> : null}
                  </span>
                </>
              )}
            </div>
          ))}
          {drawn.map((link) => (link.at ? (
            <span key={link.id} aria-hidden="true" title={link.label} data-related={link.related} className="board-link-label" style={place(link.at)}>
              <span className="truncate">{link.label}</span>
            </span>
          ) : null))}
        </div>
        {target ? <p role="status" className="board-drop">{t("board.drop", { name: target.label })}</p> : null}
      </div>
      {drawn.length ? (
        <ul className="sr-only" aria-label={t("board.links")}>
          {drawn.map((link) => <li key={link.id}>{t("board.link", { from: nameOf(link.from), to: nameOf(link.to), label: link.label })}</li>)}
        </ul>
      ) : null}
      <div className="board-foot">
        <p>{t(movable ? "board.hint" : "board.hintTouch")}</p>
        {footer}
      </div>
    </section>
  );
}

/** Il nome si cambia dove si legge: Invio o clic fuori salva, Esc annulla. */
function RenameField({ value, label, onDone }: { value: string; label: string; onDone: (next: string | null) => void }): React.JSX.Element {
  const [text, setText] = useState(value);
  const settled = useRef(false);
  const done = (keep: boolean) => {
    if (settled.current) return;
    settled.current = true;
    const next = text.trim().replace(/\s+/gu, " ");
    onDone(keep && next && next !== value ? next : null);
  };
  return (
    <input
      data-board-control
      autoFocus
      className="board-rename"
      value={text}
      maxLength={120}
      aria-label={label}
      onFocus={(event) => event.target.select()}
      onChange={(event) => setText(event.target.value)}
      onBlur={() => done(true)}
      onKeyDown={(event) => {
        event.stopPropagation();
        if (event.key === "Enter") done(true);
        if (event.key === "Escape") {
          event.preventDefault();
          event.nativeEvent.stopImmediatePropagation();
          done(false);
        }
      }}
    />
  );
}
