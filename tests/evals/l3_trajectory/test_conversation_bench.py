"""U1: la voce degli agenti su una conversazione a puntate, sul modello vero.

A pagamento, con il doppio permesso dei test live (`tests/live_llm.py`):

    DELIR_LIVE_LLM=1 DELIR_TEST_LLM_ALLOW_OPENAI=1 \\
        pytest tests/evals/l3_trajectory/test_conversation_bench.py -s

`DELIR_VOICE_REPEATS=N` (default 3: la meta di U1 chiede 3 giri su 3) ripete
ogni scenario in un tenant nuovo. Il rapporto, con le risposte intere, finisce in
`tests/evals/l3_trajectory/reports/` (fuori dal repository).

Misura, non gate: fallisce solo se nessun turno arriva a una risposta.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from tests.evals.conversation_metrics import Scenario
from tests.evals.l3_trajectory.conversation import (
    run_conversation,
    run_report,
    score_run,
    seed_conversation_world,
)
from tests.live_llm import skip_unless_live

pytestmark = pytest.mark.live_llm
skip_unless_live()

HERE = Path(__file__).resolve().parent
SCENARIOS = HERE / "fixtures" / "conversations"
REPORTS = HERE / "reports"


def test_the_agents_voice_over_a_conversation():
    repeats = max(1, int(os.environ.get("DELIR_VOICE_REPEATS", "3") or 3))
    reasoning = os.environ.get("DELIR_BENCH_REASONING", "").strip() or None
    scenarios = [
        Scenario.from_dict(json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(SCENARIOS.glob("*.json"))
    ]
    reports = []
    for scenario in scenarios:
        for round_index in range(repeats):
            world = seed_conversation_world(scenario)
            run = run_conversation(scenario, world, reasoning_effort=reasoning)
            report = run_report(scenario, run, score_run(scenario, run)) | {"round": round_index + 1}
            reports.append(report)
            print(f"\n[{'ok' if report['passed'] else 'NO'}] {scenario.id} giro {round_index + 1}/{repeats}")
            for turn in report["turns"]:
                print(f"  turno {turn['turn']} ({turn['kind']}, {turn['words']} parole, {turn['seconds']} s): "
                      f"{'; '.join(turn['violations']) or 'ok'}")
    REPORTS.mkdir(exist_ok=True)
    path = REPORTS / f"voice-{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    passed = sum(report["passed"] for report in reports)
    print(f"\nconversazioni superate: {passed}/{len(reports)}; rapporto: {path}")
    assert any(turn["reply"] for report in reports for turn in report["turns"]), "nessuna risposta"
