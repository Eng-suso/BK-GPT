"""ONB-1: che cosa passa fra due processi, dalle API su PostgreSQL, e che cosa si rifiuta."""

from __future__ import annotations

import pytest

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from tests.eventlog.test_eventlog_api import _tenant  # noqa: E402
from tests.workspace.test_macro_processes import client  # noqa: E402, F401
from tests.workspace.test_process_handoffs_api import Linked  # noqa: E402

FULL = {"what": "Conferma d'ordine\ncon la data promessa", "channel": "Email", "wait_minutes": 960,
        "incomplete_percent": 30, "note": "Manca spesso il codice articolo"}


class Described(Linked):
    def at(self, one: str, other: str) -> str:
        return f"/clients/{self.id}/handoff-contents/{one}/{other}"

    def contents(self) -> list[dict]:
        return self.call("get", f"/clients/{self.id}/handoff-contents")


@pytest.fixture
def linked(client) -> Described:  # noqa: F811
    return Described(client, _tenant())


def test_the_description_is_saved_replaced_and_removed(linked):
    at = linked.at(linked.buy, linked.store)
    assert linked.contents() == []
    saved = linked.call("put", at, FULL)
    assert {key: saved[key] for key in FULL} == FULL
    assert linked.contents() == [saved]
    # Un campo che non si manda torna sconosciuto, non resta quello di prima.
    linked.call("put", at, {"what": "Ordine"})
    [now] = linked.contents()
    assert (now["what"], now["channel"], now["wait_minutes"], now["incomplete_percent"]) == ("Ordine", "", None, None)
    linked.call("delete", at)
    linked.call("delete", at)
    assert linked.contents() == []


def test_each_direction_has_its_own_description(linked):
    linked.call("put", linked.at(linked.buy, linked.store), {"what": "Ordine"})
    linked.call("put", linked.at(linked.store, linked.buy), {"what": "Reso"})
    assert {(one["from_process_id"], one["what"]) for one in linked.contents()} == {
        (linked.buy, "Ordine"), (linked.store, "Reso")}


def test_taking_back_a_confirmation_keeps_the_description(linked):
    linked.say("confirmed")
    linked.call("put", linked.at(linked.buy, linked.store), FULL)
    linked.call("delete", linked.path(linked.buy, linked.store))
    assert [one["what"] for one in linked.contents()] == [FULL["what"]]


def test_an_archived_process_hides_it_and_a_restored_one_shows_it_again(linked):
    linked.call("put", linked.at(linked.buy, linked.store), FULL)
    linked.call("post", f"/processes/{linked.store}/archive", {})
    assert linked.contents() == []
    linked.call("post", f"/processes/{linked.store}/restore")
    assert len(linked.contents()) == 1


@pytest.mark.parametrize("change", [
    {"what": ""}, {"what": "   "}, {"what": "x" * 1001}, {"what": "a\x00b"}, {"what": None},
    {"channel": "x" * 121}, {"channel": "\x1b[31m"}, {"note": "x" * 1001}, {"note": "\x00"},
    {"wait_minutes": -1}, {"wait_minutes": 10**12}, {"wait_minutes": 1.5}, {"wait_minutes": "60"}, {"wait_minutes": True},
    {"incomplete_percent": -1}, {"incomplete_percent": 101}, {"incomplete_percent": "30"}, {"tenant_id": "altro"},
])
def test_a_wrong_value_is_refused_and_nothing_changes(linked, change):
    at = linked.at(linked.buy, linked.store)
    linked.call("put", at, FULL)
    before = linked.contents()
    assert linked.answer("put", at, {**FULL, **change}).status_code == 422
    assert linked.contents() == before


def test_the_limits_themselves_are_accepted(linked):
    edge = {"what": "x" * 1000, "channel": "y" * 120, "wait_minutes": 0, "incomplete_percent": 100, "note": ""}
    saved = linked.call("put", linked.at(linked.buy, linked.store), edge)
    assert {key: saved[key] for key in edge} == edge


def test_markup_and_sql_stay_text(linked):
    text = "<script>alert(1)</script>'; DROP TABLE workspace_processes; --"
    linked.call("put", linked.at(linked.buy, linked.store), {"what": text})
    assert linked.contents()[0]["what"] == text


def test_only_two_processes_of_this_company(linked, client):  # noqa: F811
    stranger = Linked(client, linked.headers)
    for one, other in ((linked.buy, linked.buy), (linked.buy, stranger.store), (linked.buy, "manca")):
        assert linked.answer("put", linked.at(one, other), FULL).status_code == 404
        assert linked.answer("delete", linked.at(one, other)).status_code == 404
    outsider = _tenant()
    linked.call("put", linked.at(linked.buy, linked.store), FULL)
    assert linked.answer("put", linked.at(linked.buy, linked.store), {"what": "Preso"}, outsider).status_code == 404
    assert linked.answer("get", f"/clients/{linked.id}/handoff-contents", headers=outsider).json() == []
    assert linked.contents()[0]["what"] == FULL["what"]
