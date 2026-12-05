"""La simulazione letta dalle chat, senza aprire il pannello (S0).

Il motore ha ventuno endpoint e nessuna chat poteva usarli: per sapere com'era
andata l'ultima simulazione il consulente apriva il pannello e leggeva da solo
(docs/agents/SIMULAZIONE_MULTI_AGENTE.md, S0). Qui c'e' un solo tool, di sola
lettura, con quattro viste:

- ``runs``: le simulazioni di un modello BPMN, le piu' recenti prima;
- ``run``: una simulazione, con i KPI e il collo di bottiglia, piu' gli
  esperimenti che l'advisor propone su quel collo;
- ``scenarios``: lo scenario attuale (AS-IS) e le alternative salvate;
- ``readiness``: quanto il motore simula davvero del BPMN e da dove vengono i
  parametri.

**Ogni cifra ha un id.** I KPI arrivano come fatti ``[K#]`` con il valore gia'
formattato dal codice: l'agente li cita, non li ricalcola e non ne inventa.
`untraced_figures` dice quali numeri di una risposta non vengono da quei fatti:
e' il controllo di "0 cifre non tracciate".

Lo scope: nella chat processo il runtime controlla prima del tool
(`graphs/scoped_tools.py`) che il modello BPMN sia del processo; la chat
consulente non ha un processo, quindi li' vale solo il tenant. Il tool controlla
in piu' che la simulazione chiesta sia di quel modello, e le letture sono
filtrate per tenant dallo storage. La vista ``runs`` chiude, come il pannello,
le simulazioni rimaste appese a un esecutore morto (`reap_stale_runs`).
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from backend.memory.procedural.skill_loader import message_content_to_text
from backend.toolsets.workspace import enterprise_tool_result

RUNS_LIMIT = 5
TOP_RESOURCES = 3
TOP_ELEMENTS = 5

SimulationView = Literal["runs", "run", "scenarios", "readiness"]

STATUS_LABELS = {
    "pending": "in corso",
    "completed": "completata",
    "failed": "non riuscita",
}
ORIGIN_LABELS = {
    "observed": "osservato nei dati",
    "inferred": "ricavato dai dati",
    "declared": "dichiarato nelle fonti",
    "estimated": "stimato",
    "manual": "inserito a mano",
}
EXPERIMENT_LABELS = {
    "add_resource": "una risorsa in piu'",
    "automate": "automazione di una parte del lavoro",
    "reallocate": "una risorsa spostata da un altro gruppo",
    "remove_step": "un passo senza valore tolto",
}


class ReadSimulationInput(BaseModel):
    view: SimulationView = Field(
        description=(
            "runs: le ultime simulazioni del modello; run: una simulazione (serve run_id); "
            "scenarios: AS-IS e alternative salvate; readiness: cosa il motore simula davvero "
            "e da dove vengono i parametri."
        )
    )
    bpmn_model_id: str = Field(description="Il modello BPMN simulato.")
    run_id: int | None = Field(default=None, description="La simulazione, per la vista run.")


def duration_label(seconds: float | int | None) -> str:
    """Una durata come la legge il consulente: "2 h 15 min", "40 min", "35 s"."""
    if seconds is None:
        return "n/d"
    total = max(0, round(float(seconds)))
    days, rest = divmod(total, 86_400)
    hours, rest = divmod(rest, 3_600)
    minutes, secs = divmod(rest, 60)
    if days:
        return f"{days} g {hours} h"
    if hours:
        return f"{hours} h {minutes} min"
    if minutes:
        return f"{minutes} min"
    return f"{secs} s"


def _number(value: Any, digits: int = 2) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "n/d"
    text = f"{number:,.{digits}f}".replace(",", " ").replace(".", ",")
    return text.rstrip("0").rstrip(",") if "," in text else text


def _percent(fraction: Any) -> str:
    try:
        return f"{round(float(fraction) * 100)}%"
    except (TypeError, ValueError):
        return "n/d"


class _Facts:
    """I KPI di una lettura, ognuno con il suo id `K#`."""

    def __init__(self) -> None:
        self.items: list[dict[str, str]] = []

    def add(self, label: str, value: str) -> str:
        key = f"K{len(self.items) + 1}"
        self.items.append({"id": key, "kpi": label, "valore": value})
        return key


def run_facts(summary: dict | None) -> list[dict[str, str]]:
    """I KPI di una simulazione completata, con id e valore formattato dal codice."""
    if not summary:
        return []
    facts = _Facts()
    cycle = summary.get("cycle") or {}
    waiting = summary.get("waiting") or {}
    processing = summary.get("processing") or {}
    cost = summary.get("cost") or {}
    facts.add("Casi completati", _number(summary.get("casesCompleted"), 0))
    facts.add("Tempo medio di un caso", duration_label(cycle.get("avg")))
    facts.add("Tempo di un caso, 9 casi su 10 entro", duration_label(cycle.get("p90")))
    facts.add("Attesa media per caso", duration_label(waiting.get("avg")))
    facts.add("Quota del tempo passata in attesa", _percent(waiting.get("share")))
    facts.add("Lavorazione media per caso", duration_label(processing.get("avg")))
    facts.add("Costo per caso", _number(cost.get("perCase")))
    facts.add("Casi completati all'ora", _number(summary.get("throughputPerHour")))
    resources = sorted(
        summary.get("byResource") or [], key=lambda row: row.get("utilizationPct") or 0, reverse=True
    )
    for row in resources[:TOP_RESOURCES]:
        facts.add(f"Utilizzo di {row.get('name') or row.get('id')}", f"{_number(row.get('utilizationPct') or 0, 0)}%")
    bottleneck = summary.get("bottleneck") or {}
    factors = bottleneck.get("factors") or {}
    if bottleneck.get("name") and "waitingContribution" in factors:
        facts.add(f"Quota dell'attesa totale che si forma su {bottleneck['name']}", _percent(factors["waitingContribution"]))
    return facts.items


def _run_line(run: dict) -> dict[str, Any]:
    cycle = ((run.get("summary") or {}).get("cycle") or {}).get("avg")
    return {
        "run_id": run.get("id"),
        "scenario": run.get("scenario_name"),
        "stato": STATUS_LABELS.get(str(run.get("status")), str(run.get("status"))),
        "creata": run.get("created_at"),
        "tempo_medio_di_un_caso": duration_label(cycle) if cycle is not None else None,
    }


def _experiments(run: dict) -> list[dict[str, Any]]:
    from backend.simulation.advisor import suggest_experiments

    report = suggest_experiments(run.get("summary"), run.get("scenario"), run.get("request"))
    return [
        {
            "proposta": EXPERIMENT_LABELS.get(item.kind, item.kind),
            "dove": item.target_name or item.pool_name,
            "perche": item.rationale,
            # Stima euristica a un passo: da verificare con un run, non da consegnare.
            "stima_tempo_di_un_caso": _percent(item.estimate.cycle_pct),
            "stima_costo": _percent(item.estimate.cost_pct),
        }
        for item in report.experiments
    ]


def _read_runs(bpmn_model_id: str) -> str:
    from backend.simulation.storage import count_simulation_runs, list_simulation_runs

    lines = [_run_line(run) for run in list_simulation_runs(bpmn_model_id, limit=RUNS_LIMIT)]
    summary = (
        f"{count_simulation_runs(bpmn_model_id)} simulazioni per questo modello; le ultime {len(lines)} sotto."
        if lines
        else "Nessuna simulazione per questo modello."
    )
    return enterprise_tool_result(
        status="ok",
        action="read_simulation_runs",
        entity_type="bpmn_model",
        entity_id=bpmn_model_id,
        summary=summary,
        payload={"simulazioni": lines},
    )


def _read_run(bpmn_model_id: str, run_id: int | None) -> str:
    from backend.simulation.storage import get_simulation_run

    if run_id is None:
        raise ValueError("Per la vista run serve run_id: prendilo dalla vista runs.")
    run = get_simulation_run(run_id)
    # Una simulazione di un altro modello (o di un altro tenant) non si legge da qui.
    if run is None or run.get("bpmn_model_id") != bpmn_model_id:
        raise ValueError(f"La simulazione {run_id} non e' di questo modello BPMN.")
    completed = run.get("status") == "completed"
    # I numeri di una simulazione non finita non sono un risultato: non si danno.
    summary = run.get("summary") if completed else None
    bottleneck = (summary or {}).get("bottleneck") or {}
    warnings = []
    if not completed:
        warnings.append(f"La simulazione e' {STATUS_LABELS.get(str(run.get('status')), run.get('status'))}: niente KPI.")
    if run.get("error"):
        warnings.append(str(run["error"]))
    return enterprise_tool_result(
        status="ok",
        action="read_simulation_run",
        entity_type="simulation_run",
        entity_id=str(run_id),
        summary=(
            "KPI della simulazione: cita ogni cifra con il suo id [K#] e il valore scritto qui, "
            "senza ricalcolarla."
        ),
        payload={
            "simulazione": _run_line(run),
            "kpi": run_facts(summary),
            "collo_di_bottiglia": bottleneck.get("name"),
            "esperimenti_proposti": _experiments(run) if summary else [],
            "seed": (run.get("request") or {}).get("seed"),
        },
        warnings=warnings,
    )


def _read_scenarios(bpmn_model_id: str) -> str:
    from backend.simulation.scenarios import get_scenario_workspace

    workspace = get_scenario_workspace(bpmn_model_id)

    def line(scenario) -> dict[str, Any]:
        return {
            "nome": scenario.name,
            "etichetta": scenario.label,
            "revisione": scenario.revision,
            "modifiche_rispetto_ad_as_is": len(scenario.patch),
            "modifiche_che_non_si_applicano_piu": len(scenario.conflicts),
            "esito_reale_registrato": scenario.outcome is not None,
        }

    return enterprise_tool_result(
        status="ok",
        action="read_simulation_scenarios",
        entity_type="bpmn_model",
        entity_id=bpmn_model_id,
        summary=(
            f"AS-IS {'salvato' if workspace.baseline else 'non ancora salvato'}, "
            f"{len(workspace.alternatives)} alternative."
        ),
        payload={
            "as_is": line(workspace.baseline) if workspace.baseline else None,
            "alternative": [line(item) for item in workspace.alternatives],
        },
    )


def _read_readiness(bpmn_model_id: str) -> str:
    from backend.schemas.workspace import BpmnModelResponse
    from backend.simulation.service import compatibility_report_for_model, scenario_provenance_for_model
    from backend.workspace_database import get_bpmn_model

    model = get_bpmn_model(bpmn_model_id)
    if model is None:
        raise ValueError("Modello BPMN non trovato.")
    bpmn_model = BpmnModelResponse(**model)
    compatibility = compatibility_report_for_model(bpmn_model=bpmn_model, current_bpmn_xml=None)
    provenance = scenario_provenance_for_model(bpmn_model=bpmn_model, current_bpmn_xml=None)
    changed = [item for item in compatibility.elements if item.impact != "none"]
    origins: dict[str, int] = {}
    for element in provenance.elements:
        label = ORIGIN_LABELS.get(element.provenance.origin, element.provenance.origin)
        origins[label] = origins.get(label, 0) + 1
    return enterprise_tool_result(
        status="ok",
        action="read_simulation_readiness",
        entity_type="bpmn_model",
        entity_id=bpmn_model_id,
        summary=(
            f"{compatibility.kpi_affecting} elementi del BPMN il motore li simula in modo "
            "diverso da come sono disegnati, e questo sposta i KPI."
            if compatibility.kpi_affecting
            else "Il motore simula il BPMN come e' disegnato, senza differenze che spostano i KPI."
        ),
        payload={
            "elementi_simulati_diversamente": [
                {"elemento": item.name or item.element_id, "come": item.simulated_as, "nota": item.note}
                for item in changed[:TOP_ELEMENTS]
            ],
            "prontezza_della_discovery": provenance.readiness_score,
            "fiducia_nel_processo": provenance.process_confidence,
            "informazioni_mancanti": provenance.missing_information[:TOP_ELEMENTS],
            "origine_dei_parametri": origins,
        },
    )


@tool("read_simulation", args_schema=ReadSimulationInput)
def read_simulation(view: SimulationView, bpmn_model_id: str, run_id: int | None = None) -> str:
    """Legge la simulazione di un modello BPMN, senza cambiare niente.

    Usalo quando il consulente chiede com'e' andata una simulazione, cosa
    rallenta il processo, che alternative ci sono o quanto fidarsi dei numeri.
    Parti da view="runs" per trovare la simulazione, poi view="run". Nelle
    risposte cita ogni cifra con il suo id [K#] e il valore che il tool
    restituisce: non ricalcolare, non arrotondare in altro modo, non aggiungere
    numeri. Le stime degli esperimenti proposti sono euristiche da verificare
    con una simulazione: dillo.
    """
    if view == "runs":
        return _read_runs(bpmn_model_id)
    if view == "run":
        return _read_run(bpmn_model_id, run_id)
    if view == "scenarios":
        return _read_scenarios(bpmn_model_id)
    return _read_readiness(bpmn_model_id)


# Un numero in una risposta, con il % se c'e' ("30%" non e' tracciato da
# "1 h 30 min"). Lo spazio separa le migliaia solo davanti a tre cifre ("1 200"):
# "passo 2 3 volte" sono due numeri.
_FIGURE = re.compile(r"\d{1,3}(?:[ \u00a0]\d{3})+(?:[.,]\d+)?%?|\d+(?:[.,]\d+)*%?")
# I riferimenti ai fatti non sono cifre del consulente: [K12] e' un id.
_FACT_REF = re.compile(r"\[K\d+\]")


def _figures(text: str) -> set[str]:
    return {match.replace("\u00a0", " ") for match in _FIGURE.findall(_FACT_REF.sub(" ", text))}


# Numeri di un risultato che non sono cifre da citare: id, seed, date.
_NOT_FIGURES = {"id", "run_id", "seed", "creata", "entity_id", "revisione"}


def _values(node: Any) -> list[str]:
    if isinstance(node, dict):
        return [text for key, value in node.items() if key not in _NOT_FIGURES for text in _values(value)]
    if isinstance(node, list):
        return [text for item in node for text in _values(item)]
    return [] if node is None or isinstance(node, bool) else [str(node)]


def _reported_figures(text: str) -> set[str]:
    """Le cifre che un testo riporta: in un risultato JSON, i valori senza id e date."""
    try:
        data = json.loads(text[text.index("{") : text.rindex("}") + 1])
    except ValueError:
        # Una domanda, un risultato non JSON o troncato dal runtime: tutto il testo.
        return _figures(text)
    return {figure for value in _values(data) for figure in _figures(value)}


def untraced_figures(answer: str, sources: list[str]) -> set[str]:
    """I numeri della risposta che nessuna fonte riporta.

    Un numero e' tracciato se compare, scritto uguale, in una fonte: un
    risultato di tool (per i KPI il valore gia' formattato dal codice; id, seed
    e date non contano) o la domanda del consulente.
    """
    known: set[str] = set()
    for source in sources:
        known |= _reported_figures(source)
    return _figures(answer) - known


# Contare ("3 alternative", "il passo 2") non e' citare un KPI.
_SMALL_COUNT = re.compile(r"\d")


def _read_ok(message: Any) -> bool:
    return (
        isinstance(message, ToolMessage)
        and message.name == read_simulation.name
        and getattr(message, "status", "success") != "error"
    )


def simulation_figures_have_a_source(state: dict, answer: str) -> list[str]:
    """Controllo della risposta: le cifre di un turno che ha letto la simulazione.

    Gira solo se nel turno una lettura di `read_simulation` e' riuscita. Sono
    fonti i risultati di tool e la domanda del turno, e le letture della
    simulazione dei turni prima (l'agente puo' ripetere un KPI gia' letto). Le
    cifre di una sola unita' senza % sono conteggi, non KPI.
    """
    messages = list(state.get("messages") or [])
    start = max((i for i, message in enumerate(messages) if isinstance(message, HumanMessage)), default=0)
    turn = messages[start:]
    if not any(_read_ok(message) for message in turn):
        return []
    sources = [
        message_content_to_text(message.content)
        for index, message in enumerate(messages)
        if _read_ok(message) or (index >= start and isinstance(message, (ToolMessage, HumanMessage)))
    ]
    untraced = sorted(figure for figure in untraced_figures(answer, sources) if not _SMALL_COUNT.fullmatch(figure))
    if not untraced:
        return []
    return [
        "Queste cifre della risposta non vengono dalla simulazione letta: "
        + ", ".join(untraced)
        + ". Prendile come non verificate."
    ]
