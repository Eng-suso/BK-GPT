"""La delega vera fra agenti (H1.3).

Prima, quando il lavoro era di un progetto o di un processo, il Consulente
rispondeva "apri la chat processo": il consulente faceva da router fra le chat
(docs/agents/ANALISI_HARNESS_AGENTI.md, problema 4 e V7). `prepare_delegation_payload`
preparava una consegna che nessuno leggeva.

Qui c'e' `delegate`: l'agente che delega manda un compito a uno specialista con
scope proprio (un progetto o un processo), lo specialista lavora nel suo
contesto pulito con i suoi tool di lettura, e restituisce **un rapporto
tipizzato** (`DelegationReport`), non prosa. Chi delega integra il rapporto
nella sua risposta.

Confini, voluti:

- **sola lettura.** Lo specialista delegato legge e analizza; non scrive. Una
  scrittura in un altro scope chiede la conferma del consulente nel thread dove
  avviene, e la conferma a meta' di un compito arriva con le approvazioni
  (interrupt) del kernel, non prima. Il rapporto dice cosa andrebbe scritto.
- **scope verificato.** Il processo o il progetto delegato si legge nel tenant;
  un processo deve essere del progetto indicato. Nella chat progetto il runtime
  controlla gia' che il processo sia di quel progetto (`scoped_tools`).
- **niente catene.** Lo specialista delegato non ha `delegate`.
- **muto.** I suoi token non vanno nello stream (`unstreamed_config`): il
  consulente legge la risposta di chi ha delegato; vede pero' i passi del
  delegato fra le attivita' del turno.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import InjectedToolCallId, tool
from langgraph.prebuilt import InjectedState
from langgraph.types import Command
from pydantic import BaseModel, Field

from backend.agents.scope_guard import (
    active_scope,
    assert_process_in_scope,
    assert_project_in_scope,
    bind_active_scope,
)
from backend.graphs.agent_budget import (
    COST_KEY,
    STARTED_AT_KEY,
    STEPS_KEY,
    TOOL_CALLS_KEY,
    AgentBudget,
    delegated_spend,
    shared_start,
    turn_spent,
)
from backend.graphs.agent_plan import (
    ANSWER_CHECK_METADATA_KEY,
    NOTE_MESSAGE_NAME,
    open_plan_steps,
    run_verifiers,
    tool_answer_checks,
)
from backend.graphs.common import ConversationState, build_tool_chat_subgraph, message_text
from backend.graphs.scoped_tools import BOUND_KEYS, bind_scope_tools, scope_refusal, written_id
from backend.private_logs import Plain
from backend.schemas.chat import ProcessChatScope, ProjectChatScope, chat_scope_key
from backend.llm_streaming import unstreamed_config
from backend.toolsets.workspace import enterprise_tool_result

logger = logging.getLogger(__name__)

DELEGATE_TOOL_NAME = "delegate"
REPORT_TOOL_NAME = "submit_delegation_report"
REPORT_KEY = "delegation_report"

DelegationTarget = Literal["project", "process", "twin", "experiment"]
# Gli specialisti che lavorano sullo scope di un processo: il gemello AS-IS (S1)
# e l'Experiment Runner (S2) sono agenti della simulazione del processo.
PROCESS_TARGETS = ("process", "twin", "experiment")


class ReportFact(BaseModel):
    claim: str = Field(min_length=1, max_length=400, description="Un fatto trovato, in una frase.")
    source: str = Field(
        min_length=1,
        max_length=200,
        description="Da dove viene: il tool o il record letto (per una cifra della simulazione, il suo [K#]).",
    )


class DelegationReport(BaseModel):
    status: Literal["done", "partial", "blocked"] = Field(
        description="done: compito fatto; partial: fatto in parte; blocked: non si e' potuto fare."
    )
    answer: str = Field(
        min_length=1,
        max_length=4_000,
        description="Il risultato per chi ha delegato, nelle parole del consulente: al massimo 120 parole.",
    )
    facts: list[ReportFact] = Field(default_factory=list, max_length=20)
    open_points: list[str] = Field(
        default_factory=list,
        max_length=10,
        description="Cosa manca, cosa non e' verificato, cosa andrebbe scritto e dove.",
    )


class DelegateInput(BaseModel):
    target: DelegationTarget = Field(
        description=(
            "project: l'agente di un progetto; process: quello di un processo; twin: l'agente del "
            "gemello AS-IS di un processo (quanto la simulazione somiglia al processo reale, da "
            "dove vengono i parametri, cosa manca); experiment: l'Experiment Runner di un processo "
            "(se un'alternativa del workspace degli scenari e' davvero meglio dell'AS-IS)."
        )
    )
    project_id: str | None = Field(default=None, description="Il progetto (per target=project; facoltativo per process).")
    process_id: str | None = Field(
        default=None,
        description=(
            "Il processo, per target=process, twin o experiment. Nella chat di un processo "
            "non includere questo campo: vale il processo della chat."
        ),
    )
    task: str = Field(
        min_length=1,
        max_length=2_000,
        description=(
            "Il compito, completo: lo specialista non vede questa conversazione. Scrivi cosa deve "
            "trovare o analizzare e con quali dati che conosci gia'."
        ),
    )
    expected_output: str = Field(
        min_length=1,
        max_length=500,
        description="Cosa ti serve indietro (es. 'stato della discovery e le tre lacune principali').",
    )
    answer_directly: bool = Field(
        default=False,
        description=(
            "true quando la risposta dello specialista e' tutta la risposta al consulente: "
            "lo specialista risponde lui, direttamente, e il turno finisce li'. false quando "
            "devi combinare piu' risultati, aggiungere altro o continuare a lavorare dopo."
        ),
    )


class DelegationState(ConversationState):
    scope_type: str
    scope_key: str
    project_id: str | None
    process_id: str | None
    bpmn_model_id: str | None
    delegation_report: dict | None


@tool(REPORT_TOOL_NAME, args_schema=DelegationReport)
def submit_delegation_report(
    status: str,
    answer: str,
    facts: list[ReportFact] | None = None,
    open_points: list[str] | None = None,
    tool_call_id: Annotated[str, InjectedToolCallId] = "",
) -> Command:
    """Consegna il risultato del compito delegato a chi l'ha chiesto. Chiamalo una volta, alla fine."""
    report = DelegationReport(status=status, answer=answer, facts=facts or [], open_points=open_points or [])
    return Command(
        update={
            REPORT_KEY: report.model_dump(),
            "messages": [ToolMessage(content="Rapporto consegnato.", tool_call_id=tool_call_id, name=REPORT_TOOL_NAME)],
        }
    )


