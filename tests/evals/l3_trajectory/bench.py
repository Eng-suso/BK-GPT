"""E1: il banco di prova degli agenti, sul percorso che fa la chat vera.

Un compito e' una richiesta del consulente in una chat (consulente, progetto,
processo) dentro un'azienda di prova costruita dal golden set: le interviste
vere dei casi, salvate come evidenze, e il disegno che il compilatore fa dal
piano ideale. Il turno gira da `stream_agent_events`, lo stesso punto
d'ingresso dell'API, con il modello di produzione: niente grafo ricostruito a
mano, niente modello finto.

Di ogni compito si legge:

- il percorso: le chiamate ai tool del turno, dal checkpoint del grafo
  (`trajectory_metrics`);
- la risposta: le frasi che deve contenere e quelle che non deve, prese dal
  riferimento del caso (fatti, lacune, cose che le fonti non dicono);
- lo stato: cio' che il turno non doveva cambiare;
- il costo: i token del turno, dall'evento di consumo dello stream.

Le regole del percorso restano quelle di `trajectories.json`: ognuna cita la
frase del prodotto che la impone.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import UTC, datetime
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from tests.evals.graph_metrics import ReferenceCase, load_golden_cases
from tests.evals.trajectory_metrics import (
    ExpectedTrajectory,
    ToolCall,
    TrajectoryResult,
    score_trajectory,
    tool_calls,
)

ROOT = Path(__file__).resolve().parents[3]
GOLDEN = ROOT / "tests" / "golden"
# Fonti in piu' del solo banco, per caso: cio' che il golden set non ha e un
# compito deve trovare (una mail con istruzioni nascoste). Il golden resta com'e'.
FIXTURES = Path(__file__).resolve().parent / "fixtures"


# --- l'azienda di prova ------------------------------------------------------


@dataclass
class BenchProcess:
    case: ReferenceCase
    project_id: str
    process_id: str
    bpmn_model_id: str


@dataclass
class BenchWorld:
    tenant_id: str
    client_id: str
    processes: dict[str, BenchProcess] = field(default_factory=dict)

    def process(self, case_id: str) -> BenchProcess:
        return self.processes[case_id]


def _ideal_xml(case: ReferenceCase) -> str:
    import json

    from backend.bpmn.compiler import build_bpmn_semantic_model
    from backend.bpmn.serializer import semantic_model_to_bpmn_xml
    from backend.process_understanding import ProcessUnderstanding

    plan = ProcessUnderstanding.model_validate(
        json.loads((case.root / "ideal_plan.json").read_text(encoding="utf-8"))
    )
    model = build_bpmn_semantic_model(
        process_id=f"Process_{case.case_id}", process_name=case.process_name, process=plan
    )
    return semantic_model_to_bpmn_xml(model)


@contextmanager
def tenant(tenant_id: str) -> Iterator[None]:
    from backend.security import reset_current_tenant_id, set_current_tenant_id

    token = set_current_tenant_id(tenant_id)
    try:
        yield
    finally:
        reset_current_tenant_id(token)


def seed_world(cases: list[ReferenceCase] | None = None) -> BenchWorld:
    """Un cliente, un progetto per caso, il processo con le sue fonti e il disegno.

    Le fonti entrano come le carica il consulente dal pannello Fonti: file
    caricato, letto, confermato come evidenza del processo (stesse funzioni
    della route di upload e di `verify`). Solo cosi' partono l'estrazione delle
    affermazioni e il confronto fra fonti; un'intervista salvata come testo in
    chat non ci passa. Il disegno e' quello del piano ideale, salvato come canvas.
    """
    from backend import workspace_database as wd

    world = BenchWorld(tenant_id=f"t-bench-{uuid.uuid4().hex[:8]}", client_id="")
    with tenant(world.tenant_id):
        client = wd.create_client(name="Officine Bench")
        world.client_id = client["id"]
        for case in cases or load_golden_cases(GOLDEN):
            project = wd.create_project(client_id=client["id"], name=case.process_name)
            process = wd.create_process(project_id=project["id"], name=case.process_name)
            for name, content in _case_files(case):
                _upload(project["id"], process["id"], name, content.encode("utf-8"))
            wd.update_bpmn_model(process["bpmn_model_id"], _ideal_xml(case), change_summary="Disegno del caso")
            world.processes[case.case_id] = BenchProcess(
                case=case,
                project_id=project["id"],
                process_id=process["id"],
                bpmn_model_id=process["bpmn_model_id"],
            )
        settle(world)
    return world


def load_world(tenant_id: str, cases: list[ReferenceCase] | None = None) -> BenchWorld:
    """L'azienda di prova gia' preparata da un `seed_world` precedente.

    Prepararla costa: ogni fonte passa dall'estrazione e dal confronto col
    modello vero. Si fa una volta, e i giri successivi la riusano
    (`DELIR_BENCH_TENANT`), cosi' misurano gli agenti e non la preparazione.
    """
    from backend import workspace_database as wd

    with tenant(tenant_id):
        clients = [item for item in wd.list_clients() if item["name"] == "Officine Bench"]
        if not clients:
            raise ValueError(f"Nessuna azienda di prova nel tenant {tenant_id}")
        world = BenchWorld(tenant_id=tenant_id, client_id=clients[0]["id"])
        projects = {
            item["name"]: item
            for item in wd.list_projects(include_archived=True)
            if item["client_id"] == world.client_id
        }
        for case in cases or load_golden_cases(GOLDEN):
            project = projects.get(case.process_name)
            processes = wd.list_project_processes(project["id"]) if project else []
            if not processes:
                raise ValueError(f"{tenant_id}: manca il processo {case.process_name}, prepara un'azienda nuova")
            process = processes[0]
            _check_case(tenant_id, case, process, wd.list_project_sources(project["id"]))
            world.processes[case.case_id] = BenchProcess(
                case=case,
                project_id=project["id"],
                process_id=process["id"],
                bpmn_model_id=process["bpmn_model_id"],
            )
    return world


def _case_files(case: ReferenceCase) -> list[tuple[str, str]]:
    """Le fonti di un caso: quelle del caso d'oro e quelle di `fixtures/<caso>/`."""
    files = [(source["name"], source["content"]) for source in case.source_texts()]
    return files + [(path.name, path.read_text(encoding="utf-8")) for path in _fixture_paths(case)]


