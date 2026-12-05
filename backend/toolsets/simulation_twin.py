"""Il gemello AS-IS letto da un agente (S1): `assess_twin` e il suo controllo.

Il tool restituisce due cose (`content_and_artifact`):

- il **testo** per l'agente, nelle parole del consulente, con le cifre gia'
  scritte dal codice (le cita, non le ricalcola);
- l'**artefatto** `TwinReport` (`simulation/twin.py`), intatto: e' quello che
  passa agli altri agenti della squadra. Non lo scrive il modello.

Il controllo della risposta (`twin_answer_is_the_codes`) vale ovunque il tool
arrivi: le cifre devono venire dalle letture, e lo stato del gemello detto
nella risposta deve essere quello del codice. "Validato" lo decide il codice
(regola 2 di docs/agents/SIMULAZIONE_MULTI_AGENTE.md): una risposta che chiama
validato un gemello che non lo e' viene segnata.
"""

from __future__ import annotations

import re
from typing import Any

from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from backend.graphs.agent_plan import ANSWER_CHECK_METADATA_KEY
from backend.simulation.twin import STATUS_LABELS, TwinReport, assess_twin as assess_twin_report
from backend.toolsets.simulation_read import _percent, duration_label, simulation_figures_have_a_source
from backend.toolsets.workspace import enterprise_tool_result

ASSESS_TWIN_TOOL_NAME = "assess_twin"
TOP_GAPS = 5
TOP_PARAMETERS = 12


class AssessTwinInput(BaseModel):
    bpmn_model_id: str = Field(description="Il modello BPMN del processo di cui valutare il gemello AS-IS.")


def _fidelity(report: TwinReport) -> dict[str, Any] | None:
    fidelity = report.fidelity
    if fidelity is None:
        return None
    return {
        "casi_del_log_reale": fidelity.reference_cases,
        "ripetizioni_simulate": fidelity.replications,
        "tempo_medio_di_un_caso_reale": duration_label(fidelity.cycle_real_s),
        "tempo_medio_di_un_caso_simulato": duration_label(fidelity.cycle_simulated_s),
        "scarto_sul_tempo_di_un_caso_con_incertezza": _percent(fidelity.cycle_error),
        "differenza_dei_percorsi": _percent(fidelity.path_distance),
    }


def twin_payload(report: TwinReport) -> dict[str, Any]:
    """Il rapporto come lo legge l'agente: parole del consulente, cifre scritte dal codice."""
    sources: dict[str, int] = {}
    for parameter in report.parameters:
        sources[parameter.source] = sources.get(parameter.source, 0) + 1
    return {
        "stato": report.status_label,
        "perche": report.reasons,
        "fedelta": _fidelity(report),
        "fonti_dei_parametri": sources,
        "parametri": [
            {"tipo": p.kind, "elemento": p.name, "fonte": p.source, "riferimenti": p.references}
            for p in report.parameters[:TOP_PARAMETERS]
        ],
        "lacune": [
            {
                "cosa": gap.what,
                "perche": gap.why,
                "peso_nel_tempo_dei_casi": _percent(gap.weight) if gap.weight is not None else "non noto",
            }
            for gap in report.gaps[:TOP_GAPS]
        ],
        "ordine_delle_lacune": report.gap_order,
        "simulazioni_della_baseline": report.baseline.run_ids,
    }


@tool(ASSESS_TWIN_TOOL_NAME, args_schema=AssessTwinInput, response_format="content_and_artifact")
def assess_twin(bpmn_model_id: str) -> tuple[str, dict]:
    """Valuta il gemello AS-IS del processo: quanto e' fedele e cosa manca, senza cambiare niente.

    Dice lo stato del gemello (validato, da calibrare, costruito solo dalle fonti,
    insufficiente) e perche', da dove viene ogni parametro, la fedelta' misurata
    sull'event log se c'e', e le lacune in ordine di peso. Lo stato lo decide il
    codice: riportalo com'e', con le sue ragioni. Cita le cifre come sono scritte
    qui. Le lacune diventano domande per il consulente, nell'ordine dato.
    """
    report = assess_twin_report(bpmn_model_id)
    content = enterprise_tool_result(
        status="ok",
        action=ASSESS_TWIN_TOOL_NAME,
        entity_type="bpmn_model",
        entity_id=bpmn_model_id,
        summary=f"Il gemello AS-IS e' {report.status_label}. Riporta questo stato, con le sue ragioni.",
        payload=twin_payload(report),
    )
    return content, report.model_dump()


TWIN_AGENT_CONTRACT = f"""
Sei l'AS-IS Twin Agent: il tuo mestiere e' dire quanto il gemello simulato del processo
attuale somiglia al processo reale, e cosa manca per fidarsene.
1. Chiama {ASSESS_TWIN_TOOL_NAME} con il bpmn_model_id del contesto operativo. Se serve il
   dettaglio di una simulazione, usa read_simulation.
2. Lo stato del gemello lo decide il codice: riportalo con le sue parole e le sue ragioni.
   Non chiamare validato un gemello che non lo e'; un gemello non validato da' stime.
3. Ogni parametro ha una fonte: di' quanti vengono da dati, fonti, consulente, e quanti
   sono valori di partenza del motore.
4. Le lacune diventano domande per il consulente, nell'ordine dato e con il suo perche'
   (l'ordine e' un'euristica: dillo). Non inventare lacune che il rapporto non ha.
5. Non lanci simulazioni e non cambi parametri: se serve una simulazione della baseline
   con ripetizioni, o un event log, mettilo nei punti aperti.
""".strip()


def latest_twin_report(messages: list) -> TwinReport | None:
    """L'ultimo `TwinReport` letto nel turno (l'artefatto di `assess_twin`)."""
    for message in reversed(messages):
        if (
            isinstance(message, ToolMessage)
            and message.name == ASSESS_TWIN_TOOL_NAME
            and getattr(message, "status", "success") != "error"
            and isinstance(message.artifact, dict)
        ):
            return TwinReport(**message.artifact)
    return None


# "validato" detto in positivo: non "non validato", non "non e' (ancora) validato".
_VALIDATED = re.compile(r"(?<![a-z])validat[oa](?![a-z])", re.IGNORECASE)
_NEGATED = re.compile(r"\bnon\s+(?:e'|è|ancora|e' ancora|è ancora|risulta|puo' dirsi|si puo' dire)?\s*$", re.IGNORECASE)


def _claims_validated(text: str) -> bool:
    return any(not _NEGATED.search(text[max(0, match.start() - 30) : match.start()]) for match in _VALIDATED.finditer(text))


def twin_status_is_the_codes(state: dict, answer: str) -> list[str]:
    """La risposta dice lo stato del gemello che il codice ha deciso, e non lo promuove."""
    report = latest_twin_report(list(state.get("messages") or []))
    if report is None:
        return []
    problems = []
    label = STATUS_LABELS[report.status]
    if report.status != "validato" and _claims_validated(answer):
        problems.append(
            f"La risposta presenta il gemello come validato, ma il codice dice: {label}. "
            "Correggi: un gemello non validato da' stime, non previsioni."
        )
    if label.lower() not in answer.lower():
        problems.append(f"La risposta non dice lo stato del gemello: {label}.")
    return problems


def twin_answer_is_the_codes(state: dict, answer: str) -> list[str]:
    """Controllo della risposta di `assess_twin`: lo stato del codice e cifre con fonte."""
    return [*twin_status_is_the_codes(state, answer), *simulation_figures_have_a_source(state, answer)]


assess_twin.metadata = {ANSWER_CHECK_METADATA_KEY: twin_answer_is_the_codes}
