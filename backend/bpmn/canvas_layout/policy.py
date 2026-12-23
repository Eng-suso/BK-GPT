"""Product-owned geometry. Agent tool schemas never expose these parameters."""
from dataclasses import dataclass

BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL"
BPMNDI = "http://www.omg.org/spec/BPMN/20100524/DI"
DC = "http://www.omg.org/spec/DD/20100524/DC"
DI = "http://www.omg.org/spec/DD/20100524/DI"

FLOW_TYPES = frozenset({
    "startEvent", "endEvent", "intermediateCatchEvent", "intermediateThrowEvent",
    "boundaryEvent", "task", "userTask", "serviceTask", "sendTask", "receiveTask",
    "manualTask", "businessRuleTask", "scriptTask", "subProcess", "callActivity",
    "transaction", "adHocSubProcess",
    "exclusiveGateway", "parallelGateway", "inclusiveGateway", "eventBasedGateway",
    "complexGateway",
})
# Activities that hold a flow of their own; drawn collapsed, their content has no DI.
CONTAINER_TYPES = frozenset({"subProcess", "transaction", "adHocSubProcess"})
ARTIFACT_TYPES = frozenset({"dataObjectReference", "dataStoreReference", "textAnnotation"})


@dataclass(frozen=True)
class CanvasLayoutPolicy:
    version: str = "delir-compact-v4"
    origin_x: float = 80
    origin_y: float = 80
    pool_label_width: float = 30
    lane_label_width: float = 30
    padding: float = 20
    # Around a row with a named event or gateway: its label hangs below or above.
    label_padding: float = 28
    column_gap: float = 56
    # Between two columns of activities alone: no label has to fit in there.
    activity_gap: float = 48
    row_gap: float = 112
    # The sizes of an element dropped from the canvas palette (`size` in
    # frontend/.../canvas-engine/DeliRCanvas.ts): a drawn element and a placed
    # one look the same. `tests/bpmn/test_canvas_element_sizes.py` holds them together.
    task_width: float = 160
    task_height: float = 88
    event_size: float = 36
    gateway_size: float = 50
    document_width: float = 50
    document_height: float = 64
    annotation_width: float = 160
    annotation_height: float = 88
    # Vertical gap the visual validator requires between stacked nodes.
    min_node_gap: float = 48
    route_clearance: float = 12
    # A boundary event's label hangs under its host: this far below the host's
    # bottom edge, one step lower for each further event on the same host.
    boundary_label_gap: float = 58
    boundary_label_step: float = 52
    boundary_label_width: float = 140
    boundary_label_height: float = 44
    bend_cost: float = 24
    crossing_cost: float = 400


ENTERPRISE_POLICY = CanvasLayoutPolicy()


def boundary_label_area(host_center_x: float, host_bottom: float, index: int,
                        policy: CanvasLayoutPolicy = ENTERPRISE_POLICY) -> tuple[float, float, float, float]:
    """Where the label of a host's `index`-th boundary event hangs: x, y, width, height.

    One place for it: the labels are drawn there, and the layout keeps that
    room free.
    """
    return (
        host_center_x - policy.boundary_label_width / 2,
        host_bottom + policy.boundary_label_gap + index * policy.boundary_label_step,
        policy.boundary_label_width,
        policy.boundary_label_height,
    )


def local_name(element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def tag(name: str) -> str:
    return f"{{{BPMN}}}{name}"
