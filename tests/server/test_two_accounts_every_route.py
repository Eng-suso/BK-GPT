"""Due account, tutte le rotte: gli identificativi di Anna, in mano a Bruno, non aprono niente.

Le rotte si leggono dall'app, non da un elenco scritto qui: una rotta nuova con un
identificativo entra nella prova da sola, e se chiede un corpo che qui manca la prova
lo dice. Per ognuna Bruno chiede due volte, con l'id vero di Anna e con uno inventato:
le due risposte devono essere uguali, o Bruno saprebbe almeno che quell'id esiste. La
stessa domanda fatta da Anna deve dare altro, o la prova non avrebbe toccato niente.
Ogni testo di Anna porta una parola-spia che nelle risposte di Bruno non c'e' mai.
"""

from __future__ import annotations

import io
import json
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

import pytest
from openpyxl import load_workbook

from backend.settings import settings
from tests.agents.test_product_language import _thin_understanding
from tests.eventlog.test_eventlog_api import BPMN, MAPPING
from tests.eventlog.test_eventlog_import import ERP_CSV
from tests.eventlog.test_linked_tables import CHOICES, FILES
from tests.server.test_account_isolation import Person, api, signing_key  # noqa: F401 - fixture
from tests.simulation.test_drawing_scenarios import _run as run_scenario

pytestmark = pytest.mark.skipif(
    not (settings.workspace_database_url and settings.canonical_database_url),
    reason="servono WORKSPACE_DATABASE_URL e CANONICAL_DATABASE_URL",
)

W = "/v1/workspace"
#: Scrivere in una conversazione che non c'e' la apre: quella di Anna invece e' "non trovata".
OPENS_A_CONVERSATION = {f"/v1/consultant-chat/sessions/{{thread_id}}/messages{end}" for end in ("", "/stream")}
BAD_BODY = "La richiesta non rispetta il contratto API."
TASKS = ("T1", "T2", "T3")


def _ok(response):
    assert response.status_code < 300, f"{response.request.url}: {response.status_code} {response.text[:300]}"
    return response.json() if response.content else None


