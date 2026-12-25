"""Il modello a oggetti dall'API: account veri, Postgres vero, nessuna spesa (OC-M4)."""

from __future__ import annotations

import csv
import io
import json
import random
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from backend.concepts import reading
from backend.concepts.facts import Fact
from backend.db import canonical_session
from backend.eventlog import workbench
from backend.memory import scope
from backend.memory.knowledge_graph import canonical
from backend.security import acting_as
from backend.settings import settings
from tests.server.test_account_isolation import Person, api, signing_key  # noqa: F401 - fixture

pytestmark = pytest.mark.skipif(
    not (settings.workspace_database_url and settings.canonical_database_url),
    reason="servono WORKSPACE_DATABASE_URL e CANONICAL_DATABASE_URL",
)

W = "/v1/workspace"
SENTENCES = [
    "Un ordine può avere più consegne", "Una fattura per ordine, una sola",
    "Il responsabile approva l'ordine", "Non si paga una fattura senza la consegna registrata",
]
FACTS = {
    0: [{"kind": "link", "object": "ordine", "name": "consegna", "quantity": "many"}],
    1: [{"kind": "link", "object": "ordine", "name": "fattura", "quantity": "one"}],
    2: [{"kind": "role", "object": "ordine", "name": "responsabile", "detail": "approva"}],
    3: [{"kind": "rule", "object": "fattura"}],
}


def ok(response):
    assert response.status_code < 300, f"{response.request.url}: {response.status_code} {response.text[:400]}"
    return response.json() if response.content else None


