"""Deterministic orthogonal routing around node and label obstacles."""
from __future__ import annotations

from heapq import heappop, heappush
from itertools import pairwise

import numpy as np

from .policy import ENTERPRISE_POLICY

_OVERLAP_WEIGHT = 100
# More than any drawable path costs, and small enough to add up without losing the pixels.
_BLOCKED = 1e8
_ROUNDING = 1e-3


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
    shapes = [*obstacles, *ends]
    xs = {start[0], finish[0]} | {value for box in obstacles for value in (box.x, box.right)}
    ys = {start[1], finish[1]} | {value for box in obstacles for value in (box.y, box.bottom)}
    found = [path for path in (best, _grid_route(a, start, finish, b, xs, ys, shapes, previous)) if path]
    if found and min(contacts(path) for path in found) >= _OVERLAP_WEIGHT:
        # Every way so far runs on top of another flow: the corners of the
        # obstacles leave no line beside it. Try corridors parallel to the ends.
        xs |= {end[0] + lane for end in (start, finish) for lane in lanes}
        ys |= {end[1] + lane for end in (start, finish) for lane in lanes}
        found += [path for path in [_grid_route(a, start, finish, b, xs, ys, shapes, previous)] if path]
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


def _grid_route(a, start, finish, b, xs, ys, boxes, routes):
    """The cheapest path from `start` to `finish` on the lines `xs` and `ys`, or `None`."""
    p = ENTERPRISE_POLICY
    xs, ys = sorted(xs), sorted(ys)
    across, down = _segment_costs(xs, ys, boxes, routes, p.route_clearance / 2)
    left = _cost_to(xs.index(finish[0]), ys.index(finish[1]), across, down)
    origin = (xs.index(start[0]), ys.index(start[1]), 2)
    # The search only enters the points of a cheapest path: a dense drawing
    # (26 steps, 150 gateways) went from minutes to seconds, same routes. Past
    # `_BLOCKED` the cost to go is not a real one, and the search looks everywhere.
    limit = left[0, origin[1], origin[0]] + _ROUNDING
    if limit >= _BLOCKED:
        limit = float("inf")
    queue, distance, parent = [(0, origin)], {origin: 0}, {}
    goal = None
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
            step = float(across[y, min(x, nx)] if next_direction == 0 else down[min(y, ny), x])
            if step >= _BLOCKED:
                continue
            next_value = value + step + (p.bend_cost if direction not in {2, next_direction} else 0)
            nxt = (nx, ny, next_direction)
            if next_value + left[next_direction, ny, nx] <= limit and next_value < distance.get(nxt, float("inf")):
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


def _segment_costs(xs, ys, boxes, routes, gap):
    """What each segment between two adjacent grid points costs: `[y, x]` rightwards and downwards from the point.

    Its length, plus the crossings with `routes` and the stretches it shares
    with them, each worth `_OVERLAP_WEIGHT` crossings; `_BLOCKED` when it goes
    through one of `boxes`. Each box and each earlier segment touches a
    rectangle of the grid, so it is written there in one go.

    A crossing counts also when the earlier route meets the segment exactly at
    one of its ends: grid segments end at obstacle corners, and a crossing
    there would vanish once the path is compressed.
    `tests/bpmn/test_canvas_layout_port_stubs.py` checks these costs against
    the per-pair formulas.
    """
    lines_x, lines_y = np.array(xs, float), np.array(ys, float)
    edges = np.array(_edges(boxes), float).reshape(-1, 4)
    earlier = [(w, z) for route in routes for w, z in pairwise(route) if w != z]
    horizontal = [(w[1], min(w[0], z[0]), max(w[0], z[0])) for w, z in earlier if w[1] == z[1]]
    vertical = [(w[0], min(w[1], z[1]), max(w[1], z[1])) for w, z in earlier if w[0] == z[0]]
    across = _one_way(lines_x, lines_y, edges, horizontal, vertical, gap)
    down = _one_way(lines_y, lines_x, edges[:, [2, 3, 0, 1]], vertical, horizontal, gap).T
    return across, down


def _one_way(along, lines, edges, parallel, crossing, gap):
    """The costs of the segments that run `along`, one row for each of the `lines` they can lie on."""
    begins, ends = along[:-1], along[1:]
    contacts = np.zeros((len(lines), len(begins)))
    blocked = np.zeros(contacts.shape, bool)
    for low, high, near, far in edges:
        blocked[_between(lines, near, far), _sharing(begins, ends, low, high)] = True
    for at, low, high in crossing:
        met = slice(np.searchsorted(ends, at, "left"), np.searchsorted(begins, at, "right"))
        contacts[_between(lines, low, high), met] += 1
    for at, low, high in parallel:
        beside = np.abs(lines - at) <= gap
        contacts[beside, _sharing(begins, ends, low, high)] += _OVERLAP_WEIGHT
    costs = (ends - begins) + contacts * ENTERPRISE_POLICY.crossing_cost
    costs[blocked] = _BLOCKED
    return costs


def _between(lines, low, high):
    return slice(np.searchsorted(lines, low, "right"), np.searchsorted(lines, high, "left"))


def _sharing(begins, ends, low, high):
    """The segments that share some length with the stretch from `low` to `high`."""
    return slice(np.searchsorted(ends, low, "right"), np.searchsorted(begins, high, "left"))


def _cost_to(x, y, across, down):
    """The cost to reach the point from every other, arriving there along a row (`[0, y, x]`) or a column (`[1, y, x]`).

    Each round allows one bend more, until none makes a path cheaper.
    """
    bend = ENTERPRISE_POLICY.bend_cost
    rows = np.pad(np.cumsum(across, axis=1), ((0, 0), (1, 0)))
    columns = np.pad(np.cumsum(down, axis=0), ((1, 0), (0, 0))).T
    left = np.full((2, len(rows), len(columns)), np.inf)
    left[:, y, x] = 0
    while True:
        before = left.copy()
        left[0] = _along(np.minimum(left[0], left[1] + bend), rows)
        left[1] = _along(np.minimum(left[1], left[0] + bend).T, columns).T
        if not (left < before - _ROUNDING).any():
            return left


def _along(costs, travelled):
    """Each point's cost once it may also move along its line, `travelled` from the start of the line."""
    backwards = np.minimum.accumulate(costs - travelled, axis=1) + travelled
    onwards = np.minimum.accumulate((costs + travelled)[:, ::-1], axis=1)[:, ::-1] - travelled
    return np.minimum(backwards, onwards)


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
