"""Inizi e fini di un disegno: gli stessi che `processBoundaries.ts` usa per le frecce della mappa."""

import pytest

from backend.bpmn.boundaries import event_key, read_boundaries

XML = """<b:definitions xmlns:b="http://www.omg.org/spec/BPMN/20100524/MODEL"><b:process id="P">
<b:startEvent id="s" name=" Ordine  emesso "/><b:endEvent id="e" name="Merce ricevuta"/><b:endEvent id="n"/>
<b:subProcess id="f"><b:startEvent id="s2" name="Dentro"/><b:endEvent id="e2" name="Prosegue in «Pagamenti»"/></b:subProcess>
</b:process></b:definitions>"""


def test_only_the_events_of_the_process_are_its_boundaries():
    found = read_boundaries(XML)
    assert found is not None
    assert found.starts == {"ordine emesso": "Ordine  emesso"} and found.ends == {"merce ricevuta": "Merce ricevuta"}
    assert found.ends_inside == {"merce ricevuta", "prosegue in «pagamenti»"}


@pytest.mark.parametrize("xml", [None, "", "<non chiuso", "<vuoto/>"])
def test_a_drawing_that_cannot_be_read_says_nothing(xml):
    assert read_boundaries(xml) is None


def test_the_same_name_written_differently():
    assert event_key("Perche\u0301  NO") == event_key("perch\u00e9 no")


def test_a_drawing_with_entities_is_not_read():
    assert read_boundaries('<!DOCTYPE d [<!ENTITY x "y">]><d>&x;</d>') is None