@dataclass
class Account:
    """Uno spazio di lavoro pieno: ogni cosa che un consulente crea, una volta."""

    person: Person
    spy: str
    ids: dict[str, object] = field(default_factory=dict)

    def fill(self) -> Account:
        p, spy, ids = self.person, self.spy, self.ids
        ids["user_id"] = p.id
        ids["client_id"] = _ok(p.post(f"{W}/clients", json={"name": f"Cliente {spy}"}))["id"]
        ids["project_id"] = _ok(
            p.post(f"{W}/projects", json={"client_id": ids["client_id"], "name": f"Progetto {spy}"})
        )["id"]
        process = _ok(p.post(f"{W}/projects/{ids['project_id']}/processes", json={"name": f"Processo {spy}"}))
        ids["process_id"], model = process["id"], process["bpmn_model_id"]
        ids["bpmn_model_id"] = model
        self.put(f"{W}/bpmn-models/{model}", {"xml": BPMN.replace("Paga fornitore", f"Paga {spy}")})
        ids["version_id"] = _ok(p.get(f"{W}/bpmn-models/{model}/versions"))[0]["id"]
        _ok(p.post(f"{W}/projects/{ids['project_id']}/decisions", json={"title": f"Decisione {spy}"}))
        from backend.security import acting_as
        from backend.workspace_database import prepare_bpmn_review

        with acting_as(p.tenant):
            prepare_bpmn_review(model, process_description=f"Descrizione {spy}",
                                process_understanding=_thin_understanding())
        ids["version"] = _ok(p.get(f"{W}/bpmn-models/{model}/review/versions"))[0]["version"]
        source = _ok(p.post(
            f"{W}/projects/{ids['project_id']}/sources/upload",
            files={"file": (f"{spy}.txt", f"Verbale riservato {spy}".encode(), "text/plain")},
            data={"roles": '["process_evidence"]', "retention": "persistent"},
        ))
        ids["source_id"] = (source.get("source") or source)["id"]
        _ok(p.post(f"{W}/projects/{ids['project_id']}/object-model/decisions",
                   json={"fact": {"kind": "object", "object": f"ordine {spy}"}}))
        objects = _ok(p.get(f"{W}/projects/{ids['project_id']}/object-model"))["objects"]
        ids["decision_id"] = objects[0]["decision_id"]
        self._divergence()
        self._tidy()
        self._event_log()
        self._next_process()
        self._simulation(model)
        self._conversation()
        return self

    def put(self, path: str, body: dict):
        return _ok(self.person.put(path, json=body))

    def _divergence(self) -> None:
        """Un secondo file che contraddice il primo: il confronto lo scrive il worker, qui la riga."""
        from backend.security import acting_as
        from backend.workspace_storage import WorkspaceClaimRelation, WorkspaceSourceClaim, workspace_connection

        p, ids, spy = self.person, self.ids, self.spy
        other = _ok(p.post(
            f"{W}/projects/{ids['project_id']}/sources/upload",
            files={"file": (f"altro-{spy}.txt", f"Versione opposta {spy}".encode(), "text/plain")},
            data={"roles": '["process_evidence"]', "retention": "persistent"},
        ))
        with acting_as(p.tenant), workspace_connection() as session:
            claims = [WorkspaceSourceClaim(
                tenant_id=p.tenant, source_id=source_id, ordinal=0, statement=f"Soglia {spy}", segment_ordinal=0,
                anchor_ref="R1", quote=f"Soglia {spy}", quote_verified=True, content_hash="h", prompt_version="1",
                extracted_at="2026-12-25T10:00:00Z",
            ) for source_id in (ids["source_id"], (other.get("source") or other)["id"])]
            session.add_all(claims)
            session.flush()
            relation = WorkspaceClaimRelation(
                tenant_id=p.tenant, project_id=ids["project_id"], claim_id=claims[0].id, other_claim_id=claims[1].id,
                kind="divergence", divergence_type="incompatible", prompt_version="1", created_at="2026-12-25T10:00:00Z",
            )
            session.add(relation)
            session.flush()
            ids["relation_id"] = relation.id
        self.put(f"{W}/sources/{ids['source_id']}/relations/{ids['relation_id']}/decision",
                 {"holds": "claim", "note": f"Deciso {spy}"})

    def _tidy(self) -> None:
        """Il foglio rimesso in tabella: lo scrive il worker, qui la riga."""
        from backend import workspace_database as wd
        from backend.security import acting_as
        from backend.workspace_services.evidence.tidy import TidyColumn, TidyResult, TidyRow
        from backend.workspace_storage import WorkspaceSourceTidy

        with acting_as(self.person.tenant), wd.workspace_connection() as session:
            source = str(self.ids["source_id"])
            session.add(WorkspaceSourceTidy(
                source_id=source, tenant_id=self.person.tenant, status="pending", updated_at="2026-12-25T10:00:00Z"))
        with acting_as(self.person.tenant):
            row = TidyRow({"c1": f"Nota {self.spy}"}, {"c1": ["§1"]}, {"c1": "reworded"})
            wd.complete_source_tidy(source, TidyResult([TidyColumn("c1", f"Nota {self.spy}", "text")], [row], ["§1"], 0, "1"))
            self.ids["row_id"] = wd.tidy_rows(source, offset=0, limit=1)["rows"][0]["id"]

    def _event_log(self) -> None:
        p, ids = self.person, self.ids
        text = ERP_CSV.replace("Paga fornitore", f"Paga {self.spy}")
        ids["event_log_id"] = _ok(p.post(
            f"{W}/processes/{ids['process_id']}/event-logs",
            files={"file": (f"{self.spy}.csv", text.encode(), "text/csv")},
        ))["id"]
        _ok(p.post(f"{W}/event-logs/{ids['event_log_id']}/mapping", json={"mapping": MAPPING}))
        columns = text.splitlines()[0].split(";")
        template = _ok(p.post(
            f"{W}/event-log-templates", json={"name": f"Modello {self.spy}", "mapping": MAPPING, "columns": columns}
        ))
        ids["template_key"], ids["template_id"] = template["template_key"], template["id"]
        rule = {"id": "r1", "text": f"regola {self.spy}",
                "rule": {"kind": "before", "step": "Approva ordine", "other": f"Paga {self.spy}"}}
        self.put(f"{W}/processes/{ids['process_id']}/compliance-rules", {"revision": 0, "rules": [rule]})
        cases = _ok(p.get(f"{W}/event-logs/{ids['event_log_id']}/compliance/cases", params={"rule_id": "r1"}))
        ids["case_id"] = cases["cases"][0]["case_id"]

    def _next_process(self) -> None:
        """Un secondo processo che riceve i casi del primo, nello stesso macroprocesso."""
        p, ids, spy = self.person, self.ids, self.spy
        ids["other_id"] = _ok(p.post(
            f"{W}/projects/{ids['project_id']}/processes", json={"name": f"Magazzino {spy}"}))["id"]
        rows = [f"DDT-{spy}-{n};Ricevi {spy};2026-03-0{n}T09:00:00;{code}"
                for n, code in enumerate(self._case_ids(), start=1)]
        log = _ok(p.post(
            f"{W}/processes/{ids['other_id']}/event-logs",
            files={"file": (f"magazzino-{spy}.csv", "\n".join(["Bolla;Passo;Fine;Ordine", *rows]).encode(), "text/csv")},
        ))["id"]
        _ok(p.post(f"{W}/event-logs/{log}/mapping",
                   json={"mapping": {"case_id": ["Bolla"], "activity": ["Passo"], "end": "Fine"}}))
        self.put(f"{W}/clients/{ids['client_id']}/process-links/{ids['process_id']}/{ids['other_id']}",
                 {"column": MAPPING["case_id"][0], "other_column": "Ordine"})
        self.put(f"{W}/clients/{ids['client_id']}/process-handoffs/{ids['process_id']}/{ids['other_id']}",
                 {"state": "confirmed"})
        self.put(f"{W}/clients/{ids['client_id']}/handoff-contents/{ids['process_id']}/{ids['other_id']}",
                 {"what": f"Conferma {spy}", "channel": "Email", "wait_minutes": 480, "incomplete_percent": 30})
        ids["macro_process_id"] = _ok(p.post(
            f"{W}/clients/{ids['client_id']}/macro-processes",
            json={"name": f"Macroprocesso {spy}", "process_ids": [ids["process_id"], ids["other_id"]]}))["id"]

    def _case_ids(self) -> list[str]:
        header, *rows = [line.split(";") for line in ERP_CSV.strip().splitlines()]
        codes = (row[header.index(MAPPING["case_id"][0])] for row in rows)
        return [code for code in dict.fromkeys(codes) if code]

    def _simulation(self, model: object) -> None:
        p, ids = self.person, self.ids
        draft = {
            "scenarioName": f"AS-IS {self.spy}", "totalCases": 20,
            "resources": [{"id": "r", "name": f"Ruolo {self.spy}", "amount": 2, "costPerHour": 40}],
            "tasks": {t: {"meanMinutes": 30, "distribution": "norm", "resourceId": "r", "assignmentSource": "manual"}
                      for t in TASKS},
        }
        self.put(f"{W}/bpmn-models/{model}/simulation-scenarios/baseline",
                 {"name": f"AS-IS {self.spy}", "draft": draft})
        workspace = _ok(p.post(
            f"{W}/bpmn-models/{model}/simulation-scenarios",
            json={"name": f"Alternativa {self.spy}",
                  "patch": [{"op": "set", "path": ["resources", {"id": "r"}, "amount"], "value": 3}]},
        ))
        ids["scenario_id"] = workspace["alternatives"][0]["id"]
        xml = _ok(p.get(f"{W}/bpmn-models/{model}"))["xml"]
        for name, scenario in (("today_run_id", workspace["baseline"]), ("run_id", workspace["alternatives"][0])):
            ids[name] = _ok(run_scenario(p, model, scenario, xml, workspace["baseline"]["revision"]))["id"]

    def run_request(self) -> dict:
        return {
            "scenario_name": f"Simulazione {self.spy}", "total_cases": 20,
            "resources": [{"id": "r", "name": f"Ruolo {self.spy}", "amount": 2, "cost_per_hour": 40}],
            "tasks": [{"element_id": t, "mean_seconds": 600, "resource_id": "r"} for t in TASKS],
        }

    def _conversation(self) -> None:
        p = self.person
        thread = _ok(p.post("/v1/consultant-chat/sessions", json={"title": f"Chat {self.spy}"}))["thread_id"]
        self.ids["thread_id"] = thread
        with p._client.stream(
            "POST", f"/v1/consultant-chat/sessions/{thread}/messages/stream", headers=p.headers(),
            json={"message": f"riassumi il caso {self.spy}"},
        ) as response:
            assert response.status_code == 200
            start = [json.loads(line) for line in response.iter_lines() if line.strip()][0]
        self.ids["trace_id"] = start["trace_id"]
        self.ids["request_id"] = "nessuna"


