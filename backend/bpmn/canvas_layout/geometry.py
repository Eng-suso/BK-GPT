"""Graph ranks determine X; semantic ownership determines lane bands and Y."""
from collections import defaultdict
from itertools import permutations, zip_longest
from math import ceil
from textwrap import wrap
from dataclasses import dataclass

from .policy import BPMN, ARTIFACT_TYPES, CONTAINER_TYPES, FLOW_TYPES, ENTERPRISE_POLICY, boundary_label_area, local_name, tag
from .ranks import rank_process
from .tracks import assign_tracks


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    width: float
    height: float

    @property
    def right(self):
        return self.x + self.width

    @property
    def bottom(self):
        return self.y + self.height

    @property
    def center(self):
        return (self.x + self.width / 2, self.y + self.height / 2)

    def expanded(self, margin):
        return Box(self.x - margin, self.y - margin, self.width + margin * 2, self.height + margin * 2)


def semantic_connections(root, *, expanded_subprocesses=()):
    parents = {child: parent for parent in root.iter() for child in parent}
    nodes = {e.get("id") for e in root.iter() if local_name(e) in FLOW_TYPES and e.tag.startswith("{" + BPMN + "}")}
    result = []
    for e in root.iter():
        ancestor = parents.get(e)
        while ancestor is not None and (local_name(ancestor) not in CONTAINER_TYPES or ancestor.get("id") in expanded_subprocesses):
            ancestor = parents.get(ancestor)
        if ancestor is not None:
            continue  # Internal semantics survive; collapsed children have no DI.
        kind = local_name(e)
        if kind in {"sequenceFlow", "association", "messageFlow"} and e.get("id"):
            result.append((e, e.get("sourceRef"), e.get("targetRef")))
        elif kind in {"dataInputAssociation", "dataOutputAssociation"} and e.get("id"):
            source = e.findtext(tag("sourceRef"))
            target = e.findtext(tag("targetRef"))
            owner = parents.get(e)
            while owner is not None and owner.get("id") not in nodes:
                owner = parents.get(owner)
            if owner is not None:
                if kind == "dataInputAssociation":
                    target = owner.get("id")
                else:
                    source = owner.get("id")
            result.append((e, source, target))
    return sorted(result, key=lambda item: (local_name(item[0]) != "sequenceFlow", item[0].get("id")))


# A data object or store (64), its label underneath and a corridor for the
# association to the artifact stacked below it.
_DOCUMENT_ROW = 120


