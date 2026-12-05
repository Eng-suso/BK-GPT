"""S0 sul database vero: la vista readiness di un modello appena creato."""

import json

import pytest

from backend.toolsets.simulation_read import read_simulation
from tests.simulation.test_simulation_ir_contract import MINIMAL_BPMN


def test_the_readiness_view_reads_a_real_model(api_client, new_bpmn_model):
    model_id = new_bpmn_model()
    assert api_client.put(f"/v1/workspace/bpmn-models/{model_id}", json={"xml": MINIMAL_BPMN}).status_code == 200

    result = read_simulation.invoke({"view": "readiness", "bpmn_model_id": model_id})
    body = json.loads(result[result.index("{") : result.rindex("}") + 1])

    assert body["status"] == "ok"
    assert body["entity_id"] == model_id
    assert {"elementi_simulati_diversamente", "origine_dei_parametri", "informazioni_mancanti"} <= set(body["payload"])


def test_a_fresh_model_has_no_runs_and_no_as_is(new_bpmn_model):
    model_id = new_bpmn_model()

    runs = read_simulation.invoke({"view": "runs", "bpmn_model_id": model_id})
    scenarios = read_simulation.invoke({"view": "scenarios", "bpmn_model_id": model_id})

    assert "Nessuna simulazione per questo modello." in runs
    assert "AS-IS non ancora salvato, 0 alternative." in scenarios


def test_readiness_without_a_bpmn_says_what_is_missing(new_bpmn_model):
    # Diventa l'esito del tool per il modello (graphs/tool_errors.py), non un crash.
    with pytest.raises(ValueError, match="Salva o genera un BPMN"):
        read_simulation.func(view="readiness", bpmn_model_id=new_bpmn_model())