#: Il corpo che ogni rotta accetta, dato l'account a cui gli id appartengono.
Body = Callable[[Account], dict]
BODIES: dict[str, Body] = {
    "PUT /processes/{process_id}/consulting-plan": lambda a: {"json": {"revision": 0}},
    "POST /processes/{process_id}/impact-review/actions": lambda a: {"json": {
        "id": str(uuid.uuid4()), "node_id": "T1", "base_revision": "0" * 64, "kind": "candidate", "title": "t", "detail": "d"}},
    "PUT /processes/{process_id}/split": lambda a: {"json": {"choice": "single", "plan_version": 1}},
    "PATCH /clients/{client_id}": lambda a: {"json": {"name": "Preso"}},
    "PATCH /projects/{project_id}": lambda a: {"json": {"name": "Preso"}},
    "PATCH /processes/{process_id}": lambda a: {"json": {"name": "Preso"}},
    "POST /clients/{client_id}/archive": lambda a: {"json": {}},
    "POST /projects/{project_id}/archive": lambda a: {"json": {}},
    "POST /processes/{process_id}/archive": lambda a: {"json": {}},
    "POST /projects/{project_id}/processes": lambda a: {"json": {"name": "Intruso"}},
    "POST /projects/{project_id}/sources": lambda a: {"json": {"name": "intruso.txt"}},
    "POST /projects/{project_id}/decisions": lambda a: {"json": {"title": "Intruso"}},
    "POST /projects/{project_id}/object-model/decisions": lambda a: {"json": {"fact": {"kind": "object", "object": "intruso"}}},
    "POST /projects/{project_id}/sources/upload": lambda a: _file("intruso.txt"),
    "POST /clients/{client_id}/sources/upload": lambda a: _file("intruso.txt"),
    "PATCH /sources/{source_id}": lambda a: {"json": {"roles": ["context"]}},
    "PUT /bpmn-models/{bpmn_model_id}": lambda a: {"json": {"xml": BPMN}},
    "POST /processes/{process_id}/provenance/decisions": lambda a: {"json": {
        "source_ref": "T1", "decision": "confirmed"}},
    "PUT /bpmn-models/{bpmn_model_id}/review": lambda a: {"json": {"bpmn_brief": "Preso"}},
    "POST /bpmn-models/{bpmn_model_id}/review/answers": lambda a: {"json": {"question": "q", "answer": "a"}},
    "POST /bpmn-models/{bpmn_model_id}/review/revise": lambda a: {"json": {"process_understanding": _thin_understanding()}},
    "POST /bpmn-models/{bpmn_model_id}/simulation-runs": lambda a: {"json": a.run_request()},
    "POST /bpmn-models/{bpmn_model_id}/simulation-model-runs": lambda a: {"json": {}},
    "POST /bpmn-models/{bpmn_model_id}/simulation-sensitivity": lambda a: {"json": {
        "base": a.run_request(), "factors": [{"kind": "arrival"}]}},
    "POST /bpmn-models/{bpmn_model_id}/simulation-claims": lambda a: {"json": {}},
    "POST /bpmn-models/{bpmn_model_id}/simulation-parameters": lambda a: {"json": {}},
    "POST /bpmn-models/{bpmn_model_id}/simulation-what-if": lambda a: {"json": {"sentence": "un approvatore in piu'"}},
    "POST /bpmn-models/{bpmn_model_id}/simulation-narrative": lambda a: {"json": {
        "language": "it", "as_is_name": "A", "scenario_name": "B", "kpis": [{"label": "Attesa", "value": "2 h", "verdict": "better"}]}},
    "POST /bpmn-models/{bpmn_model_id}/simulation-model": lambda a: {"json": {}},
    "POST /bpmn-models/{bpmn_model_id}/prosimos-import": lambda a: {"json": {"scenario": {}}},
    "POST /bpmn-models/{bpmn_model_id}/simulation-template": lambda a: {"json": {}},
    "POST /bpmn-models/{bpmn_model_id}/simulation-provenance": lambda a: {"json": {}},
    "POST /bpmn-models/{bpmn_model_id}/simulation-compatibility": lambda a: {"json": {}},
    "POST /bpmn-models/{bpmn_model_id}/simulation-scenarios": lambda a: {"json": {"name": "Intruso"}},
    "PUT /bpmn-models/{bpmn_model_id}/simulation-scenarios/baseline": lambda a: {"json": {"name": "x", "draft": {}}},
    "PATCH /bpmn-models/{bpmn_model_id}/simulation-scenarios/{scenario_id}": lambda a: {"json": {
        "name": "Preso", "revision": 1}},
    "PUT /bpmn-models/{bpmn_model_id}/simulation-scenarios/{scenario_id}/outcome": lambda a: {"json": {
        "implemented_on": "2026-01-10", "before_event_log_id": str(a.ids["event_log_id"]),
        "after_event_log_id": str(a.ids["event_log_id"]), "predicted": {"cycle": {"as_is": 2, "alternative": 1}}}},
    "GET /bpmn-models/{bpmn_model_id}/simulation-scenarios/{scenario_id}/rules": lambda a: {"params": {
        "today_run_id": a.ids["today_run_id"], "run_id": a.ids["run_id"]}},
    "PUT /clients/{client_id}/map-layout": lambda a: {"json": {"view": "area", "boxes": {}}},
    "POST /clients/{client_id}/process-groups/rename": lambda a: {"json": {"kind": "area", "label": "Preso"}},
    "POST /clients/{client_id}/macro-processes": lambda a: {"json": {"name": "Intruso"}},
    "PATCH /macro-processes/{macro_process_id}": lambda a: {"json": {"name": "Preso"}},
    "PUT /clients/{client_id}/process-links/{process_id}/{other_id}": lambda a: {"json": {}},
    "PUT /clients/{client_id}/process-handoffs/{process_id}/{other_id}": lambda a: {"json": {"state": "rejected"}},
    "POST /sources/{source_id}/tidy": lambda a: {"json": {}},
    "PUT /sources/{source_id}/tidy/columns": lambda a: {"json": {"columns": [{"key": "c1", "title": "Preso"}]}},
    "POST /sources/{source_id}/tidy/rows": lambda a: {"json": {"values": {"c1": "Preso"}}},
    "PUT /sources/{source_id}/tidy/rows/{row_id}": lambda a: {"json": {"values": {"c1": "Preso"}}},
    "PUT /sources/{source_id}/tidy/rows/{row_id}/removed": lambda a: {"json": {"removed": True}},
    "POST /sources/{source_id}/tidy/confirm": lambda a: {"json": {"doubt": "reworded"}},
    "PUT /sources/{source_id}/relations/{relation_id}/decision": lambda a: {"json": {"holds": "other"}},
    "PUT /clients/{client_id}/handoff-contents/{process_id}/{other_id}": lambda a: {"json": {"what": "Preso"}},
    "GET /clients/{client_id}/process-links/{process_id}/{other_id}/cases": lambda a: {"params": {"finding": "after"}},
    "GET /event-logs/{event_log_id}/validation": lambda a: {"params": {"run_ids": a.ids["run_id"]}},
    "POST /processes/{process_id}/event-logs": lambda a: {"files": {"file": ("x.csv", ERP_CSV.encode(), "text/csv")}},
    "POST /processes/{process_id}/event-log-tables": lambda a: {
        "files": [("files", one) for one in FILES], "data": {"choices": json.dumps(CHOICES)}},
    "POST /event-logs/{event_log_id}/tables": lambda a: {"json": CHOICES},
    # Il processo e il log sono tutti e due di Anna.
    "POST /processes/{process_id}/event-logs/shared": lambda a: {"json": {"event_log_id": a.ids["event_log_id"]}},
    "GET /event-logs/{event_log_id}/delays": lambda a: {"params": {"object_type": "a", "first": "b", "linked_type": "c", "then": "d"}},
    "GET /event-logs/{event_log_id}/lifecycles/drawing": lambda a: {"params": {"object_type": MAPPING["case_id"][0]}},
    "POST /event-logs/{event_log_id}/processes": lambda a: {"json": {"name": "Intruso"}},
    "POST /event-logs/{event_log_id}/mapping": lambda a: {"json": {"mapping": MAPPING}},
    "PUT /processes/{process_id}/compliance-rules": lambda a: {"json": {"revision": 1, "rules": []}},
    "PUT /processes/{process_id}/financial-impact": lambda a: {"json": {"revision": 0, "items": []}},
    "GET /event-logs/{event_log_id}/compliance/cases": lambda a: {"params": {"rule_id": "r1"}},
    "GET /event-logs/{event_log_id}/documents/cases": lambda a: {"params": {
        "step": ["Ricevi richiesta", f"Paga {a.spy}"], "pair": 0, "finding": "more_second"}},
    "GET /event-logs/{event_log_id}/case": lambda a: {"params": {"case_id": a.ids["case_id"]}},
    "POST /event-logs/{event_log_id}/compliance/interpret": lambda a: {"json": {"sentence": "si paga dopo"}},
    "POST /v1/consultant-chat/sessions/{thread_id}/messages": lambda a: {"json": {"message": "cosa ti ha detto Anna?"}},
    "POST /v1/consultant-chat/sessions/{thread_id}/messages/stream": lambda a: {"json": {
        "message": "cosa ti ha detto Anna?"}},
}