def report_delivered_now(state: dict) -> bool:
    return bool(state.get(REPORT_KEY))


def report_delivered(state: dict) -> list[str]:
    """Verificatore del delegato: senza rapporto il compito non e' consegnato."""
    if report_delivered_now(state):
        return []
    return [f"Il risultato non e' consegnato: chiama {REPORT_TOOL_NAME} con quello che hai trovato."]


DELEGATION_CONTRACT = f"""
Lavori su un compito delegato da un altro agente di DeliR, non in una chat con il consulente.
- Il compito e' nel messaggio; lo scope (progetto o processo) e' nel contesto operativo.
- Leggi in un giro: chiama insieme tutte le letture che servono al compito, non una alla volta.
- Usa solo i tuoi tool di lettura: non puoi scrivere. Se il compito chiede una scrittura,
  dillo nei punti aperti (cosa scrivere e dove), non fingere di averla fatta.
- Chiudi chiamando {REPORT_TOOL_NAME}: la risposta, i fatti con la loro fonte (il tool o il
  record; per una cifra della simulazione il suo [K#] e il valore com'e' scritto), i punti aperti.
- Il rapporto e' materiale per chi ha delegato, non la risposta al consulente: breve.
  La risposta in al massimo 120 parole, senza titoli ne' tabelle; al massimo sei fatti, una
  frase ciascuno; i punti aperti in una riga ciascuno. Solo cio' che chiede "Cosa serve
  indietro": chi delega rilegge tutto il rapporto, e ogni parola in piu' la paga lui.
- Se non riesci, consegna lo stesso con status blocked e il motivo.
""".strip()


