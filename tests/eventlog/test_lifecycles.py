"""I cicli di vita di un log a oggetti: conti fatti a mano su due ordini, tre articoli e due pacchi."""

import json
import random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient

from backend.eventlog import questions
from backend.eventlog.balance import discover_balanced
from backend.eventlog.lifecycles import draw_lifecycle, lifecycles, seen_from
from backend.eventlog.mapping import ColumnMapping, apply_mapping
from backend.eventlog.objects import UnknownObjectType
from backend.eventlog.readers import read_table
from backend.eventlog.workbench import Prepared
from scripts.ocel_reference import Event, Object, count
from tests.eventlog.test_eventlog_api import _process, _tenant, _upload

EVENTS = (
    ("Ordina", "O1 A1 A2"), ("Ordina", "O2 A3"), ("Preleva", "A1"), ("Preleva", "A2"), ("Preleva", "A3"),
    # Un pacco con articoli di due ordini.
    ("Spedisci", "P1 A1 A3"), ("Spedisci", "P2 A2"), ("Paga", "O1"), ("Paga", "O2"),
)
KINDS = {"O": "Ordine", "A": "Articolo", "P": "Pacco"}


def order_log(times: int = 1) -> bytes:
    """Lo stesso giro ripetuto ``times`` volte con oggetti nuovi, e un reclamo che nessun evento tocca."""
    ids = {f"{code}-{n}": KINDS[code[0]] for n in range(times) for _, codes in EVENTS for code in codes.split()}
    return json.dumps({
        "eventTypes": [{"name": name, "attributes": []} for name in dict.fromkeys(name for name, _ in EVENTS)],
        "objectTypes": [
            {"name": "Ordine", "attributes": [{"name": "Valore", "type": "float"}]},
            *({"name": kind, "attributes": []} for kind in ("Articolo", "Pacco", "Reclamo")),
        ],
        "objects": [
            {"id": code, "type": kind, "relationships": [],
             "attributes": [{"name": "Valore", "time": "1970-01-01T00:00:00Z", "value": 10}] if kind == "Ordine" else []}
            for code, kind in {**ids, "R-0": "Reclamo"}.items()
        ],
        "events": [
            {"id": f"e{n}-{at}", "type": name, "time": f"2026-{1 + n % 12:02d}-{1 + n // 12 % 28:02d}T{8 + at:02d}:00:00Z", "attributes": [],
             "relationships": [{"objectId": f"{code}-{n}", "qualifier": ""} for code in codes.split()]}
            for n in range(times) for at, (name, codes) in enumerate(EVENTS)
        ],
    }).encode()


def _mapping(case="Ordine", **more):
    return ColumnMapping(**{"case_id": (case,), "activity": ("ocel:activity",), "timestamp": "ocel:timestamp", **more})


def _prepared(content, mapping, name="ordini.json"):
    table = read_table(name, content)
    return Prepared(table, mapping, *apply_mapping(table, mapping))


def _touches(found):
    return {one.name: (one.events, one.together, {t.object_type: (t.events, t.several, t.most) for t in one.touches}) for one in found.activities}


def test_every_object_type_has_its_own_story_and_shared_activities_say_with_whom():
    found = lifecycles(_prepared(order_log(), _mapping()))
    assert [(one.name, one.is_case, one.objects, one.events, one.activities) for one in found.types] == [
        ("Ordine", True, 2, 4, 2), ("Articolo", False, 3, 7, 3), ("Pacco", False, 2, 2, 1),
    ]
    assert _touches(found) == {
        "Ordina": (2, 2, {"Ordine": (2, 0, 1), "Articolo": (2, 1, 2)}),
        "Preleva": (3, 0, {"Articolo": (3, 0, 1)}),
        "Spedisci": (2, 2, {"Articolo": (2, 1, 2), "Pacco": (2, 0, 1)}),
        "Paga": (2, 0, {"Ordine": (2, 0, 1)}),
    }


