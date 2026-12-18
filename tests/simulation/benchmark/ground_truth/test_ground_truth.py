"""GT-01: il generatore con verita' nota fa quello che dichiara.

Gira senza dati (SimPy soltanto); le parti che chiedono Java, MINERful o SimBank si saltano se mancano.
"""

from __future__ import annotations

import gzip
import json
import math
import random
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("simpy")

from tests.simulation.benchmark import protocol
from tests.simulation.benchmark.ground_truth import build, declare_adapter, observe, sample, simbank_adapter
from tests.simulation.benchmark.ground_truth.company import (
    DIMENSIONS,
    Empty,
    HOUR,
    WAIT_CAUSES,
    WEEK,
    Activity,
    And,
    Arrivals,
    Batch,
    Calendar,
    Company,
    Distribution,
    Drift,
    Intervention,
    Loop,
    Observation,
    Resource,
    Sequence,
    Task,
    Xor,
)
from tests.simulation.benchmark.ground_truth.interventions import apply
from tests.simulation.benchmark.ground_truth.simpy_generator import simulate
from tests.simulation.benchmark.ground_truth.truth import kpis, truth

OFFICE = Calendar("uff", tuple((day, 8.0, 17.0) for day in range(5)))


def _company(**changes: object) -> Company:
    """Un'azienda piccola con code, batch, attese esterne, priorita', loop, AND e un'assenza."""
    made = Company(
        id="gt-test",
        sector="procurement",
        variants={d: v[0] for d, v in DIMENSIONS.items()},
        horizon=4 * WEEK,
        warmup=WEEK,
        arrivals=Arrivals("stationary", 4800.0),  # ~126 casi a settimana, back office al 70%
        calendars=(OFFICE,),
        resources=(
            *(Resource(f"back{i}", "back", "uff") for i in range(3)),
            Resource("capo", "mgr", "uff", absences=((2 * WEEK, 2 * WEEK + 2 * 86400),)),
        ),
        activities=(
            Activity("a", "Registra ordine", ("back",), Distribution("exponential", 1500)),
            Activity("b", "Approva", ("mgr",), Distribution("lognormal", 500, 0.5), batch=Batch(5, 4 * HOUR)),
            Activity("c", "Verifica fornitore", ("back",), Distribution("gamma", 900, 0.7),
                     external_delay=Distribution("exponential", 2 * HOUR)),
        ),
        process=Sequence((Task("a"), And((Task("b"), Loop("ripeti_verifica", Task("c"), 0.3))))),
        priority_share=0.15,
        drift=Drift("sudden", "a", 1.2, 2 * WEEK),
        observation=Observation("noise", timestamp_noise=60.0),
        interventions=(
            Intervention("i1", "staffing", "Aggiungere una persona al back office", pool="back", added_resources=1),
            Intervention("i2", "automation", "Automatizzare la registrazione", activity="a", service_factor=0.5),
            Intervention("i3", "routing", "Meno ripetizioni della verifica", node="ripeti_verifica", repeat=0.05),
        ),
    )
    return replace(made, **changes)


@pytest.fixture(scope="module")
def run():
    return simulate(_company(), 1)


# --------------------------------------------------------------------------- il motore


def test_same_seed_same_run_and_another_seed_another_run(run):
    assert simulate(_company(), 1) == run
    assert simulate(_company(), 2).events != run.events


def test_the_five_wait_causes_sum_to_the_whole_wait(run):
    assert run.events and all(c.end is not None for c in run.cases)
    for event in run.events:
        assert len(event.waits) == len(WAIT_CAUSES) and min(event.waits) >= 0
        assert math.isclose(sum(event.waits), event.start - event.enable, abs_tol=1e-6)
    totals = {cause: sum(e.waits[i] for e in run.events) for i, cause in enumerate(WAIT_CAUSES)}
    # Ogni meccanismo del caso di prova lascia la sua causa.
    assert all(totals[cause] > 0 for cause in ("contention", "unavailability", "batching", "extraneous")), totals


def test_work_starts_only_on_shift_and_never_during_an_absence(run):
    company = _company()
    shifts = list(OFFICE.intervals(run.end + WEEK))
    absences = {r.id: r.absences for r in company.resources}
    for event in run.events:
        assert any(begin <= event.start < end for begin, end in shifts), event
        assert not any(begin <= event.start < end for begin, end in absences[event.resource]), event


