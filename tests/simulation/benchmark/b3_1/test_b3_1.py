"""B3.1: le varianti degli arrivi e i verdetti con le co-primarie, senza venv di ricerca."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from tests.simulation.benchmark import protocol
from tests.simulation.benchmark.b3_1 import arrivals, report
from tests.simulation.benchmark.log_distance import METRICS, Event

ROME = ZoneInfo("Europe/Rome")


@dataclass
class FakePhase:
    source_events: list[Event]
    cases: int
    start: datetime
    zone: ZoneInfo = field(default=ROME)


def _events(instants: list[datetime]) -> list[Event]:
    return [Event(f"c{n}", "a", t, t + timedelta(minutes=5)) for n, t in enumerate(instants)]


def _weekday_log(weeks: int = 4) -> list[datetime]:
    """Tre casi alle 9, 10, 11 di ogni giorno feriale, nessuno nel fine settimana."""
    monday = datetime(2026, 3, 2, tzinfo=ROME)  # attraversa il cambio d'ora del 29 marzo
    return [
        (monday + timedelta(days=d)).replace(hour=h).astimezone(UTC)
        for d in range(weeks * 7) if (monday + timedelta(days=d)).weekday() < 5 for h in (9, 10, 11)
    ]


def test_day_blocks_keep_weekday_hour_and_rate():
    start = datetime(2026, 4, 1, 10, 30, tzinfo=ROME).astimezone(UTC)  # mercoledi', dopo il cambio d'ora
    phase = FakePhase(_events(_weekday_log()), cases=20, start=start)
    got = arrivals.day_blocks(phase, seed=7)
    assert len(got) == 20 and got == sorted(got) and min(got) >= start
    local = [g.astimezone(ROME) for g in got]
    assert {t.hour for t in local} <= {9, 10, 11}  # ora locale conservata oltre il cambio d'ora
    assert all(t.weekday() < 5 for t in local)  # niente fine settimana
    assert local[0].hour == 11  # il primo giorno solo dopo il primo inizio
    assert (local[-1].date() - local[0].date()).days == 9  # 1 il primo giorno, poi 3 al giorno: 7 giorni feriali dopo (venerdi 10)
    assert arrivals.day_blocks(phase, seed=7) == got  # stesso seed, stessi arrivi


def test_recent_day_blocks_skip_the_quiet_past():
    quiet = [datetime(2025, 6, 2, 9, tzinfo=ROME).astimezone(UTC)]  # un caso un anno prima, poi niente
    busy = _weekday_log(weeks=5)
    start = busy[-1] + timedelta(hours=1)
    phase = FakePhase(_events(quiet + busy), cases=30, start=start)
    got = arrivals.recent_day_blocks(phase, seed=3)
    assert len(got) == 30 and (got[-1] - got[0]) < timedelta(days=14)  # tre al giorno feriale, non giorni vuoti
    assert {g.astimezone(ROME).hour for g in got} <= {9, 10, 11}


def test_last_week_blocks_follow_the_latest_rate():
    old = _weekday_log(weeks=4)  # tre casi al giorno feriale
    monday = datetime(2026, 3, 30, tzinfo=ROME)  # la quinta settimana: sei casi al giorno feriale
    grown = [(monday + timedelta(days=d)).replace(hour=9, minute=10 * m).astimezone(UTC) for d in range(5) for m in range(6)]
    start = (monday + timedelta(days=7, hours=8)).astimezone(UTC)  # il lunedi' dopo, prima delle 9
    tail = [(monday + timedelta(days=7, hours=7)).astimezone(UTC)]  # l'input finisce lunedi' (giorno parziale)
    phase = FakePhase(_events(old + grown + tail), cases=30, start=start)
    got = arrivals.last_week_blocks(phase, seed=5)
    assert len(got) == 30 and got[-1] - got[0] < timedelta(days=5)  # sei al giorno: una settimana feriale
    assert arrivals.recent_day_blocks(phase, seed=5)[-1] - got[0] > timedelta(days=5)  # quattro settimane: piu' lento


def test_day_blocks_fall_back_to_gaps_for_logs_of_a_few_hours():
    begin = datetime(2026, 3, 2, 9, tzinfo=UTC)
    phase = FakePhase(_events([begin + timedelta(minutes=2 * n) for n in range(50)]), cases=10,
                      start=begin + timedelta(hours=3), zone=ZoneInfo("UTC"))
    got = arrivals.day_blocks(phase, seed=1)
    assert got[0] == phase.start and len(got) == 10
    assert {b - a for a, b in zip(got, got[1:], strict=False)} == {timedelta(minutes=2)}


def _result(config: str, values: dict[str, float], val01: str = "supera") -> dict:
    metrics = {m: {"mean": values.get(m, 1.0), "ci95": 0.01, "replicas": [values.get(m, 1.0)] * 10} for m in METRICS}
    return {"status": "measured", "label": config, "identifiability": {m: protocol.IDENTIFIABLE for m in METRICS},
            "metrics": metrics, "cost": {"discovery_seconds": 10.0, "simulation_seconds": [1.0], "val01": val01}}


def _results(candidate: dict[str, float], val01: str = "supera") -> dict:
    found = {}
    for log in ("a", "b", "c"):
        found[(log, "validation", "simod_extr")] = _result("simod_extr", {})
        found[(log, "validation", "naive")] = _result("naive", {})
        found[(log, "validation", "simod_extr_days")] = _result("simod_extr_days", candidate, val01)
    return found


CARD = report.Card("C2", "simod_extr_days")


def test_go_needs_both_primaries():
    both = report.verdict(CARD, "validation", _results({"case_arrival": 0.5, "absolute_event": 0.5}), ["a", "b", "c"])
    assert both["verdict"] == "GO", both["reasons"]
    only_car = report.verdict(CARD, "validation", _results({"case_arrival": 0.5}), ["a", "b", "c"])
    assert only_car["verdict"] == "NO-GO"
    assert any("AED vince su 0/3" in r for r in only_car["reasons"])


def test_val01_is_compared_with_the_base():
    unsound = _results({"case_arrival": 0.5, "absolute_event": 0.5})
    for result in unsound.values():
        result["cost"]["val01"] = "non supera: ciclo"  # stesso scenario della base: non pesa sul componente
    assert report.verdict(CARD, "validation", unsound, ["a", "b", "c"])["verdict"] == "GO"
    differs = _results({"case_arrival": 0.5, "absolute_event": 0.5}, val01="non supera: ciclo")
    assert report.verdict(CARD, "validation", differs, ["a", "b", "c"])["verdict"] == "NO-GO"


def test_meta_needs_car_and_no_aed_loss_against_simod_only():
    found = _results({"case_arrival": 0.5})  # CAR vince, AED pari, contro "B = A" non conta
    assert report.verdict_meta(CARD, "validation", found, ["a", "b", "c"])["verdict"] == "GO"
    found[("c", "validation", "simod_extr_days")]["metrics"]["absolute_event"]["mean"] = 2.0
    meta = report.verdict_meta(CARD, "validation", found, ["a", "b", "c"])
    assert meta["verdict"] == "NO-GO" and any("AED perde su c" in r for r in meta["reasons"])


def test_meta_skips_logs_where_the_base_is_not_measured():
    found = _results({"case_arrival": 0.5})
    found[("c", "validation", "simod_extr")] = {"status": "out_of_budget", "label": "simod_extr", "reason": "oltre 12 GB"}
    found[("c", "validation", "simod_extr_days")] = {"status": "out_of_budget", "label": "simod_extr_days", "reason": "oltre 12 GB"}
    meta = report.verdict_meta(CARD, "validation", found, ["a", "b", "c"])
    assert meta["verdict"] == "GO", meta["reasons"]
    assert any("esclusi, base non misurata: c" in r for r in meta["reasons"])


def test_adopt_copies_simod_only_for_the_same_input(tmp_path):
    from tests.simulation.benchmark.b3_1 import run

    source, work = tmp_path / "g3b", tmp_path / "b3_1"
    for folder in (source, work):
        folder.mkdir()
        (folder / "input.csv").write_text("case,activity\n1,a\n", encoding="utf-8")
    for name in run.SIMOD_FOLDERS:
        (source / name).mkdir()
        (source / name / "meta.json").write_text("{}", encoding="utf-8")
    assert run.adopt(work, source) == list(run.SIMOD_FOLDERS)
    assert (work / "simod_extr" / "meta.json").is_file()
    assert run.adopt(work, source) == []  # gia' in cache
    half = tmp_path / "half"
    half.mkdir()
    (half / "input.csv").write_text("case,activity\n1,a\n", encoding="utf-8")
    (half / "simod_diff").mkdir()
    (half / "simod_diff" / "meta.json").write_text("{}", encoding="utf-8")
    assert run.adopt(half, source) == []  # una discovery locale: la coppia non si mescola
    other = tmp_path / "other"
    other.mkdir()
    (other / "input.csv").write_text("case,activity\n2,b\n", encoding="utf-8")
    assert run.adopt(other, source) == []  # input diverso: la discovery non vale


def test_identical_results_are_a_tie():
    found = _results({"case_arrival": 0.5})
    for key in [k for k in found if k[0] == "c"]:
        found[key]["metrics"]["case_arrival"] = {"mean": 0.0, "ci95": 0.0, "replicas": [0.0] * 3}
    meta = report.verdict_meta(CARD, "validation", found, ["a", "b", "c"])
    assert meta["verdict"] == "GO", meta["reasons"]


def test_meta_counts_w1_and_red_only_where_base_arrivals_hold():
    found = _results({"case_arrival": 0.5, "cycle_time_w1": 9.0, "relative_event": 9.0})
    for log in ("b", "c"):  # W1 e RED perdono su due log
        found[(log, "validation", "simod_extr_days")]["metrics"]["cycle_time_w1"]["mean"] = 9.0
    held = report.verdict_meta(CARD, "validation", found, ["a", "b", "c"])
    assert held["verdict"] == "NO-GO" and any("guardia W1 perde su 3 log dove" in r for r in held["reasons"])
    for log in ("a", "b"):  # arrivi della base sbagliati di giorni: W1 e RED non contano qui
        found[(log, "validation", "simod_extr")]["metrics"]["case_arrival"]["mean"] = 100.0
    exempt = report.verdict_meta(CARD, "validation", found, ["a", "b", "c"])
    assert exempt["verdict"] == "GO", exempt["reasons"]