def test_the_counts_do_not_depend_on_the_type_chosen_as_case():
    seen = [lifecycles(_prepared(order_log(), _mapping(case))) for case in ("Ordine", "Articolo", "Pacco")]
    assert _touches(seen[0]) == _touches(seen[1]) == _touches(seen[2])
    assert [one.types[0].name for one in seen] == ["Ordine", "Articolo", "Pacco"]


@pytest.mark.parametrize("kind", ["Ordine", "Articolo", "Pacco"])
def test_a_lifecycle_is_the_log_opened_from_that_type(kind):
    opened = _prepared(order_log(4), _mapping(kind))
    whole = questions.split_groups(opened, column=None, detail="balanced").groups[0]
    drawn = draw_lifecycle(_prepared(order_log(4), _mapping()), object_type=kind, detail="balanced")
    assert drawn.objects == whole.cases
    assert {step.activity for step in drawn.steps} == set(whole.sketch.steps) == set(drawn.drawing.elements)
    assert drawn == draw_lifecycle(opened, object_type=kind, detail="balanced")


def test_the_steps_are_listed_in_the_order_they_happen():
    drawn = draw_lifecycle(_prepared(order_log(4), _mapping()), object_type="Articolo", detail="balanced")
    assert [step.activity for step in drawn.steps] == ["Ordina", "Preleva", "Spedisci"]


@pytest.mark.parametrize("seed", range(12))
def test_sync_copies_and_mixed_objects_match_the_independent_count(seed):
    """``scripts/ocel_reference.py`` conta sul file, senza passare dal motore."""
    chance = random.Random(seed)
    data = json.loads(order_log(3))
    codes = [one["id"] for one in data["objects"] if one["type"] != "Reclamo"]
    for event in data["events"]:
        event["type"] = chance.choice(["Ordina", "Preleva"])
        event["relationships"] = [{"objectId": code, "qualifier": ""} for code in chance.sample(codes, chance.randint(1, 5))]
    kind = {one["id"]: one["type"] for one in data["objects"]}
    known = count(
        [Object(one["id"], one["type"], 0, 0, []) for one in data["objects"]],
        [Event(one["id"], one["type"], [(link["objectId"], "") for link in one["relationships"]]) for one in data["events"]],
    )
    case = next(iter({kind[link["objectId"]] for link in data["events"][0]["relationships"]}))
    found = lifecycles(_prepared(json.dumps(data).encode(), _mapping(case)))
    for one in found.types:
        theirs = known["as_one_case"][one.name]
        assert one.events == len(data["events"]) - theirs["left_out"]
        assert one.mixed == theirs["mixed_cases"]
        assert sum(t.several for a in found.activities for t in a.touches if t.object_type == one.name) == theirs["copied"]
    assert any(one.mixed for one in found.types)
    together = [len({kind[link["objectId"]] for link in event["relationships"]}) > 1 for event in data["events"]]
    assert sum(one.together for one in found.activities) == sum(together)


def test_a_type_without_events_or_unknown_is_not_drawn():
    prepared = _prepared(order_log(), _mapping())
    with pytest.raises(ValueError, match="Nessun evento"):
        draw_lifecycle(prepared, object_type="Reclamo", detail="balanced")
    with pytest.raises(UnknownObjectType):
        draw_lifecycle(prepared, object_type="Fattura", detail="balanced")


def test_attributes_follow_the_object_they_describe():
    prepared = _prepared(order_log(), _mapping(case_attributes=({"column": "Ordine · Valore", "name": "Valore", "type": "number"},)))
    view = seen_from(prepared.mapping, prepared.table, "Pacco")
    assert (view.case_attributes, [one.name for one in view.event_attributes]) == ((), ["Valore"])
    assert seen_from(view, prepared.table, "Ordine").case_attributes == prepared.mapping.case_attributes


ROWS = (
    b"ordine;attivita;fine;fattura;Mio fornitore\n"
    b"1;Crea;2026-01-01T08:00;;F1\n1;Fattura;2026-01-02T08:00;A;F1\n1;Fattura;2026-01-03T08:00;B;F1\n2;Crea;2026-01-04T08:00;;F1\n"
)
COLUMNS = {
    "case_id": ["ordine"], "activity": ["attivita"], "end": "fine",
    "objects": [{"name": "Fattura", "column": "fattura"}, {"name": "Fornitore", "column": "Mio fornitore"}],
}


