"""Mandatory semantic normalization → layout → visual lint → BPMN DI."""
import logging
import xml.etree.ElementTree as ET

from .geometry import Box, layout_process, semantic_connections, shared_columns
from .labels import branch_label, node_label
from .lint import lint_visual_model
from .normalizer import normalize_semantics
from .policy import BPMN, BPMNDI, CONTAINER_TYPES, DC, DI, ENTERPRISE_POLICY, CanvasLayoutPolicy, boundary_label_area, local_name, tag
from .ports import assign_ports
from .router import orthogonal_route
from .views import all_ids, inner_views, view_of

logger = logging.getLogger(__name__)

__all__ = ["apply_enterprise_layout", "CanvasLayoutPolicy", "ENTERPRISE_POLICY", "lint_visual_model"]

for prefix, uri in (("bpmn", BPMN), ("bpmndi", BPMNDI), ("dc", DC), ("di", DI)):
    ET.register_namespace(prefix, uri)


def apply_enterprise_layout(process_model, *, process_name: str | None = None, preserve: bool = False) -> str:
    """Agent geometry is discarded, including DI in raw proposed XML.

    Semantic IDs, owners, conditions, documentation and provenance survive.
    No LLM tool receives policy, rank, position or routing parameters.
    """
    if not isinstance(process_model, str):
        from backend.bpmn.serializer import semantic_model_to_bpmn_xml
        process_model = semantic_model_to_bpmn_xml(process_model, include_di=False)
    root = normalize_semantics(process_model, process_name, preserve=preserve)
    _draw(root, authored_lanes=preserve)
    for container in inner_views(root):
        # A failure on one phase costs its drawing, never the whole process.
        view = view_of(container)
        try:
            _draw(view, authored_lanes=True, taken=all_ids(root))
        except ValueError:
            logger.warning("sottoprocesso %s senza disegno proprio", container.get("id"), exc_info=True)
            continue
        root.extend(view.findall(f"{{{BPMNDI}}}BPMNDiagram"))
    report = lint_visual_model(root)
    if not report["valid"]:
        # A crowded sheet with a line on a name is a drawing the consultant can
        # still read and fix; one with work missing or covered is not.
        logger.warning("disegno affollato: %s", "; ".join(report["issues"][:5]))
        report = lint_visual_model(root, manual=True)
    if not report["valid"]:
        raise ValueError("CanvasLayoutPolicy: " + "; ".join(report["issues"]))
    return ET.tostring(root, encoding="unicode")


