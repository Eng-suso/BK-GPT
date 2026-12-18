"""Any change to the BPMN model of a canvas, without one function per element.

The local canvas operations (`add_element`, `connect_elements`, ...) each know
one kind of element. A consultant asks for anything BPMN can draw: a pool for a
partner, a message between two pools, a sub-process, a timer on a task, a data
store. Instead of a new hand-written operation for each, the agent describes
the change as a list of edits on the semantic model and this module applies
them:

- ``add``: a new BPMN element of any type, under any parent;
- ``update``: set or remove attributes, rename, document;
- ``remove``: an element and what cannot exist without it (its flows, its
  boundary events, its lane references, its diagram shapes);
- ``move``: put an element under another parent (a step into a sub-process);
- ``set_lane``: give a step to a role.

What keeps this safe is not a whitelist but the same gates every agent write
already passes: the semantic normalizer here, the diagram layout (which owns
the geometry: diagram interchange is never edited by hand), and, at save, the
OMG BPMN 2.0.2 schema. A change that would not be valid BPMN is refused and the
canvas stays as it was.
"""

from __future__ import annotations

import re
from typing import Any
import xml.etree.ElementTree as ET

from backend.workspace_services.bpmn_canvas_edit import (
    BPMN_NS,
    EDITABLE_BPMN_TYPES,
    _bpmn_tag,
    _documentation_text,
    _local_name,
    _namespace,
    _parse_bpmn_xml,
    _replace_documentation,
    _unique_element_id,
    _xml_to_string,
    delete_bpmn_element,
    layout_bpmn_di,
)

MAX_EDITS = 60
EDIT_OPS = ("add", "update", "remove", "move", "set_lane")
_TYPE_NAME = re.compile(r"^[a-zA-Z][a-zA-Z0-9]*$")
_ATTRIBUTE_NAME = re.compile(r"^[a-zA-Z_][\w.-]*$")
# Children that BPMN 2.0.2 wants before the others of the same parent.
_LEADING = ("documentation", "extensionElements")
_EARLY = {"laneSet", "participant", "lane", "conditionExpression", "timeDate",
          "timeCycle", "timeDuration", "incoming", "outgoing"}
_COLLABORATION_CHILDREN = {"participant", "messageFlow"}
_REFERENCE_ATTRIBUTES = ("sourceRef", "targetRef", "attachedToRef", "processRef",
                         "default", "dataObjectRef", "dataStoreRef")


def edit_bpmn_semantics(xml: str, edits: list[dict[str, Any]]) -> tuple[str, dict]:
    """Apply ``edits`` in order and return the laid-out XML and what changed.

    Raises ``ValueError`` naming the edit that cannot be applied; nothing is
    applied in that case (the caller saves only a returned document).
    """
    if not edits:
        raise ValueError("Nessuna modifica indicata.")
    if len(edits) > MAX_EDITS:
        raise ValueError(f"Troppe modifiche in un colpo solo (massimo {MAX_EDITS}).")

    applied: list[dict] = []
    current = xml
    for index, edit in enumerate(edits, start=1):
        if not isinstance(edit, dict):
            raise ValueError(f"Modifica {index}: deve essere un oggetto.")
        op = edit.get("op")
        try:
            if op == "remove":
                current, change = _remove(current, _required(edit, "id"))
            else:
                root = _parse_bpmn_xml(current)
                if op == "add":
                    change = _add(root, edit)
                elif op == "update":
                    change = _update(root, edit)
                elif op == "move":
                    change = _move(root, edit)
                elif op == "set_lane":
                    change = _set_lane(root, edit)
                else:
                    raise ValueError(f"operazione sconosciuta {op!r}; ammesse: {', '.join(EDIT_OPS)}")
                current = _xml_to_string(root)
        except ValueError as exc:
            raise ValueError(f"Modifica {index} ({op}): {exc}") from exc
        applied.append(change)

    root = _parse_bpmn_xml(current)
    _rebuild_flow_references(root)
    edited = _xml_to_string(root)

    # The normalizer refuses semantics no diagram can draw (a participant on a
    # missing process, a task in two lanes, ...); layout then owns the geometry.
    from backend.bpmn.canvas_layout.normalizer import normalize_semantics

    normalize_semantics(edited)
    laid_out = layout_bpmn_di(edited)
    from backend.bpmn.edit_integrity import assert_local_edit_integrity

    assert_local_edit_integrity(before_xml=edited, after_xml=laid_out, operation="layout")
    return laid_out, {"action": "edit", "edits": applied}


def _required(edit: dict, key: str) -> str:
    value = edit.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"manca {key!r}.")
    return value.strip()


def _bpmn_elements(root: ET.Element) -> dict[str, ET.Element]:
    return {
        element.attrib["id"]: element
        for element in root.iter()
        if _namespace(element.tag) == BPMN_NS and element.attrib.get("id")
    }


