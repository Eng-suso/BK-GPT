"""Le prove lette dai piani estratti davvero, con le interviste da cui vengono."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.agents.plan_provenance import verify_plan_provenance
from backend.behaviour.described import described
from backend.behaviour.evidence import Behaviour
from backend.process_understanding import ProcessUnderstanding

TESTS = Path(__file__).resolve().parents[1]
PLANS = sorted((TESTS / "fixtures" / "extracted_plans").glob("*.plan.json"))
CASES = {"esaote": "esaote_ciclo_passivo", "facility": "facility_segnalazioni_guasti"}


def _sources(plan: Path) -> list[dict]:
    folder = TESTS / "golden" / CASES[plan.name.split("_")[0]] / "sources"
    return [{"id": one.name, "name": one.name, "content": one.read_text(encoding="utf-8")} for one in sorted(folder.iterdir())]


def _read(path: Path) -> tuple[ProcessUnderstanding, list[dict], Behaviour]:
    plan, sources = ProcessUnderstanding.model_validate_json(path.read_text(encoding="utf-8")), _sources(path)
    return plan, sources, described(plan, sources, verify_plan_provenance(plan, sources))


@pytest.mark.parametrize("path", PLANS, ids=lambda path: path.name.removesuffix(".plan.json"))
def test_every_statement_leads_back_to_the_words_of_a_source(path):
    plan, sources, found = _read(path)
    texts = {one["id"]: one["content"] for one in sources}
    known = {one.id for group in (plan.steps, plan.events, plan.decisions, plan.exceptions) for one in group}
    for one in found.relations:
        assert {one.source, one.target} <= known
        assert one.passages or one.standing in ("inferred", "contradicted")
        for passage in one.passages:
            assert texts[passage.source][passage.start : passage.end] == passage.quote


@pytest.mark.parametrize("path", PLANS, ids=lambda path: path.name.removesuffix(".plan.json"))
def test_an_interview_never_becomes_a_number(path):
    _, _, found = _read(path)
    assert found.relations
    for one in (*found.activities, *found.relations, *found.traces):
        assert (one.origin, one.frequency.basis, one.frequency.share) == ("described", "unknown", None)


def test_reading_twice_gives_the_same_evidence_and_leaves_the_plan_alone():
    plan, sources, found = _read(PLANS[0])
    before = plan.model_dump_json()
    assert described(plan, sources, verify_plan_provenance(plan, sources)) == found
    assert plan.model_dump_json() == before