def test_the_objects_a_consultant_points_at_in_a_table_have_lifecycles_too():
    prepared = _prepared(ROWS, ColumnMapping.model_validate(COLUMNS), "log.csv")
    found = lifecycles(prepared)
    assert [(one.name, one.objects, one.events) for one in found.types] == [("ordine", 2, 4), ("Fattura", 2, 2), ("Fornitore", 1, 4)]
    assert _touches(found)["Fattura"] == (2, 2, {"ordine": (2, 0, 1), "Fattura": (2, 0, 1), "Fornitore": (2, 0, 1)})
    view = seen_from(prepared.mapping, prepared.table, "Fornitore")
    assert view.case_id == ("Mio fornitore",)
    assert [one.name for one in view.objects] == ["ordine", "Fattura"]
    # Il mapping ottenuto e' uno che il consulente potrebbe salvare.
    assert ColumnMapping.model_validate(view.model_dump()) == view


def test_a_case_made_of_two_columns_is_still_a_lifecycle():
    prepared = _prepared(ROWS, ColumnMapping.model_validate({**COLUMNS, "case_id": ["ordine", "attivita"]}), "log.csv")
    assert [one.name for one in lifecycles(prepared).types] == ["ordine · attivita", "Fattura", "Fornitore"]


def test_cases_with_thousands_of_steps_are_drawn_in_a_bounded_time(monkeypatch):
    tried = Counter()
    monkeypatch.setattr("backend.eventlog.balance._TOUCH_UP_EVENTS", 40_000)
    monkeypatch.setattr("backend.eventlog.balance.touch_ups", lambda block: _counted(block, tried))
    long = Counter({tuple("abc" * 300 + "d" * n): 1 for n in range(1, 21)})
    assert discover_balanced(long).steps()
    # 20 casi da 900 passi: due ritocchi bastano a rileggere 36.000 eventi.
    assert tried.total() <= 4


def _counted(block, tried):
    from backend.eventlog.touch_up import touch_ups

    for one in touch_ups(block):
        tried["ritocchi"] += 1
        yield one


# --------------------------------------------------------------------------- #
# API, con il database
# --------------------------------------------------------------------------- #


@pytest.fixture(scope="module")
def client():
    from backend.app import app

    with TestClient(app) as test_client:
        yield test_client


def _mapped(client, headers):
    process_id = _process(client, headers)
    log_id = _upload(client, headers, process_id, order_log(6), name="ordini.json").json()["id"]
    answer = client.post(
        f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": _mapping().model_dump(mode="json")}, headers=headers
    )
    assert answer.status_code == 200, answer.text
    return log_id


def _get(client, headers, log_id, path="", **params):
    return client.get(f"/v1/workspace/event-logs/{log_id}/lifecycles{path}", params=params, headers=headers)


def _create(client, headers, log_id, **body):
    return client.post(f"/v1/workspace/event-logs/{log_id}/processes", json=body, headers=headers)


def test_a_lifecycle_is_shown_and_becomes_a_process_seen_from_its_objects(client):
    headers = _tenant()
    log_id = _mapped(client, headers)
    before = _get(client, headers, log_id).json()
    assert [(one["name"], one["objects"], one["processes"]) for one in before["types"]] == [
        ("Ordine", 12, []), ("Articolo", 18, []), ("Pacco", 12, []),
    ]
    drawing = _get(client, headers, log_id, "/drawing", object_type="Articolo").json()
    assert drawing["objects"] == 18 and [step["activity"] for step in drawing["steps"]] == ["Ordina", "Preleva", "Spedisci"]
    assert all(step["element_id"] in drawing["bpmn_xml"] for step in drawing["steps"])

    made = _create(client, headers, log_id, name="Ciclo articolo", object_type="Articolo")
    assert made.status_code == 201, made.text
    process, log = made.json()["process"], made.json()["event_log"]
    assert log["mapping"]["case_id"] == ["Articolo"]
    analysis = client.get(f"/v1/workspace/event-logs/{log['id']}/analysis", headers=headers).json()
    assert analysis["quality"]["cases"] == 18
    assert all(match["element_id"] for match in analysis["activities"]["matches"])
    fit = client.get(f"/v1/workspace/event-logs/{log['id']}/conformance", headers=headers).json()
    assert fit["fitting_cases"] == fit["cases"] == 18

    after = _get(client, headers, log_id).json()
    assert [one["processes"] for one in after["types"]] == [[], [process], []]
    # Chi ripete la richiesta ritrova lo stesso processo.
    assert _create(client, headers, log_id, name="Altro nome", object_type="Articolo").json()["process"] == process