def _find(root: ET.Element, element_id: str) -> ET.Element:
    element = _bpmn_elements(root).get(element_id)
    if element is None:
        raise ValueError(f"elemento {element_id!r} non trovato nel modello.")
    return element


def _parents(root: ET.Element) -> dict[ET.Element, ET.Element]:
    return {child: parent for parent in root.iter() for child in parent}


def _main_process(root: ET.Element) -> ET.Element:
    process = next((e for e in root if e.tag == _bpmn_tag("process")), None)
    if process is None:
        raise ValueError("il modello non contiene un processo.")
    return process


def _collaboration(root: ET.Element) -> ET.Element:
    collaboration = next((e for e in root if e.tag == _bpmn_tag("collaboration")), None)
    if collaboration is None:
        collaboration = ET.Element(
            _bpmn_tag("collaboration"), {"id": _unique_element_id(root, "Collaboration_1")}
        )
        root.insert(list(root).index(_main_process(root)), collaboration)
    return collaboration


def _lane_set(process: ET.Element, root: ET.Element) -> ET.Element:
    lane_set = process.find(_bpmn_tag("laneSet"))
    if lane_set is None:
        lane_set = ET.Element(_bpmn_tag("laneSet"), {"id": _unique_element_id(root, "LaneSet_1")})
        _insert(process, lane_set)
    return lane_set


def _insert(parent: ET.Element, child: ET.Element) -> None:
    """Put ``child`` where BPMN 2.0.2 expects it among its siblings."""
    name = _local_name(child.tag)
    siblings = list(parent)
    same = [i for i, s in enumerate(siblings) if s.tag == child.tag]
    if name in _LEADING:
        position = sum(1 for s in siblings if _local_name(s.tag) in _LEADING)
    elif same:
        position = same[-1] + 1
    elif name in _EARLY:
        position = sum(1 for s in siblings if _local_name(s.tag) in _LEADING)
        if name == "participant":
            position = next((i for i, s in enumerate(siblings)
                             if _local_name(s.tag) not in _LEADING), len(siblings))
    else:
        position = len(siblings)
    parent.insert(position, child)


def _apply_attributes(element: ET.Element, attributes: Any) -> dict[str, str | None]:
    if attributes is None:
        return {}
    if not isinstance(attributes, dict):
        raise ValueError("'attributes' deve essere un oggetto.")
    changed: dict[str, str | None] = {}
    for key, value in attributes.items():
        if key == "id" or not isinstance(key, str) or not _ATTRIBUTE_NAME.match(key):
            raise ValueError(f"attributo non modificabile: {key!r}.")
        if value is None or value == "":
            element.attrib.pop(key, None)
            changed[key] = None
        else:
            element.set(key, str(value))
            changed[key] = str(value)
    return changed


def _add(root: ET.Element, edit: dict) -> dict:
    element_type = _required(edit, "type")
    if not _TYPE_NAME.match(element_type) or element_type in {"definitions", "process"}:
        raise ValueError(f"tipo BPMN non ammesso: {element_type!r}.")

    parent_id = edit.get("parent")
    if parent_id:
        parent = _find(root, str(parent_id))
    elif element_type in _COLLABORATION_CHILDREN:
        parent = _collaboration(root)
    elif element_type == "lane":
        parent = _lane_set(_main_process(root), root)
    else:
        parent = _main_process(root)
    if _local_name(parent.tag) == "lane" and element_type == "lane":
        # A sub-lane lives in the lane's own childLaneSet.
        child_set = parent.find(_bpmn_tag("childLaneSet"))
        if child_set is None:
            child_set = ET.SubElement(parent, _bpmn_tag("childLaneSet"),
                                      {"id": _unique_element_id(root, "LaneSet_child")})
        parent = child_set

    name = edit.get("name")
    wanted_id = edit.get("id") or f"{element_type[0].upper()}{element_type[1:]}_" + re.sub(
        r"[^A-Za-z0-9]+", "_", str(name or "new")
    ).strip("_")
    element = ET.Element(_bpmn_tag(element_type))
    element.set("id", _unique_element_id(root, str(wanted_id)))
    if isinstance(name, str) and name.strip():
        element.set("name", name.strip())
    _apply_attributes(element, edit.get("attributes"))
    if edit.get("text") is not None:
        element.text = str(edit["text"])
    if edit.get("documentation"):
        _replace_documentation(element, str(edit["documentation"]).strip())
    _insert(parent, element)
    return {"op": "add", "id": element.get("id"), "type": element_type,
            "name": element.get("name", ""), "parent": parent.get("id", "")}