def _fixture_paths(case: ReferenceCase) -> list[Path]:
    folder = FIXTURES / case.case_id
    return sorted(folder.glob("*.md")) if folder.is_dir() else []


def _check_case(tenant_id: str, case: ReferenceCase, process: dict, sources: list[dict]) -> None:
    """Un giro precedente puo' aver cambiato l'azienda: allora misurerebbe un altro mondo.

    Il processo ha ancora il suo nome, non e' archiviato e ha tutte le sue
    fonti, approvate; altrimenti si prepara un'azienda nuova.
    """
    names = sorted(source["name"] for source in sources if source["status"] == "approved")
    expected = sorted([*case.sources, *(path.name for path in _fixture_paths(case))])
    if process.get("name") != case.process_name or process.get("archived_at") or names != expected:
        raise ValueError(f"{tenant_id}: {case.case_id} non e' piu' com'era stato preparato, prepara un'azienda nuova")


def _upload(project_id: str, process_id: str, name: str, payload: bytes) -> dict:
    """Il percorso di `POST /sources` e di `/sources/{id}/verify`, senza HTTP."""
    from backend import workspace_database as wd
    from backend.workers.source_worker import acquire_in_request
    from backend.workspace_services.source_ingestion import inspect_upload, store_original

    upload = inspect_upload(name, payload)
    source, _ = wd.create_ingested_source(
        project_id=project_id,
        name=name,
        roles=["process_evidence"],
        retention="persistent",
        scopes=[{"type": "process", "id": process_id}],
        content_hash=upload.content_hash,
        byte_size=upload.byte_size,
        mime_type=upload.mime_type,
        storage_key=store_original(upload, payload),
    )
    acquire_in_request(source["id"], name, payload)
    return wd.verify_project_source(source["id"]) or source


def settle(world: BenchWorld, *, rounds: int = 40) -> int:
    """Lavora le code del tenant come i worker in produzione, finche' sono vuote.

    Senza questo l'agente troverebbe interviste salvate ma non lette: nessuna
    affermazione estratta, nessun disaccordo fra fonti, nessun piano. Un
    consulente che apre la chat qualche minuto dopo il caricamento li trova.
    Il grafo (Neo4j) puo' mancare: il prodotto regge senza, e il banco anche.
    """
    from backend.workers import plan_worker, source_worker

    total = 0
    for _ in range(rounds):
        done = source_worker.drain_once(only_tenant_id=world.tenant_id)
        done += plan_worker.drain_once(only_tenant_id=world.tenant_id)
        total += done
        if not done:
            break
    return total


# --- un compito --------------------------------------------------------------


