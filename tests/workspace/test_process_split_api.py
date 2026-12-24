"""Il consulente divide un processo grande: nascono i processi, con il loro piano e le loro fonti."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from backend import workspace_database as wd  # noqa: E402
from backend.agents.process_snapshot import build_process_snapshot  # noqa: E402
from backend.graphs.process.nodes import load_evidence_ledger  # noqa: E402
from backend.llm import gateway  # noqa: E402
from backend.process_understanding import ProcessUnderstanding  # noqa: E402
from backend.security import acting_as  # noqa: E402
from backend.workspace_services.source_document import content_digest  # noqa: E402
from backend.workspace_storage import WorkspaceProcess, WorkspaceSource, workspace_connection  # noqa: E402
from tests.eventlog.test_eventlog_api import _tenant  # noqa: E402
from tests.workspace.test_macro_processes import Company, client  # noqa: E402, F401

PLAN = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "live_plans" / "ciclo_passivo_dieci_interviste.plan.json").read_text()
)
NAME = "Ciclo passivo"


class Big(Company):
    """Un'azienda con un processo grande, il suo piano e due interviste."""

    def __init__(self, client, headers) -> None:
        super().__init__(client, headers)
        self.origin = self.process(NAME)
        self.tenant = headers["X-DeliR-Tenant-ID"]
        plan = ProcessUnderstanding.model_validate(PLAN)
        said = [quote for step in plan.steps for quote in step.source_evidence]
        with acting_as(self.tenant):
            for name, words in (("Intervista a Laura", said[::2]), ("Intervista a Marco", said[1::2])):
                self._interview(name, "\n".join(words))
            sources = load_evidence_ledger(self.project, self.origin)["source_set_id"]
            wd.prepare_bpmn_review(f"{self.origin}-bpmn", "Dieci interviste", PLAN, evidence_source_set_id=sources)

    def _interview(self, name: str, words: str) -> None:
        source = wd.create_project_source(self.project, name, "Intervista", process_id=self.origin, content_hash=content_digest(words))
        with workspace_connection() as session:
            session.get_one(WorkspaceSource, source["id"]).extracted_text = words

    def split(self) -> dict:
        return self.call("get", f"/processes/{self.origin}/split")

    def decide(self, **request) -> dict:
        found = self.split()
        body = {"choice": "separate", "plan_version": found["plan_version"], "processes": found["proposal"], **request}
        return self.call("put", f"/processes/{self.origin}/split", body)

    def items(self) -> dict[str, dict]:
        return {one["id"]: one for one in self.call("get", f"/clients/{self.id}/processes")}


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    """La suddivisione e' un conto sul piano: nessuna chiamata al modello."""
    def refuse(*args, **kwargs):
        raise AssertionError("la suddivisione ha chiamato il modello")

    monkeypatch.setattr(gateway, "run", refuse)
    monkeypatch.setattr("backend.process_understanding.llm_run", refuse)


@pytest.fixture
def big(client) -> Big:  # noqa: F811
    return Big(client, _tenant())


def test_the_question_says_why_and_what_would_come_out(big):
    found = big.split()
    assert found["recommended"] == "separate" and len({one["unit"] for one in found["proposal"]}) == 6
    assert found["decision"] is None and found["overview_xml"] is None
    assert [len(one["phase_ids"]) for one in found["proposal"]] == [1, 2, 1, 1, 2, 2]
    assert sum(phase["steps"] for phase in found["phases"]) > 100
    assert big.items()[big.origin]["split"] is None