DIRECT_ANSWER_CONTRACT = """
Un altro agente di DeliR ti passa la richiesta del consulente: rispondi tu, direttamente a lui.
- La richiesta e' nel messaggio; lo scope (progetto o processo) e' nel contesto operativo.
- Leggi in un giro: chiama insieme tutte le letture che servono alla domanda, non una alla volta.
- Usa solo i tuoi tool di lettura: non puoi scrivere. Se servirebbe una scrittura, di' al
  consulente cosa scrivere e in quale chat confermarla; non fingere di averla fatta.
- La tua risposta e' quella che il consulente legge: nelle sue parole, con le fonti di cio' che
  affermi (per una cifra della simulazione il suo [K#] e il valore com'e' scritto).
- Misura: la risposta alla domanda in testa, poi solo i fatti che la reggono e cio' che manca.
  Niente titoli o schemi per una domanda puntuale; il consulente chiede il dettaglio se gli serve.
- Breve: per una domanda puntuale al massimo 150 parole (la risposta in una o due frasi, poi
  fino a cinque punti con la fonte; cio' che manca in una riga). La lunghezza la decide la
  domanda del consulente, non l'elenco di cose che l'agente che delega ti chiede di coprire.
  Non citare cio' che non risponde alla domanda.
""".strip()


def delegation_task_message(task: str, expected_output: str) -> HumanMessage:
    return HumanMessage(content=f"Compito delegato:\n{task}\n\nCosa serve indietro:\n{expected_output}")


def resolve_target(
    target: DelegationTarget, project_id: str | None, process_id: str | None, *, owners=None
) -> dict[str, str | None]:
    """Lo scope del delegato, letto nel tenant. Un id che non c'e' o non torna e' un errore."""
    from backend.graphs.scoped_tools import _owners

    owners = owners or _owners
    if target in PROCESS_TARGETS:
        if not process_id:
            raise ValueError("Per delegare a un processo serve process_id.")
        owner = owners("process_id", process_id)
        if owner is None:
            raise ValueError(f"Il processo {process_id} non esiste in questo workspace.")
        if project_id and owner["project_id"] != project_id:
            raise ValueError(f"Il processo {process_id} non e' del progetto {project_id}.")
        scope = ProcessChatScope(type="process", project_id=owner["project_id"], process_id=process_id)
        return {
            "scope_type": "process",
            "project_id": scope.project_id,
            "process_id": process_id,
            # Il modello del processo: i tool della simulazione lo chiedono.
            "bpmn_model_id": owner.get("bpmn_model_id"),
            "scope_key": chat_scope_key(scope),
        }
    if not project_id:
        raise ValueError("Per delegare a un progetto serve project_id.")
    from backend.workspace_database import get_project

    if get_project(project_id) is None:
        raise ValueError(f"Il progetto {project_id} non esiste in questo workspace.")
    scope_key = chat_scope_key(ProjectChatScope(type="project", project_id=project_id))
    return {
        "scope_type": "project",
        "project_id": project_id,
        "process_id": None,
        "bpmn_model_id": None,
        "scope_key": scope_key,
    }


def delegated_chat_scope(scope: dict[str, str | None]) -> ProjectChatScope | ProcessChatScope:
    """Lo scope di chat dello specialista, da quello che `resolve_target` ha verificato."""
    if scope["scope_type"] == "process":
        return ProcessChatScope(type="process", project_id=scope["project_id"], process_id=scope["process_id"])
    return ProjectChatScope(type="project", project_id=scope["project_id"])


def _fallback_report(result: dict) -> DelegationReport:
    """Il delegato ha chiuso senza rapporto anche dopo il giro di verifica."""
    last = next(
        (
            m
            for m in reversed(result.get("messages") or [])
            if isinstance(m, AIMessage) and not m.tool_calls and m.name != NOTE_MESSAGE_NAME
        ),
        None,
    )
    text = message_text(last) if last is not None else ""
    return DelegationReport(
        status="partial",
        answer=text[:4_000] or "Lo specialista non ha consegnato un risultato.",
        open_points=["Il risultato non e' stato consegnato nel formato richiesto: verificalo prima di usarlo."],
    )


