"""L'Experiment Runner per gli agenti (S2): `run_experiment`, `compare_scenario` e il loro controllo.

Come il gemello (`simulation_twin.py`), ogni tool restituisce il **testo** per
l'agente, con le cifre gia' scritte dal codice, e l'**artefatto**
`ComparisonVerdict` intatto, che passa agli altri agenti della squadra.

Il verdetto lo decide il codice: `migliora` / `peggiora` solo con un intervallo
che esclude lo zero. Il controllo della risposta (`verdict_is_the_codes`) segna
chi presenta come miglioramento un'alternativa non distinguibile dal caso, e chi
non dice l'esito.
"""

from __future__ import annotations

import re
from typing import Any

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from backend.graphs.agent_plan import ANSWER_CHECK_METADATA_KEY
from backend.graphs.delegation import artifacts_in
from backend.simulation.experiment import MAX_REPLICATIONS, OUTCOME_LABELS, ComparisonVerdict, KpiDelta
from backend.simulation.service import SimulationCapacityError
from backend.simulation.experiment_runner import (
    DEFAULT_REPLICATIONS,
    ExperimentNotReady,
    scenario_verdict,
    start_experiment,
)
from backend.toolsets.simulation_read import (
    COMPARE_SCENARIO_TOOL_NAME,
    RUN_EXPERIMENT_TOOL_NAME,
    _number,
    _percent,
    affirmations,
    duration_label,
    simulation_figures_have_a_source,
)
from backend.toolsets.workspace import enterprise_tool_result

EXPERIMENT_TOOLS = (RUN_EXPERIMENT_TOOL_NAME, COMPARE_SCENARIO_TOOL_NAME)


class CompareScenarioInput(BaseModel):
    bpmn_model_id: str = Field(description="Il modello BPMN del processo.")
    scenario_id: int = Field(description="L'alternativa del workspace degli scenari da confrontare con l'AS-IS.")


class RunExperimentInput(CompareScenarioInput):
    replications: int = Field(
        default=DEFAULT_REPLICATIONS,
        ge=2,
        le=MAX_REPLICATIONS,
        description="Ripetizioni per parte (AS-IS e alternativa), con gli stessi seed.",
    )


def _value(item: KpiDelta, value: float) -> str:
    if item.kpi in {"cycle", "waiting"}:
        return duration_label(abs(value))
    return _number(abs(value))


def _kpi_line(item: KpiDelta) -> dict[str, Any]:
    change = "meno" if item.delta < 0 else "piu'"
    return {
        "kpi": item.label,
        "esito": OUTCOME_LABELS[item.outcome],
        "as_is": _value(item, item.baseline),
        "alternativa": _value(item, item.alternative),
        "differenza": f"{_value(item, item.delta)} in {change}" if item.delta else "nessuna",
        "intervallo": f"da {_signed(item, item.low)} a {_signed(item, item.high)}",
        "probabilita_che_migliori": _probability(item.probability_better),
    }


def _probability(value: float) -> str:
    """Mai "100%" o "0%": con poche ripetizioni la certezza non c'e' (come `formatProbability` del pannello)."""
    if value > 0.99:
        return "> 99%"
    if value < 0.01:
        return "< 1%"
    return _percent(value)


def _signed(item: KpiDelta, value: float) -> str:
    return ("-" if value < 0 else "+") + _value(item, value)


def verdict_payload(verdict: ComparisonVerdict) -> dict[str, Any]:
    """Il verdetto come lo legge l'agente: parole del consulente, cifre scritte dal codice."""
    primary = verdict.primary
    return {
        "alternativa": verdict.alternative_scenario,
        "contro": verdict.baseline_scenario,
        "esito": verdict.outcome_label,
        "kpi_principale": primary.label,
        "kpi": [_kpi_line(item) for item in verdict.kpis],
        # Con piu' alternative insieme l'intervallo e' piu' largo del 95% (Bonferroni).
        "livello_degli_intervalli": _percent(1 - 0.05 / verdict.comparisons) if verdict.comparisons > 1 else "95%",
        "metodo": verdict.method,
        "ripetizioni_per_parte": verdict.replications,
        "alternative_confrontate_insieme": verdict.comparisons,
        "intervallo_abbastanza_stretto": verdict.precise_enough,
        "ripetizioni_consigliate": verdict.replications_suggested,
        "note": verdict.notes,
        "simulazioni": {"as_is": verdict.baseline_run_ids, "alternativa": verdict.alternative_run_ids},
    }


