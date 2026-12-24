"""Geometry violations are a write gate; crossing minimization is reported."""
from itertools import combinations, pairwise
from math import isfinite

import numpy as np

from .geometry import Box, semantic_connections
from .labels import _crosses_lane_border
from .policy import ARTIFACT_TYPES, BPMN, BPMNDI, CONTAINER_TYPES, DC, DI, FLOW_TYPES, local_name, tag
from .router import meetings, segment_hits_box, segments_of
from .views import drawn_views


def lint_visual_model(root, *, manual: bool = False) -> dict:
    """Every diagram of the document on its own: two levels never share a sheet."""
    reports = [_lint_view(view, manual=manual) for view in drawn_views(root)]
    return {
        "valid": all(report["valid"] for report in reports),
        "issues": sorted({issue for report in reports for issue in report["issues"]}),
        "warnings": list(dict.fromkeys(warning for report in reports for warning in report["warnings"])),
        "metrics": {key: sum(report["metrics"][key] for report in reports) for key in reports[0]["metrics"]},
    }


def _lint_view(root, *, manual: bool) -> dict:
    elements = {e.get("id"): e for e in root.iter() if e.get("id")}

    def is_gateway(node_id):
        return node_id in elements and local_name(elements[node_id]).endswith("Gateway")

    shapes, labels = {}, {}
    issues: list[str] = []
    warnings: list[str] = []
    counts: dict[str | None, int] = {}
    for shape in root.iter(f"{{{BPMNDI}}}BPMNShape"):
        ref = shape.get("bpmnElement")
        if ref not in elements:
            issues.append(f"Forma con riferimento semantico sconosciuto: {ref}.")
        counts[ref] = counts.get(ref, 0) + 1
        bounds = shape.find(f"{{{DC}}}Bounds")
        if bounds is None:
            issues.append(f"Forma senza bounds: {ref}.")
            continue
        try:
            box = Box(*(float(bounds.get(key, "nan")) for key in ("x", "y", "width", "height")))
            if not all(isfinite(value) for value in (box.x, box.y, box.width, box.height)) or min(box.width, box.height) <= 0:
                raise ValueError
        except ValueError:
            issues.append(f"Bounds non validi: {ref}.")
            continue
        shapes[ref] = box
        label = shape.find(f"{{{BPMNDI}}}BPMNLabel/{{{DC}}}Bounds")
        if label is not None:
            try:
                label_box = Box(*(float(label.get(key, "nan")) for key in ("x", "y", "width", "height")))
                if not all(isfinite(v) for v in (label_box.x, label_box.y, label_box.width, label_box.height)) or min(label_box.width, label_box.height) <= 0:
                    raise ValueError
                labels[ref] = label_box
            except ValueError:
                issues.append(f"Bounds etichetta non validi: {ref}.")
    containers = [e for e in root.iter() if e.tag.startswith("{" + BPMN + "}") and local_name(e) in CONTAINER_TYPES]
    descendants = {sub.get("id"): {e.get("id") for e in sub.iter() if e is not sub} for sub in containers}
    expanded = {s.get("bpmnElement") for s in root.iter(f"{{{BPMNDI}}}BPMNShape") if s.get("isExpanded") == "true"}
    hidden = {ref for sub_id, refs in descendants.items() if sub_id not in expanded for ref in refs}
    for ref, element in elements.items():
        if ref in hidden:
            continue
        if local_name(element) in FLOW_TYPES | ARTIFACT_TYPES | {"participant", "lane"} and counts.get(ref) != 1:
            issues.append(f"L'elemento {ref} deve avere una sola forma DI.")
    visible = {ref: box for ref, box in shapes.items() if ref in elements and local_name(elements[ref]) in FLOW_TYPES | ARTIFACT_TYPES}
    for edge in root.iter(f"{{{BPMNDI}}}BPMNEdge"):
        bounds = edge.find(f"{{{BPMNDI}}}BPMNLabel/{{{DC}}}Bounds")
        if bounds is not None:
            try:
                box = Box(*(float(bounds.get(key, "nan")) for key in ("x", "y", "width", "height")))
                if not all(isfinite(v) for v in (box.x, box.y, box.width, box.height)) or min(box.width, box.height) <= 0:
                    raise ValueError
                labels[edge.get("bpmnElement")] = box
            except ValueError:
                issues.append(f"Etichetta flusso non valida: {edge.get('bpmnElement')}.")
    for (left, a), (right, b) in combinations(visible.items(), 2):
        if elements[left].get("attachedToRef") == right or elements[right].get("attachedToRef") == left:
            continue
        if right in descendants.get(left, set()) and _contains(a, b) or left in descendants.get(right, set()) and _contains(b, a):
            continue
        if _overlap(a, b):
            issues.append(f"Elementi sovrapposti: {left}, {right}.")
    for label_id, label in labels.items():
        for ref, box in visible.items():
            if _overlap(label, box):
                (warnings if manual else issues).append(f"Etichetta {label_id} sovrapposta a {ref}.")
    for (left, a), (right, b) in combinations(labels.items(), 2):
        if _overlap(a, b):
            (warnings if manual else issues).append(f"Etichette sovrapposte: {left}, {right}.")
    for participant in root.iter(tag("participant")):
        container = shapes.get(participant.get("id"))
        process = elements.get(participant.get("processRef"))
        if container and process is not None:
            for node in process:
                child = shapes.get(node.get("id"))
                if child and not _contains(container, child):
                    issues.append(f"Il nodo {node.get('id')} è fuori dalla pool del processo.")
                label = labels.get(node.get("id"))
                if label and not _contains(container, label):
                    (warnings if manual else issues).append(f"Etichetta {node.get('id')} fuori dalla pool.")
    for lane in root.iter(tag("lane")):
        lane_box = shapes.get(lane.get("id"))
        if lane_box:
            for label_id, label in labels.items():
                if _crosses_lane_border(label, lane_box, margin=1):
                    (warnings if manual else issues).append(f"Etichetta {label_id} sul separatore della lane {lane.get('id')}.")
        for ref in lane.findall(tag("flowNodeRef")):
            child = shapes.get(ref.text)
            if lane_box and child and not _contains(lane_box, child):
                issues.append(f"Il nodo {ref.text} è fuori dalla lane del suo owner.")
    connections = {element.get("id"): (source, target) for element, source, target in semantic_connections(root, expanded_subprocesses=expanded)}
    routes: list[tuple[str | None, str | None, str | None, list[tuple[float, float]]]] = []
    # The segments of `routes` one after the other, and where each route begins.
    drawn, begins = np.empty((4, 0)), [0]
    edge_counts: dict[str | None, int] = {}
    edge_crossings = 0
    docks: dict[tuple[str | None, tuple[float, float]], list[tuple[str | None, str]]] = {}
    for edge in root.iter(f"{{{BPMNDI}}}BPMNEdge"):
        ref = edge.get("bpmnElement")
        edge_counts[ref] = edge_counts.get(ref, 0) + 1
        try:
            points = [(float(e.get("x", "nan")), float(e.get("y", "nan"))) for e in edge.findall(f"{{{DI}}}waypoint")]
        except ValueError:
            issues.append(f"Coordinate collegamento non valide: {ref}.")
            continue
        if ref not in elements:
            issues.append(f"Collegamento con riferimento sconosciuto: {ref}.")
        if len(points) < 2 or any(not all(isfinite(value) for value in point) for point in points):
            issues.append(f"Collegamento senza percorso valido: {ref}.")
            continue
        if any(a[0] != b[0] and a[1] != b[1] for a, b in pairwise(points)):
            (warnings if manual else issues).append(f"Collegamento non ortogonale: {ref}.")
        for label_id, label in labels.items():
            if any(segment_hits_box(a, b, label) for a, b in pairwise(points)):
                (warnings if manual else issues).append(f"Il flusso {ref} attraversa l'etichetta {label_id}.")
        semantic = elements.get(ref)
        if ref in connections:
            source, target = connections[ref]
            for node_id, box in visible.items():
                if node_id in {source, target} or {source, target}.issubset(descendants.get(node_id, set())):
                    continue
                if any(segment_hits_box(a, b, box) for a, b in pairwise(points)):
                    issues.append(f"Il flusso {ref} attraversa {node_id}.")
        if semantic is not None and local_name(semantic) == "sequenceFlow":
            source, target = semantic.get("sourceRef"), semantic.get("targetRef")
            segments = segments_of([points])
            crossed, shared = (met.sum(axis=0) for met in meetings(segments, drawn))
            for index, (old_ref, old_source, old_target, old_points) in enumerate(routes):
                stretch = slice(begins[index], begins[index + 1])
                # Fan-out and fan-in: flows leaving one vertex (or entering one)
                # share a trunk before they part, as in OMG's own examples. A
                # gateway does it, and so does an activity entered by several
                # flows (an implicit merge, legal BPMN). The shared trunk is the
                # notation, not an overlap.
                fan_out = source == old_source and points[0] == old_points[0]
                fan_in = target == old_target and points[-1] == old_points[-1]
                if not (fan_out or fan_in) and shared[stretch].any():
                    (warnings if manual else issues).append(f"I flussi {old_ref} e {ref} si sovrappongono.")
                if {source, target}.intersection({old_source, old_target}):
                    continue
                edge_crossings += int(crossed[stretch].sum())
            routes.append((ref, source, target, points))
            drawn = np.hstack([drawn, segments])
            begins.append(drawn.shape[1])
            docks.setdefault((source, points[0]), []).append((ref, "out"))
            docks.setdefault((target, points[-1]), []).append((ref, "in"))
    # Expanded manual subprocesses also have internal sequence edges.
    required_edges = set(connections) | {flow.get("id") for flow in root.iter(tag("sequenceFlow")) if flow.get("id") not in hidden}
    for ref in required_edges:
        if edge_counts.get(ref) != 1:
            issues.append(f"Il flusso {ref} deve avere una sola linea DI.")
    for (node_id, _point), entries in docks.items():
        if len(entries) < 2:
            continue
        if len({direction for _, direction in entries}) == 1:
            continue  # fan-out or fan-in: a gateway's, or an implicit merge or split on a node
        (warnings if manual else issues).append(
            f"Flussi {', '.join(sorted(str(ref) for ref, _ in entries))} condividono lo stesso punto di aggancio su {node_id}."
        )
    if edge_crossings:
        warnings.append(f"Incroci residui tra flussi: {edge_crossings}.")
    return {"valid": not issues, "issues": sorted(set(issues)), "warnings": warnings, "metrics": {"shapes": len(shapes), "sequence_flows": len(routes), "edge_crossings": edge_crossings}}


def _overlap(a, b):
    return a.x < b.right and a.right > b.x and a.y < b.bottom and a.bottom > b.y


def _contains(container, child):
    return container.x <= child.x and container.y <= child.y and container.right >= child.right and container.bottom >= child.bottom
