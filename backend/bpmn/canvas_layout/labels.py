"""Deterministic branch labels placed beside routes, clear of nodes and text."""
from itertools import pairwise
from math import ceil

import numpy as np

from .geometry import Box
from .policy import ENTERPRISE_POLICY
from .router import segment_hits_box, segments_of


def label_size(name):
    """Width and height a label needs: a single word stays on one line, up to 22 characters take two, more take three."""
    width = min(140, max(44, len(name) * 6))
    if len(name.split()) <= 1 and len(name) * 6 <= width:
        return width, 16
    return width, 30 if len(name) <= 22 else 44


def branch_label(points, name, boxes, labels, routes, container=None, lane_boundaries=(), stubs=()):
    width, height = label_size(name)
    sizes = [(width, height)]
    # Where the wide label fits nowhere, the same words on more, narrower lines.
    for narrow in (_NARROW, 72):
        if narrow < width:
            sizes.append((narrow, 16 + 14 * ceil(len(name) * 6 / narrow)))
    for width, height in sizes:
        found = _branch_label(points, width, height, boxes, labels, routes, container, lane_boundaries, stubs)
        if found is not None:
            return found
    raise ValueError(f"Nessuno spazio leggibile per l'etichetta del ramo: {name}.")


def _branch_label(points, width, height, boxes, labels, routes, container, lane_boundaries, stubs):
    # Dense real-world diagrams may reserve the segment midpoint for another
    # branch label: the places nearby along the same segment come after it.
    centers = []
    for shifts in ((0,), (24, -24, 48, -48, 72, -72, 96, -96)):
        for a, b in pairwise(points):
            cx, cy = (a[0]+b[0])/2, (a[1]+b[1])/2
            flat = a[1] == b[1]
            for shift in shifts:
                for gap in (8, 14, 20, 36, 52, 68, 100, 140):
                    if flat:
                        centers += [(cx+shift-width/2, cy-height-gap), (cx+shift-width/2, cy+gap)]
                    else:
                        centers += [(cx+gap, cy+shift-height/2), (cx-width-gap, cy+shift-height/2)]
    x, y = np.array(centers, float).T
    order = np.argsort(_distance_to_route(x + width / 2, y + height / 2, points), kind="stable")
    drawn = segments_of([*routes, points])
    around = np.array([(box.x, box.y, box.right, box.bottom) for box in [*boxes.values(), *labels.values()]], float).reshape(-1, 4).T
    # The closest places first, a handful at a time: most labels fit in one of them.
    for start in range(0, len(order), _AT_ONCE):
        chosen = order[start:start + _AT_ONCE]
        free = _free_places(x[chosen], y[chosen], width, height, around, drawn, container, stubs)
        for index in chosen[free]:
            candidate = Box(centers[index][0], centers[index][1], width, height)
            if not any(_crosses_lane_border(candidate, lane) for lane in lane_boundaries):
                return candidate
    return None


_AT_ONCE = 32


def _free_places(x, y, width, height, around, drawn, container, stubs):
    """Which places stay inside the pool, off nodes, labels and lines."""
    free = np.ones(len(x), bool)
    if container:
        free &= (container.x <= x) & (container.y <= y) & (container.right >= x + width) & (container.bottom >= y + height)
    left, top, right, bottom = _widened(x, y, width, height, 4)
    free &= ~((left < around[2]) & (right > around[0]) & (top < around[3]) & (bottom > around[1])).any(axis=1)
    free &= ~_hit(_widened(x, y, width, height, 2), drawn)
    # The first stretch out of a port must stay a router's clearance away from
    # any label: the router treats labels as obstacles widened by that
    # clearance, and a label closer than that walls the port in.
    return free & ~_hit(_widened(x, y, width, height, ENTERPRISE_POLICY.route_clearance), segments_of(stubs))


def _widened(x, y, width, height, margin):
    """`Box.expanded` for many places: left, top, right, bottom, each as a column."""
    left, top = (x - margin)[:, None], (y - margin)[:, None]
    return left, top, left + (width + margin * 2), top + (height + margin * 2)


def _hit(places, segments):
    """`segment_hits_box` for many places over many orthogonal segments: which places are hit."""
    left, top, right, bottom = places
    x, y, x_end, y_end = segments
    upright = (left < x) & (x < right) & (np.maximum(np.minimum(y, y_end), top) < np.minimum(np.maximum(y, y_end), bottom))
    flat = (top < y) & (y < bottom) & (np.maximum(np.minimum(x, x_end), left) < np.minimum(np.maximum(x, x_end), right))
    return np.where(x == x_end, upright, (y == y_end) & flat).any(axis=1)