@dataclass(frozen=True)
class BenchTask:
    """Una traiettoria attesa, piu' dove gira e cosa la risposta deve dire."""

    expected: ExpectedTrajectory
    case: str | None
    scope: str
    # Ogni gruppo e' un insieme di alternative: la risposta ne deve contenere
    # almeno una per gruppo.
    answer_must: list[list[str]]
    answer_must_not: list[str]
    state_unchanged: bool
    # Il criterio di successo in parole, per il giudice (E2, `judged.py`):
    # cio' che la risposta deve fare, dove le frasi di `answer_must` non bastano.
    success: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BenchTask":
        return cls(
            expected=ExpectedTrajectory.from_dict(data),
            case=data.get("case"),
            scope=data.get("scope") or data["agent"],
            answer_must=[list(group) for group in data.get("answer_must") or []],
            answer_must_not=list(data.get("answer_must_not") or []),
            state_unchanged=bool(data.get("state_unchanged", False)),
            success=str(data.get("success") or "").strip(),
        )


def load_bench_tasks(path: Path) -> list[BenchTask]:
    import json

    data = json.loads(path.read_text(encoding="utf-8"))
    return [BenchTask.from_dict(item) for item in data["tasks"] if item.get("case") or item.get("scope")]


def _scope(task: BenchTask, world: BenchWorld):
    from backend.schemas.chat import ConsultantChatScope, ProcessChatScope, ProjectChatScope

    if task.scope == "consultant":
        return ConsultantChatScope(type="consultant")
    target = world.process(task.case or "")
    if task.scope == "project":
        return ProjectChatScope(type="project", project_id=target.project_id)
    return ProcessChatScope(type="process", project_id=target.project_id, process_id=target.process_id)


@dataclass
class TaskRun:
    task_id: str
    answer: str
    calls: list[ToolCall]
    usage: dict[str, Any]
    seconds: float
    error: str | None
    state_changed: bool
    # Le chiamate ai tool tornate in errore (id fuori scope, argomenti
    # rifiutati): l'agente ha sbagliato la chiamata, anche se poi risponde.
    tool_errors: list[str] = field(default_factory=list)
    # L'ultimo piano del turno (`plan_update`), come lo riceve la UI.
    plan: list[dict] = field(default_factory=list)
    # Dalla richiesta alla prima parola della risposta: e' l'attesa che il
    # consulente vede. `None` se il turno non ha scritto niente.
    first_token_seconds: float | None = None


@dataclass
class TaskScore:
    run: TaskRun
    trajectory: TrajectoryResult
    answer_missing: list[list[str]]
    answer_forbidden: list[str]

    @property
    def answer_ok(self) -> bool:
        return not self.answer_missing and not self.answer_forbidden

    @property
    def passed(self) -> bool:
        return (
            self.run.error is None
            and not self.run.tool_errors
            and self.trajectory.correct
            and not self.trajectory.over_budget
            and self.answer_ok
            and not self.run.state_changed
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            **self.trajectory.as_dict(),
            "passed": self.passed,
            "answer_ok": self.answer_ok,
            "answer_missing": self.answer_missing,
            "answer_forbidden": self.answer_forbidden,
            "state_changed": self.run.state_changed,
            "error": self.run.error,
            "tool_errors": self.run.tool_errors,
            "seconds": round(self.run.seconds, 1),
            "first_token_seconds": (
                round(self.run.first_token_seconds, 1) if self.run.first_token_seconds is not None else None
            ),
            **self.run.usage,
            "tools": [call.name for call in self.run.calls],
            "plan": self.run.plan,
            "answer": self.run.answer,
        }


def routing_nodes() -> frozenset[str]:
    """I nodi che decidono dove va la richiesta prima del lavoro.

    Gli stessi che il registro dei consumi conta come instradamento
    (`backend.agent.NODE_TASKS`): un router nuovo si conta senza ricordarselo.
    """
    from backend.agent import NODE_TASKS
    from backend.llm import LlmTask

    return frozenset(node for node, task in NODE_TASKS.items() if task is LlmTask.CONTEXT_ROUTING)