class Project:
    def __init__(self, person: Person, name: str = "Acquisti") -> None:
        self.person = person
        self.client_id = ok(person.post(f"{W}/clients", json={"name": f"Officina {uuid.uuid4().hex[:6]}"}))["id"]
        self.id = ok(person.post(f"{W}/projects", json={"client_id": self.client_id, "name": name}))["id"]
        self.url = f"{W}/projects/{self.id}/object-model"

    def model(self) -> dict:
        return ok(self.person.get(self.url))

    def names(self) -> list[str]:
        return sorted(one["name"] for one in self.model()["objects"])

    def side(self, one: str, other: str) -> dict:
        model = self.model()
        names = {item["key"]: item["name"] for item in model["objects"]}
        return next(s for pair in model["links"] for s in pair if (names[s["object"]], names[s["other"]]) == (one, other))

    def decide(self, fact: dict, *, accepted: bool = True, replaces: str | None = None, adds: bool = False):
        return self.person.post(f"{self.url}/decisions", json={"fact": fact, "accepted": accepted, "replaces": replaces, "adds": adds})

    def told(self, sentences: list[str], *, source: str = "Intervista.docx", workspace_source_id: str | None = None) -> None:
        """Le affermazioni come le scrive il worker delle fonti."""
        with acting_as(self.person.tenant):
            ids = scope.resolve(self.id)
            canonical.write_source_claims(
                consultant_id=ids.consultant_id, client_id=ids.client_id, project_id=ids.project_id,
                workspace_source_id=workspace_source_id or str(uuid.uuid4()), title=source, content_hash=uuid.uuid4().hex,
                segments=[canonical.SourceSegment(n, f"§{n}", {}) for n in range(len(sentences))],
                claims=[canonical.SourceClaim(n, one, n, one, True) for n, one in enumerate(sentences)],
            )

    def events(self, rows: list[dict[str, str]], objects: list[tuple[str, str]], case: str = "Ordine") -> str:
        process = ok(self.person.post(f"{W}/projects/{self.id}/processes", json={"name": "Ciclo passivo"}))["id"]
        out = io.StringIO()
        writer = csv.DictWriter(out, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
        log = ok(self.person.post(f"{W}/processes/{process}/event-logs", files={"file": ("ordini.csv", out.getvalue().encode(), "text/csv")}))["id"]
        ok(self.person.post(f"{W}/event-logs/{log}/mapping", json={"mapping": {
            "case_id": [case], "activity": ["Attivita"], "end": "Fine",
            "objects": [{"name": name, "column": column} for name, column in objects],
        }}))
        return log


@pytest.fixture()
def anna(api, signing_key) -> Project:  # noqa: F811
    return Project(Person(api, signing_key[0]))


@pytest.fixture()
def model_reads(monkeypatch):
    """Il modello finto risponde con i fatti di ogni frase; tiene il conto delle frasi che gli arrivano."""
    asked: list[str] = []

    def read(_project_id, statements):
        asked.extend(one.text for one in statements)
        return {one.id: tuple(Fact.model_validate(f) for f in FACTS.get(SENTENCES.index(one.text), [])) if one.text in SENTENCES else ()
                for one in statements}

    monkeypatch.setattr(reading, "read", read)
    return asked


def test_from_the_source_to_the_concept_and_back_to_its_sentence(anna, model_reads):
    anna.told(SENTENCES)
    empty = anna.model()
    assert (empty["objects"], empty["links"], empty["unread"]) == ([], [], 4)
    assert ok(anna.person.post(f"{anna.url}/read")) == {"read": 4, "unread": 0}
    model = anna.model()
    assert [one["name"] for one in model["objects"]] == ["ordine", "fattura", "consegna"]
    sentences = {one["id"]: one for one in model["statements"]}
    declared = anna.side("ordine", "fattura")
    assert declared["quantity"] == "one" and declared["decision_id"] is None
    proof = sentences[declared["stated"][0]["statement_id"]]
    assert (proof["text"], proof["quote_verified"], proof["source"]) == (SENTENCES[1], True, "Intervista.docx")
    rule = next(item for one in model["objects"] for item in one["items"] if item["kind"] == "rule")
    assert rule["detail"] == SENTENCES[3]
    # Riletto non costa niente: le frasi gia' lette non tornano al modello.
    assert ok(anna.person.post(f"{anna.url}/read")) == {"read": 0, "unread": 0}
    assert model_reads == SENTENCES


def test_a_source_read_again_takes_its_facts_away_and_leaves_the_choices(anna, model_reads):
    source = str(uuid.uuid4())
    anna.told(SENTENCES[:2], workspace_source_id=source)
    ok(anna.person.post(f"{anna.url}/read"))
    ok(anna.decide({"kind": "link", "object": "ordine", "name": "fattura", "quantity": "many"}))
    anna.told(SENTENCES[2:3], workspace_source_id=source)
    ok(anna.person.post(f"{anna.url}/read"))
    # La frase sulle consegne non c'e' piu', la scelta del consulente si'.
    assert anna.names() == ["fattura", "ordine"]
    assert anna.side("ordine", "fattura")["quantity"] == "many" and anna.side("ordine", "fattura")["stated"] == []


def test_without_the_model_key_the_model_is_written_by_hand(anna):
    anna.told(SENTENCES)
    refused = anna.person.post(f"{anna.url}/read")
    assert refused.status_code == 503 and "a mano" in refused.text
    assert anna.model()["unread"] == 4
    ok(anna.decide({"kind": "link", "object": "ordine", "name": "consegna", "quantity": "at_least_one"}))
    assert anna.side("ordine", "consegna")["quantity"] == "at_least_one"


def test_without_the_knowledge_database_the_page_says_why(anna, monkeypatch):
    monkeypatch.setattr(settings, "canonical_database_url", None)
    for answer in (anna.person.get(anna.url), anna.person.get(f"{anna.url}/comparison"), anna.decide({"kind": "object", "object": "ordine"})):
        assert answer.status_code == 503 and "non configurato" in answer.text


def test_a_choice_can_be_changed_undone_and_removed(anna, model_reads):
    anna.told(SENTENCES)
    ok(anna.person.post(f"{anna.url}/read"))
    fact = {"kind": "link", "object": "ordine", "name": "fattura", "quantity": "many"}
    ok(anna.decide(fact))
    first = anna.side("ordine", "fattura")["decision_id"]
    ok(anna.decide({**fact, "quantity": "at_most_one"}, replaces=first))
    second = anna.side("ordine", "fattura")
    assert second["quantity"] == "at_most_one" and second["decision_id"] != first
    ok(anna.person.delete(f"{anna.url}/decisions/{second['decision_id']}"))
    assert anna.side("ordine", "fattura")["quantity"] == "one"
    assert anna.person.delete(f"{anna.url}/decisions/{second['decision_id']}").status_code == 404
    assert anna.person.delete(f"{anna.url}/decisions/non-un-id").status_code == 404
    ok(anna.decide({"kind": "object", "object": "consegna"}, accepted=False))
    assert anna.names() == ["fattura", "ordine"]
    removed = anna.model()["removed"]
    assert [(one["fact"]["kind"], one["fact"]["object"]) for one in removed] == [("object", "consegna")]
    ok(anna.person.delete(f"{anna.url}/decisions/{removed[0]['decision_id']}"))
    assert anna.names() == ["consegna", "fattura", "ordine"]


def test_a_name_can_be_corrected_more_than_once(anna):
    ok(anna.decide({"kind": "object", "object": "ordini"}))
    for name in ("Ordine", "ORDINE", "Ordine cliente", "Ordine"):
        shown = anna.model()["objects"][0]
        ok(anna.decide({"kind": "same", "object": shown["name"], "name": name}, replaces=shown["name_decision_id"]))
        assert anna.names() == [name]
    assert anna.decide({"kind": "same", "object": "Ordine", "name": "Altro"}).status_code == 409


def test_after_joining_two_names_a_choice_can_still_change(anna):
    for name in ("fattura", "invoice"):
        ok(anna.decide({"kind": "link", "object": "ordine", "name": name, "quantity": "many"}))
    ok(anna.decide({"kind": "same", "object": "invoice", "name": "fattura"}))
    seen = anna.side("ordine", "fattura")["decision_id"]
    ok(anna.decide({"kind": "link", "object": "ordine", "name": "fattura", "quantity": "one"}, replaces=seen))
    assert anna.side("ordine", "fattura")["quantity"] == "one"


def test_what_was_removed_can_be_added_again_by_hand(anna):
    ok(anna.decide({"kind": "link", "object": "ordine", "name": "fornitore"}, adds=True))
    ok(anna.decide({"kind": "object", "object": "fornitore"}, accepted=False))
    assert anna.model()["links"] == []
    ok(anna.decide({"kind": "link", "object": "consegna", "name": "fornitore"}, adds=True))
    model = anna.model()
    assert model["removed"] == [] and len(model["links"]) == 2
    again = anna.decide({"kind": "link", "object": "consegna", "name": "fornitore", "quantity": "one"}, adds=True)
    assert again.status_code == 409 and "già presente" in again.text


@pytest.mark.parametrize("fact", [{"kind": "same", "object": "a1", "name": "b2"}, {"kind": "in_data", "object": "ordine", "name": "Order"}])
def test_a_name_or_a_match_is_undone_not_refused(anna, fact):
    assert anna.decide(fact, accepted=False).status_code == 422


def test_what_was_removed_is_not_quoted_as_knowledge_and_the_history_stays(anna):
    ok(anna.decide({"kind": "object", "object": "lotto"}, accepted=False))
    ok(anna.decide({"kind": "object", "object": "ordine"}))
    with acting_as(anna.person.tenant):
        ids = scope.resolve(anna.id)
        with canonical_session(ids.consultant_id, ids.client_id) as session:
            rows = session.execute(text(
                "SELECT statement, status, claim_status, created_by FROM kg_claim WHERE client_id = :c ORDER BY created_at"),
                {"c": ids.client_id}).all()
    assert [tuple(row) for row in rows] == [
        ("lotto è un oggetto di lavoro.", "rejected", "unsupported", "consultant"),
        ("ordine è un oggetto di lavoro.", "active", "confirmed", "consultant"),
    ]


def test_names_of_the_client_never_reach_the_graph_queue(anna):
    ok(anna.decide({"kind": "link", "object": "Zaffiro Spa", "name": "commessa", "quantity": "many"}))
    with acting_as(anna.person.tenant):
        ids = scope.resolve(anna.id)
        with canonical_session(ids.consultant_id, ids.client_id) as session:
            definition = session.execute(text("SELECT count(*) FROM kg_claim WHERE client_id = :c AND concepts IS NOT NULL"), {"c": ids.client_id})
            assert definition.scalar_one() == 1
    import psycopg

    with psycopg.connect(settings.canonical_migrator_url.replace("+psycopg", "")) as admin:
        queued = admin.execute("SELECT payload::text FROM graph_outbox WHERE client_id = %s", (ids.client_id,)).fetchall()
    assert queued and not any("Zaffiro" in row[0] or "commessa" in row[0] for row in queued)


# --------------------------------------------------------------------------- #
# Con i dati
# --------------------------------------------------------------------------- #


def rows_with_truth(seed: int = 7, orders: int = 60) -> tuple[list[dict[str, str]], dict[str, list[str]]]:
    """Ordini con 0, 1 o 2 fatture. La verita' si scrive mentre si generano, senza passare dal motore."""
    random_ = random.Random(seed)
    rows, truth, invoice = [], {"none": [], "several": []}, 0
    for number in range(orders):
        order, count = f"ORD-{number:03}", random_.choice([0, 1, 1, 1, 1, 2])
        rows.append({"Ordine": order, "Attivita": "Crea ordine", "Fine": f"2026-03-{number % 28 + 1:02}T08:00:00", "Fattura": ""})
        for _ in range(count):
            invoice += 1
            for step, hour in (("Registra fattura", 10), ("Paga fattura", 15)):
                rows.append({"Ordine": order, "Attivita": step, "Fine": f"2026-03-{number % 28 + 1:02}T{hour + invoice % 3}:00:00",
                             "Fattura": f"FT-{invoice:03}"})
        if count == 0:
            truth["none"].append(order)
        elif count > 1:
            truth["several"].append(order)
    return rows, truth


def test_the_interviews_come_first_and_the_data_check_them_later(anna, model_reads):
    anna.told(SENTENCES)
    ok(anna.person.post(f"{anna.url}/read"))
    ok(anna.decide({"kind": "link", "object": "fattura", "name": "ordine", "quantity": "one"}))
    before = anna.model()
    assert ok(anna.person.get(f"{anna.url}/comparison")) == {"logs": []}
    # Senza dati nessun conteggio e nessun codice, in nessun punto della risposta.
    assert not {"objects", "examples", "broken"} & set(json.dumps(before["links"]).replace('"', " ").split())
    rows, truth = rows_with_truth()
    anna.events(rows, [("Fattura", "Fattura")])
    assert anna.model() == before
    [log] = ok(anna.person.get(f"{anna.url}/comparison"))["logs"]
    assert {one["key"]: one["type"] for one in log["matches"]}.keys() == {one["key"] for one in before["objects"] if one["name"] in ("ordine", "fattura")}
    names = {one["key"]: one["name"] for one in before["objects"]}
    checks = {(names[one["object"]], names[one["other"]]): one for one in log["checks"]}
    invoices = checks["ordine", "fattura"]
    assert (invoices["finding"], invoices["objects"]) == ("broken", 60)
    assert (invoices["without"], invoices["several"]) == (len(truth["none"]), len(truth["several"]))
    assert invoices["broken"] == len(truth["none"]) + len(truth["several"])
    assert set(invoices["examples"]) <= {*truth["none"], *truth["several"]}
    assert checks["fattura", "ordine"]["finding"] == "holds"


def test_the_consultant_says_which_data_type_is_the_object(anna):
    ok(anna.decide({"kind": "link", "object": "commessa", "name": "documento contabile", "quantity": "at_most_one"}))
    rows, truth = rows_with_truth()
    anna.events(rows, [("Fattura", "Fattura")])
    [log] = ok(anna.person.get(f"{anna.url}/comparison"))["logs"]
    assert log["checks"] == [] and sorted(one["type"] for one in log["undeclared"]) == ["Fattura", "Ordine"]
    ok(anna.decide({"kind": "in_data", "object": "commessa", "name": "Ordine"}))
    ok(anna.decide({"kind": "in_data", "object": "documento contabile", "name": "Fattura"}))
    [log] = ok(anna.person.get(f"{anna.url}/comparison"))["logs"]
    [check] = [one for one in log["checks"] if one["finding"] == "broken"]
    assert check["broken"] == len(truth["several"]) and log["undeclared"] == []


def test_a_log_is_counted_once_and_one_too_big_does_not_hide_the_page(anna, monkeypatch):
    ok(anna.decide({"kind": "link", "object": "ordine", "name": "fattura", "quantity": "one"}))
    rows, _ = rows_with_truth()
    anna.events([{**row, "Fattura": row["Fattura"] and f"{uuid.uuid4().hex[:4]}{row['Fattura']}"} for row in rows], [("Fattura", "Fattura")])
    run, asked = workbench.run, []

    def lost(*args, **kwargs):
        raise workbench.WorkbenchLost

    def counted(*args, **kwargs):
        asked.append(args)
        return run(*args, **kwargs)

    monkeypatch.setattr(workbench, "run", lost)
    [log] = ok(anna.person.get(f"{anna.url}/comparison"))["logs"]
    assert "troppo grande" in log["unreadable"] and log["checks"] == []
    monkeypatch.setattr(workbench, "run", counted)
    first = ok(anna.person.get(f"{anna.url}/comparison"))
    ok(anna.decide({"kind": "object", "object": "consegna"}))
    assert ok(anna.person.get(f"{anna.url}/comparison")) == first and first["logs"][0]["checks"]
    assert len(asked) == 1


# --------------------------------------------------------------------------- #
# Sicurezza e piu' consulenti
# --------------------------------------------------------------------------- #


def test_another_company_sees_nothing_and_changes_nothing(anna, api, signing_key, model_reads):  # noqa: F811
    anna.told(SENTENCES)
    ok(anna.person.post(f"{anna.url}/read"))
    ok(anna.decide({"kind": "object", "object": "reclamo"}))
    decision = next(one["decision_id"] for one in anna.model()["objects"] if one["name"] == "reclamo")
    before = anna.model()
    bruno = Project(Person(api, signing_key[0]))
    assert bruno.model()["objects"] == [] and bruno.model()["unread"] == 0
    assert bruno.person.get(anna.url).status_code == 404
    assert bruno.person.get(f"{anna.url}/comparison").status_code == 404
    assert bruno.person.post(f"{anna.url}/read").status_code == 404
    assert bruno.person.delete(f"{anna.url}/decisions/{decision}").status_code == 404
    # L'id di Anna, chiesto dentro un progetto di Bruno.
    assert bruno.person.delete(f"{bruno.url}/decisions/{decision}").status_code == 404
    assert bruno.person.post(f"{anna.url}/decisions", json={"fact": {"kind": "object", "object": "x"}}).status_code == 404
    assert api.get(anna.url).status_code == 401
    assert anna.model() == before


@pytest.mark.parametrize("fact", [
    {"kind": "object", "object": ""}, {"kind": "object", "object": "x" * 5000}, {"kind": "drop", "object": "ordine"},
    {"kind": "link", "object": "ordine", "name": "fattura", "quantity": "12"}, {"kind": "object", "object": "a", "client_id": "altro"},
])
def test_a_malformed_fact_is_refused(anna, fact):
    assert anna.decide(fact).status_code == 422
    assert anna.model()["objects"] == []


def test_hostile_names_are_only_names(anna):
    hostile = "'); DROP TABLE kg_claim; --"
    script = "<img src=x onerror=alert(1)>"
    ok(anna.decide({"kind": "link", "object": hostile, "name": script}))
    assert anna.names() == sorted([hostile, script])


def test_colleagues_on_the_same_point_do_not_lose_a_change(anna):
    fact = {"kind": "link", "object": "ordine", "name": "fattura", "quantity": "one"}
    ok(anna.decide(fact))
    seen = anna.side("ordine", "fattura")["decision_id"]
    with ThreadPoolExecutor(6) as together:
        answers = list(together.map(
            lambda quantity: anna.decide({**fact, "quantity": quantity}, replaces=seen).status_code,
            ["many", "at_most_one", "at_least_one", "many", "at_most_one", "at_least_one"],
        ))
    # Uno solo passa; agli altri si dice che il punto e' cambiato.
    assert sorted(answers) == [204, 409, 409, 409, 409, 409]
    # Anche chi non sapeva che ci fosse gia' una scelta.
    assert anna.decide(fact).status_code == 409


def test_colleagues_on_different_points_all_save_and_accounts_stay_apart(anna, api, signing_key):  # noqa: F811
    bruno = Project(Person(api, signing_key[0]))
    work = [(who, f"{who_name} oggetto {n}") for n in range(6) for who, who_name in ((anna, "anna"), (bruno, "bruno"))]
    with ThreadPoolExecutor(8) as together:
        answers = list(together.map(lambda one: one[0].decide({"kind": "object", "object": one[1]}).status_code, work))
    assert set(answers) == {204}
    assert anna.names() == [f"anna oggetto {n}" for n in range(6)] and bruno.names() == [f"bruno oggetto {n}" for n in range(6)]


def test_two_people_reading_together_do_not_write_twice(anna, model_reads):
    anna.told(SENTENCES)
    with ThreadPoolExecutor(4) as together:
        answers = list(together.map(lambda _: anna.person.post(f"{anna.url}/read").status_code, range(4)))
    assert 200 in answers and set(answers) <= {200, 429}
    model = anna.model()
    assert model["unread"] == 0 and len(anna.side("ordine", "fattura")["stated"]) == 1


def test_a_deleted_project_takes_its_model_away(anna):
    ok(anna.decide({"kind": "object", "object": "ordine"}))
    with acting_as(anna.person.tenant):
        ids = scope.resolve(anna.id)
    ok(anna.person.delete(f"{W}/projects/{anna.id}"))
    with acting_as(anna.person.tenant), canonical_session(ids.consultant_id, ids.client_id) as session:
        left = session.execute(text("SELECT count(*) FROM kg_claim WHERE client_id = :c AND concepts IS NOT NULL"), {"c": ids.client_id})
        assert left.scalar_one() == 0