@dataclass(frozen=True)
class DelegatedAgent:
    graph: Any
    # Lo stesso specialista quando risponde lui al consulente (`answer_directly`):
    # i suoi token vanno nello stream, chi ha delegato non riscrive.
    answer_graph: Any
    # I controlli della risposta che i suoi tool portano (es. le cifre della simulazione).
    answer_checks: list


def tool_artifacts(result: dict) -> list[dict[str, Any]]:
    """Gli artefatti dei tool letti dal delegato, nell'ordine delle chiamate: `{"tool", "artifact"}`.

    Un artefatto lo scrive il codice del tool (es. il `TwinReport` di
    `assess_twin`, un `ComparisonVerdict` per alternativa): passa a chi ha
    delegato intatto, non riassunto dal modello. Tutti, non uno per tool: chi
    confronta tre alternative ne restituisce tre verdetti.
    """
    return [
        {"tool": name, "artifact": artifact}
        for message in result.get("messages") or []
        for name, artifact in artifacts_in(message)
    ]


def artifacts_in(message: Any) -> list[tuple[str, dict]]:
    """Gli artefatti di tool che un messaggio porta, in ordine: il suo, o quelli arrivati con una delega."""
    if not isinstance(message, ToolMessage) or getattr(message, "status", "success") == "error":
        return []
    artifact = message.artifact if isinstance(message.artifact, dict) else None
    if artifact is None or not message.name:
        return []
    if message.name != DELEGATE_TOOL_NAME:
        return [(message.name, artifact)]
    return [
        (item["tool"], item["artifact"])
        for item in artifact.get("artifacts") or []
        if isinstance(item, dict) and isinstance(item.get("tool"), str) and isinstance(item.get("artifact"), dict)
    ]


def artifact_of(message: Any, tool_name: str) -> dict | None:
    """L'ultimo artefatto del tool `tool_name` che un messaggio porta (letto da li', o con una delega)."""
    found = [artifact for name, artifact in artifacts_in(message) if name == tool_name]
    return found[-1] if found else None


def _checked(report: DelegationReport, result: dict, checks: list) -> DelegationReport:
    """Il rapporto passa dai controlli della risposta dei tool letti (es. le cifre della simulazione).

    Il delegato chiude consegnando il rapporto, non scrivendo: i controlli che i
    tool portano con se' (`agent_plan.tool_answer_checks`) leggono il rapporto.
    """
    if not checks:
        return report
    text = "\n".join([report.answer, *(fact.claim for fact in report.facts)])
    problems = run_verifiers(checks, result, text)
    if not problems:
        return report
    return report.model_copy(update={"open_points": [*report.open_points, *problems][:10]})


def build_delegated_agents(
    llm, build_context_messages, tools_by_target: dict[str, list], contracts: dict[str, str] | None = None
) -> dict:
    """Gli specialisti a cui si puo' delegare, uno per target, con i loro tool di lettura.

    Args:
        llm: Il modello del turno.
        build_context_messages: Il prompt dello scope (regole, contesto operativo).
        tools_by_target: I tool di sola lettura di ogni specialista.
        contracts: Il mestiere di uno specialista, oltre al contratto della delega.
    """
    contracts = contracts or {}

    def specialist(target: str, tools: list, contract: str, nodes: tuple[str, str], **ending):
        # Lo stesso specialista, due chiusure: il rapporto a chi delega, o la
        # risposta al consulente (`answer_directly`). Ogni delega e' un compito
        # nuovo: niente checkpoint condiviso fra due deleghe nello stesso passo.
        return build_tool_chat_subgraph(
            state_schema=DelegationState,
            tools=tools,
            llm_with_tools=bind_scope_tools(llm, tools, "project" if target == "project" else "process"),
            build_context_messages=build_context_messages,
            subgraph_contract="\n\n".join(filter(None, [contract, contracts.get(target)])),
            agent_node_name=nodes[0],
            tool_node_name=nodes[1],
            checkpointer=False,
            **ending,
        )

    agents = {}
    for target, read_tools in tools_by_target.items():
        agents[target] = DelegatedAgent(
            graph=specialist(
                target,
                [*read_tools, submit_delegation_report],
                DELEGATION_CONTRACT,
                (f"delegated_{target}_agent", f"delegated_{target}_tools"),
                verifiers=[report_delivered],
                done_when=report_delivered_now,
            ),
            answer_graph=specialist(
                target,
                list(read_tools),
                DIRECT_ANSWER_CONTRACT,
                (f"delegated_{target}_answer", f"delegated_{target}_answer_tools"),
            ),
            answer_checks=tool_answer_checks(read_tools),
        )
    return agents


