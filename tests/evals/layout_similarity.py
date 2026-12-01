"""Il layout prodotto somiglia a quello che una persona ha disegnato?

Misure sul DI (le coordinate) di due modelli con gli stessi elementi, appaiati
per tipo e nome:

- `lane_order`: le corsie dall'alto in basso sono nello stesso ordine;
- `x_order`: quanto concorda l'ordine da sinistra a destra dei nodi (tau di
  Kendall, 1 = identico, -1 = rovesciato);
- `y_order`: lo stesso dall'alto in basso, fra nodi della stessa corsia;
- `crossings`, `bends`, `length`: incroci fra flussi, curve per flusso e
  lunghezza dei percorsi, ciascuno come rapporto prodotto / originale (1 =
  uguale, sopra 1 = peggio);
- `area_per_node`: quanto spazio occupa il disegno, rapporto prodotto /
  originale.

Le misure non chiedono che le coordinate coincidano: chiedono che il disegno
si legga allo stesso modo.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from itertools import combinations, pairwise

from tests.evals.bpmn_equivalence import BPMN, _norm

BPMNDI = "http://www.omg.org/spec/BPMN/20100524/DI"
DC = "http://www.omg.org/spec/DD/20100524/DC"
DI = "http://www.omg.org/spec/DD/20100524/DI"


@dataclass(frozen=True)
class LayoutComparison:
    lane_order: bool
    x_order: float
    y_order: float
    crossings: float
    bends: float
    length: float
    area_per_node: float
    # Detour of a flow: its length over the shortest orthogonal way between its
    # ends (1 = straight or a plain L). The 90th percentile over the flows of
    # the drawing, as a ratio to the original's.
    detour: float = 1.0

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class _Drawing:
    centers: dict[tuple, tuple[float, float]]
    lane_of: dict[tuple, str]
    lanes_top_down: list[str]
    edges: list[list[tuple[float, float]]]
    area: float
    nodes: int


def _drawing(xml: str) -> _Drawing:
    root = ET.fromstring(xml.strip())
    elements = {e.get("id"): e for e in root.iter() if e.get("id")}
    bounds: dict[str, tuple[float, float, float, float]] = {}
    for shape in root.iter(f"{{{BPMNDI}}}BPMNShape"):
        box = shape.find(f"{{{DC}}}Bounds")
        if box is not None:
            bounds[shape.get("bpmnElement")] = tuple(float(box.get(k)) for k in ("x", "y", "width", "height"))
    lane_of_id: dict[str, str] = {}
    lanes: list[tuple[float, str]] = []
    for lane in root.iter(f"{{{BPMN}}}lane"):
        name = _norm(lane.get("name"))
        if lane.get("id") in bounds:
            lanes.append((bounds[lane.get("id")][1], name))
        for ref in lane.findall(f"{{{BPMN}}}flowNodeRef"):
            lane_of_id[(ref.text or "").strip()] = name
    centers, lane_of, seen = {}, {}, {}
    for element_id, (x, y, w, h) in bounds.items():
        element = elements.get(element_id)
        if element is None or not element.get("name"):
            continue
        kind = element.tag.split("}")[-1]
        if kind in {"lane", "participant"}:
            continue
        key = (kind, _norm(element.get("name")))
        seen[key] = seen.get(key, 0) + 1
        key = (*key, seen[key])  # same type and name twice: told apart by order
        centers[key] = (x + w / 2, y + h / 2)
        lane_of[key] = lane_of_id.get(element_id, "")
    edges = []
    for edge in root.iter(f"{{{BPMNDI}}}BPMNEdge"):
        element = elements.get(edge.get("bpmnElement"))
        if element is None or element.tag.split("}")[-1] != "sequenceFlow":
            continue
        points = [(float(w.get("x")), float(w.get("y"))) for w in edge.findall(f"{{{DI}}}waypoint")]
        if len(points) >= 2:
            edges.append(points)
    xs = [v for b in bounds.values() for v in (b[0], b[0] + b[2])]
    ys = [v for b in bounds.values() for v in (b[1], b[1] + b[3])]
    area = (max(xs) - min(xs)) * (max(ys) - min(ys)) if xs and ys else 0.0
    return _Drawing(centers, lane_of, [name for _, name in sorted(lanes)], edges, area, max(1, len(centers)))


def _tau(pairs: list[tuple[float, float]]) -> float:
    concordant = discordant = 0
    for (a1, b1), (a2, b2) in combinations(pairs, 2):
        sign = (a1 - a2) * (b1 - b2)
        if sign > 0:
            concordant += 1
        elif sign < 0:
            discordant += 1
    total = concordant + discordant
    return round((concordant - discordant) / total, 3) if total else 1.0


def _crossings(edges) -> int:
    def cross(a, b, c, d):
        # Segmenti ortogonali: uno orizzontale e uno verticale che si tagliano dentro.
        if a[1] == b[1] and c[0] == d[0]:
            h, v = (a, b), (c, d)
        elif a[0] == b[0] and c[1] == d[1]:
            h, v = (c, d), (a, b)
        else:
            return 0
        x, y = v[0][0], h[0][1]
        return int(min(h[0][0], h[1][0]) < x < max(h[0][0], h[1][0]) and min(v[0][1], v[1][1]) < y < max(v[0][1], v[1][1]))

    return sum(
        cross(a, b, c, d)
        for first, second in combinations(edges, 2)
        for a, b in pairwise(first)
        for c, d in pairwise(second)
    )


def _detour_p90(edges) -> float:
    ratios = []
    for points in edges:
        direct = abs(points[-1][0] - points[0][0]) + abs(points[-1][1] - points[0][1])
        length = sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in pairwise(points))
        if direct > 0:
            ratios.append(length / direct)
    if not ratios:
        return 1.0
    ratios.sort()
    return ratios[min(len(ratios) - 1, int(0.9 * len(ratios)))]


def drawn_by_hand(xml: str) -> bool:
    """Flows drawn orthogonally, as modelling tools and people draw them.

    Process-discovery tools export a layout of straight diagonal lines: it is
    not a drawing anyone chose, and the orthogonal measures above do not apply
    to it.
    """
    segments = [(a, b) for edge in _drawing(xml).edges for a, b in pairwise(edge)]
    diagonal = sum(a[0] != b[0] and a[1] != b[1] for a, b in segments)
    return bool(segments) and diagonal <= len(segments) / 2


def _ratio(produced: float, original: float) -> float:
    if original == 0:
        return 1.0 if produced == 0 else float(1 + produced)
    return round(produced / original, 3)


def compare_layouts(original_xml: str, produced_xml: str) -> LayoutComparison:
    original, produced = _drawing(original_xml), _drawing(produced_xml)
    common = [key for key in original.centers if key in produced.centers]
    x_pairs = [(original.centers[k][0], produced.centers[k][0]) for k in common]
    y_pairs = [
        (original.centers[k][1], produced.centers[k][1])
        for k in common
        if original.lane_of.get(k) == produced.lane_of.get(k)
    ]
    bends_o = sum(len(e) - 2 for e in original.edges) / max(1, len(original.edges))
    bends_p = sum(len(e) - 2 for e in produced.edges) / max(1, len(produced.edges))
    length_o = sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for e in original.edges for a, b in pairwise(e))
    length_p = sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for e in produced.edges for a, b in pairwise(e))
    return LayoutComparison(
        lane_order=original.lanes_top_down == produced.lanes_top_down,
        x_order=_tau(x_pairs),
        y_order=_tau(y_pairs),
        crossings=_ratio(_crossings(produced.edges), _crossings(original.edges)),
        bends=_ratio(bends_p, bends_o),
        length=_ratio(length_p / produced.nodes, length_o / original.nodes),
        area_per_node=_ratio(produced.area / produced.nodes, original.area / original.nodes),
        detour=_ratio(_detour_p90(produced.edges), _detour_p90(original.edges)),
    )