def layout_process(process, top: float, connections, *, ranks=None, columns=None, authored_lanes: bool = False):
    """Boxes, lanes and pool boundary of one process.

    `ranks` and `columns`, when given, are the columns shared by every
    pool of a collaboration (`shared_columns`), so that a message drops
    straight from its sender to its receiver.
    """
    p = ENTERPRISE_POLICY
    initial_top = top
    nodes = {e.get("id"): e for e in process if local_name(e) in FLOW_TYPES and e.tag.startswith("{" + BPMN + "}")}
    own_ranks, feedback, parents = rank_process(process, nodes)
    ranks = {node_id: (ranks or {}).get(node_id, rank) for node_id, rank in own_ranks.items()}
    ordinary = {node_id: node for node_id, node in nodes.items() if local_name(node) != "boundaryEvent"}
    terminal = max((ranks[i] for i in ordinary), default=0) + 1
    lane_set = process.find(tag("laneSet"))
    lanes = list(lane_set.iter(tag("lane"))) if lane_set is not None else []
    owner = {ref.text: lane.get("id") for lane in lanes for ref in lane.findall(tag("flowNodeRef"))}
    # Event/gateway placement may inherit a neighboring visual band. This does
    # not assign ownership or create flowNodeRefs in the semantic model.
    for node_id in sorted(nodes, key=lambda i: (ranks[i], i)):
        if node_id in owner or not (local_name(nodes[node_id]).endswith("Event") or local_name(nodes[node_id]).endswith("Gateway")):
            continue
        host = nodes[node_id].get("attachedToRef")
        adjacent = sorted(parents[node_id], key=lambda i: (-ranks[i], i))
        adjacent += sorted(target for e, source, target in connections if source == node_id and target in nodes)
        candidates = ([host] if host else []) + adjacent
        choice = next((owner[i] for i in candidates if i in owner), None)
        if choice:
            owner[node_id] = choice
    # A model a person drew lists its lanes in the order they chose: that order
    # is the starting point. Otherwise the role that works first comes first.
    lane_order = _order_lanes(lanes if authored_lanes else sorted(lanes, key=lambda lane: (
        min((ranks.get(ref.text, terminal + 1) for ref in lane.findall(tag("flowNodeRef"))), default=terminal + 1),
        min((e.get("id") for e, _, target in connections if target in {ref.text for ref in lane.findall(tag("flowNodeRef"))} and local_name(e) == "sequenceFlow"), default=""),
        lane.get("id"),
    )), owner, connections)
    bands = [lane.get("id") for lane in lane_order]
    if any(node_id not in owner for node_id in ordinary) or not bands:
        bands.append(None)  # Unassigned work stays unassigned; never invent a role.
    tracks = assign_tracks(process, nodes, ranks, feedback, owner)
    from .arches import arch_heights  # The labels it measures are placed on this module's boxes.

    heights = arch_heights(process, nodes, ranks, tracks, feedback, owner)
    row_of = {flow.get("id", ""): flow.get("sourceRef", "") for flow in process.findall(tag("sequenceFlow"))}
    arches: dict[str, float] = {}
    sizes = {node_id: _size(node) for node_id, node in ordinary.items()}
    if columns is None:
        columns = _columns(ordinary, ranks)
    centers, x = {}, p.origin_x + p.pool_label_width + p.lane_label_width + p.padding
    right = x + p.task_width
    for rank, following in zip_longest(sorted(columns), sorted(columns)[1:]):
        column = columns[rank]
        centers[rank] = x + column.width / 2
        right = x + column.width + p.padding
        roomy = column.labelled or following is not None and columns[following].labelled
        x += column.width + (p.column_gap if roomy else p.activity_gap)
    boxes, lane_boxes = {}, {}
    artifacts = {e.get("id"): e for e in process if local_name(e) in ARTIFACT_TYPES and e.get("id")}
    artifact_owner, artifact_neighbor = {}, {}
    for artifact_id in artifacts:
        neighbors = {other for _, source, target in connections for other in ([target] if source == artifact_id else [source] if target == artifact_id else []) if other in ordinary}
        neighbor = min(neighbors, key=lambda i: (ranks[i], i)) if neighbors else None
        artifact_owner[artifact_id] = (owner.get(neighbor), ranks.get(neighbor, 0))
        artifact_neighbor[artifact_id] = neighbor
    if any(band is None for band, _ in artifact_owner.values()) and None not in bands:
        bands.append(None)
    for band in bands:
        grouped = defaultdict(list)
        for node_id in ordinary:
            if owner.get(node_id) == band:
                grouped[ranks[node_id]].append(node_id)
        band_tracks = [tracks[i] for group in grouped.values() for i in group] or [0]
        first_track = min(band_tracks)
        content_height = max((sizes[i][1] + (52 if _hangs_a_label(nodes[i]) else 0) for group in grouped.values() for i in group), default=p.task_height)
        margin = p.label_padding if any(_hangs_a_label(nodes[i]) for group in grouped.values() for i in group) else p.padding
        row_pitch = max(p.row_gap, content_height + max(p.padding, p.min_node_gap))
        # A boundary event's label hangs below its host (`boundary_label_area`).
        # The row beneath that host - an urgent
        # branch, an external escalation - starts past the label, or the label
        # lands on the task drawn there. Only that gap widens: the other rows
        # of the lane keep their pitch.
        last_track = max(band_tracks)
        hanging_at: dict[int, int] = defaultdict(int)
        for group in grouped.values():
            for host in group:
                count = sum(node.get("attachedToRef") == host for node in nodes.values())
                hanging_at[tracks[host]] = max(hanging_at[tracks[host]], count)
        # Room for the flows that pass over each row, labels included.
        above: dict[int, float] = defaultdict(float)
        for flow_id, (_, reach) in heights.items():
            if owner.get(row_of[flow_id]) == band:
                track = tracks[row_of[flow_id]]
                above[track] = max(above[track], reach + p.route_clearance / 2)
        offset, row_offset = 0.0, {}
        for track in range(first_track, last_track + 1):
            if track > first_track:
                offset += max(0.0, above[track] - (p.route_clearance if hanging_at.get(track - 1) else row_pitch - content_height))
            row_offset[track] = offset
            hanging = hanging_at.get(track, 0)
            labels_below = p.boundary_label_gap + (hanging - 1) * p.boundary_label_step + p.boundary_label_height
            offset += max(row_pitch, content_height + labels_below + p.route_clearance) if hanging else row_pitch
        main_height = row_offset[last_track] + content_height + margin * 2
        if not grouped:
            main_height = p.label_padding * 2  # Retain a real but unused role as a compact band.
        # Return flows run back over the top of the row they leave: a channel
        # above it keeps the loop and its label inside the lane.
        channel: float = 48 if any(e.get("id") in feedback and owner.get(source) == band for e, source, _ in connections) else 0
        channel = max(channel, above[first_track] - margin)
        main_height += channel
        for rank, group in sorted(grouped.items()):
            for node_id in group:
                width, height = sizes[node_id]
                cy = top + channel + margin + content_height / 2 + row_offset[tracks[node_id]]
                boxes[node_id] = Box(centers[rank] - width / 2, cy - height / 2, width, height)
        for flow_id, (height, _) in heights.items():
            if owner.get(row_of[flow_id]) == band:
                track = tracks[row_of[flow_id]]
                arches[flow_id] = min(boxes[i].y for group in grouped.values() for i in group if tracks[i] == track) - height
        documents = sorted((rank, artifact_id) for artifact_id, (doc_band, rank) in artifact_owner.items() if doc_band == band)
        beside = _under_their_activity(
            documents, artifact_neighbor, boxes, band=band, bands=bands, owner=owner, tracks=tracks,
            nodes=nodes, connections=connections, floor=top + main_height,
        )
        boxes.update(beside)
        shelf = _shelve([item for item in documents if item[1] not in beside], centers)
        doc_rows = 1 + max((row for _, row in shelf.values()), default=-1)
        # Room under the lane only for labels hanging from the last row: the
        # others hang into the gap before the next row.
        boundary_count = hanging_at.get(last_track, 0) if grouped else 0
        boundary_space = (
            p.boundary_label_gap + (boundary_count - 1) * p.boundary_label_step + p.boundary_label_height + p.padding
            if boundary_count else 0
        )
        band_height = main_height + boundary_space + (p.padding + doc_rows * _DOCUMENT_ROW if doc_rows else 0)
        if band is not None:
            lane_boxes[band] = Box(p.origin_x + p.pool_label_width, top, right - p.origin_x - p.pool_label_width, band_height)
        for artifact_id, (cx, row) in shelf.items():
            width, height = (p.annotation_width, p.annotation_height) if local_name(artifacts[artifact_id]) == "textAnnotation" else (p.document_width, p.document_height)
            boxes[artifact_id] = Box(cx - width / 2, top + main_height + boundary_space + p.padding + row * _DOCUMENT_ROW, width, height)
        top += band_height
    for node_id, node in nodes.items():
        if local_name(node) != "boundaryEvent":
            continue
        host = boxes.get(node.get("attachedToRef"))
        if host is None:
            raise ValueError(f"Evento boundary {node_id} senza posizione dell'attività ospite.")
        siblings = sorted(i for i, e in nodes.items() if e.get("attachedToRef") == node.get("attachedToRef"))
        index = siblings.index(node_id)
        cx = host.center[0] + (index - (len(siblings) - 1) / 2) * 48
        boxes[node_id] = Box(cx - 18, host.bottom - 18, 36, 36)
    return boxes, lane_boxes, ranks, feedback, arches, Box(p.origin_x, initial_top, right - p.origin_x, top - initial_top), top


