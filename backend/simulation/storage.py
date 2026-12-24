from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from collections.abc import Callable
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, object_session

from backend.private_logs import Plain
from backend.schemas.simulation import CreateSimulationRunRequest
from backend.schemas.simulation_model import CreateSimulationModelRunRequest
from backend.security import get_current_tenant_id
from backend.settings import settings
from backend.simulation.engine import DEFAULT_ENGINE
from backend.simulation.models import ProsimosScenario, ProsimosSimulationResult
from backend.simulation.queue import LEGACY_STALE_RUN_ERROR, admit, hold_queue, queue_view, reap_stale_runs
from backend.workspace_storage import (
    WorkspaceSimulationRun,
    WorkspaceSimulationRunArtifact,
    WorkspaceSimulationRunLog,
    workspace_connection,
)


logger = logging.getLogger(__name__)


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


# La scadenza dei run morti ora la decide la coda (P0.3): battito, non eta'.
STALE_RUN_ERROR = LEGACY_STALE_RUN_ERROR


def simulation_run_to_dict(
    run: WorkspaceSimulationRun,
    *,
    summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": run.id,
        "bpmn_model_id": run.bpmn_model_id,
        "process_id": run.process_id,
        "scenario_name": run.scenario_name,
        "engine": run.engine,
        "status": run.status,
        "idempotency_key": run.idempotency_key,
        "request": json.loads(run.request_json or "{}"),
        "scenario": json.loads(run.scenario_json or "{}"),
        "result": json.loads(run.result_json or "{}"),
        "outputs": json.loads(run.outputs_json or "[]"),
        # Full-log KPI summary (from the artifact table). Small — always included
        # so run cards / detail can show KPIs without fetching the replay blob.
        "summary": summary,
        "error": run.error,
        "created_at": run.created_at,
        "completed_at": run.completed_at,
        # In coda (con la posizione) o in corso: cosa dire al consulente mentre aspetta.
        "queue": view.model_dump() if (session := object_session(run)) is not None and (view := queue_view(session, run)) else None,
    }


#: Un run piccolo finisce in meno di mezzo secondo: lo stesso invio arrivato subito dopo e' un doppio
#: clic o un ritentativo, non la richiesta di rifarlo.
RESENT_WITHIN = timedelta(seconds=3)


def _already_sent(session: Session, bpmn_model_id: str, keys: list[str]) -> list[WorkspaceSimulationRun]:
    """I run di questo stesso invio, in volo o appena finiti, nell'ordine delle chiavi. Va chiamata col lock della coda."""
    # Prima di dire "ce n'e' gia' uno in volo": uno senza battito non lo e'.
    reap_stale_runs(session)
    found = session.execute(
        select(WorkspaceSimulationRun)
        .where(WorkspaceSimulationRun.tenant_id == get_current_tenant_id())
        .where(WorkspaceSimulationRun.bpmn_model_id == bpmn_model_id)
        .where(WorkspaceSimulationRun.idempotency_key.in_(keys))
        .where(or_(
            WorkspaceSimulationRun.status == "pending",
            and_(WorkspaceSimulationRun.status == "completed", WorkspaceSimulationRun.created_at >= (datetime.now(UTC) - RESENT_WITHIN).isoformat()),
        ))
        .order_by(WorkspaceSimulationRun.id.desc())
    ).scalars().all()
    return sorted(found, key=lambda run: keys.index(run.idempotency_key or ""))


