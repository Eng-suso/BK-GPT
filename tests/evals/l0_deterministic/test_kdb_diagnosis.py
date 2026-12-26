"""KD-M3: i due conti che dicono dove si perde il processo, su un caso fatto a mano."""

from __future__ import annotations

from itertools import pairwise

from backend.process_understanding import ProcessFlowEdge, ProcessStep, ProcessUnderstanding
from tests.evals.kdb.baselines import CURRENT
from tests.evals.kdb.diagnosis import lost_activities, order_kept, recognised
from tests.evals.kdb.engines import structure
from tests.evals.kdb.reading import read_model

TEXT = "The clerk checks the invoice and stamps the folder. Then the manager pays the supplier. The archive closes the case."
NAMES = {"a": "Check invoice", "b": "Stamp folder", "c": "Pay supplier", "d": "Close case", "e": "Weigh parcel"}


def _reference():
    order = list(NAMES)
    tasks = "".join(f'<task id="{key}" name="{name}"/>' for key, name in NAMES.items())
    flows = "".join(f'<sequenceFlow id="f{a}" sourceRef="{a}" targetRef="{b}"/>' for a, b in pairwise(order))
    return read_model(f'<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"><process id="P">{tasks}{flows}</process></definitions>')


def _plan(*arrows: tuple[str, str]) -> ProcessUnderstanding:
    return ProcessUnderstanding(
        title="Fatture",
        steps=[
            ProcessStep(id="s1", label="Controllare la fattura", source_evidence=["The clerk checks the invoice and stamps the folder"]),
            ProcessStep(id="s2", label="Pagare il fornitore", source_evidence=["Then the manager pays the supplier"]),
        ],
        flow_edges=[ProcessFlowEdge(id=f"f{n}", source_id=a, target_id=b, label="") for n, (a, b) in enumerate(arrows)],
    )


GLOSSARY = {"Controllare la fattura": "Check the invoice", "Pagare il fornitore": "Pay the supplier"}
SOURCES = [{"id": "t", "name": "t", "content": TEXT}]


def test_un_attivita_unita_non_e_un_attivita_mai_letta() -> None:
    plan, reference = _plan(), _reference()
    found = recognised(plan, reference, GLOSSARY)
    assert found == {"s1": "a", "s2": "c"}
    assert lost_activities(plan, reference, found, [TEXT]) == {
        "reference": 5, "recognised": 2, "merged": 1, "unread": 1, "other_words": 1,
    }


def test_l_ordine_detto_si_confronta_con_quello_vero() -> None:
    reference = _reference()
    for arrows, verdict in (((("s1", "s2"),), "right"), ((("s2", "s1"),), "reversed"), ((), "silent")):
        plan = _plan(*arrows)
        assert order_kept(plan, reference, recognised(plan, reference, GLOSSARY), SOURCES) == {verdict: 1}


def test_il_prodotto_di_oggi_disegna_il_piano_senza_cambiarlo() -> None:
    plan = _plan(("s1", "s2"))
    assert structure(plan, CURRENT) is plan


def test_due_ordini_opposti_senza_un_giro_non_ne_dicono_nessuno() -> None:
    plan, reference = _plan(("s1", "s2"), ("s2", "s1")), _reference()
    assert order_kept(plan, reference, recognised(plan, reference, GLOSSARY), SOURCES) == {"silent": 1}