def _draw(root: ET.Element, *, authored_lanes: bool, taken: set[str | None] | None = None) -> None:
    """Add to `root` the diagram of its top level: shapes, routes and labels."""
    connections = semantic_connections(root)
    p = ENTERPRISE_POLICY
    boxes, containers, ranks, feedback, arches = {}, {}, {}, set(), {}
    top = p.origin_y
    participants = list(root.iter(tag("participant")))
    # Pools stack in the order the model lists its participants.
    order = {participant.get("processRef"): index for index, participant in enumerate(participants)}
    processes = sorted(root.findall(tag("process")), key=lambda e: (order.get(e.get("id"), len(order)), e.get("id")))
    shared_ranks, shared_grid = shared_columns(processes, root) if len(processes) > 1 else (None, None)
    for process in processes:
        placed, lanes, process_ranks, loops, process_arches, boundary, bottom = layout_process(
            process, top, connections, ranks=shared_ranks, columns=shared_grid, authored_lanes=authored_lanes
        )
        boxes.update(placed)
        containers.update(lanes)
        ranks.update(process_ranks)
        feedback.update(loops)
        arches.update(process_arches)
        participant = next((e for e in participants if e.get("processRef") == process.get("id")), None)
        if participant is not None:
            containers[participant.get("id")] = boundary
        top = bottom + p.padding * 2
    width = max((box.right for box in [*boxes.values(), *containers.values()]), default=500) - p.origin_x
    for participant in sorted(participants, key=lambda e: e.get("id", "")):
        if participant.get("id") not in containers:
            containers[participant.get("id")] = Box(p.origin_x, top, width, 64)
            top += 64 + p.padding * 2
    collaboration = root.find(tag("collaboration"))
    plane_owner = collaboration if collaboration is not None else root.find(tag("process"))
    if plane_owner is None:
        raise ValueError("CanvasLayoutPolicy: documento senza processo ne' collaborazione.")
    plane_ref = plane_owner.get("id", "")
    taken = all_ids(root) if taken is None else taken

    def allocate(seed):
        candidate, number = seed, 1
        while candidate in taken:
            candidate, number = f"{seed}_{number}", number + 1
        taken.add(candidate)
        return candidate

    diagram = ET.SubElement(root, f"{{{BPMNDI}}}BPMNDiagram", {"id": allocate("DeliR_Diagram")})
    plane = ET.SubElement(diagram, f"{{{BPMNDI}}}BPMNPlane", {"id": allocate("DeliR_Plane"), "bpmnElement": plane_ref})
    elements = {e.get("id", ""): e for e in root.iter() if e.get("id")}
    pools = {key: box for key, box in containers.items() if local_name(elements[key]) == "participant"}
    routable = [(c.get("id"), local_name(c), source, target) for c, source, target in connections
                if {source, target} <= boxes.keys() | pools.keys()]
    boundary_events = [key for key, e in elements.items() if local_name(e) == "boundaryEvent"]
    ports = assign_ports(
        [(flow_id, source, target) for flow_id, kind, source, target in routable if kind == "sequenceFlow"],
        boxes,
        attachments=[(flow_id, source, target) for flow_id, kind, source, target in routable
                     if kind != "sequenceFlow" and local_name(elements[source]) != "boundaryEvent"],
        # A boundary event sits on its host's bottom edge and its exception flow
        # leaves downward: the host's bottom and the event's other sides are
        # never handed out. Its flow still takes a port on the target, so it
        # cannot land on the point where another flow enters.
        reserved={
            **{elements[key].get("attachedToRef", ""): {"bottom"} for key in boundary_events},
            **{key: {"left", "right", "top"} for key in boundary_events},
        },
        pools=pools,
    )
    docked, turns = set(), set()
    for connection, source, target in connections:
        if connection.get("id") not in ports:
            continue
        for node, other, port in ((source, target, ports[connection.get("id")][0]), (target, source, ports[connection.get("id")][1])):
            docked.add((node, port.side))
            if node in boxes and other in boxes:
                (nx, ny), (ox, oy) = boxes[node].center, boxes[other].center
                if ox != nx and oy != ny:
                    turns.add((node, ("right" if ox > nx else "left", "bottom" if oy > ny else "top")))
    # The first stretch out of every port stays free of branch labels, also
    # for flows not routed yet.
    clearance = 2 * p.route_clearance
    stubs = [[port.point, (port.point[0] + port.normal[0] * clearance, port.point[1] + port.normal[1] * clearance)]
             for pair in ports.values() for port in pair]
    labels: dict[str | None, Box] = {}
    # Boundary-event labels have a fixed place under their host: they go first,
    # so every label placed after them can step around them.
    for element_id, box in sorted({**containers, **boxes}.items(), key=lambda item: (
            item[0] in boxes, local_name(elements[item[0]]) != "boundaryEvent", ranks.get(item[0], -1), item[0])):
        kind = local_name(elements[element_id])
        attrs = {"id": allocate(f"{element_id}_di"), "bpmnElement": element_id}
        if kind in {"participant", "lane"}:
            attrs["isHorizontal"] = "true"
        if kind in CONTAINER_TYPES:
            attrs["isExpanded"] = "false"
        if kind == "exclusiveGateway":
            # BPMN 2.0 leaves the X of an exclusive gateway optional in DI:
            # without the flag other tools draw an empty diamond.
            attrs["isMarkerVisible"] = "true"
        shape = ET.SubElement(plane, f"{{{BPMNDI}}}BPMNShape", attrs)
        _bounds(shape, box)
        if elements[element_id].get("name") and (kind.endswith("Event") or kind.endswith("Gateway") or kind in {"dataObjectReference", "dataStoreReference"}):
            if kind == "boundaryEvent":
                host_id = elements[element_id].get("attachedToRef")
                siblings = sorted(i for i, e in elements.items() if e.get("attachedToRef") == host_id)
                label = Box(*boundary_label_area(boxes[host_id].center[0], boxes[host_id].bottom, siblings.index(element_id)))
            else:
                pool = next((c for key, c in containers.items() if local_name(elements[key]) == "participant"
                             and c.x <= box.x and c.y <= box.y and c.right >= box.right and c.bottom >= box.bottom), None)
                lanes_boxes = [c for key, c in containers.items() if local_name(elements[key]) == "lane"]
                sides = {side for node, side in docked if node == element_id}
                corners = {corner for node, corner in turns if node == element_id}
                label = node_label(box, elements[element_id].get("name"), sides, boxes, labels, pool, lanes_boxes, corners, stubs)
            labels[element_id] = label
            _bounds(ET.SubElement(shape, f"{{{BPMNDI}}}BPMNLabel"), label)
    # Feedback routes come last; they may use outer channels without changing
    # the forward happy-path rank assignment.
    previous: list[list[tuple[float, float]]] = []
    for connection, source, target in sorted(connections, key=lambda item: (item[0].get("id") in feedback, local_name(item[0]) != "sequenceFlow", item[0].get("id"))):
        positions = {**boxes, **pools}
        if source not in positions or target not in positions:
            raise ValueError(f"Collegamento senza estremi visibili: {connection.get('id')}.")
        obstacle_boxes = dict(boxes)
        obstacle_boxes[source], obstacle_boxes[target] = positions[source], positions[target]
        pair = ports.get(connection.get("id"))
        # Flows leaving the same vertex (or entering the same one) fan out or
        # in along a shared trunk: they are not obstacles to one another.
        others = [route for route in previous if pair is None or (route[0] != pair[0].point and route[-1] != pair[1].point)]
        downward, arch = local_name(elements[source]) == "boundaryEvent", arches.get(connection.get("id"))
        points: list[tuple[float, float]] = []
        # Hemmed in, a line may pass over a name, then close to a shape: it reads
        # worse than a clean one, and far better than a sheet with no drawing.
        for names, tight in ((labels, False), ({}, False), ({}, True)):
            try:
                points = orthogonal_route(source, target, obstacle_boxes, names, others, downward=downward,
                                          ports=pair, over=arch, tight=tight)
                break
            except ValueError:
                if tight:
                    raise
        edge = ET.SubElement(plane, f"{{{BPMNDI}}}BPMNEdge", {"id": allocate(f"{connection.get('id')}_di"), "bpmnElement": connection.get("id")})
        for x, y in points:
            ET.SubElement(edge, f"{{{DI}}}waypoint", {"x": _number(x), "y": _number(y)})
        if connection.get("name") and local_name(connection) in {"sequenceFlow", "messageFlow"}:
            # A message flow runs between pools: its label may sit in the gap.
            container = None if local_name(connection) == "messageFlow" or source not in boxes else next((box for key, box in containers.items() if local_name(elements[key]) == "participant" and box.x <= boxes[source].x and box.y <= boxes[source].y and box.right >= boxes[source].right and box.bottom >= boxes[source].bottom), None)
            lane_boundaries = [box for key, box in containers.items() if local_name(elements[key]) == "lane"]
            try:
                edge_label: Box | None = branch_label(
                    points, connection.get("name"), boxes, labels, previous, container, lane_boundaries, stubs
                )
            except ValueError:
                # The connection keeps its name in the model; with no free spot
                # its label is left to the viewer rather than losing the sheet.
                logger.warning("nome senza spazio libero: %s", connection.get("name"))
                edge_label = None
            if edge_label is not None:
                labels[connection.get("id")] = edge_label
                _bounds(ET.SubElement(edge, f"{{{BPMNDI}}}BPMNLabel"), edge_label)
        previous.append(points)


def _bounds(parent, box):
    ET.SubElement(parent, f"{{{DC}}}Bounds", {key: _number(value) for key, value in zip(("x", "y", "width", "height"), (box.x, box.y, box.width, box.height), strict=True)})


def _number(value):
    return format(value, ".6f").rstrip("0").rstrip(".")