def create_simulation_run(
    *,
    bpmn_model_id: str,
    process_id: str,
    scenario_name: str,
    request: CreateSimulationRunRequest | CreateSimulationModelRunRequest,
    scenario: ProsimosScenario,
    idempotency_key: str | None = None,
    bpmn_xml: str | None = None,
) -> tuple[dict[str, Any], bool]:
    """Il run entra in coda; ``SimulationQueueFull`` se la coda e' piena.

    Se lo stesso run e' gia' in volo, o appena finito, restituisce quello, e ``False``: il controllo sta sotto il
    lock della coda, quindi due invii nello stesso istante non creano due run.
    """
    with workspace_connection() as session:
        hold_queue(session)
        if idempotency_key is not None and (existing := _already_sent(session, bpmn_model_id, [idempotency_key])):
            return simulation_run_to_dict(existing[0]), False
        admit(session)
        run = _new_run(
            bpmn_model_id=bpmn_model_id,
            process_id=process_id,
            scenario_name=scenario_name,
            request=request,
            scenario=scenario,
            idempotency_key=idempotency_key,
            bpmn_xml=bpmn_xml,
        )
        session.add(run)
        session.flush()
        return simulation_run_to_dict(run), True


def create_simulation_run_group(
    *,
    bpmn_model_id: str,
    process_id: str,
    members: list[tuple[CreateSimulationRunRequest, ProsimosScenario, str, str]],
) -> list[dict[str, Any]]:
    """Un gruppo di ripetizioni (SIM-04) in coda, tutto in una transazione.

    ``members``: (richiesta, scenario, chiave di idempotenza, BPMN) di ognuna.
    Se il gruppo e' gia' in volo (lo stesso invio, ritentato) restituisce
    quello: il controllo sta sotto il lock della coda, quindi due invii insieme
    non creano due gruppi. Coda piena: non entra nessuna ripetizione.
    """
    keys = [key for _, _, key, _ in members]
    with workspace_connection() as session:
        hold_queue(session)
        if existing := _already_sent(session, bpmn_model_id, keys):
            return [simulation_run_to_dict(run) for run in existing]
        admit(session, runs=len(members))
        runs = [
            _new_run(
                bpmn_model_id=bpmn_model_id,
                process_id=process_id,
                scenario_name=request.scenario_name,
                request=request,
                scenario=scenario,
                idempotency_key=key,
                bpmn_xml=bpmn_xml,
            )
            for request, scenario, key, bpmn_xml in members
        ]
        session.add_all(runs)
        session.flush()
        return [simulation_run_to_dict(run) for run in runs]


def _new_run(
    *,
    bpmn_model_id: str,
    process_id: str,
    scenario_name: str,
    request: CreateSimulationRunRequest | CreateSimulationModelRunRequest,
    scenario: ProsimosScenario,
    idempotency_key: str | None,
    bpmn_xml: str | None,
) -> WorkspaceSimulationRun:
    return WorkspaceSimulationRun(
        tenant_id=get_current_tenant_id(),
        bpmn_model_id=bpmn_model_id,
        process_id=process_id,
        scenario_name=scenario_name,
        engine=DEFAULT_ENGINE,
        status="pending",
        idempotency_key=idempotency_key,
        request_json=request.model_copy(
            update={"current_bpmn_xml": None}
        ).model_dump_json(),
        scenario_json=json.dumps(scenario.payload, ensure_ascii=False),
        model_json=json.dumps(scenario.model, ensure_ascii=False) if scenario.model is not None else None,
        result_json="{}",
        outputs_json="[]",
        error=None,
        created_at=now_iso(),
        completed_at=None,
        # Il run entra in coda con il BPMN normalizzato: chiunque lo prenda lo esegue.
        bpmn_xml=bpmn_xml,
        attempts=0,
    )


def complete_simulation_run(
    *,
    run_id: int,
    result: ProsimosSimulationResult,
    summary: dict[str, Any] | None = None,
    replay: dict[str, Any] | None = None,
    log_csv: str | None = None,
    worker_id: str | None = None,
) -> dict[str, Any]:
    # Stato, KPI e log nella stessa transazione: chi vede il run "completed"
    # trova anche i suoi KPI e il suo log (B6: il giro della coda li esegue
    # mentre l'API risponde ad altri). Un risultato scartato perche' arrivato
    # dopo la chiusura non lascia dietro di se' nemmeno l'artefatto.
    return _update_simulation_run(
        run_id=run_id,
        status="completed",
        result=result,
        error=None,
        worker_id=worker_id,
        artifact=(summary, replay) if summary is not None or replay is not None else None,
        log_csv=log_csv,
    )


