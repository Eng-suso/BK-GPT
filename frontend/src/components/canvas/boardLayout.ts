import dagre from "@dagrejs/dagre";

/**
 * Dove sta ogni riquadro della lavagna dei processi.
 *
 * Le posizioni scelte dal consulente vincono sempre; il resto si dispone da
 * solo, senza coprire niente. Le chiavi sono le stesse che il backend conserva
 * (`map_layout_json`), quindi non si cambiano senza una migrazione.
 */
export type Box = { x: number; y: number; w: number; h: number };
export type Boxes = Record<string, Box>;
/** Senza tono il collegamento e' solo suggerito: tratteggiato. */
export type BoardLink = { from: string; to: string; label: string; tone?: "green" | "blue" | "red"; /** Torna indietro: si disegna, ma non decide chi viene prima. */ back?: boolean; /** Il nome lo legge solo chi non vede il tratto. */ quiet?: boolean };

export const groupKey = (groupId: string) => `g:${groupId}`;
export const itemKey = (groupId: string | null, itemId: string) => `i:${groupId ?? ""}|${itemId}`;

export const ITEM = { w: 232, h: 72 };
export const PAD = 14;
export const HEAD = 48;
const GAP = 12;
/** Fra due riquadri uniti da un passaggio serve posto per il suo nome. */
const LINK_GAP = 56;
const BETWEEN = 48;
const RANK = 156;
/** Senza nomi sulle frecce i riquadri stanno piu' vicini. */
const QUIET_RANK = 80;

type Input = {
  groups: { id: string }[];
  items: { key: string; groupId: string | null }[];
  links: BoardLink[];
  saved?: Boxes;
  /** Larghezza utile: decide quante colonne, non lo zoom. */
  width: number;
};

const overlaps = (a: Box, b: Box, gap = 0) =>
  a.x < b.x + b.w + gap && b.x < a.x + a.w + gap && a.y < b.y + b.h + gap && b.y < a.y + a.h + gap;

/** Il rettangolo che contiene tutto. */
export function boundsOf(boxes: Box[]): Box {
  if (!boxes.length) return { x: 0, y: 0, w: 0, h: 0 };
  const x = Math.min(...boxes.map((box) => box.x));
  const y = Math.min(...boxes.map((box) => box.y));
  return {
    x,
    y,
    w: Math.max(...boxes.map((box) => box.x + box.w)) - x,
    h: Math.max(...boxes.map((box) => box.y + box.h)) - y,
  };
}

/** La misura minima di un gruppo: contiene i suoi processi. */
export function minimumGroup(origin: { x: number; y: number }, members: Box[]): { w: number; h: number } {
  return {
    w: Math.max(ITEM.w + PAD * 2, ...members.map((box) => box.x + box.w + PAD - origin.x)),
    h: Math.max(HEAD + PAD, ...members.map((box) => box.y + box.h + PAD - origin.y)),
  };
}

function shelves(sizes: { key: string; w: number; h: number }[], width: number, top: number): Boxes {
  const placed: Boxes = {};
  let x = 0;
  let y = top;
  let row = 0;
  for (const { key, w, h } of sizes) {
    if (x > 0 && x + w > width) {
      x = 0;
      y += row + BETWEEN / 2;
      row = 0;
    }
    placed[key] = { x, y, w, h };
    x += w + BETWEEN / 2;
    row = Math.max(row, h);
  }
  return placed;
}