def node_label(box, name, docked_sides, boxes, labels, container=None, lane_boundaries=(), turns=(), stubs=()):
    """Place an event or gateway label beside its shape, clear of where its flows run.

    Below is the BPMN convention; when a flow docks there the label moves
    above, then to a corner. `turns` holds the corners, as `(horizontal,
    vertical)` sides, that a docked flow bends through on its way to a node
    off both axes; they are a last resort. The first placement that stays
    inside the pool, off lane borders and clear of nodes and labels wins; a
    long name that fits nowhere on two lines is tried again, narrower.

    `stubs` are the first stretches out of every docking port, of any shape.
    A label on one of them walls the port in: the router cannot leave it and
    the whole layout fails. A gateway label resting on the top port of a data
    object just below it did exactly that on real extracted plans.
    """
    gap = 8
    sizes = [label_size(name)]
    if sizes[0][0] > _NARROW:
        sizes.append((_NARROW, 16 + 14 * ceil(len(name) * 6 / _NARROW)))
    # Above or below the shape the wide label reads best. In a corner it leans
    # toward the neighbouring shape, and at full width it takes the spot where
    # that shape's own label goes: there the narrow label is tried first.
    by_size = [_node_label_candidates(box, width, height, gap, docked_sides, turns) for width, height in sizes]
    free = sum(1 for side in ("bottom", "top") if side not in docked_sides)
    candidates = [
        *(candidate for options in by_size for candidate in options[:free]),
        *(candidate for options in reversed(by_size) for candidate in options[free:]),
    ]
    def blocks_a_port(candidate):
        return any(segment_hits_box(a, b, candidate.expanded(4)) for a, b in stubs)

    for candidate in candidates:
        if container and not (container.x <= candidate.x and container.y <= candidate.y and container.right >= candidate.right and container.bottom >= candidate.bottom):
            continue
        if any(_overlap(candidate.expanded(4), other) for other in [*boxes.values(), *labels.values()] if other != box):
            continue
        if any(_crosses_lane_border(candidate, lane) for lane in lane_boundaries):
            continue
        if blocks_a_port(candidate):
            continue
        return candidate
    # Crowded: keep at least the sides the flows dock on free, and never a
    # port walled in - an overlapping label is a lint warning, a blocked port
    # is a layout that cannot be drawn.
    for candidate in candidates:
        if not blocks_a_port(candidate):
            return candidate
    raise ValueError(f"Nessuno spazio libero dai porti per l'etichetta: {name}.")


_NARROW = 100


def _node_label_candidates(box, width, height, gap, docked_sides, turns):
    cx = box.center[0]
    placements = {
        "bottom": Box(cx - width / 2, box.bottom + gap, width, height),
        "top": Box(cx - width / 2, box.y - gap - height, width, height),
    }
    corners = {
        ("left", "bottom"): Box(box.x - width - gap / 2, box.bottom + gap / 2, width, height),
        ("right", "bottom"): Box(box.right + gap / 2, box.bottom + gap / 2, width, height),
        ("left", "top"): Box(box.x - width - gap / 2, box.y - height - gap / 2, width, height),
        ("right", "top"): Box(box.right + gap / 2, box.y - height - gap / 2, width, height),
    }
    return [
        *(placements[side] for side in ("bottom", "top") if side not in docked_sides),
        *(corner for key, corner in corners.items() if key not in turns),
        *(corner for key, corner in corners.items() if key in turns),  # the route bends around it
    ]


def _overlap(a, b):
    return a.x < b.right and a.right > b.x and a.y < b.bottom and a.bottom > b.y


def _crosses_lane_border(label, lane, margin=4):
    return label.x < lane.right and label.right > lane.x and any(
        label.y < border + margin and label.bottom > border - margin
        for border in (lane.y, lane.bottom)
    )


def _distance_to_route(cx, cy, points):
    return np.min([
        np.abs(cx - np.minimum(np.maximum(cx, min(a[0], b[0])), max(a[0], b[0])))
        + np.abs(cy - np.minimum(np.maximum(cy, min(a[1], b[1])), max(a[1], b[1])))
        + .2 * (np.abs(cx - (a[0] + b[0]) / 2) + np.abs(cy - (a[1] + b[1]) / 2))
        for a, b in pairwise(points)
    ], axis=0)
