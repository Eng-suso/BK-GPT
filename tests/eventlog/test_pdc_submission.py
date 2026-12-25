"""La consegna al Process Discovery Contest: dai file del concorso al log classificato, senza server."""

from __future__ import annotations

from pathlib import Path
from xml.etree.ElementTree import parse

import pytest

from scripts import pdc_submission
from scripts.benchmark_pdc import children, is_positive, trace_of

USUAL = [("a", "b", "c", "d"), ("a", "c", "b", "d")]


def _write(path: Path, cases: list[tuple[tuple[str, ...], bool | None]], *, namespace: str = "") -> str:
    """Un log come quelli del concorso: senza date, con la classificazione solo se c'e'. Torna il percorso senza estensione."""
    traces = "".join(
        f'<trace><string key="concept:name" value="caso {n}"/>'
        + ("" if positive is None else f'<boolean key="pdc:isPos" value="{str(positive).lower()}"/>')
        + "".join(f'<event><string key="concept:name" value="{step}"/></event>' for step in case)
        + "</trace>"
        for n, (case, positive) in enumerate(cases)
    )
    Path(f"{path}.xes").write_text(f'<?xml version="1.0"?><log xes.version="1.0"{namespace}>{traces}</log>', encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("namespace", ["", ' xmlns="http://www.xes-standard.org/"'])
def test_the_two_programs_go_from_the_training_log_to_the_classified_log(tmp_path: Path, namespace: str):
    good, bad = USUAL[0], ("d", "a", "c")
    training = _write(tmp_path / "training", [(case, None) for case in USUAL * 60], namespace=namespace)
    test = _write(tmp_path / "test", [(good, None), (bad, None), (good, None)], namespace=namespace)
    base = _write(tmp_path / "base", [(bad, None), (good, None), (good, None)], namespace=namespace)
    # Il punto nel nome non e' un'estensione.
    model, classified = str(tmp_path / "models" / "model.v1"), tmp_path / "out" / "test.v1"

    assert pdc_submission.main(["discover", training, model]) == 0
    assert pdc_submission.main(["classify", test, base, model, str(classified)]) == 0

    traces = children(parse(f"{classified}.xes").getroot(), "trace")
    # A parita' il caso non e' piu' vicino di quello base.
    assert [is_positive(trace) for trace in traces] == [True, False, False]
    assert [trace_of(trace) for trace in traces] == [good, bad, good]


def test_traces_marked_as_wrong_are_not_learned(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    learned: list[tuple[str, ...]] = []
    monkeypatch.setattr(pdc_submission, "discover", lambda cases: learned.extend(cases))
    training = _write(tmp_path / "training", [(USUAL[0], True), (("d", "a"), False), (USUAL[1], None)])

    pdc_submission.main(["discover", training, str(tmp_path / "model")])

    assert learned == USUAL


def test_logs_of_different_length_are_refused():
    model = pdc_submission.discover(USUAL * 60)
    with pytest.raises(ValueError, match="2 casi e quello base 1"):
        pdc_submission.classify(model, USUAL, USUAL[:1])


def test_a_case_without_steps_is_judged_like_the_others():
    model = pdc_submission.discover(USUAL * 60)

    # Vuoto contro giusto, giusto contro vuoto, vuoto contro vuoto.
    assert pdc_submission.classify(model, [(), USUAL[0], ()], [USUAL[0], (), ()]) == [False, True, False]
