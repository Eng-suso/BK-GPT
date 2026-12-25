"""Il lavoro che passa direttamente da un'azienda all'altra si disegna, senza inventare niente.

Un modello che legge «il cliente compila la richiesta, la compagnia la controlla»
mette spesso i due in pool separati e li unisce con una freccia di sequenza. BPMN
2.0 non lo permette (7.6.1) e il disegno non usciva affatto: «Collegamento … con
estremi non validi nel processo». Era il caso di quasi meta' dei piani scritti
da un modello leggendo descrizioni pubbliche.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml
from backend.bpmn.canvas_layout import apply_enterprise_layout
from backend.process_understanding import ProcessUnderstanding
from backend.workspace_services.bpmn_canvas_edit import validate_bpmn_layout

NS = {"b": "http://www.omg.org/spec/BPMN/20100524/MODEL"}


def _plan(
    path: list[str], *, performers: dict[str, list[str]], pools: list[dict], lanes: list[dict] | None = None,
    messages: list[dict] | None = None, cut: tuple[tuple[str, str], ...] = (), **more,
) -> ProcessUnderstanding:
    """Un piano che dice tutti i suoi flussi: `s1`, `s2`… sono passaggi, gli altri eventi."""
    actors = sorted({actor for who in performers.values() for actor in who})
    return ProcessUnderstanding.model_validate({
        "title": "Rilascio di una tessera",
        "actors": [{"id": actor, "label": actor.title(), "kind": "role"} for actor in actors],
        "steps": [
            {"id": item, "label": f"Passaggio {item}", "actor_ids": performers.get(item, [])}
            for item in path if item[1:].isdigit()
        ],
        "events": [
            {"id": item, "label": item, "type": item.split("_")[0], "actor_ids": performers.get(item, [])}
            for item in path if not item[1:].isdigit()
        ],
        "flow_edges": [
            {"id": f"e_{source}_{target}", "source_id": source, "target_id": target, "label": ""}
            for source, target in zip(path, path[1:], strict=False) if (source, target) not in cut
        ],
        "bpmn_topology": {"pools": pools, "lanes": lanes or [], "message_flows": messages or []},
        **more,
    })


def _pool(key: str, *actors: str, external: bool = False, rendering: str = "expanded") -> dict:
    return {"id": key, "label": key.title(), "actor_ids": list(actors), "is_external": external, "rendering_intent": rendering}


def _compiled(plan: ProcessUnderstanding):
    return build_bpmn_semantic_model(process_id="p", process_name=plan.title, process=plan)


def _lane_of(model) -> dict[str, str]:
    names = {lane.id: lane.name for lane in model.lanes}
    return {node.id: names.get(node.laneId or "", "") for node in model.flowNodes}


def _drawn(model) -> ET.Element:
    """Il disegno finito, come lo riceve il canvas."""
    xml = apply_enterprise_layout(semantic_model_to_bpmn_xml(model))
    assert not validate_bpmn_layout(xml).get("issues")
    return ET.fromstring(xml)


THREAD = ["start_a", "s1", "s2", "s3", "end_a"]
BY_TURNS = {"start_a": ["cliente"], "s1": ["cliente"], "s2": ["sportello"], "s3": ["cliente"]}


def test_work_that_goes_back_and_forth_is_one_process_with_a_lane_each():
    model = _compiled(_plan(THREAD, performers=BY_TURNS, pools=[_pool("cliente", "cliente", external=True), _pool("compagnia", "sportello")]))

    drawing = _drawn(model)
    assert len(drawing.findall("b:process", NS)) == 1
    assert [(flow.sourceRef, flow.targetRef) for flow in model.sequenceFlows] == list(zip(THREAD, THREAD[1:], strict=False)), (
        "every told step in the told order, and nothing added"
    )
    lane = _lane_of(model)
    assert (lane["s1"], lane["s2"], lane["s3"]) == ("Cliente", "Compagnia", "Cliente")
    assert any("Cliente, Compagnia" in warning for warning in model.model_warnings), "the consultant is told"


def test_a_role_named_only_by_its_lane_works_in_the_pool_of_that_lane():
    """Il pool dell'azienda non elenca nessuno: chi ci lavora lo dicono le sue corsie."""
    model = _compiled(_plan(
        THREAD, performers=BY_TURNS,
        pools=[_pool("compagnia"), _pool("cliente", "cliente", external=True)],
        lanes=[{"id": "l1", "label": "Sportello", "pool_id": "compagnia", "actor_ids": ["sportello"]}],
    ))

    _drawn(model)
    lane = _lane_of(model)
    assert (lane["s1"], lane["s2"]) == ("Cliente", "Sportello")