def _verdict_result(action: str, bpmn_model_id: str, verdict: ComparisonVerdict) -> tuple[str, dict]:
    summary = f"«{verdict.alternative_scenario}» contro l'AS-IS: {verdict.outcome_label} sul {verdict.primary.label}."
    if verdict.replications_suggested:
        summary += f" L'intervallo e' largo: con {verdict.replications_suggested} ripetizioni per parte si stringe."
    content = enterprise_tool_result(
        status="ok",
        action=action,
        entity_type="bpmn_model",
        entity_id=bpmn_model_id,
        summary=summary + " Riporta questo esito, con il suo intervallo.",
        payload=verdict_payload(verdict),
    )
    return content, verdict.model_dump()


def _not_ready(action: str, bpmn_model_id: str, reason: str) -> tuple[str, None]:
    content = enterprise_tool_result(
        status="pending",
        action=action,
        entity_type="bpmn_model",
        entity_id=bpmn_model_id,
        summary=f"Ancora nessun verdetto: {reason}",
        payload={},
    )
    return content, None


@tool(COMPARE_SCENARIO_TOOL_NAME, args_schema=CompareScenarioInput, response_format="content_and_artifact")
def compare_scenario(bpmn_model_id: str, scenario_id: int) -> tuple[str, dict | None]:
    """Il verdetto di un'alternativa del workspace contro l'AS-IS, dalle simulazioni gia' fatte.

    Per ogni KPI: valori, differenza, intervallo al 95% ed esito (migliora,
    peggiora, non distinguibile dal caso). L'esito lo decide il codice: riportalo
    com'e'. Se le simulazioni mancano o sono in corso, lo dice.
    """
    try:
        return _verdict_result(COMPARE_SCENARIO_TOOL_NAME, bpmn_model_id, scenario_verdict(bpmn_model_id, scenario_id))
    except ExperimentNotReady as exc:
        return _not_ready(COMPARE_SCENARIO_TOOL_NAME, bpmn_model_id, str(exc))


@tool(RUN_EXPERIMENT_TOOL_NAME, args_schema=RunExperimentInput, response_format="content_and_artifact")
def run_experiment(
    bpmn_model_id: str, scenario_id: int, replications: int = DEFAULT_REPLICATIONS
) -> tuple[str, dict | None]:
    """Mette a confronto un'alternativa salvata nel workspace con l'AS-IS: stesse ripetizioni, stessi seed.

    Lancia solo scenari che il consulente ha salvato; non cambia scenari ne'
    parametri. Rilanciato uguale non rifa' le simulazioni gia' fatte. Se sono
    gia' finite restituisce il verdetto; altrimenti dice quante sono in coda e il
    verdetto si legge dopo con compare_scenario.
    """
    try:
        started = start_experiment(bpmn_model_id, scenario_id, replications)
        if started.pending == 0:
            return _verdict_result(RUN_EXPERIMENT_TOOL_NAME, bpmn_model_id, scenario_verdict(bpmn_model_id, scenario_id))
    except (ExperimentNotReady, ValueError, SimulationCapacityError) as exc:
        # Coda piena o run rifiutato: lo si dice, e il consulente sa cosa fare.
        return _not_ready(RUN_EXPERIMENT_TOOL_NAME, bpmn_model_id, str(exc))
    content = enterprise_tool_result(
        status="ok",
        action=RUN_EXPERIMENT_TOOL_NAME,
        entity_type="bpmn_model",
        entity_id=bpmn_model_id,
        summary=(
            f"Esperimento in coda: «{started.alternative_scenario}» contro «{started.baseline_scenario}», "
            f"{started.replications} ripetizioni per parte con gli stessi seed. Il verdetto si legge con "
            f"{COMPARE_SCENARIO_TOOL_NAME} quando le simulazioni sono finite."
        ),
        payload={
            "simulazioni_in_coda": started.pending,
            "simulazioni": {"as_is": started.baseline_run_ids, "alternativa": started.alternative_run_ids},
        },
    )
    return content, None


