"""Flows that pass over a row: skips and returns, each at a height of its own.

Drawn one at a time, two nested arches ended up a few pixels apart and the
inner one's label had to jump over the outer line, where it read as the outer
one's. Here the shorter arch runs lower, and the next one starts above its
label: every label sits on its own line, and arches nested in each other never
cross.
"""
from .labels import label_size
from .policy import ENTERPRISE_POLICY, local_name, tag

_LABEL_GAP = 8


def arch_heights(process, nodes, ranks, tracks, feedback, owner) -> dict[str, tuple[float, float]]:
    """Flow id -> how far above its row the arch runs, and how far its label reaches.

    An arch joins two nodes of one row over the nodes between them, or goes back.
    """
    rows: dict[tuple, list[tuple[int, int, str, str]]] = {}
    ordinary = {node_id for node_id, node in nodes.items() if local_name(node) != "boundaryEvent"}
    for flow in process.findall(tag("sequenceFlow")):
        source, target, flow_id = flow.get("sourceRef"), flow.get("targetRef"), flow.get("id", "")
        if not {source, target} <= ordinary or source == target:
            continue
        row = (owner.get(source), tracks[source])
        if row != (owner.get(target), tracks[target]):
            continue
        low, high = sorted((ranks[source], ranks[target]))
        between = any(
            low < ranks[other] < high and (owner.get(other), tracks[other]) == row for other in ordinary
        )
        if flow_id in feedback or between:
            rows.setdefault(row, []).append((low, high, flow_id, flow.get("name") or ""))

    heights: dict[str, tuple[float, float]] = {}
    for arches in rows.values():
        placed: list[tuple[int, int, str]] = []
        for low, high, flow_id, name in sorted(arches, key=lambda arch: (arch[1] - arch[0], arch)):
            height = max(
                (heights[other][1] + _LABEL_GAP for a, b, other in placed if low < b and a < high),
                default=ENTERPRISE_POLICY.route_clearance,
            )
            heights[flow_id] = (height, height + (_LABEL_GAP + label_size(name)[1] if name else _LABEL_GAP * 2))
            placed.append((low, high, flow_id))
    return heights