TWO_PROCESSES = ["start_a", "s1", "end_a", "start_b", "s2", "s3", "end_b"]


def test_two_companies_that_only_exchange_messages_keep_their_own_process():
    """Inizi e fini non dicono di chi sono: stanno nel processo dei passi a cui sono uniti."""
    model = _compiled(_plan(
        TWO_PROCESSES, cut=(("end_a", "start_b"),),
        performers={"s1": ["cliente"], "s2": ["sportello"], "s3": ["sportello"]},
        pools=[_pool("cliente", "cliente", external=True), _pool("compagnia", "sportello")],
        messages=[{"id": "m1", "label": "Richiesta", "source_ref": "s1", "target_ref": "s2"}],
    ))

    drawing = _drawn(model)
    names = [{node.get("id") for node in process} & set(TWO_PROCESSES) for process in drawing.findall("b:process", NS)]
    assert sorted(map(sorted, names)) == [["end_a", "s1", "start_a"], ["end_b", "s2", "s3", "start_b"]]
    assert [(flow.sourceRef, flow.targetRef) for flow in model.messageFlows] == [("s1", "s2")]


def test_only_the_pools_the_work_passes_through_are_joined():
    model = _compiled(_plan(
        [*TWO_PROCESSES[:3], "start_b", "s2", "s3", "s4", "end_b"], cut=(("end_a", "start_b"),),
        performers={"s1": ["banca"], "s2": ["cliente"], "s3": ["sportello"], "s4": ["cliente"]},
        pools=[_pool("compagnia", "sportello"), _pool("cliente", "cliente", external=True), _pool("banca", "banca", external=True)],
        messages=[
            {"id": "m1", "label": "Conferma di pagamento", "source_ref": "s1", "target_ref": "s3"},
            {"id": "m2", "label": "Tessera", "source_ref": "s3", "target_ref": "s4"},
        ],
    ))

    assert len(_drawn(model).findall("b:process", NS)) == 2
    assert [flow.name for flow in model.messageFlows] == ["Conferma di pagamento"], (
        "between two lanes of one process a message cannot be drawn"
    )
    assert any("Tessera" in warning for warning in model.model_warnings), "and the consultant is told"


def test_an_exception_stays_with_the_step_it_interrupts():
    model = _compiled(_plan(
        TWO_PROCESSES, cut=(("end_a", "start_b"),),
        performers={"s1": ["cliente"], "s2": ["sportello"], "s3": ["sportello"]},
        pools=[_pool("compagnia", "sportello"), _pool("cliente", "cliente", external=True)],
        exceptions=[{"id": "x1", "label": "Documento scaduto", "attached_to_step_id": "s1"}],
    ))

    _drawn(model)
    process_of = {node.id: node.processId for node in model.flowNodes}
    assert process_of["x1"] == process_of["s1"] is not None


def test_the_work_of_a_closed_pool_is_drawn_where_the_flow_needs_it():
    """Un pool chiuso non mostra i suoi passi: quelli raccontati restano nel processo che li aspetta."""
    model = _compiled(_plan(
        THREAD, performers=BY_TURNS,
        pools=[_pool("compagnia", "sportello"), _pool("cliente", "cliente", external=True, rendering="black_box")],
    ))

    assert len(_drawn(model).findall("b:process", NS)) == 1
    assert {"s1", "s2", "s3"} <= {node.id for node in model.flowNodes}