def _under_their_activity(documents, neighbor_of, boxes, *, band, bands, owner, tracks, nodes, connections, floor) -> dict:
    """Documents drawn right under the activity that uses them, where that spot is free.

    A modeller puts a document next to its task, not at the bottom of the lane.
    The spot is free when nothing of the lane sits there (document and label
    included), it stays inside the lane's rows, and no flow leaves the task
    downward - toward a lower row or a lower lane - through the same spot.
    Documents that find no such spot go to the shelf under the work.
    """
    placed: dict = {}
    band_index = {lane: index for index, lane in enumerate(bands)}
    lane_boxes = [box for node_id, box in boxes.items() if owner.get(node_id) == band]
    # Labels take room too: a boundary event's hangs under its host and is
    # wider than it; a named event's or gateway's sits under the shape.
    hosts: dict[str, list[str]] = {}
    for node_id, node in nodes.items():
        if node.get("attachedToRef") in boxes:
            hosts.setdefault(node.get("attachedToRef"), []).append(node_id)
    for host_id, events in hosts.items():
        host_box = boxes[host_id]
        for index, _ in enumerate(sorted(events)):
            lane_boxes.append(Box(*boundary_label_area(host_box.center[0], host_box.bottom, index)))
    for node_id, box in boxes.items():
        node = nodes.get(node_id)
        if node is not None and owner.get(node_id) == band and node.get("name") and (
            local_name(node).endswith("Event") or local_name(node).endswith("Gateway")
        ):
            lane_boxes.append(Box(box.center[0] - 70, box.bottom + 4, 140, 52))
    p = ENTERPRISE_POLICY
    documents_ids = {document_id for _, document_id in documents}
    for _, document_id in documents:
        activity = neighbor_of.get(document_id)
        host = boxes.get(activity)
        if host is None or any(node.get("attachedToRef") == activity for node in nodes.values()):
            continue
        partners = {target if source == activity else source for _, source, target in connections
                    if activity in (source, target) and (source in nodes and target in nodes)}
        # A message flow to another pool leaves the activity straight down or up:
        # the spot under it is its way out.
        if any(
            activity in (source, target) and (target if source == activity else source) not in nodes
            and (target if source == activity else source) not in documents_ids
            for _, source, target in connections
        ):
            continue
        if any(
            (owner.get(other) == band and tracks.get(other, 0) > tracks.get(activity, 0))
            or band_index.get(owner.get(other), -1) > band_index.get(band, -1)
            for other in partners
        ):
            continue
        cx = host.center[0]
        for slot in range(2):
            box = Box(cx - p.document_width / 2 + slot * 80, host.bottom + 28, p.document_width, p.document_height)
            # The document and its label underneath, up to 140 px wide.
            zone = Box(box.center[0] - 75, box.y, 150, p.document_height + 50)
            if zone.bottom > floor:
                break
            if any(_overlap(zone, other) for other in [*lane_boxes, *placed.values()]):
                continue
            placed[document_id] = box
            break
    return placed