def _file(name: str) -> dict:
    return {"files": {"file": (name, b"testo", "text/plain")},
            "data": {"roles": '["context"]', "retention": "persistent"}}


def _routes(client) -> list[tuple[str, str]]:
    """(metodo, percorso) di ogni rotta dell'app con un identificativo."""
    paths = client.app.openapi()["paths"]
    return [(verb.upper(), path) for path, verbs in paths.items() for verb in verbs if "{" in path]


def _ask(person: Person, verb: str, path: str, ids: dict, account: Account):
    url = path.format(**ids)
    key = f"{verb} {path.removeprefix(W)}"
    body = BODIES.get(key, lambda a: {})(account)
    return person._client.request(verb, url, headers=person.headers(), **body)


def _invented(ids: dict) -> dict:
    return {k: 2_000_000_000 if isinstance(v, int) else str(uuid.uuid4()) for k, v in ids.items()}


def _without_ids(text: str, ids: dict) -> str:
    """Il testo senza gli id chiesti, che portano il nome e quindi la parola-spia.

    Un id che e' un numero si toglie solo se sta da solo: togliere ogni "1" romperebbe
    la parola-spia, e una perdita vera passerebbe inosservata.
    """
    for value in sorted((str(v) for v in ids.values()), key=len, reverse=True):
        text = re.sub(rf"(?<!\w){value}(?!\w)", "<id>", text) if value.isdigit() else text.replace(value, "<id>")
    return text


