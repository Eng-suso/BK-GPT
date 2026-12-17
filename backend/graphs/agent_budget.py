"""Quanto puo' durare un agente prima che il runtime lo fermi.

Il ciclo agente -> tool -> agente di `build_tool_chat_subgraph` non aveva
nessun tetto: ne' di passi di decisione, ne' di chiamate a tool, ne' di tempo.
Finiva quando il modello smetteva di chiedere tool, cioe' quando **il modello**
decideva di aver finito. Con `model_timeout_seconds=45` e un retry, ogni passo
puo' costare fino a novanta secondi, e nessuno stava contando i passi.

Il budget e' politica del runtime, come il budget del loop di engineering e
quello dei tentativi di correzione del canvas: l'agente decide *cosa* fare, il
runtime decide *per quanto*. Non e' una euristica di qualita' - non giudica se
il lavoro e' fatto bene - e' una garanzia di terminazione.

Quattro limiti, perche' i modi di non finire sono quattro:

- `max_decision_steps`: il modello continua a ragionare senza concludere;
- `max_tool_calls`: il modello continua a leggere senza scrivere;
- `deadline_seconds`: tutto procede, ma troppo lentamente perche' qualcuno stia
  ancora aspettando dall'altra parte;
- `max_cost_usd`: tutto procede e in tempo, ma il compito costa piu' di quanto
  vale. Con budget di passi da agente vero (decine, non otto) e' il limite che
  conta: il costo cresce con i passi e con il contesto, non con il tempo.

Quando un budget si esaurisce il turno **non finge di aver finito**: il
sottografo si ferma e lascia in stato il motivo, cosi' chi scrive la risposta
puo' dire che si e' fermato e perche'.
"""

from __future__ import annotations

from dataclasses import dataclass
from time import monotonic

from backend.settings import settings


@dataclass(frozen=True)
class AgentBudget:
    """I limiti di un run agentico, letti dalla configurazione del server."""

    max_decision_steps: int
    max_tool_calls: int
    deadline_seconds: float
    # `None`: nessun tetto di spesa (i test che misurano solo passi e tool).
    max_cost_usd: float | None = None

    @classmethod
    def from_settings(cls) -> "AgentBudget":
        return cls(
            max_decision_steps=max(1, int(settings.agent_max_decision_steps)),
            # Almeno uno: con zero il controllo scatterebbe prima del primo
            # passo, e una configurazione sbagliata renderebbe muto ogni turno
            # invece di togliere i tool.
            max_tool_calls=max(1, int(settings.agent_max_tool_calls)),
            deadline_seconds=max(1.0, float(settings.agent_run_deadline_seconds)),
            # 0 = nessun tetto, come gli altri tetti di spesa dei settings.
            max_cost_usd=float(settings.agent_max_turn_cost_usd) or None,
        )


# Le chiavi di stato del budget. Vivono in `ConversationState`, quindi il tetto
# e' condiviso fra i subagenti di uno stesso scope: tre passate da N passi
# ciascuna non sono tre budget, sono un budget solo.
#
# `ConsultantState` - lo schema del grafo esterno, che e' quello persistito nel
# checkpoint - **non** le dichiara, ed e' voluto: LangGraph filtra lo stato sul
# confine fra schemi diversi, quindi i contatori non sopravvivono al turno. Se
# qualcuno le aggiungesse la', ogni thread arriverebbe al proprio tetto una volta
# sola e poi ogni turno successivo nascerebbe gia' scaduto.
STEPS_KEY = "agent_decision_steps"
TOOL_CALLS_KEY = "agent_tool_calls"
STARTED_AT_KEY = "agent_run_started_at"
EXHAUSTED_KEY = "agent_budget_exhausted"
COST_KEY = "agent_turn_cost_usd"
# Quello che hanno speso le deleghe del turno (`graphs/delegation.py`). Canali a
# somma: due deleghe nello stesso passo partono dagli stessi contatori, e ognuna
# restituisce solo cio' che ha aggiunto, cosi' la spesa di entrambe resta.
DELEGATED_STEPS_KEY = "agent_delegated_steps"
DELEGATED_TOOL_CALLS_KEY = "agent_delegated_tool_calls"
DELEGATED_COST_KEY = "agent_delegated_cost_usd"
# I canali che misurano il turno: chi invoca un sottografo a mano (non come
# nodo) deve passarli, o il sottografo riparte con un budget nuovo.
TURN_BUDGET_KEYS = (STEPS_KEY, TOOL_CALLS_KEY, STARTED_AT_KEY, EXHAUSTED_KEY, COST_KEY)
# Le spese delle deleghe: si passano in ingresso a un sottografo invocato a mano,
# perche' veda quanto ha gia' speso il turno, ma non si riportano indietro: i
# canali sommano, e riportarli li conterebbe due volte.
DELEGATED_BUDGET_KEYS = (DELEGATED_STEPS_KEY, DELEGATED_TOOL_CALLS_KEY, DELEGATED_COST_KEY)


def run_started_at(state: dict) -> float:
    """L'istante di partenza del run, fissato una volta sola.

    Riscriverlo a ogni passo renderebbe la scadenza sempre lontana, cioe'
    inesistente - lo stesso difetto per cui confrontare uno snapshot con se
    stesso rende il controllo di deriva sempre vero.
    """
    started = state.get(STARTED_AT_KEY)
    if isinstance(started, (int, float)) and started > 0:
        return float(started)
    return monotonic()