def test_the_lifecycle_of_the_case_is_the_drawing_of_every_case(client):
    headers = _tenant()
    log_id = _mapped(client, headers)
    whole = _create(client, headers, log_id, name="Tutti").json()["process"]
    assert _create(client, headers, log_id, name="Ordine", object_type="Ordine").json()["process"] == whole
    assert _get(client, headers, log_id).json()["types"][0]["processes"] == [whole]


def test_a_process_stays_with_its_object_when_the_case_changes(client):
    headers = _tenant()
    log_id = _mapped(client, headers)
    made = _create(client, headers, log_id, name="Ordini", object_type="Ordine").json()["process"]
    again = client.post(
        f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": _mapping("Articolo").model_dump(mode="json")}, headers=headers,
    )
    assert again.status_code == 200, again.text
    assert {one["name"]: one["processes"] for one in _get(client, headers, log_id).json()["types"]} == {"Articolo": [], "Ordine": [made], "Pacco": []}


def test_several_consultants_at_once_get_one_process_per_lifecycle(client):
    headers = _tenant()
    log_id = _mapped(client, headers)
    asked = ["Articolo", "Pacco", "Ordine"] * 3
    with ThreadPoolExecutor(len(asked)) as pool:
        made = list(pool.map(lambda kind: _create(client, headers, log_id, name=kind, object_type=kind), asked))
        seen = list(pool.map(lambda _: _get(client, headers, log_id).json(), range(4)))
    assert {one.status_code for one in made} == {201}
    assert len({one.json()["process"]["id"] for one in made}) == 3
    assert all(one == seen[0] for one in seen)


def test_wrong_requests_say_why(client):
    headers = _tenant()
    log_id = _mapped(client, headers)
    assert _get(client, headers, log_id, "/drawing", object_type="Fattura").status_code == 422
    assert _get(client, headers, log_id, "/drawing", object_type="Reclamo").status_code == 409
    assert _create(client, headers, log_id, name="x", object_type="Fattura").status_code == 422
    assert _create(client, headers, log_id, name="x", object_type="Pacco", column="Ordine", value="O1").status_code == 422
    # Un'altra azienda non vede niente.
    stranger = _tenant()
    assert _get(client, stranger, log_id).status_code == 404
    assert _get(client, stranger, log_id, "/drawing", object_type="Ordine").status_code == 404
    assert _create(client, stranger, log_id, name="x", object_type="Ordine").status_code == 404


def test_hostile_names_stay_text_in_the_drawing_and_in_the_new_process(client):
    headers = _tenant()
    kind, step = '<script>alert("1")</script> & \'x\'', ']]><task id="falso"/> "Ordina" & co'
    content = order_log(6).decode().replace('"Articolo"', json.dumps(kind)).replace('"Ordina"', json.dumps(step)).encode()
    log_id = _upload(client, headers, _process(client, headers), content, name="ordini.json").json()["id"]
    client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": _mapping().model_dump(mode="json")}, headers=headers)
    drawing = _get(client, headers, log_id, "/drawing", object_type=kind).json()
    names = {node.get("name") for node in ElementTree.fromstring(drawing["bpmn_xml"]).iter()}
    assert step in names and "falso" not in {node.get("id") for node in ElementTree.fromstring(drawing["bpmn_xml"]).iter()}
    made = _create(client, headers, log_id, name="Prova", object_type=kind)
    assert made.status_code == 201, made.text
    assert made.json()["event_log"]["origin"]["object_type"] == kind