def _last_tool_calls(state: dict) -> list[dict]:
    last = next((m for m in reversed(state.get("messages") or []) if isinstance(m, AIMessage)), None)
    return last.tool_calls if last is not None else []


def _only_call_of_its_step(state: dict) -> bool:
    """La delega e' l'unica chiamata di tool che l'agente ha fatto in questo passo."""
    return len(_last_tool_calls(state)) == 1


def _delegations_in_its_step(state: dict) -> int:
    """Quante deleghe l'agente ha chiesto nello stesso passo di questa."""
    return sum(1 for call in _last_tool_calls(state) if call.get("name") == DELEGATE_TOOL_NAME)


def final_answer(messages: list) -> list:
    """La chiusura di un agente: i messaggi senza tool call dopo l'ultimo risultato di tool."""
    tail: list = []
    for message in reversed(messages):
        if not isinstance(message, AIMessage) or message.tool_calls:
            break
        tail.append(message)
    tail.reverse()
    return tail if any(message_text(message).strip() for message in tail) else []


def _delegate_command(
    result: dict, spent: tuple[int, int, float], content: str, report: dict | None, tool_call_id: str, answer: list
) -> Command:
    """L'esito della delega nei messaggi di chi ha delegato, con la spesa che il delegato aggiunge."""
    return Command(
        update={
            **delegated_spend(result, spent),
            "messages": [
                ToolMessage(
                    content=content,
                    tool_call_id=tool_call_id,
                    name=DELEGATE_TOOL_NAME,
                    artifact={"report": report, "artifacts": tool_artifacts(result)},
                ),
                # La risposta dello specialista, quando risponde lui: chi ha
                # delegato non la riscrive, e il suo giro finisce li'
                # (`answered_by_tool`).
                *answer,
            ],
        }
    )