EXPERIMENT_AGENT_CONTRACT = f"""
Sei l'Experiment Runner: il tuo mestiere e' dire se un'alternativa del workspace degli
scenari e' davvero meglio dell'AS-IS, o se la differenza potrebbe essere il caso.
1. Leggi il workspace (read_simulation con view=scenarios) per trovare l'alternativa.
   Lavori solo su alternative salvate dal consulente: non ne inventi e non le modifichi.
2. Chiama {COMPARE_SCENARIO_TOOL_NAME}. Se non ci sono simulazioni della versione di oggi,
   chiama {RUN_EXPERIMENT_TOOL_NAME} (5 ripetizioni per parte, se il compito non dice altro).
   Se le simulazioni sono in coda, dillo: il verdetto arriva dopo, non lo anticipi.
3. Se il verdetto chiede piu' ripetizioni (intervallo largo) e il compito lo consente,
   rilancia {RUN_EXPERIMENT_TOOL_NAME} una volta sola, con le ripetizioni consigliate: ogni
   rilancio con un numero diverso rifa' anche quelle gia' fatte. Oltre {MAX_REPLICATIONS} non si
   va, e l'intervallo largo si dice.
4. L'esito lo decide il codice: migliora o peggiora solo con un intervallo che esclude
   lo zero. Una differenza non distinguibile dal caso non e' un miglioramento: dillo cosi'.
5. Cita le cifre come sono scritte nel verdetto, con l'intervallo.
""".strip()


def latest_verdicts(messages: list) -> list[ComparisonVerdict]:
    """I verdetti del turno, uno per alternativa: letti o arrivati da una delega, l'ultimo in ordine vince."""
    found: dict[int | None, ComparisonVerdict] = {}
    for message in messages:
        for name, artifact in artifacts_in(message):
            if name in EXPERIMENT_TOOLS:
                verdict = ComparisonVerdict(**artifact)
                found[verdict.scenario_id] = verdict
    return list(found.values())


# Dire che un'alternativa migliora ("meglio aspettare" non lo dice).
_IMPROVES = re.compile(r"(?<![a-zà])(?:migliora|migliorano|miglioramento|migliore|migliori)(?![a-z])", re.IGNORECASE)
# Come si puo' dire ogni esito senza tradirlo.
_OUTCOME_WORDS = {
    "migliora": ("miglior", "meglio"),
    "peggiora": ("peggior",),
    "non_distinguibile": ("non distinguibil", "non si distingu", "dal caso", "non e' possibile dire", "non si puo' dire"),
}


def verdict_is_the_codes(state: dict, answer: str) -> list[str]:
    """La risposta dice l'esito che il codice ha deciso, e non promuove un'alternativa non distinguibile."""
    verdicts = latest_verdicts(list(state.get("messages") or []))
    if not verdicts:
        return []
    problems = []
    lowered = answer.lower()
    # Un miglioramento si puo' dire dove il codice lo ha trovato: un'alternativa che
    # migliora, o nella stessa frase un KPI che migliora ("il costo per caso migliora").
    improved_kpis = {item.label for v in verdicts for item in v.kpis if item.outcome == "migliora"}
    if all(verdict.outcome != "migliora" for verdict in verdicts):
        unfounded = [
            clause for clause in affirmations(_IMPROVES, answer)
            if not any(label in clause.lower() for label in improved_kpis)
        ]
        if unfounded:
            names = ", ".join(f"«{v.alternative_scenario}»: {v.outcome_label}" for v in verdicts)
            problems.append(
                f"La risposta presenta un miglioramento, ma il codice dice: {names}. "
                "Correggi: senza un intervallo che esclude lo zero non c'e' miglioramento."
            )
    for verdict in verdicts:
        if not any(word in lowered for word in _OUTCOME_WORDS[verdict.outcome]):
            problems.append(f"La risposta non dice l'esito di «{verdict.alternative_scenario}»: {verdict.outcome_label}.")
    return problems


for _tool in (compare_scenario, run_experiment):
    _tool.metadata = {ANSWER_CHECK_METADATA_KEY: [verdict_is_the_codes, simulation_figures_have_a_source]}