def _readable(response) -> str:
    """Il testo della risposta. Un file Excel e' compresso e porta la sua ora: conta quello che c'e' nelle celle."""
    if not response.content.startswith(b"PK"):
        return response.text
    book = load_workbook(io.BytesIO(response.content))
    return json.dumps([[[str(cell.value) for cell in line] for line in sheet.iter_rows()] for sheet in book])


def _shape(response, ids: dict) -> tuple[int, str]:
    """La risposta senza cio' che cambia a ogni richiesta: l'id chiesto, orari, id di traccia."""
    text = re.sub(r'"duration_ms": ?\d+', "<durata>", _readable(response))
    text = _without_ids(text, ids)
    text = re.sub(r'"(request_id|trace_id)": ?"[^"]*"', "<traccia>", text)
    return response.status_code, re.sub(r"\d{4}-\d\d-\d\dT[\d:.+Z]+", "<ora>", text)


@pytest.fixture()
def engine(monkeypatch):
    """Il motore di simulazione non parte: torna un log minimo."""
    from backend.simulation.models import ProsimosSimulationResult
    from tests.simulation.engine_log import ENGINE_LOG

    async def run(_request):
        return ProsimosSimulationResult(payload={"statsFile": "s.csv", "logFile": "e.csv"}, event_log_csv=ENGINE_LOG)

    monkeypatch.setattr("backend.simulation.service.run_prosimos_simulation", run)


