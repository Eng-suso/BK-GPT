"""One drawing per level: the process, and each sub-process that has a flow of its own.

BPMN 2.0 lets a collapsed sub-process be drawn in a diagram of its own (one
BPMNDiagram whose plane refers to it, 12.2.3). A view is that level seen as if
it were a whole process: the same semantic elements, only their own diagram.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

from .policy import BPMN, BPMNDI, CONTAINER_TYPES, FLOW_TYPES, local_name, tag

_DIAGRAM = f"{{{BPMNDI}}}BPMNDiagram"


def all_ids(root: ET.Element) -> set[str | None]:
    return {e.get("id") for e in root.iter() if e.get("id")}


def inner_views(root: ET.Element) -> list[ET.Element]:
    """The sub-processes with work inside: at least two flow nodes joined by a flow."""
    return [
        e for e in root.iter()
        if e.tag.startswith("{" + BPMN + "}") and local_name(e) in CONTAINER_TYPES
        and sum(local_name(child) in FLOW_TYPES for child in e) > 1 and e.find(tag("sequenceFlow")) is not None
    ]


def view_of(container: ET.Element, diagram: ET.Element | None = None) -> ET.Element:
    """A document that holds only what `container` contains, and its diagram when given."""
    root = ET.Element(tag("definitions"))
    process = ET.SubElement(root, tag("process"), {"id": container.get("id", ""), "name": container.get("name", "")})
    process.extend(list(container))
    if diagram is not None:
        root.append(diagram)
    return root


def drawn_views(root: ET.Element) -> list[ET.Element]:
    """The document split by diagram: the top level first, then one view per drawn sub-process."""
    containers = {e.get("id"): e for e in root.iter() if local_name(e) in CONTAINER_TYPES and e.tag.startswith("{" + BPMN + "}")}
    inner = []
    top = ET.Element(root.tag, root.attrib)
    for child in root:
        plane = child.find(f"{{{BPMNDI}}}BPMNPlane") if child.tag == _DIAGRAM else None
        owner = containers.get(plane.get("bpmnElement")) if plane is not None else None
        if owner is not None:
            inner.append(view_of(owner, child))
        else:
            top.append(child)
    return [top, *inner]