def _write_simulation_log(session: Session, *, run_id: int, log_csv: str) -> None:
    existing = session.get(WorkspaceSimulationRunLog, run_id)
    if existing is None:
        session.add(
            WorkspaceSimulationRunLog(
                run_id=run_id,
                tenant_id=get_current_tenant_id(),
                log_csv=log_csv,
                created_at=now_iso(),
            )
        )
    else:
        existing.log_csv = log_csv


def get_simulation_log_csv(run_id: int) -> str | None:
    """Il CSV del motore di un run del tenant corrente; ``None`` se non c'e'."""
    with workspace_connection() as session:
        run = session.get(WorkspaceSimulationRun, run_id)
        if run is None or run.tenant_id != get_current_tenant_id():
            return None
        row = session.get(WorkspaceSimulationRunLog, run_id)
        return row.log_csv if row is not None else None


def _write_simulation_artifact(
    session: Session,
    *,
    run_id: int,
    summary: dict[str, Any],
    replay: dict[str, Any],
) -> None:
    existing = session.get(WorkspaceSimulationRunArtifact, run_id)
    if existing is None:
        session.add(
            WorkspaceSimulationRunArtifact(
                run_id=run_id,
                tenant_id=get_current_tenant_id(),
                replay_schema_version=settings.sim_replay_schema_version,
                summary_json=json.dumps(summary, ensure_ascii=False),
                replay_json=json.dumps(replay, ensure_ascii=False),
                created_at=now_iso(),
            )
        )
    else:
        existing.replay_schema_version = settings.sim_replay_schema_version
        existing.summary_json = json.dumps(summary, ensure_ascii=False)
        existing.replay_json = json.dumps(replay, ensure_ascii=False)


def get_simulation_replay(run_id: int) -> dict[str, Any] | None:
    """The heavy display artifact — fetched only by the replay endpoint."""
    with workspace_connection() as session:
        run = session.get(WorkspaceSimulationRun, run_id)
        if run is None or run.tenant_id != get_current_tenant_id():
            return None
        artifact = session.get(WorkspaceSimulationRunArtifact, run_id)
        if artifact is None:
            return None
        return {
            "schema_version": artifact.replay_schema_version,
            "replay": json.loads(artifact.replay_json or "{}"),
        }


def get_simulation_run_model(run_id: int) -> tuple[bool, dict[str, Any] | None]:
    """Il modello IR che il run ha simulato.

    ``(False, None)``: il run non c'e' (o e' di un altro tenant).
    ``(True, None)``: il run c'e' ma e' anteriore alla 0033 e il modello non
    e' stato conservato.
    """
    with workspace_connection() as session:
        run = session.get(WorkspaceSimulationRun, run_id)
        if run is None or run.tenant_id != get_current_tenant_id():
            return False, None
        return True, json.loads(run.model_json) if run.model_json else None


def _summary_for(session, run_id: int) -> dict[str, Any] | None:
    artifact = session.get(WorkspaceSimulationRunArtifact, run_id)
    if artifact is None:
        return None
    return json.loads(artifact.summary_json or "{}") or None


def fail_simulation_run(*, run_id: int, error: str, worker_id: str | None = None) -> dict[str, Any]:
    return _update_simulation_run(
        run_id=run_id,
        status="failed",
        result=ProsimosSimulationResult(),
        error=error,
        worker_id=worker_id,
    )


def get_simulation_run(run_id: int) -> dict[str, Any] | None:
    with workspace_connection() as session:
        # E' la rotta che il frontend interroga ogni pochi secondi: e' qui che
        # una simulazione morta deve smettere di sembrare viva.
        reap_stale_runs(session)
        run = session.get(WorkspaceSimulationRun, run_id)
        if run is None or run.tenant_id != get_current_tenant_id():
            return None
        return simulation_run_to_dict(run, summary=_summary_for(session, run_id))