def test_no_resource_works_on_more_cases_than_its_capacity(run):
    changes = sorted((t, delta, e.resource) for e in run.events for t, delta in ((e.start, 1), (e.end, -1)))
    busy: Counter[str] = Counter()
    for _, delta, resource in changes:  # a parita' di istante prima chi finisce (-1)
        busy[resource] += delta
        assert busy[resource] <= 1


def test_the_batch_waits_until_five_or_the_timeout(run):
    batching = WAIT_CAUSES.index("batching")
    lots: dict[float, list[float]] = {}  # rilascio del lotto -> attese di batch dei suoi casi
    for event in (e for e in run.events if e.activity == "b"):
        lots.setdefault(round(event.enable + event.waits[batching], 3), []).append(event.waits[batching])
    assert max(map(len, lots.values())) == 5
    for waits in lots.values():
        # Un lotto parte pieno, o quando il primo arrivato ha aspettato tutto il timeout.
        assert len(waits) == 5 or max(waits) == pytest.approx(4 * HOUR)


def test_counterfactuals_share_the_random_numbers():
    as_is = simulate(_company(), 3)
    to_be = simulate(apply(_company(), _company().interventions[1]), 3)
    assert [c.arrival for c in as_is.cases] == [c.arrival for c in to_be.cases]
    assert [c.urgent for c in as_is.cases] == [c.urgent for c in to_be.cases]


# --------------------------------------------------------------------------- interventi e verita'


def test_each_intervention_changes_what_it_says():
    company = _company()
    staffing, automation, routing = (apply(company, i) for i in company.interventions)
    assert len([r for r in staffing.resources if r.pool == "back"]) == 4
    assert automation.activity("a").service.mean == 750
    assert routing.process != company.process
    longer = apply(company, Intervention("i4", "capacity", "Un'ora in piu'", pool="back", added_hours=1.0))
    extended = {r.calendar for r in longer.resources if r.pool == "back"}
    assert all(longer.calendar(c).weekly_hours() == OFFICE.weekly_hours() + 5 for c in extended)
    with pytest.raises(ValueError):
        apply(company, Intervention("x", "automation", "?", activity="nessuna", service_factor=0.5))


def test_the_true_effects_go_the_right_way():
    found, _ = truth(_company(), (1, 2, 3))
    staffing, automation, routing = (found.effects[i] for i in ("i1", "i2", "i3"))
    assert staffing["wait_contention"].mean < 0
    assert automation["cycle_time_mean"].mean < 0
    assert routing["cycle_time_mean"].mean < 0
    assert all(effect.standard_error >= 0 for effect in staffing.values())
    assert len(found.as_is) == 3


def test_kpis_count_only_the_cases_after_the_warmup(run):
    company = _company()
    measured = kpis(company, run)
    weeks = (company.horizon - company.warmup) / WEEK
    finished = [c for c in run.cases if c.end is not None and company.warmup <= c.end < company.horizon]
    assert measured["throughput_week"] == pytest.approx(len(finished) / weeks)
    arrived = [c for c in run.cases if company.warmup <= c.arrival < company.horizon]
    assert measured["throughput_week"] == pytest.approx(len(arrived) / weeks, rel=0.1)  # sistema stabile
    assert 0.5 < measured["utilization[back]"] < 0.9 and measured["unfinished"] == 0


# --------------------------------------------------------------------------- log osservato


def test_the_observed_log_loses_events_and_resources_as_declared(run):
    company = _company(observation=Observation("missing_events", missing_events=0.2, missing_resource=0.1))
    rows = observe.observed(company, run)
    assert len(rows) == pytest.approx(0.8 * len(run.events), rel=0.05)
    assert sum(not r.resource for r in rows) == pytest.approx(0.1 * len(rows), rel=0.2)
    assert observe.observed(company, run) == rows


def test_the_observed_log_is_censored_to_its_window(run):
    window = (WEEK, 3 * WEEK)
    company = _company(observation=Observation("censoring", censor_start=window[0], censor_end=window[1]))
    rows = observe.observed(company, run)
    assert rows and all(window[0] <= r.start and r.end <= window[1] for r in rows)


def test_written_logs_are_byte_for_byte_reproducible(run, tmp_path: Path):
    company = _company()
    for name in ("a", "b"):
        observe.write_observed(tmp_path / f"{name}.csv.gz", observe.observed(company, run))
        observe.write_truth_events(tmp_path / f"{name}.truth.csv.gz", company, run)
    assert (tmp_path / "a.csv.gz").read_bytes() == (tmp_path / "b.csv.gz").read_bytes()
    assert (tmp_path / "a.truth.csv.gz").read_bytes() == (tmp_path / "b.truth.csv.gz").read_bytes()
    header = gzip.decompress((tmp_path / "a.csv.gz").read_bytes()).decode().splitlines()[0]
    assert header.split(",") == list(observe.COLUMNS)