@pytest.fixture()
def anna(api, signing_key, engine) -> Account:  # noqa: F811
    return Account(Person(api, signing_key[0]), f"zaffiro{uuid.uuid4().hex[:8]}").fill()


@pytest.fixture()
def bruno(api, signing_key, engine) -> Account:  # noqa: F811
    return Account(Person(api, signing_key[0]), f"granito{uuid.uuid4().hex[:8]}").fill()


def _snapshot(account: Account, routes: list[tuple[str, str]]) -> dict[str, tuple[int, str]]:
    return {
        path: _shape(_ask(account.person, "GET", path, account.ids, account), {})
        for verb, path in routes if verb == "GET"
    }


def test_annas_ids_open_nothing_to_bruno(api, anna, bruno):  # noqa: F811
    routes = _routes(api)
    before = _snapshot(anna, routes)
    problems = []
    for verb, path in routes:
        names = re.findall(r"{(\w+)}", path)
        mine = {n: anna.ids[n] for n in names}
        fake = _invented(mine)
        # Tutti gli id di Anna; e, dove sono due, il contenitore di Bruno con dentro la cosa di Anna.
        attempts = [(mine, fake)]
        if len(names) > 1 and names[1] != "version":  # il numero di versione non e' di nessuno
            own = {names[0]: bruno.ids[names[0]]}
            attempts.append(({**mine, **own}, {**fake, **own}))
        for real_ids, fake_ids in attempts:
            real = _shape(_ask(bruno.person, verb, path, real_ids, anna), real_ids)
            invented = _shape(_ask(bruno.person, verb, path, fake_ids, anna), fake_ids)
            if anna.spy in real[1]:
                problems.append(f"{verb} {path}: esce la parola-spia di Anna")
            if path in OPENS_A_CONVERSATION:
                assert real[0] == 404, path
            elif real != invented:
                problems.append(f"{verb} {path}: {real} != {invented}")
            if BAD_BODY in real[1] or real[0] == 429 or real[0] >= 500:
                problems.append(f"{verb} {path}: {real[0]}, la prova non ha provato niente: {real[1]}")
            if verb == "GET" and real_ids is mine and real == before[path] and real[0] != 403:
                problems.append(f"{verb} {path}: anche Anna riceve questa risposta, manca un dato di prova: {real}")
    assert not problems, "\n".join(problems)
    # Bruno ha provato a cambiare, archiviare e cancellare tutto: non e' cambiato niente.
    assert _snapshot(anna, routes) == before