def turn_spent(state: dict) -> tuple[int, int, float]:
    """Passi, chiamate a tool e spesa del turno: dell'agente piu' delle sue deleghe."""
    return (
        int(state.get(STEPS_KEY) or 0) + int(state.get(DELEGATED_STEPS_KEY) or 0),
        int(state.get(TOOL_CALLS_KEY) or 0) + int(state.get(DELEGATED_TOOL_CALLS_KEY) or 0),
        float(state.get(COST_KEY) or 0.0) + float(state.get(DELEGATED_COST_KEY) or 0.0),
    )


def delegated_spend(result: dict, spent: tuple[int, int, float]) -> dict:
    """Cio' che una delega aggiunge al turno: lo stato finale del delegato meno `spent`.

    Il delegato parte da `turn_spent` di chi delega; la differenza va nei canali
    `DELEGATED_*`, che si sommano, cosi' la spesa si conta una volta sola.
    """
    steps, tool_calls, cost = spent
    return {
        DELEGATED_STEPS_KEY: int(result.get(STEPS_KEY) or 0) - steps,
        DELEGATED_TOOL_CALLS_KEY: int(result.get(TOOL_CALLS_KEY) or 0) - tool_calls,
        DELEGATED_COST_KEY: float(result.get(COST_KEY) or 0.0) - cost,
    }


def shared_start(spent: tuple[int, int, float], budget: AgentBudget, parties: int) -> tuple[int, int, float]:
    """Da dove parte una delega che divide il resto del turno con le altre dello stesso passo.

    Le deleghe chieste insieme partono dallo stesso `turn_spent`: senza dividere,
    ognuna potrebbe spendere tutto il resto e il turno sforerebbe il tetto per il
    numero delle deleghe. Ognuna parte invece come se le altre avessero gia' preso
    la loro parte; `delegated_spend` dal punto di partenza conta solo cio' che spende
    davvero. Almeno un passo e una chiamata a testa, perche' una delega che nasce
    scaduta non legge niente.
    """
    if parties <= 1:
        return spent
    steps, tool_calls, cost = spent

    def start(used: int, cap: int) -> int:
        return max(used, cap - max((cap - used) // parties, 1))

    shared_cost = cost
    if budget.max_cost_usd is not None:
        shared_cost = max(cost, budget.max_cost_usd - (budget.max_cost_usd - cost) / parties)
    return (
        start(steps, budget.max_decision_steps),
        start(tool_calls, budget.max_tool_calls),
        shared_cost,
    )


def exhausted_reason(state: dict, budget: AgentBudget, *, now: float | None = None) -> str | None:
    """Perche' questo run deve fermarsi adesso, se deve.

    Args:
        state: Lo stato del turno, non affidabile.
        budget: I limiti in vigore.
        now: L'istante corrente, iniettabile per i test.

    Returns:
        La ragione tecnica, o `None` se il run puo' proseguire.
    """
    steps, tool_calls, cost = turn_spent(state)
    elapsed = (now if now is not None else monotonic()) - run_started_at(state)

    if steps >= budget.max_decision_steps:
        return (
            f"Budget di passi esaurito: {steps} decisioni su un massimo di "
            f"{budget.max_decision_steps}."
        )
    if tool_calls >= budget.max_tool_calls:
        return (
            f"Budget di chiamate a strumenti esaurito: {tool_calls} su un massimo "
            f"di {budget.max_tool_calls}."
        )
    if elapsed >= budget.deadline_seconds:
        return (
            f"Tempo massimo del turno superato: {int(elapsed)}s su "
            f"{int(budget.deadline_seconds)}s."
        )
    if budget.max_cost_usd is not None and cost >= budget.max_cost_usd:
        return (
            f"Budget di spesa del compito esaurito: {cost:.2f} $ su un massimo di "
            f"{budget.max_cost_usd:.2f} $."
        )
    return None


def response_cost_usd(response) -> float:
    """Quanto e' costata una decisione dell'agente, stimata dal listino.

    Legge i token dalla risposta (`usage_metadata`, che il client in streaming
    chiede con `stream_usage`). Il prezzo e' quello del nome che riporta il
    fornitore se il listino lo conosce, altrimenti quello del modello
    configurato per la chat: il fornitore riporta spesso il nome di uno
    snapshot datato (`gpt-...-2026-05-01`) che il listino non elenca, ed e' la
    stessa scelta di `record_turn_usage`.

    Senza nessun prezzo il costo e' zero: il tetto per compito non inventa una
    spesa che non sa stimare (al ripiego pessimista del contatore fermerebbe
    ogni compito dopo pochi passi). A quel punto il freno e' il tetto
    giornaliero in token dell'installazione (`spend_cap`).
    """
    from backend.llm.prices import estimate_cost, price_for
    from backend.llm.tasks import chat_model
    from backend.llm.usage import extract_tokens

    tokens = extract_tokens(response)
    if not tokens.input and not tokens.output:
        return 0.0
    metadata = getattr(response, "response_metadata", None) or {}
    candidates = (metadata.get("model_name"), metadata.get("model"), chat_model(), settings.openai_model)
    model = next((str(name) for name in candidates if name and price_for(str(name)) is not None), None)
    if model is None:
        return 0.0
    cost = estimate_cost(
        model,
        input_tokens=tokens.input,
        output_tokens=tokens.output,
        cached_input_tokens=tokens.cached_input,
        cache_write_input_tokens=tokens.cache_write_input,
    )
    return float(cost or 0.0)


BUDGET_EXHAUSTED_MESSAGE = (
    "Mi sono fermato prima di finire: questo turno ha superato il tempo, il "
    "numero di passaggi o la spesa che ha a disposizione. Quello che ho salvato resta "
    "salvato, il resto non lo racconto come fatto."
)