/** Chi ha passaggi si legge da sinistra a destra (o dall'alto); gli altri stanno sotto, in fila. */
function arrange(sizes: { key: string; w: number; h: number }[], links: BoardLink[], width: number): Boxes {
  const known = new Set(sizes.map((size) => size.key));
  const real = links.filter((link) => link.from !== link.to && known.has(link.from) && known.has(link.to));
  const linked = new Set(real.flatMap((link) => [link.from, link.to]));
  if (!linked.size) return shelves(sizes, width, 0);

  const wide = width >= 640;
  const gap = wide ? (real.every((link) => link.quiet) ? QUIET_RANK : RANK) : LINK_GAP + 24;
  const graph = new dagre.graphlib.Graph({ multigraph: true });
  graph.setGraph({ rankdir: wide ? "LR" : "TB", ranksep: gap, nodesep: BETWEEN });
  graph.setDefaultEdgeLabel(() => ({}));
  for (const size of sizes) if (linked.has(size.key)) graph.setNode(size.key, { width: size.w, height: size.h });
  for (const [index, link] of real.entries()) graph.setEdge(link.from, link.to, {}, String(index));
  dagre.layout(graph);

  const placed: Boxes = {};
  for (const size of sizes) {
    if (!linked.has(size.key)) continue;
    const node = graph.node(size.key) as { x: number; y: number };
    placed[size.key] = { x: node.x - size.w / 2, y: node.y - size.h / 2, w: size.w, h: size.h };
  }
  const bounds = boundsOf(Object.values(placed));
  for (const box of Object.values(placed)) {
    box.x -= bounds.x;
    box.y -= bounds.y;
  }
  if (bounds.w > width) Object.assign(placed, wide ? inTurns(placed, gap, width) : inOneColumn(placed));
  const used = boundsOf(Object.values(placed));
  return {
    ...placed,
    ...shelves(sizes.filter((size) => !linked.has(size.key)), Math.max(width, used.w), used.h + BETWEEN),
  };
}

/**
 * Una catena piu' lunga della vista gira a capo: la prima riga va a destra, la
 * seconda torna a sinistra. Chi viene dopo resta accanto o sotto, mai lontano.
 */
function inTurns(placed: Boxes, gap: number, width: number): Boxes {
  const ranks = new Map<number, [string, Box][]>();
  for (const entry of Object.entries(placed)) {
    const center = Math.round(entry[1].x + entry[1].w / 2);
    ranks.set(center, [...(ranks.get(center) ?? []), entry]);
  }
  const steps = [...ranks].sort(([one], [other]) => one - other).map(([, members]) => members.sort(([, one], [, other]) => one.y - other.y));
  const column = Math.max(...Object.values(placed).map((box) => box.w));
  const columns = Math.max(1, Math.floor((width + gap) / (column + gap)));
  const next: Boxes = {};
  let top = 0;
  for (let first = 0; first < steps.length; first += columns) {
    const row = steps.slice(first, first + columns);
    const heights = row.map((members) => members.reduce((sum, [, box]) => sum + box.h, BETWEEN * (members.length - 1)));
    const tall = Math.max(...heights);
    const back = (first / columns) % 2 === 1;
    for (const [index, members] of row.entries()) {
      const place = back ? columns - 1 - index : index;
      let y = top + (tall - heights[index]) / 2;
      for (const [key, box] of members) {
        next[key] = { ...box, x: place * (column + gap) + (column - box.w) / 2, y };
        y += box.h + BETWEEN;
      }
    }
    top += tall + BETWEEN * 2;
  }
  return next;
}

/** Sul telefono: uno sotto l'altro, nell'ordine del lavoro. */
function inOneColumn(placed: Boxes): Boxes {
  const next: Boxes = {};
  let y = 0;
  for (const [key, box] of Object.entries(placed).sort(([, one], [, other]) => one.y - other.y || one.x - other.x)) {
    next[key] = { ...box, x: 0, y };
    y += box.h + LINK_GAP;
  }
  return next;
}

/** Chi consegna sta sopra chi riceve: cosi' i passaggi vanno in giu' senza scavalcare nessuno. */
function inWorkOrder<Item extends { key: string }>(members: Item[], links: BoardLink[]): Item[] {
  const left = [...members];
  const ordered: Item[] = [];
  while (left.length) {
    const waiting = new Set(left.map((item) => item.key));
    const free = left.findIndex(
      (item) => !links.some((link) => link.to === item.key && link.from !== item.key && waiting.has(link.from)),
    );
    // In un giro chiuso nessuno e' libero: si riparte dal primo.
    ordered.push(...left.splice(Math.max(0, free), 1));
  }
  return ordered;
}

/** Il primo posto libero dentro un gruppo, colonna per colonna. */
function freeSlot(origin: Box, taken: Box[], columns: number, gap: number): Box {
  for (let index = 0; ; index += 1) {
    const slot = {
      x: origin.x + PAD + (index % columns) * (ITEM.w + GAP),
      y: origin.y + HEAD + Math.floor(index / columns) * (ITEM.h + gap),
      ...ITEM,
    };
    if (!taken.some((box) => overlaps(slot, box))) return slot;
  }
}

