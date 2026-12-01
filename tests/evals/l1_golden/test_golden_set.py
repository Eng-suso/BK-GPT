"""Il golden set sul prodotto: quanto bene DeliR mappa un processo, in numeri.

Si misura cio' che il consulente riceve. Ogni caso passa da «Genera BPMN» come
in produzione (`tests/evals/l1_golden/product_run.py`): interviste salvate,
sintesi per fonte, consolidamento, disegno, revisore, riparazione. Il canvas
salvato, riletto dal database, e' quello che si confronta col riferimento.

`tests/evals/l0_deterministic/test_golden_graph_metrics.py` verifica il tratto
che deve essere esatto - dal piano ideale al disegno - e gira in ogni CI. Qui il
modello e' vero: spento di default, perche' costa chiamate e non e'
deterministico.

    DELIR_GOLDEN_EVAL=1 DELIR_LIVE_LLM=1 uv run pytest tests/evals/l1_golden/test_golden_set.py -q -s

Servono anche le DSN workspace e canonical: il prodotto scrive evidenze, piano e
canvas.

Per ogni caso: confronto col riferimento, verifica di provenance, esito del
revisore e punteggio BEF4LLM del canvas contro quello del piano ideale. Il
rapporto finisce in `tests/golden/reports/<caso>.json`; il piano in
`<caso>.plan.json`, per riprodurre offline un guasto del compilatore senza
ripagare l'estrazione.

Fanno fallire, senza tolleranza, i difetti del runtime: una bozza non
consegnata, un canvas che non coincide con il piano, un piano non corrente.
Un caso `validated` confrontato con `tests/golden/baseline.json` fa fallire il
run se peggiora oltre la tolleranza, o se smette di essere onesto. Un caso
`draft_da_validare` viene misurato e riportato ma non fa fallire le metriche: un
riferimento non ancora firmato da un consulente non e' un metro.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from backend.settings import settings
from tests.live_llm import ENABLED as LIVE_LLM_ENABLED
from tests.live_llm import provider_ready

_ENABLED = os.environ.get("DELIR_GOLDEN_EVAL") == "1"

pytestmark = [
    pytest.mark.live_llm,
    pytest.mark.skipif(
        not _ENABLED
        or not LIVE_LLM_ENABLED
        or not provider_ready()
        or not all((settings.workspace_database_url, settings.canonical_database_url)),
        reason=(
            "golden eval spento: servono DELIR_GOLDEN_EVAL=1, DELIR_LIVE_LLM=1, "
            "il modello dei test (DELIR_TEST_LLM_*) e le DSN"
        ),
    ),
]

GOLDEN = Path(__file__).resolve().parents[2] / "golden"
REPORTS = GOLDEN / "reports"
BASELINE = GOLDEN / "baseline.json"
# I layer del revisore che contano cose, non giudizi: un loro rilievo e' un
# difetto del runtime.
RUNTIME_LAYERS = {"plan_currency", "canvas_plan", "review_plan"}


def _cases():
    from tests.evals.graph_metrics import load_golden_cases

    return load_golden_cases(GOLDEN)


@pytest.mark.parametrize("case", _cases() if _ENABLED else [], ids=lambda case: case.case_id)
def test_the_product_maps_the_golden_case(case):
    from backend.agents.plan_provenance import verify_plan_provenance
    from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml
    from backend.process_understanding import ProcessUnderstanding
    from tests.evals.bef4llm import evaluate as bef4llm
    from tests.evals.graph_metrics import (
        compare,
        knowledge_metrics,
        parse_bpmn,
        plan_shape,
        regressions,
    )
    from tests.evals.l1_golden.product_run import run_product

    run = run_product(case)
    result = run.result
    plan_data = (run.snapshot.process_understanding if run.snapshot else None) or {}
    REPORTS.mkdir(parents=True, exist_ok=True)
    if plan_data:
        (REPORTS / f"{case.case_id}.plan.json").write_text(
            json.dumps(plan_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    assert result.status == "drafted", f"{case.case_id}: {result.reason_code}: {result.reason} {result.issues}"
    assert run.canvas_xml, f"{case.case_id}: il canvas salvato e' vuoto"
    assert run.snapshot is not None and run.snapshot.plan_is_current, f"{case.case_id}: piano non corrente"

    plan = ProcessUnderstanding.model_validate(plan_data)
    conformance = result.conformance
    ideal = ProcessUnderstanding.model_validate(
        json.loads((case.root / "ideal_plan.json").read_text(encoding="utf-8"))
    )
    reference_xml = semantic_model_to_bpmn_xml(
        build_bpmn_semantic_model(process_id=f"Process_{case.case_id}", process_name=case.process_name, process=ideal)
    )
    report = {
        **compare(parse_bpmn(run.canvas_xml), case).as_dict(),
        # Oltre al disegno: il piano cita le fonti, afferma i fatti, dice i
        # disaccordi? Contratto v2 del riferimento (tests/golden/README.md).
        **knowledge_metrics(plan_data, case),
        "status": case.status,
        "draft_metrics": result.metrics,
        "conformance": (
            {
                "verdict": conformance.verdict,
                "repairs": result.conformance_repairs,
                "findings": [item.model_dump(mode="json") for item in conformance.findings],
                "llm_audit": conformance.llm_audit,
            }
            if conformance
            else None
        ),
        "pending_verification": list(result.pending_verification),
        "provenance": verify_plan_provenance(plan, run.sources).summary(),
        "bef4llm": bef4llm(run.canvas_xml, reference_xml=reference_xml).as_dict(),
        "plan": plan_shape(plan_data),
    }
    (REPORTS / f"{case.case_id}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({key: value for key, value in report.items() if key != "plan"}, ensure_ascii=False, indent=2))

    runtime_defects = [
        item.message for item in (conformance.findings if conformance else []) if item.layer in RUNTIME_LAYERS
    ]
    assert runtime_defects == [], f"{case.case_id}: difetti del runtime: {runtime_defects}"

    if case.status != "validated":
        pytest.skip(f"{case.case_id}: riferimento non ancora validato, misurato e non usato come gate")

    baseline = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else {}
    if case.case_id not in baseline:
        pytest.skip(f"{case.case_id}: nessuna baseline registrata, il rapporto la puo' diventare")

    found = regressions(report, baseline[case.case_id])
    assert not found, "regressioni sul golden set:\n" + "\n".join(found)