def _overlap(a: "Box", b: "Box") -> bool:
    return a.x < b.right and b.x < a.right and a.y < b.bottom and b.y < a.bottom


# A document and its label (up to 140 px wide, centred under it) take one slot.
_DOCUMENT_SLOT = 160


def _shelve(documents: list[tuple[int, str]], centers: dict) -> dict[str, tuple[float, int]]:
    """Centre and row of every document of a lane, side by side under the work.

    A document sits under the column of the activity that reads or writes it.
    When that spot is taken it moves up to two slots right, then left, inside
    the pool's columns, before it opens a new row: the documents of a busy step
    spread along the lane instead of stacking into a column that makes the
    whole lane tall.
    """
    p = ENTERPRISE_POLICY
    rows: list[list[float]] = []
    placed: dict[str, tuple[float, int]] = {}
    # A slot never leaves the columns of the pool.
    low, high = min(centers.values(), default=0.0), max(centers.values(), default=0.0)
    for rank, document_id in documents:
        want = centers.get(rank, p.origin_x + p.padding + 100)
        spots = [want + shift * _DOCUMENT_SLOT for shift in (0, 1, 2, -1, -2)]
        spots = [spot for spot in spots if low <= spot <= high] or [want]
        for row, taken in enumerate([*rows, []]):
            cx = next((spot for spot in spots if all(abs(spot - other) >= _DOCUMENT_SLOT for other in taken)), None)
            if cx is not None:
                if row == len(rows):
                    rows.append([])
                rows[row].append(cx)
                placed[document_id] = (cx, row)
                break
    return placed


def _hangs_a_label(node) -> bool:
    """Whether the name is written under the symbol instead of inside it."""
    return bool(node.get("name")) and local_name(node).endswith(("Event", "Gateway"))


