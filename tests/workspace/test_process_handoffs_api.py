"""F2 (ADR-002): i collegamenti fra processi si confermano, si rifiutano e restano, dalle API su PostgreSQL."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from backend import workspace_database as wd  # noqa: E402
from backend.security import acting_as  # noqa: E402
from backend.workspace_database.process_handoffs import save_split_handoffs  # noqa: E402
from backend.workspace_storage import workspace_connection  # noqa: E402
from tests.eventlog.test_eventlog_api import _tenant  # noqa: E402
from tests.workspace.test_macro_processes import Company, client  # noqa: E402, F401
from tests.workspace.test_process_split_api import Big, no_model  # noqa: E402, F401


def _flow(start: str, end: str) -> str:
    return f"""<b:definitions xmlns:b="http://www.omg.org/spec/BPMN/20100524/MODEL" id="D" targetNamespace="t">
  <b:process id="P"><b:startEvent id="s" name="{start}"/><b:userTask id="t" name="Lavora"/><b:endEvent id="e" name="{end}"/>
  <b:sequenceFlow id="f1" sourceRef="s" targetRef="t"/><b:sequenceFlow id="f2" sourceRef="t" targetRef="e"/></b:process></b:definitions>"""


class Linked(Company):
    """Due processi che si incontrano su «Ordine emesso»."""

    def __init__(self, client, headers) -> None:
        super().__init__(client, headers)
        self.tenant = headers["X-DeliR-Tenant-ID"]
        self.buy, self.store = self.process("Acquisti"), self.process("Magazzino")
        self.draw(self.buy, "Fabbisogno", "Ordine emesso")
        self.draw(self.store, "ordine  emesso", "Merce ricevuta")

    def draw(self, process_id: str, start: str, end: str) -> None:
        with acting_as(self.tenant):
            wd.update_bpmn_model(f"{process_id}-bpmn", _flow(start, end), change_summary="prova", source="manual")

    def path(self, one: str, other: str) -> str:
        return f"/clients/{self.id}/process-handoffs/{one}/{other}"

    def say(self, state: str) -> None:
        self.call("put", self.path(self.buy, self.store), {"state": state})

    def saved(self) -> list[tuple]:
        found = self.call("get", f"/clients/{self.id}/process-handoffs")
        return [(one["state"], one["origin"], one["missing_events"]) for one in found]


@pytest.fixture
def linked(client) -> Linked:  # noqa: F811
    return Linked(client, _tenant())


def test_a_decision_stays_and_can_be_taken_back(linked):
    assert linked.saved() == []
    linked.say("confirmed")
    assert linked.saved() == [("confirmed", "name", [])]
    linked.say("rejected")
    assert linked.saved() == [("rejected", "name", [])]
    linked.call("delete", linked.path(linked.buy, linked.store))
    linked.call("delete", linked.path(linked.buy, linked.store))
    assert linked.saved() == []


def test_removing_the_event_asks_again_and_putting_it_back_does_not(linked):
    linked.say("confirmed")
    linked.draw(linked.buy, "Fabbisogno", "Ordine annullato")
    assert linked.saved() == [("suggested", "name", ["Ordine emesso"])]
    linked.draw(linked.buy, "Fabbisogno", "Ordine emesso")
    assert linked.saved() == [("confirmed", "name", [])]
    linked.draw(linked.store, "Merce in arrivo", "Merce ricevuta")
    assert linked.saved() == [("suggested", "name", ["Ordine emesso"])]
    # Il consulente lo conferma lo stesso: da qui vale la sua parola, non l'evento.
    linked.say("confirmed")
    assert linked.saved() == [("confirmed", "name", [])]


def test_a_refusal_does_not_depend_on_the_drawing(linked):
    linked.say("rejected")
    linked.draw(linked.buy, "Fabbisogno", "Ordine annullato")
    assert linked.saved() == [("rejected", "name", [])]


def test_two_processes_without_a_common_event_are_linked_by_the_consultant(linked):
    linked.call("put", linked.path(linked.store, linked.buy), {"state": "confirmed"})
    assert linked.saved() == [("confirmed", "consultant", [])]


def test_a_link_back_to_an_earlier_process_is_a_return(linked):
    """Aggiunto a mano o no, un ritorno non cambia chi viene prima sulla mappa."""
    bills = linked.process("Fatture")
    linked.say("confirmed")
    linked.call("put", linked.path(linked.store, bills), {"state": "confirmed"})
    linked.call("put", linked.path(bills, linked.buy), {"state": "confirmed"})
    found = linked.call("get", f"/clients/{linked.id}/process-handoffs")
    assert {(one["from_process_id"], one["to_process_id"]): one["goes_back"] for one in found} == {
        (linked.buy, linked.store): False, (linked.store, bills): False, (bills, linked.buy): True,
    }


def test_an_archived_process_takes_its_links_out_of_sight(linked):
    linked.say("confirmed")
    linked.call("post", f"/processes/{linked.store}/archive", {})
    assert linked.saved() == []


def test_two_decisions_together_leave_one(linked):
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(linked.say, ["confirmed", "rejected"] * 3))
    assert len(linked.saved()) == 1


def test_only_two_processes_of_this_company_can_be_linked(linked, client):  # noqa: F811
    stranger = Linked(client, linked.headers)
    body = {"state": "confirmed"}
    for one, other in ((linked.buy, linked.buy), (linked.buy, stranger.store), (linked.buy, "manca")):
        assert linked.answer("put", linked.path(one, other), body).status_code == 404
    assert linked.answer("put", linked.path(linked.buy, linked.store), {"state": "suggested"}).status_code == 422
    outsider = _tenant()
    assert linked.answer("put", linked.path(linked.buy, linked.store), body, outsider).status_code == 404
    assert linked.answer("get", f"/clients/{linked.id}/process-handoffs", headers=outsider).json() == []


# --- la suddivisione ----------------------------------------------------------


def _pairs(company: Company) -> dict[tuple[str, str], str]:
    return {
        (one["from_process_id"], one["to_process_id"]): one["state"]
        for one in company.call("get", f"/clients/{company.id}/process-handoffs")
    }


def test_a_split_links_the_processes_it_makes(client):  # noqa: F811
    big = Big(client, _tenant())
    made = [one["process_id"] for one in big.decide()["decision"]["processes"]]
    found = _pairs(big)
    assert set(found.values()) == {"suggested"}
    assert set(zip(made, made[1:], strict=False)) <= set(found), "ogni processo passa il lavoro al successivo"
    # Chi torna a un processo di prima lo dice: la mappa non lo scambia per l'inizio del lavoro.
    back = {
        (one["from_process_id"], one["to_process_id"])
        for one in big.call("get", f"/clients/{big.id}/process-handoffs") if one["goes_back"]
    }
    assert back == {pair for pair in found if made.index(pair[1]) < made.index(pair[0])} != set()
    # Ripetere la scelta non aggiunge niente, e una decisione presa resta.
    first = next(iter(found))
    big.call("put", f"/clients/{big.id}/process-handoffs/{first[0]}/{first[1]}", {"state": "confirmed"})
    big.decide()
    assert _pairs(big) == {**found, first: "confirmed"}
    # Annullare riporta alla proposta: il collegamento non sparisce.
    big.call("delete", f"/clients/{big.id}/process-handoffs/{first[0]}/{first[1]}")
    assert _pairs(big) == found


def test_the_drawing_of_a_part_holds_the_confirmation(client):  # noqa: F811
    """La fine «Prosegue in ...» arriva nel disegno con le stesse parole: aprirlo non fa richiedere la conferma."""
    big = Big(client, _tenant())
    big.decide()
    # Anche le fini che nella vista d'insieme stanno dentro una fase.
    source = next(iter(_pairs(big)))[0]
    mine = [pair for pair in _pairs(big) if pair[0] == source]
    for _, target in mine:
        big.call("put", f"/clients/{big.id}/process-handoffs/{source}/{target}", {"state": "confirmed"})
    assert big.call("post", f"/processes/{source}/bpmn-draft")["status"] == "drafted"
    assert {_pairs(big)[pair] for pair in mine} == {"confirmed"}
    drawn = big.call("get", f"/bpmn-models/{source}-bpmn")["xml"]
    with acting_as(big.tenant):
        wd.update_bpmn_model(f"{source}-bpmn", drawn.replace("Prosegue in", "Finito per"), change_summary="x", source="manual")
    assert {_pairs(big)[pair] for pair in mine} == {"suggested"}


def test_renaming_a_part_keeps_the_confirmation(client):  # noqa: F811
    """La fine nel disegno gia' fatto dice ancora il nome di prima, quella nuova il nome di adesso."""
    big = Big(client, _tenant())
    made = [one["process_id"] for one in big.decide()["decision"]["processes"]]
    big.call("put", f"/clients/{big.id}/process-handoffs/{made[0]}/{made[1]}", {"state": "confirmed"})
    big.call("post", f"/processes/{made[0]}/bpmn-draft")
    proposal = big.split()["proposal"]
    big.decide(processes=[proposal[0], {**proposal[1], "name": "Ordine al fornitore"}, *proposal[2:]])
    assert _pairs(big)[made[0], made[1]] == "confirmed"
    big.call("post", f"/processes/{made[0]}/bpmn-draft")
    assert _pairs(big)[made[0], made[1]] == "confirmed"


def test_a_link_the_split_no_longer_makes_stays_only_while_decided(client):  # noqa: F811
    big = Big(client, _tenant())
    made = [one["process_id"] for one in big.decide()["decision"]["processes"]]
    big.call("put", f"/clients/{big.id}/process-handoffs/{made[0]}/{made[1]}", {"state": "rejected"})
    with acting_as(big.tenant), workspace_connection() as session:
        save_split_handoffs(session, made, [])
    assert _pairs(big) == {(made[0], made[1]): "rejected"}
    big.call("delete", f"/clients/{big.id}/process-handoffs/{made[0]}/{made[1]}")
    assert _pairs(big) == {}


def test_going_back_to_one_process_hides_the_links(client):  # noqa: F811
    big = Big(client, _tenant())
    big.decide()
    big.decide(choice="single", processes=[])
    assert _pairs(big) == {}