def test_separate_processes_are_born_whole(big):
    found = big.decide()
    born = found["decision"]["processes"]
    assert [one["name"] for one in born] == [one["name"] for one in found["proposal"]]
    items = big.items()
    assert items[big.origin]["split"]["process_ids"] == [one["process_id"] for one in born]
    assert big.call("get", f"/projects/{big.project}")["processes"] == 7
    macro = big.tree()[0]
    assert (macro["name"], macro["process_ids"]) == (NAME, [one["process_id"] for one in born])
    for one in born:
        # Nella vista d'insieme ogni casella chiama il suo processo.
        assert f'id="{one["node_id"]}"' in found["overview_xml"]
        assert items[one["process_id"]]["process_area"] == one["unit"]
    assert found["overview_xml"].count("callActivity ") == 6
    # Le fonti del progetto restano le due interviste.
    assert {one["name"] for one in big.call("get", f"/projects/{big.project}/sources")} == {
        "Intervista a Laura", "Intervista a Marco"}
    assert big.call("get", f"/projects/{big.project}/impact")["sources"] == 2

    with acting_as(big.tenant):
        # Gli estratti li legge solo il processo per cui sono nati: a tutto il progetto sarebbero fonti doppie.
        assert len(wd.list_project_sources(big.project)) == 2
        for one in born:
            read = wd.list_project_sources(big.project, read_by_process=one["process_id"])
            assert {source["process_id"] for source in read} == {big.origin, one["process_id"]}
            snapshot = build_process_snapshot(one["process_id"])
            assert snapshot.plan_is_current and snapshot.has_semantic_model
            assert snapshot.evidence_count
            summary = snapshot.provenance.summary()
            assert summary["grounded_ratio"] > 0.5, (one["name"], summary)


def test_a_new_process_draws_itself_without_reading_the_interviews_again(big):
    first = big.decide()["decision"]["processes"][0]["process_id"]
    drawn = big.call("post", f"/processes/{first}/bpmn-draft")
    assert drawn["status"] == "drafted", drawn
    assert drawn["metrics"]["llm_calls"] == 0
    assert "Prosegue in" in big.call("get", f"/bpmn-models/{first}-bpmn")["xml"]


def test_the_same_choice_twice_or_together_makes_the_same_processes(big):
    found = big.split()
    body = {"choice": "separate", "plan_version": found["plan_version"], "processes": found["proposal"]}
    with ThreadPoolExecutor(3) as pool:
        answers = list(pool.map(lambda _: big.answer("put", f"/processes/{big.origin}/split", body), range(3)))
    assert [answer.status_code for answer in answers] == [200, 200, 200]
    assert len({json.dumps(answer.json()["decision"], sort_keys=True) for answer in answers}) == 1
    assert len(big.items()) == 7 and len(big.tree()) == 1


def test_changing_the_split_keeps_what_did_not_change_and_archives_the_rest(big):
    before = big.decide()["decision"]["processes"]
    proposal = big.split()["proposal"]
    joined = {**proposal[4], "name": "Fattura e pagamento", "phase_ids": proposal[4]["phase_ids"] + proposal[5]["phase_ids"]}
    renamed = {**proposal[0], "name": "Richiesta d'acquisto"}
    after = big.decide(processes=[renamed, *proposal[1:4], joined])["decision"]["processes"]

    assert [one["process_id"] for one in after[:4]] == [one["process_id"] for one in before[:4]]
    assert after[0]["name"] == "Richiesta d'acquisto"
    gone = {one["process_id"] for one in before[4:]}
    assert not gone & set(big.items())
    archived = big.call("get", f"/processes/{before[5]['process_id']}/impact")
    assert archived["name"] == before[5]["name"]
    # Tornare indietro riporta gli stessi processi, non altri uguali.
    assert [one["process_id"] for one in big.decide()["decision"]["processes"]] == [one["process_id"] for one in before]
    assert big.tree()[0]["process_ids"] == [one["process_id"] for one in before]
    # E un processo solo li archivia tutti.
    alone = big.decide(choice="single", processes=[])
    assert alone["decision"]["processes"] == [] and set(big.items()) == {big.origin}


def test_all_the_steps_on_one_sheet_is_a_choice_too(big):
    before = big.split()["plan_version"]
    chosen = big.decide(choice="single", detail="steps", processes=[])
    assert (chosen["decision"]["detail"], chosen["plan_version"]) == ("steps", before + 1)
    review = big.call("get", f"/bpmn-models/{big.origin}-bpmn/review")
    kinds = {node["type"] for node in review["bpmn_semantic_model"]["flowNodes"] if not node.get("triggeredByEvent")}
    assert "subProcess" not in kinds
    # Riconfermarla non cambia piu' il piano.
    assert big.decide(choice="single", detail="steps", processes=[])["plan_version"] == before + 1