@dataclass(frozen=True)
class Column:
    """A rank of the drawing: how wide it is, and whether text hangs beside its symbols."""

    width: float
    labelled: bool


def _columns(ordinary: dict, ranks: dict) -> dict[int, Column]:
    """Every column: as wide as its widest node, with room for an event or gateway label."""
    p = ENTERPRISE_POLICY
    held: defaultdict[int, list] = defaultdict(list)
    for node_id, node in ordinary.items():
        held[ranks[node_id]].append(node)
    return {rank: Column(
        width=max(max(_size(node)[0], 160 if _hangs_a_label(node) else p.event_size) for node in nodes),
        labelled=any(local_name(node).endswith(("Event", "Gateway")) for node in nodes),
    ) for rank, nodes in held.items()}


def shared_columns(processes, root) -> tuple[dict, dict]:
    """One grid of columns for every pool of a collaboration.

    Each process keeps its own ranks: a pool stays compact, as people draw it,
    and a message that answers later is drawn with a bend rather than by
    stretching both pools (forcing every receiver into its sender's column
    made the restaurant model of PMo three times wider). Sharing the column
    widths keeps the columns of the pools aligned, so a message between two
    nodes in the same column drops straight.
    """
    ranks: dict[str, int] = {}
    ordinary: dict = {}
    for process in processes:
        nodes = {e.get("id"): e for e in process if local_name(e) in FLOW_TYPES and e.tag.startswith("{" + BPMN + "}")}
        ranks.update(rank_process(process, nodes)[0])
        ordinary.update({node_id: node for node_id, node in nodes.items() if local_name(node) != "boundaryEvent"})
    return ranks, _columns(ordinary, ranks)


def _size(node):
    p = ENTERPRISE_POLICY
    kind = local_name(node)
    if kind.endswith("Event"):
        return p.event_size, p.event_size
    if kind.endswith("Gateway"):
        return p.gateway_size, p.gateway_size
    name = node.get("name", "")
    # Every activity has the size of one dropped by hand: the canvas picks the
    # largest text that fits it. It grows only when the name would be cut even
    # at the smallest text (11 px, `fittingTaskFont` in Renderer.ts).
    lines = sum(max(1, len(wrap(line, width=int((p.task_width - 24) / (11 * .51))))) for line in name.splitlines())
    return p.task_width, max(p.task_height, 24 + ceil(lines * 11 * 1.3))


def _order_lanes(lanes: list, owner: dict, connections) -> list:
    """Lanes in the order that keeps handoffs shortest.

    A flow from one lane to another crosses every lane in between: a role that
    only works with one other role belongs next to it. The order minimises the
    lanes crossed by all sequence flows together; among equal orders the one
    closest to the starting order wins, so the result is stable. Up to
    seven lanes every order is tried; beyond, each lane in turn is moved to the
    position that shortens the handoffs most.
    """
    # Nested lanes (childLaneSet) stay inside their parent: the flat list is
    # kept as given rather than permuted across levels.
    if len(lanes) < 3 or any(lane.find(tag("childLaneSet")) is not None for lane in lanes):
        return lanes
    ids = [lane.get("id") for lane in lanes]
    pairs = [
        (owner[source], owner[target])
        for element, source, target in connections
        if local_name(element) == "sequenceFlow" and owner.get(source) in ids and owner.get(target) in ids
        and owner[source] != owner[target]
    ]
    if not pairs:
        return lanes

    def cost(order: tuple) -> tuple[int, tuple]:
        position = {lane_id: index for index, lane_id in enumerate(order)}
        return sum(abs(position[a] - position[b]) for a, b in pairs), tuple(abs(position[i] - ids.index(i)) for i in ids)

    if len(ids) <= 7:
        best = min(permutations(ids), key=cost)
    else:
        best = tuple(ids)
        improved = True
        while improved:
            improved = False
            for lane_id in ids:
                rest = [item for item in best if item != lane_id]
                candidate = min((tuple(rest[:i] + [lane_id] + rest[i:]) for i in range(len(rest) + 1)), key=cost)
                if cost(candidate) < cost(best):
                    best, improved = candidate, True
    by_id = {lane.get("id"): lane for lane in lanes}
    return [by_id[lane_id] for lane_id in best]