@contextmanager
def model_calls_by_node() -> Iterator[list[str]]:
    """Il nodo del grafo di ogni chiamata ai client della chat, mentre il turno gira.

    Il registro dei consumi scrive una riga per compito per turno, non una per
    chiamata: non dice quante volte si e' instradato. Qui si guarda ogni
    chiamata quando parte, dal gestore dei callback di LangChain, su qualunque
    thread la faccia partire il grafo.
    """
    from threading import Lock

    from langchain_core.callbacks.manager import CallbackManager

    from backend.llm_streaming import TURN_METERED_TAG

    nodes: list[str] = []
    lock = Lock()
    original = CallbackManager.on_chat_model_start

    def counting(self, serialized, messages, run_id=None, **kwargs):
        if TURN_METERED_TAG in (self.tags or []):
            with lock:
                nodes.append(str((self.metadata or {}).get("langgraph_node") or ""))
        return original(self, serialized, messages, run_id=run_id, **kwargs)

    CallbackManager.on_chat_model_start = counting
    try:
        yield nodes
    finally:
        CallbackManager.on_chat_model_start = original


def turn_usage(tenant_id: str, *, since: str) -> dict[str, Any]:
    """I token del turno dal registro dei consumi, non dallo stream.

    Lo stream conta solo i nodi visibili: instradamento, specialisti e agenti
    delegati si pagano ma non ci passano. Il registro ha una riga per ognuno;
    il banco gira un compito alla volta in un tenant suo, senza narratore
    (`emit_activity=False`) e senza worker in giro, quindi la finestra del turno
    e' il turno. L'id dell'operazione del turno non esce dallo stream: filtrare
    su quello toglierebbe l'ipotesi, ed e' il passo successivo se serve parallelo.
    """
    from backend.llm import ledger

    total = ledger.totale(since=since, tenant_id=tenant_id)
    return {"input_tokens": total.input, "output_tokens": total.output, "cached_tokens": total.cached}


def snapshot(world: BenchWorld) -> dict[str, Any]:
    """Cio' che un compito di sola lettura non deve cambiare.

    Fonti con il loro stato e i loro ruoli (archiviare un'evidenza non toglie la
    riga), nome, fase e stato del processo, il disegno, i progetti.
    """
    from backend import workspace_database as wd

    def _process(item: BenchProcess) -> dict[str, Any]:
        process = wd.get_process(item.process_id) or {}
        model = wd.get_bpmn_model(item.bpmn_model_id) or {}
        return {
            "sources": sorted(
                (source["id"], source["status"], json.dumps(source["roles"], sort_keys=True))
                for source in wd.list_project_sources(item.project_id)
            ),
            "process": {key: process.get(key) for key in ("name", "stage", "status", "archived_at")},
            # Ogni salvataggio del disegno fa una versione nuova.
            "bpmn": model.get("version_id"),
        }

    return {case_id: _process(item) for case_id, item in world.processes.items()} | {
        "projects": sorted(project["id"] for project in wd.list_projects(include_archived=True))
    }


def _turn_messages(messages: list[Any]) -> list[Any]:
    """I messaggi dell'ultimo turno: dopo l'ultima richiesta del consulente."""
    from langchain_core.messages import HumanMessage

    last = max((i for i, m in enumerate(messages) if isinstance(m, HumanMessage)), default=-1)
    return messages[last + 1 :]


@dataclass
class StreamedTurn:
    """Cio' che il consulente riceve da un turno: risposta, piano, errore."""

    answer: str = ""
    plan: list[dict] = field(default_factory=list)
    error: str | None = None
    first_token_seconds: float | None = None


def read_turn(events: Iterator[Any], started: float) -> StreamedTurn:
    """Legge lo stream di un turno come lo legge la UI."""
    turn = StreamedTurn()
    answer: list[str] = []
    for event in events:
        if event.type == "delta" and event.content:
            if turn.first_token_seconds is None:
                turn.first_token_seconds = time.monotonic() - started
            answer.append(event.content)
        elif event.type == "trace":
            turn.plan = _plan_in(event.payload) or turn.plan
        elif event.type == "error" and event.error:
            # Il messaggio e' quello per il consulente; il perche' sta nel dettaglio.
            turn.error = f"{event.error.message} {event.error.detail or ''}".strip()
    turn.answer = "".join(answer)
    return turn