@pytest.mark.parametrize(("change", "words"), [
    (lambda parts: parts[1:], "Ogni fase"),
    (lambda parts: [parts[1], parts[0], *parts[2:]], "Ogni fase"),
    (lambda parts: [{**parts[0], "name": " "}, *parts[1:]], "nome"),
    (lambda parts: [{**parts[0], "name": parts[1]["name"].upper()}, *parts[1:]], "stesso nome"),
    (lambda parts: [{**parts[0], "phase_ids": [i for one in parts for i in one["phase_ids"]]}], "almeno due"),
])
def test_a_split_that_does_not_stand_is_refused_in_words(big, change, words):
    found = big.split()
    answer = big.answer("put", f"/processes/{big.origin}/split", {
        "choice": "separate", "plan_version": found["plan_version"], "processes": change(found["proposal"]),
    })
    assert answer.status_code == 422 and words in answer.text
    assert set(big.items()) == {big.origin}


def test_a_plan_that_changed_meanwhile_is_not_split_blindly(big):
    found = big.split()
    with acting_as(big.tenant):
        wd.revise_bpmn_review(f"{big.origin}-bpmn", PLAN, "Corretto")
    answer = big.answer("put", f"/processes/{big.origin}/split", {
        "choice": "separate", "plan_version": found["plan_version"], "processes": found["proposal"],
    })
    assert answer.status_code == 409


def test_new_work_in_the_whole_process_is_told_after_the_split(big):
    assert big.decide()["decision"]["outdated"] is False
    changed = json.loads(json.dumps(PLAN))
    changed["steps"][0]["label"] = "Rilevare il fabbisogno in reparto"
    with acting_as(big.tenant):
        wd.revise_bpmn_review(f"{big.origin}-bpmn", changed, "Corretto")
    decision = big.split()["decision"]
    assert decision["outdated"] is True
    # Solo il processo con quel passaggio: riconfermando, gli altri restano gli stessi.
    assert [one["outdated"] for one in decision["processes"]].count(True) == 1


def test_nobody_else_sees_or_splits_it(big):
    stranger = _tenant()
    path = f"/processes/{big.origin}/split"
    assert big.answer("get", path, headers=stranger).status_code == 404
    body = {"choice": "single", "plan_version": 1, "processes": []}
    assert big.answer("put", path, body, headers=stranger).status_code == 404


def test_deleting_an_interview_takes_its_extracts_away(big):
    big.decide()
    with acting_as(big.tenant), workspace_connection() as session:
        sources = {one.name: one.id for one in session.query(WorkspaceSource).filter_by(process_id=big.origin)}
        extracts = session.query(WorkspaceSource).filter(WorkspaceSource.extract_of.isnot(None)).count()
        assert extracts >= 6
        session.delete(session.get_one(WorkspaceSource, sources["Intervista a Laura"]))
    with acting_as(big.tenant), workspace_connection() as session:
        left = session.query(WorkspaceSource).filter(WorkspaceSource.extract_of.isnot(None)).all()
        assert left and {one.name for one in left} == {"Intervista a Marco"}


def test_the_whole_project_can_still_be_deleted(big):
    big.decide()
    big.call("delete", f"/projects/{big.project}")
    with acting_as(big.tenant), workspace_connection() as session:
        assert session.query(WorkspaceProcess).filter_by(tenant_id=big.tenant).count() == 0


def test_a_process_without_a_plan_has_nothing_to_split(client):  # noqa: F811
    company = Company(client, _tenant())
    process = company.process("Assunzione")
    found = company.call("get", f"/processes/{process}/split")
    assert (found["recommended"], found["phases"], found["plan_version"]) == ("single", [], 0)