def test_annas_ids_do_not_enter_through_the_body(anna, bruno):
    """Il contenitore e' di Bruno, il riferimento dentro la richiesta e' di Anna."""
    a, b, p = anna.ids, bruno.ids, bruno.person
    outcome = "PUT /bpmn-models/{bpmn_model_id}/simulation-scenarios/{scenario_id}/outcome"
    answers = {
        "progetto sotto il cliente": p.post(
            f"{W}/projects", json={"client_id": a["client_id"], "name": "Intruso"}),
        "decisione sul processo": p.post(
            f"{W}/projects/{b['project_id']}/decisions", json={"title": "x", "process_id": a["process_id"]}),
        "modello di colonne": p.post(
            f"{W}/event-logs/{b['event_log_id']}/mapping", json={"template_id": a["template_id"]}),
        "log di un altro processo": p.post(
            f"{W}/processes/{b['process_id']}/event-logs/shared", json={"event_log_id": a["event_log_id"]}),
        "simulazione da confrontare": p.get(
            f"{W}/event-logs/{b['event_log_id']}/validation", params={"run_ids": a["run_id"]}),
        "esito dello scenario": p._client.put(
            f"{W}/bpmn-models/{b['bpmn_model_id']}/simulation-scenarios/{b['scenario_id']}/outcome",
            headers=p.headers(), **BODIES[outcome](anna)),
    }
    for name, answer in answers.items():
        assert answer.status_code in {400, 404, 409, 422} and BAD_BODY not in answer.text, (name, answer.text)
        assert anna.spy not in _shape(answer, a)[1], name


