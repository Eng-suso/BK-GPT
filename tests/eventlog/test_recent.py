"""Le risposte tenute pronte: si rifanno solo quando devono, e non occupano memoria per sempre."""

from __future__ import annotations

import time

import pytest

from backend.eventlog import questions, workbench
from backend.eventlog.mapping import ColumnMapping
from backend.eventlog.recent import Recent
from tests.eventlog.test_eventlog_api import MAPPING
from tests.eventlog.test_eventlog_import import ERP_CSV


def test_the_least_used_answer_leaves_first():
    recent: Recent[str] = Recent(2)
    made = []

    def ask(name: str) -> str:
        return recent.get((name,), lambda: made.append(name) or name.upper())

    assert [ask(name) for name in ("a", "b", "a", "c", "a", "b")] == ["A", "B", "A", "C", "A", "B"]
    assert made == ["a", "b", "c", "b"]


def test_a_failed_answer_is_asked_again():
    recent: Recent[int] = Recent(2)

    def fail() -> int:
        raise ValueError("no")

    with pytest.raises(ValueError):
        recent.get(("a",), fail)
    assert recent.get(("a",), lambda: 1) == 1


def test_answers_leave_when_nobody_asks():
    recent: Recent[int] = Recent(2, idle=0.05)
    assert recent.get(("a",), lambda: 1) == 1
    deadline = time.monotonic() + 5
    while recent._found and time.monotonic() < deadline:
        time.sleep(0.01)
    assert recent.get(("a",), lambda: 2) == 2


def _cases(file: workbench.LogFile, mapping: ColumnMapping) -> list[str]:
    return workbench.run(file, mapping, lambda prepared: sorted(prepared.mapped()[0].cases()))


def test_a_small_file_is_read_once_and_each_mapping_has_its_events():
    workbench.close()
    payload, reads = ERP_CSV.encode(), []

    def load() -> bytes:
        reads.append(1)
        return payload

    def file(delimiter: str | None, content: str = "uno") -> workbench.LogFile:
        return workbench.LogFile("erp.csv", content, len(payload), delimiter, load)

    mapping = ColumnMapping.model_validate(MAPPING)
    preview = workbench.run(file(None), None, questions.preview)
    by_order = mapping.model_copy(update={"case_id": mapping.case_id[:1]})
    assert [_cases(file(preview.delimiter), used) for used in (mapping, by_order, mapping)] == [
        ["PO-1 · 1", "PO-2 · 1"], ["PO-1", "PO-2"], ["PO-1 · 1", "PO-2 · 1"],
    ]
    assert len(reads) == 1

    workbench.run(file(None, "due"), None, questions.preview)
    assert len(reads) == 2
    workbench.close()