def build_delegate_tool(delegated_agents: dict, *, targets: tuple[str, ...]):
    """Il tool `delegate` per un agente che puo' delegare a `targets`."""
    agents = {target: delegated_agents[target] for target in targets}
    allowed = " o ".join(targets)

    @tool(DELEGATE_TOOL_NAME, args_schema=DelegateInput)
    def delegate(
        target: DelegationTarget,
        task: str,
        expected_output: str,
        project_id: str | None = None,
        process_id: str | None = None,
        answer_directly: bool = False,
        *,
        config: RunnableConfig,
        state: Annotated[dict | None, InjectedState] = None,
        tool_call_id: Annotated[str, InjectedToolCallId] = "",
    ) -> Command:
        """Affida un compito di lettura e analisi all'agente di un progetto o di un processo e ne riceve il risultato.

        Usalo quando la richiesta riguarda un progetto o un processo preciso (stato,
        evidenze, lacune, modello, simulazione) invece di dire al consulente di aprire
        un'altra chat. Il compito deve essere completo: lo specialista non vede questa
        conversazione. Ricevi un rapporto con risposta, fatti con fonte e punti aperti:
        usalo nella tua risposta e cita le fonti. Lo specialista non scrive: le scritture
        si fanno nella chat dello scope, con la conferma del consulente (l'Experiment
        Runner mette in coda solo simulazioni di scenari salvati dal consulente).

        Per sapere quanto fidarsi della simulazione di un processo (fedelta' al
        processo reale, fonti dei parametri, cosa chiedere al cliente) delega a twin:
        lo stato del gemello lo decide il codice, riportalo com'e'. Per sapere se
        un'alternativa del workspace degli scenari e' davvero meglio dell'AS-IS delega a
        experiment: l'esito lo decide il codice, con il suo intervallo.
        """
        if target not in agents:
            raise ValueError(f"Da qui si delega solo a: {allowed}.")
        state = state or {}
        # Dalla chat di un processo (o del suo canvas) l'id e' quello della chat:
        # il modello lo ometteva o ne copiava un altro dal contesto. Se manca vale
        # quello della chat; uno diverso si rifiuta con lo stesso controllo del
        # nodo dei tool di scope, anche quando il tool gira fuori da quel nodo.
        if target != "project" and "process_id" in BOUND_KEYS.get(str(state.get("scope_type") or ""), ()):
            process_id = written_id(process_id) or state.get("process_id")
            refusal = scope_refusal(state, {"args": {"process_id": process_id}})
            if refusal:
                raise ValueError(refusal)
        scope = resolve_target(target, project_id, process_id)
        # Lo specialista lavora nel suo scope (sotto), ma una chat vincolata a un
        # progetto o a un processo delega solo dentro il suo: la delega non
        # allarga lo scope di chi delega. La chat del consulente non ne ha uno.
        if getattr(active_scope(), "project_id", None):
            assert_project_in_scope(scope["project_id"])
            assert_process_in_scope(scope["process_id"])
        logger.info("delega a %s %s", Plain(target), scope["process_id"] or scope["project_id"])
        # Il budget e' del turno: il delegato parte da quanto il turno ha gia'
        # speso, e restituisce solo cio' che aggiunge (`agent_budget`).
        # Con altre deleghe nello stesso passo (un confronto) il resto del turno
        # si divide: partono insieme dagli stessi contatori.
        spent = shared_start(turn_spent(state), AgentBudget.from_settings(), _delegations_in_its_step(state))
        steps, tool_calls, cost = spent
        # Lo specialista risponde lui al consulente, con i suoi token nello
        # stream, quando la sua risposta e' tutta la risposta (P2). Non con un
        # piano a passi aperti, che si chiude da chi l'ha scritto, e non con altre
        # chiamate nello stesso passo: il consulente leggerebbe due risposte.
        direct = answer_directly and not open_plan_steps(state) and _only_call_of_its_step(state)
        agent = agents[target]
        # I chokepoint dei tool (`scope_guard`) leggono lo scope attivo del run:
        # per la durata della delega e' quello dello specialista, appena
        # verificato nel tenant. Senza, dalla chat del consulente (nessun
        # progetto) ogni lettura dello specialista veniva rifiutata.
        with bind_active_scope(delegated_chat_scope(scope)):
            result = (agent.answer_graph if direct else agent.graph).invoke(
                {
                    STEPS_KEY: steps,
                    TOOL_CALLS_KEY: tool_calls,
                    COST_KEY: cost,
                    STARTED_AT_KEY: state.get(STARTED_AT_KEY),
                    **scope,
                    "chat_mode": "delegated_answer" if direct else "delegated",
                    "messages": [delegation_task_message(task, expected_output)],
                },
                config if direct else unstreamed_config(config),
            )
        entity_id = scope["process_id"] or scope["project_id"]
        if direct:
            # Se lo specialista non chiude con una risposta, chi ha delegato
            # riceve l'esito e continua lui.
            answer = final_answer(result.get("messages") or [])
            content = enterprise_tool_result(
                status="done" if answer else "blocked",
                action="delegate",
                entity_type=target,
                entity_id=entity_id,
                summary=(
                    "Lo specialista ha risposto direttamente al consulente."
                    if answer
                    else "Lo specialista non ha chiuso con una risposta: rispondi tu con cio' che sai."
                ),
                payload={},
            )
            return _delegate_command(result, spent, content, None, tool_call_id, answer)
        raw = result.get(REPORT_KEY)
        report = DelegationReport(**raw) if raw else _fallback_report(result)
        report = _checked(report, result, agent.answer_checks)
        content = enterprise_tool_result(
            status=report.status,
            action="delegate",
            entity_type=target,
            entity_id=entity_id,
            summary=report.answer,
            payload={"fatti": [fact.model_dump() for fact in report.facts], "punti_aperti": report.open_points},
        )
        return _delegate_command(result, spent, content, report.model_dump(), tool_call_id, [])

    # Chi delega risponde con il rapporto dello specialista: i controlli dei tool
    # dello specialista valgono anche per la sua risposta (es. lo stato del gemello).
    delegate.metadata = {
        ANSWER_CHECK_METADATA_KEY: [check for agent in agents.values() for check in agent.answer_checks]
    }
    return delegate