# --------------------------------------------------------------------------- aziende estratte


def test_development_companies_cover_every_variant_of_every_dimension():
    assert build.uncovered("dev") == {}


def test_the_benchmark_reaches_the_size_of_the_goal():
    """Meta GT-01: almeno 50 aziende x 3 interventi e 2 generatori che non vengono da Prosimos."""
    bank = len(simbank_adapter.POLICIES)
    total = sum(sum(c.values()) + bank for c in build.COUNTS.values())
    assert total >= 50
    assert {g for c in build.COUNTS.values() for g in c} | {"simbank"} >= {"declare", "simbank"}
    assert all(len(p) - 1 == 3 for p in simbank_adapter.POLICIES.values())


def test_final_companies_cannot_be_regenerated_outside_the_freeze(monkeypatch: pytest.MonkeyPatch):
    """Il seme e il codice sono pubblici: rigenerarle in memoria scavalcherebbe la guardia sui file."""
    with pytest.raises(protocol.HoldoutAccessError):
        sample.plan("final", 3, build.MASTER_SEED)
    with pytest.raises(protocol.HoldoutAccessError):
        simbank_adapter.companies("final", build.MASTER_SEED, 10)
    with protocol.selection_phase(), pytest.raises(protocol.HoldoutAccessError):
        sample.companies("final", 1, build.MASTER_SEED)
    monkeypatch.setattr(protocol, "_freezing", protocol.LOCK_GT_PATH)  # build.py final
    final = {i for i, _ in sample.plan("final", 3, build.MASTER_SEED)}
    assert final and not final & {i for i, _ in sample.plan("dev", 3, build.MASTER_SEED)}


@pytest.mark.parametrize("index", [0, 7, 19])
def test_sampled_companies_have_three_interventions_in_business_words(index: int):
    company_id, variants = sample.plan("dev", 30, build.MASTER_SEED)[index]
    company = sample.company(company_id, variants, build.MASTER_SEED)
    assert len(company.interventions) == 3
    kinds = {i.kind for i in company.interventions}
    assert variants["interventions"].removeprefix("no_") not in kinds
    for intervention in company.interventions:
        assert intervention.description and "_" not in intervention.description.split("'")[0]
        assert apply(company, intervention) != company
    assert sample.company(company_id, variants, build.MASTER_SEED) == company


def test_routing_on_an_exception_reduces_the_exception_and_never_adds_work():
    """Il bug del primo build: il ramo vuoto e' il piu' frequente e finiva per spostare casi nell'eccezione."""
    rare = Xor("xor_eccezione", ((0.95, Empty()), (0.05, Sequence((Task("a"), Task("b"))))))
    names = {"a": "Richiedi integrazione", "b": "Ricevi integrazione"}
    for seed in range(20):
        made = sample._routing(random.Random(seed), Sequence((rare,)), "i3", names)
        assert made.branches[1] < 0.05 and made.branches[0] > 0.95
        assert made.description.startswith("Fare 'Richiedi integrazione' in meno casi (dal 5% al ")


# --------------------------------------------------------------------------- Declare


def test_declare_constraints_follow_ltlf():
    acts = ["A", "B", "C"]
    C = declare_adapter.Constraint  # noqa: N806
    cases = {
        C("response", "A", "B"): ({("A", "C", "B"), ("C",)}, {("A", "C"), ("B", "A")}),
        C("precedence", "A", "B"): ({("A", "B"), ("C",)}, {("B", "A"), ("C", "B")}),
        C("chain_response", "A", "B"): ({("A", "B", "C"), ("C",)}, {("A", "C", "B"), ("A",)}),
        C("not_coexistence", "A", "B"): ({("A", "C"), ("B",)}, {("A", "B"), ("B", "C", "A")}),
        C("init", "A", ""): ({("A", "B")}, {("B", "A")}),
        C("at_most_one", "A", ""): ({("A", "B"), ("B",)}, {("A", "A")}),
    }
    for constraint, (good, bad) in cases.items():
        for trace in good:
            assert declare_adapter.satisfies(trace, (constraint,), acts), (constraint, trace)
        for trace in bad:
            assert not declare_adapter.satisfies(trace, (constraint,), acts), (constraint, trace)