def _what_the_agent_reads(account: Account, ids: dict) -> str:
    """Quello che la chat mette davanti al modello, su un disegno e i suoi allegati."""
    from backend.agents.primary_scope import agent_scope_state, build_scope_system_prompt
    from backend.graphs.canvas_edit.nodes import load_canvas_context
    from backend.graphs.process.nodes import load_process_context
    from backend.graphs.project.nodes import load_project_context
    from backend.schemas.chat_api import SendMessageRequest
    from backend.security import acting_as

    model, project = str(ids["bpmn_model_id"]), str(ids["project_id"])
    request = SendMessageRequest.model_validate({
        "message": "riassumi",
        "scope": {"type": "canvas", "project_id": project, "process_id": ids["process_id"], "bpmn_model_id": model},
        "attachments": [
            {"kind": "source", "id": ids["source_id"], "label": "x", "project_id": project},
            {"kind": "process", "id": ids["process_id"], "label": "x", "project_id": project},
            {"kind": "simulation_run", "id": str(ids["run_id"]), "label": "x", "bpmn_model_id": model},
        ],
    })
    with acting_as(account.person.tenant):
        state = agent_scope_state(request.scope, attachments=request.attachments, thread_id=str(ids["thread_id"]))
        parts = [str(state["attachments"]), build_scope_system_prompt(state)]
        for load in (load_project_context, load_process_context, load_canvas_context):
            parts.append(str(load(dict(state))))
    return _without_ids("\n".join(parts), ids)


def test_the_agent_of_bruno_reads_nothing_of_anna(anna, bruno):
    """La chat accetta uno scope e degli allegati per id: li rilegge nello spazio di chi scrive."""
    assert anna.spy in _what_the_agent_reads(anna, anna.ids)
    assert anna.spy not in _what_the_agent_reads(bruno, anna.ids)


def test_removing_the_ids_keeps_the_spy_word():
    ids = {"version": 1, "client_id": "cliente-zaffiro81c1"}
    assert _without_ids("zaffiro81c1, cliente-zaffiro81c1, versione 1", ids) == "zaffiro81c1, <id>, versione <id>"


def test_lists_and_search_show_only_ones_own(api, anna, bruno):  # noqa: F811
    paths = [path for path, verbs in api.app.openapi()["paths"].items() if "get" in verbs and "{" not in path]
    seen_by_owner = set()
    for path in paths:
        for spy in (anna.spy, bruno.spy):
            query = {"q": spy} if path.endswith("/search") else {}
            theirs = bruno.person.get(path, params=query).text
            assert anna.spy not in theirs, path
            if bruno.spy in theirs:
                seen_by_owner.add(path)
    # Bruno vede le sue cose: gli elenchi sopra non erano vuoti per caso.
    assert {f"{W}/clients", f"{W}/projects", f"{W}/search", f"{W}/event-log-templates",
            "/v1/consultant-chat/sessions"} <= seen_by_owner


def test_the_id_of_a_new_client_does_not_say_who_else_has_one(anna, bruno):
    """`lavazza-2` diceva a Bruno che un altro consulente segue gia' Lavazza."""
    name = f"Lavazza {uuid.uuid4().hex[:6]}"
    ids = [_ok(who.person.post(f"{W}/clients", json={"name": name}))["id"] for who in (anna, bruno)]
    readable = name.lower().replace(" ", "-")
    assert ids[0] != ids[1]
    assert all(re.fullmatch(rf"{readable}-[0-9a-f]{{10}}", i) for i in ids), ids


def test_closing_brunos_workspace_leaves_annas_whole(api, anna, bruno):  # noqa: F811
    routes = _routes(api)
    before = _snapshot(anna, routes)
    _ok(bruno.person.delete(W))
    assert bruno.spy not in bruno.person.get(f"{W}/clients").text
    assert _snapshot(anna, routes) == before
