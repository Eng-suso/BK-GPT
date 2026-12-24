"""Deterministic orthogonal routing around node and label obstacles."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from heapq import heappop, heappush
from itertools import pairwise
from typing import NamedTuple

from .policy import ENTERPRISE_POLICY

_OVERLAP_WEIGHT = 100


def segment_hits_box(a, b, box):
    if a[0] == b[0]:
        return box.x < a[0] < box.right and max(min(a[1], b[1]), box.y) < min(max(a[1], b[1]), box.bottom)
    if a[1] == b[1]:
        return box.y < a[1] < box.bottom and max(min(a[0], b[0]), box.x) < min(max(a[0], b[0]), box.right)
    # Slab clipping against the open rectangle. Manual annotation associations
    # may be diagonal: a diagonal is not an intersection with every node.
    enter, leave = 0.0, 1.0
    for origin, delta, low, high in (
        (a[0], b[0] - a[0], box.x, box.right),
        (a[1], b[1] - a[1], box.y, box.bottom),
    ):
        start, end = sorted(((low - origin) / delta, (high - origin) / delta))
        enter, leave = max(enter, start), min(leave, end)
        if enter >= leave:
            return False
    return enter < leave


def compress(points):
    result = []
    for point in points:
        if result and point == result[-1]:
            continue
        if len(result) >= 2 and ((point[0] == result[-1][0] == result[-2][0]) or (point[1] == result[-1][1] == result[-2][1])):
            result.pop()
        result.append(point)
    return result


def orthogonal_route(source_id, target_id, boxes, labels, previous=(), downward=False, ports=None, over=None, tight=False):
    """Route a connection between two nodes.

    `ports` is the `(source, target)` pair of docking ports the flow must use;
    without it the flow leaves the source's right side (its bottom when
    `downward`) and enters the target's left side. `over` is the height an
    arch keeps for itself above its row (`arches`): it is taken when free.
    `tight` lets the line pass close to the shapes, never through them: the last
    resort between shapes that leave no full corridor.
    """
    p = ENTERPRISE_POLICY
    source, target = boxes[source_id], boxes[target_id]
    if ports is not None:
        (a, out_normal), (b, in_normal) = (ports[0].point, ports[0].normal), (ports[1].point, ports[1].normal)
    else:
        a, out_normal = ((source.center[0], source.bottom), (0, 1)) if downward else ((source.right, source.center[1]), (1, 0))
        b, in_normal = (target.x, target.center[1]), (-1, 0)
    clearance = p.route_clearance / 4 if tight else p.route_clearance
    start = (a[0] + out_normal[0] * clearance, a[1] + out_normal[1] * clearance)
    finish = (b[0] + in_normal[0] * clearance, b[1] + in_normal[1] * clearance)
    obstacles = [box if key in {source_id, target_id} else box.expanded(clearance) for key, box in boxes.items()]
    obstacles += [box.expanded(4) for box in labels.values()]
    # Past its docking stub a route keeps clear of its own two shapes too, so
    # it never grazes a vertex where another flow docks.
    ends = [boxes[key].expanded(clearance - 1) for key in {source_id, target_id}]
    alongside = p.route_clearance / 2
    in_way, around_ends = _edges(obstacles), _edges(ends)

    def clear(points):
        segments = list(pairwise(points))
        return not (
            any(_blocked(u, v, in_way) for u, v in segments) or any(_blocked(u, v, around_ends) for u, v in segments[1:-1])
        )

    def contacts(points):
        """Crossings with the routes already drawn, a shared stretch weighing as many crossings.

        A crossing is tolerated when unavoidable; two flows running on one line
        read as a single flow, so that is never the cheaper choice.
        """
        return sum(
            _cross(u, v, w, z) + _overlap(u, v, w, z, alongside) * _OVERLAP_WEIGHT
            for u, v in pairwise(points) for other in previous for w, z in pairwise(other)
        )

    def shape_cost(points):
        length = sum(abs(u[0] - v[0]) + abs(u[1] - v[1]) for u, v in pairwise(points))
        return length + max(0, len(points) - 2) * p.bend_cost

    def cost(points):
        return shape_cost(points) + contacts(points) * p.crossing_cost

    if over is not None and out_normal == in_normal == (0, -1):
        arch = [a, (a[0], over), (b[0], over), b]
        if clear(arch) and not contacts(arch):
            return arch

    candidates = [[a, b]] if _straight(a, b, out_normal, in_normal) else []
    middle_x = (start[0] + finish[0]) / 2
    candidates.extend([
        [a, start, (middle_x, start[1]), (middle_x, finish[1]), finish, b],
        [a, start, (start[0], finish[1]), finish, b],
        [a, start, (finish[0], start[1]), finish, b],
    ])
    # Lanes parallel to the ends give a flow that leaves next to an earlier one
    # (two boundary events on one task) a corridor of its own.
    lanes = [step * p.route_clearance * 2 for step in (-3, -2, -1, 1, 2, 3)]
    ys = sorted({box.y - p.route_clearance for box in boxes.values()} | {box.bottom + p.route_clearance for box in boxes.values()}
                | {end[1] + lane for end in (start, finish) for lane in lanes})
    candidates.extend([a, start, (start[0], y), (finish[0], y), finish, b] for y in ys)
    # Vertical channels next to the nodes, and beside the midline, so a flow
    # never has to share its stretch with one routed before it.
    xs = sorted({box.x - p.route_clearance for box in boxes.values()} | {box.right + p.route_clearance for box in boxes.values()}
                | {middle_x + lane for lane in lanes} | {end[0] + lane for end in (start, finish) for lane in lanes})
    candidates.extend([a, start, (x, start[1]), (x, finish[1]), finish, b] for x in xs)
    # The cheapest free candidate. Contacts only add to the cost of a shape, so
    # past the best cost no candidate can win: most are never checked at all.
    best, best_cost = None, float("inf")
    for shape, path, drawn in sorted((shape_cost(drawn := compress(path)), drawn, path) for path in candidates):
        if shape > best_cost:
            break
        if clear(drawn) and (total := cost(path), path) < (best_cost, best or path):
            best, best_cost = path, total
    if best is not None and not contacts(best):
        return best
    # Obstacle-corner visibility grid is a bounded fallback for complex paths.
    # Common linear and cross-lane paths use the candidates above.
    grid_index = _GridIndex([*obstacles, *ends], previous)
    xs = {start[0], finish[0]} | {value for box in obstacles for value in (box.x, box.right)}
    ys = {start[1], finish[1]} | {value for box in obstacles for value in (box.y, box.bottom)}
    found = [path for path in (best, _grid_route(a, start, finish, b, xs, ys, grid_index)) if path]
    if found and min(contacts(path) for path in found) >= _OVERLAP_WEIGHT:
        # Every way so far runs on top of another flow: the corners of the
        # obstacles leave no line beside it. Try corridors parallel to the ends.
        xs |= {end[0] + lane for end in (start, finish) for lane in lanes}
        ys |= {end[1] + lane for end in (start, finish) for lane in lanes}
        found += [path for path in [_grid_route(a, start, finish, b, xs, ys, grid_index)] if path]
    if not found:
        raise ValueError(f"Nessun percorso ortogonale privo di ostacoli: {source_id} → {target_id}.")
    return min(found, key=lambda path: (cost(path), path))


def _edges(boxes):
    return [(box.x, box.right, box.y, box.bottom) for box in boxes]


def _blocked(u, v, edges):
    """`segment_hits_box` for an orthogonal segment over many boxes at once."""
    if u[1] == v[1]:
        y, x1, x2 = u[1], min(u[0], v[0]), max(u[0], v[0])
        return any(by < y < bb and max(x1, bx) < min(x2, br) for bx, br, by, bb in edges)
    x, y1, y2 = u[0], min(u[1], v[1]), max(u[1], v[1])
    return any(bx < x < br and max(y1, by) < min(y2, bb) for bx, br, by, bb in edges)


def _grid_route(a, start, finish, b, xs, ys, grid_index):
    """The cheapest path from `start` to `finish` on the lines `xs` and `ys`, or `None`."""
    p = ENTERPRISE_POLICY
    alongside = p.route_clearance / 2
    xs, ys = sorted(xs), sorted(ys)
    origin = (xs.index(start[0]), ys.index(start[1]), 2)
    queue, distance, parent = [(0, origin)], {origin: 0}, {}
    goal = None
    # A grid segment is open or closed, and touches earlier routes so many
    # times, whatever direction the search reaches it from. Each one is
    # reached from up to three directions and from both ends: computing it
    # once per call kept the answer and took a dense real plan (19 steps, 29
    # flows) from minutes to seconds.
    segment_costs = {}

    def segment_cost(u, v):
        key = (u, v) if u <= v else (v, u)
        if key not in segment_costs:
            segment_costs[key] = grid_index.cost(key[0], key[1], alongside)
        return segment_costs[key]
    while queue:
        value, current = heappop(queue)
        if value != distance[current]:
            continue
        x, y, direction = current
        if (xs[x], ys[y]) == finish:
            goal = current
            break
        for nx, ny, next_direction in ((x-1, y, 0), (x+1, y, 0), (x, y-1, 1), (x, y+1, 1)):
            if not (0 <= nx < len(xs) and 0 <= ny < len(ys)):
                continue
            u, v = (xs[x], ys[y]), (xs[nx], ys[ny])
            # Grid segments end at obstacle corners; charge a crossing even
            # when it falls exactly on a grid vertex, before compression.
            touches = segment_cost(u, v)
            if touches is None:
                continue
            next_value = value + abs(u[0]-v[0]) + abs(u[1]-v[1]) + touches * p.crossing_cost + (p.bend_cost if direction not in {2, next_direction} else 0)
            nxt = (nx, ny, next_direction)
            if next_value < distance.get(nxt, float("inf")):
                distance[nxt], parent[nxt] = next_value, current
                heappush(queue, (next_value, nxt))
    if goal is None:
        return None
    path = []
    while goal != origin:
        path.append((xs[goal[0]], ys[goal[1]]))
        goal = parent[goal]
    path.append(start)
    return compress([a, *reversed(path), b])


class _GridIndex:
    """The obstacles and earlier routes, pre-split for one grid search.

    The grid search asks the same question for every segment between two
    adjacent grid points: is it free of `boxes`, and how many times does it
    touch `routes`? Asked through `segment_hits_box`, a crossing test and
    `_overlap` that is three Python calls per pair, and a dense real plan
    asked it some 250 million times. Here each grid line keeps, sorted, what a
    segment on it can meet, and counts by bisection. A grid segment always has a
    length, so only its two orthogonal cases exist; a degenerate earlier
    segment (a point) never crosses nor overlaps anything and is left out.

    A grid crossing counts also when the earlier route meets the segment
    exactly at one of its ends: grid segments end at obstacle corners, and a
    crossing there would vanish once the path is compressed.
    `tests/bpmn/test_canvas_layout_port_stubs.py` keeps the per-pair formulas
    this replaced and checks both give the same cost.
    """

    def __init__(self, boxes, routes):
        self.boxes = _edges(boxes)
        self.horizontal, self.vertical = [], []
        self._lines = {}
        for route in routes:
            for w, z in pairwise(route):
                if w == z:
                    continue
                if w[1] == z[1]:
                    self.horizontal.append((w[1], min(w[0], z[0]), max(w[0], z[0])))
                elif w[0] == z[0]:
                    self.vertical.append((w[0], min(w[1], z[1]), max(w[1], z[1])))

    def cost(self, u, v, gap):
        """`None` when the segment `u`-`v` is blocked, else its weighted contacts.

        Same value as `segment_hits_box` over the boxes, and grid crossings
        plus `_overlap * _OVERLAP_WEIGHT` summed over the routes.
        """
        if u[1] == v[1]:
            line, begin, end = self._line(True, u[1], gap), min(u[0], v[0]), max(u[0], v[0])
        else:
            line, begin, end = self._line(False, u[0], gap), min(u[1], v[1]), max(u[1], v[1])
        if line.boxes.meeting(begin, end):
            return None
        crossings = bisect_right(line.crossed, end) - bisect_left(line.crossed, begin)
        return crossings + line.alongside.meeting(begin, end) * _OVERLAP_WEIGHT

    def _line(self, horizontal, at, gap):
        """What a segment on the grid line `at` can meet: kept, since a search asks for every segment of the line."""
        key = (horizontal, at, gap)
        if key not in self._lines:
            along, across = (self.horizontal, self.vertical) if horizontal else (self.vertical, self.horizontal)
            boxes = self.boxes if horizontal else [(by, bb, bx, br) for bx, br, by, bb in self.boxes]
            self._lines[key] = _Line(
                _Stretches((low, high) for low, high, near, far in boxes if near < at < far and low < high),
                sorted(place for place, low, high in across if low < at < high),
                _Stretches((low, high) for place, low, high in along if abs(at - place) <= gap),
            )
        return self._lines[key]


class _Line(NamedTuple):
    boxes: _Stretches
    crossed: list[float]
    alongside: _Stretches


class _Stretches:
    """Stretches of one line, to count those that share some length with another."""

    def __init__(self, stretches):
        found = list(stretches)
        self.lows, self.highs = sorted(low for low, _ in found), sorted(high for _, high in found)

    def meeting(self, begin, end):
        # Those that start before the end, less those already over at the beginning.
        return bisect_left(self.lows, end) - bisect_right(self.highs, begin)


def _straight(a, b, out_normal, in_normal):
    """True when one segment leaves `a` along its port and enters `b` along its port."""
    if a[0] != b[0] and a[1] != b[1]:
        return False
    step = ((b[0] > a[0]) - (b[0] < a[0]), (b[1] > a[1]) - (b[1] < a[1]))
    return step == out_normal == (-in_normal[0], -in_normal[1])


def _overlap(a, b, c, d, gap=0.0):
    """True when two segments run along one line for a stretch (not just touch at a point).

    With `gap`, parallel segments closer than that count too: a few pixels
    apart they still read as one line.
    """
    if a[1] == b[1] and c[1] == d[1] and abs(a[1] - c[1]) <= gap:
        return min(max(a[0], b[0]), max(c[0], d[0])) - max(min(a[0], b[0]), min(c[0], d[0])) > 0
    if a[0] == b[0] and c[0] == d[0] and abs(a[0] - c[0]) <= gap:
        return min(max(a[1], b[1]), max(c[1], d[1])) - max(min(a[1], b[1]), min(c[1], d[1])) > 0
    return False


def _cross(a, b, c, d):
    if a[1] == b[1] and c[0] == d[0]:
        return min(a[0], b[0]) < c[0] < max(a[0], b[0]) and min(c[1], d[1]) < a[1] < max(c[1], d[1])
    if a[0] == b[0] and c[1] == d[1]:
        return _cross(c, d, a, b)
    return False