def test_declare_models_that_cannot_run_are_drawn_again():
    C = declare_adapter.Constraint  # noqa: N806
    base = (C("init", "s"), C("existence", "a"))
    # L'ultima attivita' chiede una risposta dopo di se' (il caso trovato nel build).
    assert not declare_adapter._consistent((*base, C("response", "a", "b"), C("end", "a")))
    # Due attivita' obbligate che si escludono.
    assert not declare_adapter._consistent((*base, C("precedence", "x", "a"), C("not_coexistence", "x", "a")))
    assert declare_adapter._consistent((*base, C("response", "a", "b"), C("not_coexistence", "c", "d")))
    rng = random.Random(1)
    assert all(declare_adapter._consistent(declare_adapter.model(rng, list("sabcdefg"))) for _ in range(200))


@pytest.mark.skipif(not declare_adapter.available(), reason="MINERful non scaricato o Java assente")
def test_minerful_traces_satisfy_the_hidden_model_and_are_reproducible():
    rng = random.Random(5)
    activities = [f"att{i}" for i in range(6)]
    constraints = declare_adapter.model(rng, activities)
    first = declare_adapter.traces(constraints, activities, seed=11, count=50)
    assert first == declare_adapter.traces(constraints, activities, seed=11, count=50)
    assert all(declare_adapter.satisfies(t, constraints, activities) for t in first)


# --------------------------------------------------------------------------- SimBank


@pytest.mark.skipif(not simbank_adapter.available(), reason="SimBank non scaricato")
def test_simbank_policies_run_on_the_same_cases():
    company = replace(simbank_adapter.companies("dev", build.MASTER_SEED, 30)[0], cases=30)
    bank, always = company.policies[:2]
    first = simbank_adapter.run_policy(company, bank)
    assert first == simbank_adapter.run_policy(company, bank)
    other = simbank_adapter.run_policy(company, always)
    assert [c[0]["amount"] for c in first] == [c[0]["amount"] for c in other]
    rows = simbank_adapter.observed_rows(company, first)
    assert "quality" not in simbank_adapter.OBSERVED_COLUMNS and len(rows) == sum(map(len, first))


# --------------------------------------------------------------------------- manifest e lucchetto


def test_the_development_manifest_lists_every_development_company():
    manifest = json.loads(build.MANIFEST_PATH.read_text(encoding="utf-8"))
    planned = {i for g, n in build.COUNTS["dev"].items() for i, _ in sample.plan("dev", n, build.MASTER_SEED, generator=g)}
    planned |= {c.id for c in simbank_adapter.companies("dev", build.MASTER_SEED, build.BANK_CASES)}
    assert {e["id"] for e in manifest["dev"]} == planned
    for entry in manifest["dev"]:
        assert set(entry["files"]) == {f"{entry['id']}.{s}" for s in ("as_is.csv.gz", "brief.json", "truth.json", "truth_events.csv.gz")}
        assert len(entry["interventions"]) == 3
    assert manifest["master_seed"] == build.MASTER_SEED and manifest["truth_seeds"] == list(build.TRUTH_SEEDS)


def test_the_final_companies_are_frozen_closed_and_their_digest_is_in_the_protocol():
    if not protocol.LOCK_GT_PATH.is_file():
        pytest.fail("aziende finali non congelate: build.py final")
    lock = protocol.load_lock(protocol.LOCK_GT_PATH)
    manifest = json.loads(build.MANIFEST_PATH.read_text(encoding="utf-8"))
    ids = [h["id"] for h in lock["holdouts"]]
    assert len(set(ids)) == len(ids) == sum(build.COUNTS["final"].values()) + len(simbank_adapter.POLICIES)
    assert not set(ids) & {e["id"] for e in manifest["dev"]}
    assert all(len(h["files"]) == 4 and all(len(f["sha256"]) == 64 for f in h["files"]) for h in lock["holdouts"])
    assert lock["frozen_on"] <= build.FROZEN_ON and lock["covers_every_variant"] is True
    assert protocol.lock_digest(protocol.LOCK_GT_PATH) in protocol.PROTOCOL_DOC.read_text(encoding="utf-8")
    some = lock["holdouts"][0]
    assert protocol.is_holdout(f"cache/{some['dataset']}/{some['files'][0]['path']}")
    assert not protocol.is_holdout("cache/gt01-dev/gt01-dev-000/gt01-dev-000.truth.json")


def test_frozen_final_companies_in_the_cache_match_the_lock():
    if not protocol.LOCK_GT_PATH.is_file() or not build.split_dir(build.SPLITS[1]).is_dir():
        pytest.skip("aziende finali non costruite qui: build.py final")
    assert protocol.verify_frozen(build.split_dir(build.SPLITS[1]).parent, protocol.LOCK_GT_PATH) == []