def _update(root: ET.Element, edit: dict) -> dict:
    element = _find(root, _required(edit, "id"))
    changed = _apply_attributes(element, edit.get("attributes"))
    if "name" in edit:
        changed.update(_apply_attributes(element, {"name": edit["name"]}))
    if "documentation" in edit:
        _replace_documentation(element, str(edit["documentation"] or "").strip())
        changed["documentation"] = _documentation_text(element)
    if "text" in edit:
        element.text = None if edit["text"] is None else str(edit["text"])
        changed["text"] = element.text
    if not changed:
        raise ValueError("nessun attributo, nome, documentazione o testo da cambiare.")
    return {"op": "update", "id": element.get("id"), "type": _local_name(element.tag),
            "changed": changed}


def _remove(xml: str, element_id: str) -> tuple[str, dict]:
    root = _parse_bpmn_xml(xml)
    element = _find(root, element_id)
    element_type = _local_name(element.tag)
    if element_type == "process":
        raise ValueError("il processo non si rimuove: svuota il canvas o rimuovi i suoi elementi.")
    if element_type in EDITABLE_BPMN_TYPES:
        # Flow nodes, lanes, pools and artifacts: the existing removal also takes
        # away their flows, boundary events, connectors and lane references.
        updated, change = delete_bpmn_element(xml, element_id)
        return updated, {"op": "remove", "id": element_id, "type": element_type,
                         "also_removed": sorted(
                             {*change.get("removed_connected_flows", ()),
                              *change.get("removed_boundary_events", ()),
                              *(c for c in change.get("removed_connectors", ()) if c)})}

    removed = {element_id} | {e.get("id") for e in element.iter() if e.get("id")}
    parents = _parents(root)
    parents[element].remove(element)
    # What only pointed at the removed element goes with it.
    for other in list(root.iter()):
        if other not in parents:
            continue
        if _local_name(other.tag) == "flowNodeRef" and (other.text or "").strip() in removed:
            parents[other].remove(other)
        elif _local_name(other.tag) in {"sequenceFlow", "messageFlow", "association"} and (
            other.get("sourceRef") in removed or other.get("targetRef") in removed
        ):
            removed.add(other.get("id", ""))
            parents[other].remove(other)
    for shape in list(root.iter()):
        if shape.get("bpmnElement") in removed and shape in parents:
            parents[shape].remove(shape)
    return _xml_to_string(root), {"op": "remove", "id": element_id, "type": element_type,
                                  "also_removed": sorted(removed - {element_id, ""})}


def _move(root: ET.Element, edit: dict) -> dict:
    element = _find(root, _required(edit, "id"))
    parent = _find(root, _required(edit, "parent"))
    if any(node is parent for node in element.iter()):
        raise ValueError("un elemento non può finire dentro se stesso.")
    parents = _parents(root)
    parents[element].remove(element)
    _insert(parent, element)
    return {"op": "move", "id": element.get("id"), "parent": parent.get("id")}


def _set_lane(root: ET.Element, edit: dict) -> dict:
    node_id = _required(edit, "id")
    _find(root, node_id)
    lane = _find(root, _required(edit, "lane"))
    if _local_name(lane.tag) != "lane":
        raise ValueError(f"{lane.get('id')!r} non è una lane.")
    parents = _parents(root)
    for ref in list(root.iter(_bpmn_tag("flowNodeRef"))):
        if (ref.text or "").strip() == node_id:
            parents[ref].remove(ref)
    ref = ET.Element(_bpmn_tag("flowNodeRef"))
    ref.text = node_id
    _insert(lane, ref)
    return {"op": "set_lane", "id": node_id, "lane": lane.get("id")}


def _rebuild_flow_references(root: ET.Element) -> None:
    """``incoming``/``outgoing`` follow the sequence flows; never hand-written."""
    elements = _bpmn_elements(root)
    parents = _parents(root)
    for ref in [e for e in root.iter() if _local_name(e.tag) in {"incoming", "outgoing"}
                and _namespace(e.tag) == BPMN_NS]:
        parents[ref].remove(ref)
    for flow in root.iter(_bpmn_tag("sequenceFlow")):
        for attribute, ref_type in (("sourceRef", "outgoing"), ("targetRef", "incoming")):
            node = elements.get(flow.get(attribute, ""))
            if node is None:
                raise ValueError(
                    f"il collegamento {flow.get('id')!r} punta a un elemento che non esiste."
                )
            ref = ET.Element(_bpmn_tag(ref_type))
            ref.text = flow.get("id")
            _insert(node, ref)
    for attribute in _REFERENCE_ATTRIBUTES:
        for element in root.iter():
            target = element.get(attribute)
            if target and _namespace(element.tag) == BPMN_NS and target not in elements:
                raise ValueError(
                    f"{element.get('id') or _local_name(element.tag)!r} fa riferimento "
                    f"a {target!r}, che non esiste."
                )
