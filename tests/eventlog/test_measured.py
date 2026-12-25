"""I valori della simulazione misurati sul log: numeri calcolati a mano, poi l'API."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from backend.eventlog.measured import WorkingTime, measure
from backend.eventlog.model import CanonicalEvent, EventLog
from backend.simulation.parameter_proposals import week_windows
from tests.eventlog.test_conformance import _bpmn, _flows
from tests.eventlog.test_eventlog_api import _process, _tenant, _upload

ROME = ZoneInfo("Europe/Rome")
OFFICE = week_windows(None)
CHOICE = _bpmn(
    '<startEvent id="S"/><task id="A" name="Controlla"/><exclusiveGateway id="G"/>'
    '<task id="B" name="Approva"/><task id="C" name="Respingi"/><exclusiveGateway id="J"/><endEvent id="E"/>'
    + _flows(("S", "A"), ("A", "G"), ("G", "B"), ("G", "C"), ("B", "J"), ("C", "J"), ("J", "E"))
)
SAME = {name: name for name in "ABC"}


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=ROME)


def event(case: str, step: str, start: str | None, end: str, who: str | None = None) -> CanonicalEvent:
    return CanonicalEvent(case_id=case, activity=step, start=at(start) if start else None, end=at(end), resource=who)


def values(events: list[CanonicalEvent], roles=None, **choices):
    found = measure(EventLog("real", tuple(events)), bpmn_xml=CHOICE, matches=SAME, roles=roles or {}, windows=OFFICE,
                    timezone="Europe/Rome", **choices)
    return {(m.kind, m.target_id): m for m in found}


def _choice_flows() -> dict[str, str]:
    """Il ramo verso B e quello verso C."""
    import re
    return {target: flow for flow, target in re.findall(r'<sequenceFlow id="([^"]+)" sourceRef="G" targetRef="([^"]+)"', CHOICE)}


def test_working_time_skips_nights_and_weekends():
    week = WorkingTime(OFFICE)
    # Venerdi' alle 16 - lunedi' alle 10: un'ora venerdi', una lunedi'.
    assert week.between(datetime(2026, 3, 6, 16), datetime(2026, 3, 9, 10)) == 2 * 3600
    assert week.between(datetime(2026, 3, 7, 10), datetime(2026, 3, 8, 10)) == 0
    # Quattro settimane intere.
    assert week.between(datetime(2026, 3, 2), datetime(2026, 3, 30)) == 4 * 40 * 3600
    assert week.open_at(datetime(2026, 3, 6, 17)) and not week.open_at(datetime(2026, 3, 6, 17, 1))


def test_overlapping_windows_are_counted_once():
    assert WorkingTime([(0, 100), (50, 200), (300, 300)]).week == 200


def test_a_step_closed_the_next_day_does_not_last_the_night():
    # Lunedi' 16 -> martedi' 10: un'ora piu' un'ora.
    found = values([event(str(n), "A", "2026-03-02T16:00", "2026-03-03T10:00") for n in range(12)])
    duration = found["duration", "A"]
    assert (duration.value, duration.observations, duration.reasons) == (120, 12, ())


def test_work_done_outside_the_calendar_keeps_the_clock_and_says_so():
    found = values([event(str(n), "A", "2026-03-02T22:00", "2026-03-02T22:30") for n in range(12)])
    assert found["duration", "A"].value == 30
    assert found["duration", "A"].reasons == ("outside_calendar",)


def test_no_duration_without_a_start_or_with_dates_only():
    assert not [k for k in values([event(str(n), "A", None, "2026-03-02T10:00") for n in range(12)]) if k[0] == "duration"]
    dates = [event(str(n), "A", "2026-03-02T00:00", "2026-03-04T00:00") for n in range(12)]
    assert not [k for k in values(dates) if k[0] == "duration"]


def test_arrivals_use_working_hours_and_leave_isolated_dates_out():
    # Un caso ogni ora di lavoro, dal lunedi' alle 9 per due giorni, e una data scritta male.
    starts = [f"2026-03-0{day}T{hour:02d}:00" for day in (2, 3) for hour in range(9, 17)]
    events = [event(str(n), "A", start, start) for n, start in enumerate(starts)]
    good = values(events)["arrival", None]
    assert (good.value, good.observations) == (60, 16)
    wrong = [*events, event("x", "A", "1948-01-26T10:00", "1948-01-26T10:00")]
    assert values(wrong)["arrival", None].value > 100_000
    assert values(wrong, since=at("2026-03-01T00:00"), until=at("2026-03-31T00:00"))["arrival", None].value == 60


def test_people_are_counted_on_a_typical_day():
    events = []
    # In un mese passano 12 persone diverse, ma ogni giorno ne lavorano 3.
    for day in range(12):
        when = (datetime(2026, 3, 2) + timedelta(days=day)).strftime("%Y-%m-%dT10:00")
        events += [event(f"{day}-{n}", "A", when, when, f"utente{(day + n) % 12}") for n in range(3)]
    found = values(events, {"ufficio": ("Ufficio acquisti", ["A"])})
    assert found["headcount", "ufficio"].value == 3
    # Il log scrive il nome dell'ufficio: non si contano persone.
    office = [event(e.case_id, "A", "2026-03-02T10:00", "2026-03-02T11:00", "Ufficio Acquisti") for e in events]
    assert ("headcount", "ufficio") not in values(office, {"ufficio": ("Ufficio acquisti", ["A"])})


def test_branch_shares_count_only_the_cases_that_follow_the_drawing():
    def case(name: str, steps: str) -> list[CanonicalEvent]:
        return [event(name, step, None, f"2026-03-02T1{i}:00") for i, step in enumerate(steps)]

    events = [e for n in range(9) for e in case(f"b{n}", "AB")] + [e for n in range(3) for e in case(f"c{n}", "AC")]
    # Fuori disegno: non dicono niente sulla decisione.
    events += [e for n in range(4) for e in case(f"x{n}", "BA")]
    found, flows = values(events), _choice_flows()
    assert (found["branch", flows["B"]].value, found["branch", flows["C"]].value) == (75, 25)
    assert found["branch", flows["B"]].observations == 12
    assert found["branch", flows["B"]].parent_id == "G"
    # Se la maggior parte dei casi e' fuori disegno, le quote non si inseriscono da sole.
    many = events + [e for n in range(20) for e in case(f"y{n}", "BA")]
    assert values(many)["branch", flows["B"]].reasons == ("partial_fit",)


def test_rounded_shares_add_up_to_a_hundred():
    def case(name: str, steps: str) -> list[CanonicalEvent]:
        return [event(name, step, None, f"2026-03-02T1{i}:00") for i, step in enumerate(steps)]

    found = values([e for n, last in enumerate("BBBBCCC") for e in case(str(n), "A" + last)])
    shares = [m.value for (kind, _), m in found.items() if kind == "branch"]
    assert sum(shares) == 100 and sorted(shares) == [42.86, 57.14]


def test_few_observations_are_shown_but_never_ready_to_use():
    found = values([event(str(n), "A", "2026-03-02T10:00", "2026-03-02T10:20") for n in range(3)])
    assert found["duration", "A"].reasons == ("few_cases",) and not found["duration", "A"].usable


# --- API ------------------------------------------------------------------------


@pytest.fixture(scope="module")
def client():
    from backend.app import app

    with TestClient(app) as test_client:
        yield test_client


def _file() -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["case_id", "activity", "start", "end", "resource"])
    first = datetime(2026, 3, 2, 9)
    for n in range(16):
        start = first + timedelta(days=n // 8, hours=n % 8)
        for index, (step, who) in enumerate((("Ricevi richiesta", f"p{n % 2}"), ("Approvazione ordine", "capo"), ("Paga fornitore", f"p{n % 2}"))):
            begin = start + timedelta(minutes=index * 15)
            writer.writerow([n, step, begin.isoformat(), (begin + timedelta(minutes=10)).isoformat(), who])
    return out.getvalue().encode()


FILE_MAPPING = {"case_id": ["case_id"], "activity": ["activity"], "start": "start", "end": "end", "resource": "resource"}


def _measured(client, headers, process_id):
    return client.get(f"/v1/workspace/processes/{process_id}/measured-parameters", headers=headers)


def test_the_measured_values_come_from_the_last_analysed_log(client):
    headers = _tenant()
    process_id = _process(client, headers)
    assert _measured(client, headers, process_id).json() == {"event_log": None, "parameters": []}

    log_id = _upload(client, headers, process_id, _file(), name="fatture.csv").json()["id"]
    assert _measured(client, headers, process_id).json()["event_log"] is None
    mapped = client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": FILE_MAPPING}, headers=headers)
    assert mapped.status_code == 200, mapped.text

    body = _measured(client, headers, process_id).json()
    assert body["event_log"]["name"] == "fatture.csv"
    found = {(p["kind"], p["target_id"]): p for p in body["parameters"]}
    assert found["arrival", None]["value"] == 60
    assert {found["duration", task]["value"] for task in ("T1", "T2", "T3")} == {10}
    people = {target: p["value"] for (kind, target), p in found.items() if kind == "headcount"}
    assert sorted(people.values()) == [1, 2]
    assert body == _measured(client, headers, process_id).json()


def test_another_tenant_sees_neither_the_values_nor_the_logs(client):
    owner, other = _tenant(), _tenant()
    process_id = _process(client, owner)
    log_id = _upload(client, owner, process_id, _file(), name="riservato.csv").json()["id"]
    client.post(f"/v1/workspace/event-logs/{log_id}/mapping", json={"mapping": FILE_MAPPING}, headers=owner)
    project_id = _project_of(client, owner)

    assert _measured(client, owner, process_id).status_code == 200
    assert _measured(client, other, process_id).status_code == 404
    listed = client.get(f"/v1/workspace/projects/{project_id}/event-logs", headers=owner)
    assert [log["name"] for log in listed.json()] == ["riservato.csv"]
    assert client.get(f"/v1/workspace/projects/{project_id}/event-logs", headers=other).status_code == 404


def _project_of(client, headers) -> str:
    return client.get("/v1/workspace/projects", headers=headers).json()[0]["id"]


def test_a_step_drawn_twice_has_the_same_duration_in_both_boxes():
    drawing = _bpmn(
        '<startEvent id="S"/><task id="A" name="Controlla"/><task id="B" name="Approva"/><task id="A2" name="controlla"/><endEvent id="E"/>'
        + _flows(("S", "A"), ("A", "B"), ("B", "A2"), ("A2", "E"))
    )
    log = EventLog("real", (event("1", "Controlla", "2026-03-02T09:00", "2026-03-02T10:00"),))
    found = measure(log, bpmn_xml=drawing, matches={"Controlla": "A"}, roles={}, windows=OFFICE, timezone="Europe/Rome")
    assert {m.target_id: m.value for m in found if m.kind == "duration"} == {"A": 60, "A2": 60}
