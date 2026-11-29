"""Il compilatore rifa' i modelli BPMN reali.

Ogni modello del PMo Dataset (`datasets/pmo`, 55 modelli BPMN 2.0 pubblicati,
fra cui quelli di Camunda con pool e corsie) viene letto come piano
(`backend/bpmn/plan_import.py`), ricompilato e confrontato con l'originale
(`tests/evals/bpmn_equivalence.py`): stessi nodi con lo stesso tipo e lo
stesso nome, stessi flussi, stesse corsie e pool, stessi message flow, stessa
forma del grafo. Il riferimento e' il modello pubblicato, mai il compilatore.

`KNOWN_DIFFERENT` sono i modelli che il compilatore oggi non sa ancora rifare,
con il perche'. Sono `xfail` **strict**: quando uno torna uguale il test
fallisce finche' non lo si toglie dalla lista. La lista puo' solo accorciarsi.

Il report completo, con le differenze di ogni modello:

    uv run python -m scripts.bpmn_round_trip datasets/pmo/bpmn
"""

from __future__ import annotations

from pathlib import Path

import pytest

PMO = Path(__file__).resolve().parents[2] / "datasets" / "pmo" / "bpmn"

KNOWN_DIFFERENT = {
    "20": "layout: piu' flussi entrano in un parallelo dallo stesso lato",
    "22": "un solo pool senza corsie: il compilatore non disegna la collaborazione",
    "23": "piu' processi espansi in pool diversi, con message flow",
    "24": "piu' processi espansi in pool diversi, con message flow",
    "27": "layout: nessun percorso libero da un gateway alla fine",
    "29": "layout: gateway con quattro rami sullo stesso lato",
    "34": "layout: parallelo con piu' rami sullo stesso lato",
    "36": "layout: gateway con tre rami sullo stesso lato",
    "38": "piu' processi espansi in pool diversi, con message flow",
}


def _cases():
    return [
        pytest.param(path, id=path.stem, marks=pytest.mark.xfail(reason=KNOWN_DIFFERENT[path.stem], strict=True))
        if path.stem in KNOWN_DIFFERENT
        else pytest.param(path, id=path.stem)
        for path in sorted(PMO.glob("*.bpmn"))
    ]


@pytest.mark.parametrize("path", _cases())
def test_the_compiler_rebuilds_a_published_model(path: Path):
    from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml
    from backend.bpmn.plan_import import plan_from_bpmn
    from tests.evals.bpmn_equivalence import compare_models

    original = path.read_text(encoding="utf-8")
    plan = plan_from_bpmn(original)
    produced = semantic_model_to_bpmn_xml(
        build_bpmn_semantic_model(process_id=f"Process_{path.stem}", process_name=plan.title, process=plan)
    )

    comparison = compare_models(original, produced)
    assert comparison.equal, f"PMo {path.stem}:\n" + "\n".join(comparison.differences)


def test_the_reference_set_is_the_whole_pmo_dataset():
    assert len(list(PMO.glob("*.bpmn"))) == 55