/** Toglie per intero le mappe meno recenti (`i:<mappa>|<riquadro>`) finche' i riquadri rientrano nel limite. L'ultima resta. */
export function newestScopes(boxes: Boxes, limit: number): Boxes {
  const scopeOf = (key: string) => key.slice(0, key.indexOf("|"));
  let entries = Object.entries(boxes);
  while (entries.length > limit) {
    const oldest = scopeOf(entries[0][0]);
    const rest = entries.filter(([key]) => scopeOf(key) !== oldest);
    if (!rest.length) break;
    entries = rest;
  }
  return Object.fromEntries(entries);
}

export function layoutBoard({ groups, items, links, saved = {}, width }: Input): Boxes {
  const boxes: Boxes = {};
  const groupOf = new Map(items.map((item) => [item.key, item.groupId]));
  const inside = (key: string) => {
    const group = groupOf.get(key);
    return group === undefined || group === null ? key : groupKey(group);
  };
  const onward = links.map((link) => (link.back ? { ...link, from: link.to, to: link.from } : link));
  const groupLinks = onward.map((link) => ({ ...link, from: inside(link.from), to: inside(link.to) }));

  const plans = groups.map((group) => {
    const members = inWorkOrder(items.filter((item) => item.groupId === group.id), onward);
    const keys = new Set(members.map((item) => item.key));
    const gap = links.some((link) => keys.has(link.from) && keys.has(link.to)) ? LINK_GAP : GAP;
    const columns = gap === GAP && members.length > 4 ? 2 : 1;
    const rows = Math.max(1, Math.ceil(members.length / columns));
    return {
      key: groupKey(group.id),
      members,
      gap,
      columns,
      w: PAD * 2 + columns * ITEM.w + (columns - 1) * GAP,
      h: HEAD + rows * ITEM.h + (rows - 1) * gap + PAD,
    };
  });

  const tops = [
    ...plans.map(({ key, w, h }) => ({ key, w, h })),
    ...items.filter((item) => item.groupId === null).map((item) => ({ key: item.key, ...ITEM })),
  ];
  const kept = tops.filter((top) => saved[top.key]);
  for (const top of kept) boxes[top.key] = { ...saved[top.key] };
  const fresh = tops.filter((top) => !saved[top.key]);
  // Con qualcosa gia' messo a mano, cio' che e' arrivato dopo sta sotto: non sposta niente.
  const below = kept.length ? boundsOf(kept.map((top) => boxes[top.key])) : null;
  const automatic = below
    ? shelves(fresh, Math.max(width, below.w), below.y + below.h + BETWEEN)
    : arrange(fresh, groupLinks, width);
  Object.assign(boxes, automatic);

  for (const plan of plans) {
    const group = boxes[plan.key];
    const placed: Box[] = [];
    for (const item of plan.members) {
      const own = saved[item.key];
      if (own) placed.push((boxes[item.key] = { ...ITEM, x: own.x, y: own.y }));
    }
    for (const item of plan.members) {
      if (!boxes[item.key]) placed.push((boxes[item.key] = freeSlot(group, placed, plan.columns, plan.gap)));
    }
    const least = minimumGroup(group, placed);
    boxes[plan.key] = { ...group, w: Math.max(group.w, least.w), h: Math.max(group.h, least.h) };
  }
  return boxes;
}

type Route = { path: string; at: (t: number) => Point };

type Point = { x: number; y: number };

function curve(a: Point, c: Point, d: Point, b: Point): Route {
  return {
    path: `M${a.x},${a.y} C${c.x},${c.y} ${d.x},${d.y} ${b.x},${b.y}`,
    at: (t) => {
      const u = 1 - t;
      const mix = (axis: "x" | "y") =>
        u ** 3 * a[axis] + 3 * u * u * t * c[axis] + 3 * u * t * t * d[axis] + t ** 3 * b[axis];
      return { x: mix("x"), y: mix("y") };
    },
  };
}

/** Quanto si allarga una curva che passa di fianco a un riquadro in mezzo. */
const DETOUR = 120;
/** Quanto si alza, o si abbassa, una curva che scavalca un riquadro sulla stessa riga. */
const ARC = 72;

/**
 * La curva fra due riquadri, dal lato piu' vicino al lato piu' vicino.
 *
 * Fra due riquadri in colonna con un terzo in mezzo la linea dritta sparirebbe
 * dietro: in quel caso gira di fianco. Fra due riquadri in fila lo scavalca: sopra
 * chi va a destra, sotto chi torna a sinistra. `lane` la sposta di lato: andata e ritorno
 * sulla stessa curva, tratteggiati, sembrerebbero una linea piena.
 */