# Le simulazioni lette per trovare l'ultimo gruppo di uno scenario: AS-IS e
# alternative, fino a 20 ripetizioni ciascuna, piu' varianti di sensitivita'.
GROUP_RUNS_READ = 400


def latest_group(runs: list[dict[str, Any]], belongs: Callable[[dict[str, Any]], bool]) -> list[dict[str, Any]]:
    """Le ripetizioni dell'ultimo gruppo fra i run per cui `belongs` vale, in ordine.

    `runs`: le piu' recenti prima (`list_simulation_runs`). Un run senza gruppo e'
    un gruppo da solo. Il gemello (la baseline) e gli esperimenti (ogni scenario)
    scelgono cosi' le ripetizioni da leggere.
    """
    members = [run for run in runs if belongs(run)]
    if not members:
        return []
    group = (members[0].get("request") or {}).get("replication_group")
    if not group:
        return [members[0]]
    return sorted(
        (run for run in members if (run.get("request") or {}).get("replication_group") == group),
        key=lambda run: run["id"],
    )


def list_simulation_runs(bpmn_model_id: str, limit: int | None = None) -> list[dict[str, Any]]:
    """Le simulazioni di un modello, le piu' recenti prima; `limit` legge solo le ultime."""
    with workspace_connection() as session:
        reap_stale_runs(session)
        query = (
            select(WorkspaceSimulationRun)
            .where(WorkspaceSimulationRun.tenant_id == get_current_tenant_id())
            .where(WorkspaceSimulationRun.bpmn_model_id == bpmn_model_id)
            .order_by(WorkspaceSimulationRun.id.desc())
        )
        if limit is not None:
            query = query.limit(limit)
        rows = session.execute(query).scalars().all()
        return [
            simulation_run_to_dict(row, summary=_summary_for(session, row.id))
            for row in rows
        ]


def _update_simulation_run(
    *,
    run_id: int,
    status: str,
    result: ProsimosSimulationResult,
    error: str | None,
    worker_id: str | None = None,
    artifact: tuple[dict[str, Any] | None, dict[str, Any] | None] | None = None,
    log_csv: str | None = None,
) -> dict[str, Any]:
    with workspace_connection() as session:
        run = session.get(WorkspaceSimulationRun, run_id)
        if run is None or run.tenant_id != get_current_tenant_id():
            raise ValueError(f"Simulation run non trovata: {run_id}")

        # Un esecutore dato per morto, il cui run e' tornato in coda o e' di un
        # altro, consegna tardi: il suo esito non vale piu'.
        # Un run gia' preso accetta l'esito solo dal suo esecutore.
        stolen = run.started_at is not None and (worker_id is None or run.worker_id != worker_id)
        if run.status != "pending" or stolen:
            # Arriva un risultato per una simulazione gia' chiusa: quasi sempre
            # una che avevamo dichiarato morta e che invece stava ancora
            # girando. Scriverlo adesso la riporterebbe in vita dopo che il
            # consulente ne ha gia' lanciata un'altra, e cancellerebbe la frase
            # che spiega cosa era successo.
            logger.warning(
                "risultato tardivo per la simulazione %s, gia' %s: scartato",
                run_id,
                Plain(run.status),
            )
            return simulation_run_to_dict(run, summary=_summary_for(session, run_id))

        run.status = status
        run.result_json = json.dumps(result.payload, ensure_ascii=False)
        run.outputs_json = json.dumps(result.outputs, ensure_ascii=False)
        run.error = error
        run.completed_at = now_iso()
        if artifact is not None:
            summary, replay = artifact
            _write_simulation_artifact(session, run_id=run_id, summary=summary or {}, replay=replay or {})
        if log_csv:
            _write_simulation_log(session, run_id=run_id, log_csv=log_csv)
        session.flush()
        updated = simulation_run_to_dict(run)
        if artifact is not None:
            updated["summary"] = artifact[0]
        return updated