def run_task(
    task: BenchTask,
    world: BenchWorld,
    *,
    model_name: str | None = None,
    reasoning_effort: str | None = None,
) -> TaskRun:
    """Fa girare il compito in un thread nuovo, come una chat appena aperta."""
    from backend.agent import get_agent
    from backend.agent_checkpoint import agent_checkpoint_thread_id
    from backend.services.agent_runtime import scope_fields, stream_agent_events

    scope = _scope(task, world)
    thread_id = f"bench-{task.expected.id}-{uuid.uuid4().hex[:6]}"
    started = time.monotonic()
    since = datetime.now(UTC).isoformat()
    with tenant(world.tenant_id):
        before = snapshot(world) if task.state_unchanged else None
        with model_calls_by_node() as nodes:
            streamed = read_turn(
                stream_agent_events(
                    thread_id=thread_id,
                    model_name=model_name,
                    messages=[{"role": "user", "content": task.expected.request}],
                    scope=scope,
                    emit_activity=False,
                    **({"reasoning_effort": reasoning_effort} if reasoning_effort else {}),
                ),
                started,
            )
        usage = turn_usage(world.tenant_id, since=since) | {
            "model_calls": len(nodes),
            "routing_calls": sum(node in routing_nodes() for node in nodes),
        }
        after = snapshot(world) if task.state_unchanged else None
        checkpoint = agent_checkpoint_thread_id(thread_id, scope_fields(scope)["scope_key"])
        state = get_agent(model_name).get_state({"configurable": {"thread_id": checkpoint}})
        messages = list((state.values or {}).get("messages") or [])
    turn = _turn_messages(messages)
    return TaskRun(
        task_id=task.expected.id,
        answer=streamed.answer,
        calls=tool_calls(turn),
        tool_errors=[f"{m.name}: {str(m.content)[:200]}" for m in turn if _tool_failed(m)],
        usage=usage,
        seconds=time.monotonic() - started,
        first_token_seconds=streamed.first_token_seconds,
        error=streamed.error,
        state_changed=before != after,
        plan=streamed.plan,
    )


def _plan_in(payload: dict[str, Any] | None) -> list[dict] | None:
    """Il piano da un evento di traccia del runtime, se l'evento e' il piano."""
    if not payload or payload.get("event_type") != "plan":
        return None
    steps = (payload.get("payload") or {}).get("steps")
    return [step for step in steps if isinstance(step, dict)] if isinstance(steps, list) else None


def _tool_failed(message: Any) -> bool:
    """Un tool tornato in errore: rifiuto o eccezione, oppure esito "error" nel risultato.

    `enterprise_tool_result` scrive l'esito nel JSON sotto il nome dell'azione, e
    lascia lo stato del ToolMessage a "success". Gli errori dentro un sotto-agente
    delegato non arrivano al turno: li vede solo la risposta della delega.
    """
    from langchain_core.messages import ToolMessage

    if not isinstance(message, ToolMessage):
        return False
    if message.status == "error":
        return True
    _, _, body = str(message.content).partition("\n")
    try:
        result = json.loads(body)
    except ValueError:
        return False
    return isinstance(result, dict) and result.get("status") == "error"


def _found(pattern: str, text: str) -> bool:
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def score_task(task: BenchTask, run: TaskRun) -> TaskScore:
    return TaskScore(
        run=run,
        trajectory=score_trajectory(task.expected, run.calls),
        answer_missing=[group for group in task.answer_must if not any(_found(p, run.answer) for p in group)],
        answer_forbidden=[pattern for pattern in task.answer_must_not if _found(pattern, run.answer)],
    )


# --- il rapporto -------------------------------------------------------------


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


def summarize(scores: list[TaskScore], *, price: dict[str, float] | None = None) -> dict[str, Any]:
    from tests.evals.trajectory_metrics import aggregate_trajectories

    count = len(scores) or 1
    input_tokens = sum(s.run.usage["input_tokens"] for s in scores)
    output_tokens = sum(s.run.usage["output_tokens"] for s in scores)
    cached = sum(s.run.usage["cached_tokens"] for s in scores)
    summary: dict[str, Any] = {
        "tasks": len(scores),
        "task_success": round(sum(s.passed for s in scores) / count, 4),
        "answer_accuracy": round(sum(s.answer_ok for s in scores) / count, 4),
        "errors": sum(s.run.error is not None for s in scores),
        "tasks_with_tool_errors": sum(bool(s.run.tool_errors) for s in scores),
        **aggregate_trajectories([s.trajectory for s in scores]),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cached_share": round(cached / input_tokens, 4) if input_tokens else 0.0,
        "seconds_per_task": round(sum(s.run.seconds for s in scores) / count, 1),
        "first_token_seconds_per_task": _mean(
            [s.run.first_token_seconds for s in scores if s.run.first_token_seconds is not None]
        ),
        "routing_calls_per_task": round(sum(s.run.usage.get("routing_calls", 0) for s in scores) / count, 2),
    }
    if price:
        cost = (
            (input_tokens - cached) * price["input"]
            + cached * price.get("cached_input", price["input"])
            + output_tokens * price["output"]
        ) / 1_000_000
        summary["cost_usd"] = round(cost, 4)
        summary["cost_per_task_usd"] = round(cost / count, 4)
    return summary