export function routeLink(from: Box, to: Box, others: Box[] = [], lane = 0): Route {
  const horizontal = to.x >= from.x + from.w || from.x >= to.x + to.w;
  if (!horizontal) {
    const [x1, x2] = [from.x + from.w / 2, to.x + to.w / 2].sort((p, q) => p - q);
    const [top, bottom] = from.y < to.y ? [from, to] : [to, from];
    const gap = { x: x1 - 1, y: top.y + top.h, w: x2 - x1 + 2, h: bottom.y - top.y - top.h };
    if (others.some((box) => overlaps(box, gap))) {
      const a = { x: from.x + from.w, y: from.y + from.h / 2 + lane };
      const b = { x: to.x + to.w, y: to.y + to.h / 2 + lane };
      const out = Math.max(a.x, b.x) + DETOUR + lane;
      return curve(a, { x: out, y: a.y }, { x: out, y: b.y }, b);
    }
  }
  if (horizontal) {
    const [left, right] = from.x < to.x ? [from, to] : [to, from];
    const [y1, y2] = [from.y + from.h / 2, to.y + to.h / 2].sort((p, q) => p - q);
    const gap = { x: left.x + left.w, y: y1 - 1, w: right.x - left.x - left.w, h: y2 - y1 + 2 };
    if (others.some((box) => overlaps(box, gap))) {
      const [top, bottom] = from.y < to.y ? [from, to] : [to, from];
      const between = bottom.y - top.y - top.h;
      const [ax, bx] = [from.x + from.w / 2 + lane, to.x + to.w / 2 + lane];
      if (between >= BETWEEN) {
        // Su due righe diverse passa nello spazio fra l'una e l'altra.
        const down = from === top;
        const [ay, by] = down ? [from.y + from.h, to.y] : [from.y, to.y + to.h];
        const middle = (ay + by) / 2 + lane;
        return curve({ x: ax, y: ay }, { x: ax, y: middle }, { x: bx, y: middle }, { x: bx, y: by });
      }
      const over = from.x < to.x;
      const edge = over ? Math.min(from.y, to.y) - ARC : Math.max(from.y + from.h, to.y + to.h) + ARC;
      return curve({ x: ax, y: over ? from.y : from.y + from.h }, { x: ax, y: edge }, { x: bx, y: edge }, { x: bx, y: over ? to.y : to.y + to.h });
    }
  }
  const forward = horizontal ? to.x >= from.x : to.y >= from.y;
  const [a, b] = horizontal
    ? [
        { x: forward ? from.x + from.w : from.x, y: from.y + from.h / 2 + lane },
        { x: forward ? to.x : to.x + to.w, y: to.y + to.h / 2 + lane },
      ]
    : [
        { x: from.x + from.w / 2 + lane, y: forward ? from.y + from.h : from.y },
        { x: to.x + to.w / 2 + lane, y: forward ? to.y : to.y + to.h },
      ];
  const bend = Math.max(24, Math.abs(horizontal ? b.x - a.x : b.y - a.y) / 2) * (forward ? 1 : -1);
  const c = horizontal ? { x: a.x + bend, y: a.y } : { x: a.x, y: a.y + bend };
  const d = horizontal ? { x: b.x - bend, y: b.y } : { x: b.x, y: b.y - bend };
  return curve(a, c, d, b);
}

/** Quanto si scosta una freccia quando c'e' anche quella opposta. */
export const LANE = 9;

export const LABEL = { h: 24, maxWidth: 140 };

/** Il nome del passaggio, sulla sua curva e senza coprire altri nomi o riquadri. */
export function placeLabel(route: Route, text: string, busy: Box[]): Box {
  const w = Math.min(LABEL.maxWidth, text.length * 6.4 + 20);
  let fallback: Box | null = null;
  for (const lift of [0, 26, -26, 52, -52]) {
    for (const t of [0.5, 0.4, 0.6, 0.3, 0.7]) {
      const point = route.at(t);
      const box = { x: point.x - w / 2, y: point.y - LABEL.h / 2 + lift, w, h: LABEL.h };
      fallback ??= box;
      if (!busy.some((other) => overlaps(box, other, 2))) return box;
    }
  }
  return fallback!;
}
