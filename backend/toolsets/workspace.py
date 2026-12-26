import logging
from typing import Any, Literal

from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from langgraph.types import Command
from pydantic import BaseModel, Field

from backend import workspace_database
from backend.security import get_current_consultant_id
from backend.agents.scope_guard import assert_project_in_scope
from backend.toolsets.common import format_workspace_result
from backend.schemas.workspace import IsoDate
from backend.workspace_services.brief_writing import (
    DELIVERABLES_DESCRIPTION,
    NEXT_STEP_DESCRIPTION,
    OPEN_ISSUES_DESCRIPTION,
    brief_problems,
)
from backend.workspace_defaults import (
    CLIENT_STATUS_DESCRIPTION,
    PROCESS_STAGE_DESCRIPTION,
    PROCESS_STATUS_DESCRIPTION,
    PROJECT_TRACKED_FIELDS,
    PROJECT_OBJECTIVE_DESCRIPTION,
    PROJECT_PHASE_DESCRIPTION,
    PROJECT_STATUS_DESCRIPTION,
    ClientStatus,
    ProcessStage,
    ProcessStatus,
    ProjectPhase,
    ProjectStatus,
)


def tool_state_write(*, tool_call_id: str, state: dict[str, Any], content: str) -> Command:
    """Build a graph-state update containing typed fields and a reader-facing tool message.
    
    Args:
        tool_call_id (str): Untrusted identifier associated with the tool call.
        state (dict[str, Any]): Untrusted state fields to update according to the
            graph's reducers.
        content (str): Untrusted reader-facing result content.
    
    Returns:
        Command: A state update that includes the supplied fields and a
        ``ToolMessage`` associated with ``tool_call_id``.
    
    The function does not persist state or raise errors explicitly; the graph
    runtime applies the update and its configured reducer semantics.
    """
    return Command(
        update={
            **state,
            "messages": [ToolMessage(content=content, tool_call_id=tool_call_id)],
        }
    )


def enterprise_state_write(
    *,
    tool_call_id: str,
    state: dict[str, Any],
    **result_fields,
) -> Command:
    """
    Create a state update containing a standardized enterprise result envelope.
    
    Args:
        tool_call_id (str): Untrusted tool-call identifier used to associate the result
            with the calling tool.
        state (dict[str, Any]): Untrusted graph state fields to update.
        **result_fields: Untrusted fields used to construct the enterprise result
            envelope.
    
    Returns:
        Command: A graph state update that includes the supplied fields and a
            reader-facing tool message containing the enterprise result.
    """
    return tool_state_write(
        tool_call_id=tool_call_id,
        state=state,
        content=enterprise_tool_result(**result_fields),
    )


def enterprise_tool_result(
    *,
    status: str,
    action: str,
    entity_type: str,
    summary: str,
    entity_id: str | None = None,
    payload: dict | list | None = None,
    warnings: list[str] | None = None,
    next_actions: list[dict] | None = None,
) -> str:
    """
    Builds a standardized workspace result payload for presentation to the reader.
    
    All supplied values are treated as untrusted result data. Missing optional collections
    are represented as empty collections, and the resulting payload always includes status,
    action, entity type, entity identifier, summary, payload, warnings, and next actions.
    This function does not persist data or mutate workspace state.
    
    Args:
        status (str): Untrusted result status.
        action (str): Untrusted action identifier.
        entity_type (str): Untrusted entity type.
        summary (str): Untrusted reader-facing result summary.
        entity_id (str | None): Untrusted identifier of the affected entity.
        payload (dict | list | None): Untrusted result data.
        warnings (list[str] | None): Untrusted warnings associated with the result.
        next_actions (list[dict] | None): Untrusted recommended follow-up actions.
    
    Returns:
        str: Formatted workspace result containing the supplied result fields.
    """
    return format_workspace_result(
        action,
        {
            "status": status,
            "action": action,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "summary": summary,
            "payload": payload or {},
            "warnings": warnings or [],
            "next_actions": next_actions or [],
        },
    )

logger = logging.getLogger(__name__)


class HomeDashboardUpdateInput(BaseModel):
    summary: str = Field(description="Concise dashboard summary to show in Home.")
    priorities: list[str] = Field(default_factory=list, description="Priority items for the consultant.")
    risks: list[str] = Field(default_factory=list, description="Workspace-level risks or blockers.")
    next_actions: list[str] = Field(default_factory=list, description="Concrete next actions to surface.")


class HomeItemInput(BaseModel):
    title: str = Field(description="Short reader-facing item title.")
    reason: str = Field(description="Why this item matters now.")
    owner: str = Field(default="Consult Macro Agent", description="Owner or responsible scope.")
    related_entity_id: str | None = Field(default=None, description="Optional related client/project/process id.")


class ClientRecordInput(BaseModel):
    operation: str = Field(description="Use create, inspect, or summarize. Do not use for hypothetical examples.")
    name: str = Field(description="Client name.")
    sector: str | None = Field(default=None, description="Client sector when the user stated it.")
    status: ClientStatus | None = Field(default=None, description=CLIENT_STATUS_DESCRIPTION)
    owner: str | None = Field(default=None, description="Client owner when the user stated it.")
    contact: str | None = Field(default=None, description="Non-sensitive contact note when provided.")


class MilestoneInput(BaseModel):
    """Un traguardo del progetto, e se e' stato raggiunto."""

    title: str = Field(description="The milestone as the consultant named it.")
    status: Literal["planned", "done"] = Field(
        default="planned",
        description="`done` when the milestone has been reached, `planned` when it is still ahead.",
    )


def milestone_payload(values: list | None) -> list | None:
    """Flatten validated milestone entries into what the database layer stores.

    Args:
        values: Milestone entries as validated by the tool schema: `MilestoneInput`
            instances for the structured form, plain strings for bare titles.

    Returns:
        list | None: The same entries as mappings or strings, or `None` when the
        caller declared no milestone list.
    """
    if values is None:
        return None

    return [value.model_dump() if isinstance(value, MilestoneInput) else value for value in values]


MILESTONES_DESCRIPTION = (
    "Planned milestones, when stated. A plain string is a milestone still ahead; "
    'send {"title": "...", "status": "done"} for one already reached.'
)

MILESTONES_REPLACEMENT_DESCRIPTION = (
    "Full replacement list of milestones. Send every entry you want kept, not only the new ones. "
    "An entry sent as a plain string keeps the state that milestone already had, so listing them "
    'does not reopen what is done; send {"title": "...", "status": "done"} to mark one reached, '
    '"planned" to reopen it.'
)


class ProjectRecordInput(BaseModel):
    """I campi di un progetto, con la stessa definizione che legge il consulente.

    Fase e stato non sono testo libero inventato al volo: il vocabolario e le sue
    definizioni stanno in `workspace_defaults`, e sono gli stessi che la UI mostra
    nel form di modifica.
    """

    client_id: str = Field(description="Id of the client this project belongs to.")
    name: str = Field(description="Project name.")
    objective: str | None = Field(default=None, description=PROJECT_OBJECTIVE_DESCRIPTION)
    phase: ProjectPhase | None = Field(default=None, description=PROJECT_PHASE_DESCRIPTION)
    status: ProjectStatus | None = Field(default=None, description=PROJECT_STATUS_DESCRIPTION)
    progress: int = Field(default=0, description="Completion percentage, 0-100.")
    next_step: str | None = Field(default=None, description=NEXT_STEP_DESCRIPTION)
    milestones: list[MilestoneInput | str] = Field(
        default_factory=list,
        description=MILESTONES_DESCRIPTION,
    )
    open_issues: list[str] = Field(default_factory=list, description=OPEN_ISSUES_DESCRIPTION)
    deliverables: list[str] = Field(default_factory=list, description=DELIVERABLES_DESCRIPTION)


class ProjectUpdateInput(BaseModel):
    """Una modifica parziale: si dichiarano solo i campi che cambiano."""

    project_id: str = Field(description="Id of the project to update.")
    name: str | None = Field(default=None, description="New project name, only when it changes.")
    objective: str | None = Field(default=None, description=PROJECT_OBJECTIVE_DESCRIPTION)
    lead: str | None = Field(
        default=None,
        description="Person who runs this engagement, by name, as the consultant said it.",
    )
    # Stesso validatore del confine HTTP: una data proposta dal modello non e'
    # piu' affidabile di una che arriva dal client, e "prossimo mese" non deve
    # poter entrare nella colonna.
    start_date: IsoDate = Field(
        default=None,
        description="Engagement start date as YYYY-MM-DD. Send it only when the consultant states it.",
    )
    end_date: IsoDate = Field(
        default=None,
        description="Engagement end date as YYYY-MM-DD. Send it only when the consultant states it.",
    )
    phase: ProjectPhase | None = Field(default=None, description=PROJECT_PHASE_DESCRIPTION)
    status: ProjectStatus | None = Field(default=None, description=PROJECT_STATUS_DESCRIPTION)
    progress: int | None = Field(default=None, description="Completion percentage, 0-100.")
    next_step: str | None = Field(default=None, description=NEXT_STEP_DESCRIPTION)
    milestones: list[MilestoneInput | str] | None = Field(
        default=None,
        description=MILESTONES_REPLACEMENT_DESCRIPTION,
    )
    open_issues: list[str] | None = Field(
        default=None,
        description="Full replacement list: send every entry you want kept. " + OPEN_ISSUES_DESCRIPTION,
    )
    deliverables: list[str] | None = Field(
        default=None,
        description="Full replacement list: send every entry you want kept. " + DELIVERABLES_DESCRIPTION,
    )


class ProcessRecordInput(BaseModel):
    """I campi di un processo, con lo stesso vocabolario che vede il consulente."""

    project_id: str = Field(description="Id of the project this process belongs to.")
    name: str = Field(description="Process name as the consultant named it.")
    stage: ProcessStage | None = Field(default=None, description=PROCESS_STAGE_DESCRIPTION)
    status: ProcessStatus | None = Field(default=None, description=PROCESS_STATUS_DESCRIPTION)
    owner: str | None = Field(
        default=None,
        description="Owner or business area, only when the consultant named one. Do not guess.",
    )
    readiness: int = Field(default=0, description="How complete the process knowledge is, 0-100.")


class ProcessUpdateInput(BaseModel):
    """Una modifica parziale: si dichiarano solo i campi che cambiano."""

    process_id: str = Field(description="Id of the process to update.")
    name: str | None = Field(default=None, description="New process name, only when it changes.")
    stage: ProcessStage | None = Field(default=None, description=PROCESS_STAGE_DESCRIPTION)
    status: ProcessStatus | None = Field(default=None, description=PROCESS_STATUS_DESCRIPTION)
    owner: str | None = Field(default=None, description="Owner or business area.")
    readiness: int | None = Field(default=None, description="How complete the process knowledge is, 0-100.")


class InitialWorkspaceSetupInput(BaseModel):
    client_name: str = Field(description="Client name for setup.")
    project_name: str | None = Field(default=None, description="Initial project name, if requested.")
    project_objective: str | None = Field(default=None, description=PROJECT_OBJECTIVE_DESCRIPTION)
    process_name: str | None = Field(default=None, description="Initial process stub name, if requested.")
    source_name: str | None = Field(default=None, description="Initial source/evidence name, if requested.")
    decision_title: str | None = Field(default=None, description="Initial open decision title, if requested.")
    reason: str = Field(description="Why this setup should be created now.")
    client_sector: str | None = Field(default=None, description="Client sector when the user stated it.")
    client_status: ClientStatus | None = Field(default=None, description=CLIENT_STATUS_DESCRIPTION)
    client_owner: str | None = Field(default=None, description="Client owner when the user stated it.")


PENDING_WORKSPACE_WRITE = "workspace_write"


def _plain(value: Any) -> Any:
    """Argomenti di un tool resi serializzabili, per congelarli in un'azione in attesa."""
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def gate_workspace_write(tool_name: str, arguments: dict[str, Any], preview: str) -> str | None:
    """L'autonomia scelta dal consulente decide se questa scrittura parte.

    - Auto: parte (ritorna `None`).
    - Chiedi approvazione: non parte. La chiamata viene congelata come azione in
      attesa sul thread e il tool risponde che serve il si' del consulente; lo
      esegue `confirm_workspace_write`.
    - Manuale: non parte, e il tool lo dice con il motivo.

    Returns:
        Il risultato da restituire al modello al posto della scrittura, o `None`
        se la scrittura puo' partire.
    """
    from backend.agents.chat_mode import (
        WORKSPACE_RECORD_WRITE,
        WriteNeedsApproval,
        WriteNotAllowedInMode,
        assert_write_allowed,
    )

    try:
        assert_write_allowed(WORKSPACE_RECORD_WRITE)
    except WriteNotAllowedInMode as exc:
        return enterprise_tool_result(
            status="blocked",
            action=tool_name,
            entity_type="workspace_record",
            summary=str(exc),
            warnings=["Niente e' stato creato: dillo al consulente con queste parole."],
        )
    except WriteNeedsApproval:
        from backend.agents.run_context import active_thread_id
        from backend.memory import pending_actions

        thread_id = active_thread_id()
        if not thread_id:
            return enterprise_tool_result(
                status="blocked",
                action=tool_name,
                entity_type="workspace_record",
                summary="Serve l'approvazione del consulente, ma questa chiamata non appartiene a una conversazione.",
            )
        open_action = pending_actions.open_action(
            consultant_id=get_current_consultant_id(), thread_id=thread_id
        )
        if open_action is not None and open_action.get("action") != PENDING_WORKSPACE_WRITE:
            # Un thread ha una sola conferma aperta: una proposta nuova non deve
            # cancellare, senza dirlo, la cancellazione di una memoria in attesa.
            return enterprise_tool_result(
                status="blocked",
                action=tool_name,
                entity_type="workspace_record",
                summary=(
                    "C'e' gia' un'altra conferma in attesa su questa conversazione: "
                    f"{open_action.get('preview') or ''}. Fatti rispondere su quella prima."
                ),
            )
        # Piu' scritture proposte nello stesso giro si sommano in una proposta
        # sola: un "si'" le approva tutte, nell'ordine in cui sono state proposte.
        previous = (open_action or {}).get("params") or {}
        writes = [*(previous.get("writes") or []), {"tool": tool_name, "arguments": _plain(arguments)}]
        previews = [*(previous.get("previews") or []), preview]
        combined = "; ".join(previews)
        action = pending_actions.propose(
            consultant_id=get_current_consultant_id(),
            thread_id=thread_id,
            action=PENDING_WORKSPACE_WRITE,
            params={"writes": writes, "previews": previews},
            preview=combined,
        )
        return enterprise_tool_result(
            status="awaiting_confirmation",
            action=tool_name,
            entity_type="workspace_record",
            entity_id=action["id"],
            summary=(
                f"Proposta in attesa di approvazione, NON ancora eseguita: {combined}. "
                "Mostrala al consulente e chiedi un si' esplicito. Non dire che e' stato creato."
            ),
            payload={
                "pending_action_id": action["id"],
                "preview": combined,
                "next_step": "confirm_workspace_write(operation='confirm'|'cancel')",
            },
        )
    return None



@tool
def get_workspace_overview() -> str:
    """
    Read a compact global workspace overview for consultant-level synthesis and routing.
    Use in Consulting/Home scope before giving cross-client or cross-project priorities,
    risks, next actions, or setup recommendations. This is read-only.
    """
    clients = workspace_database.list_clients()
    projects = workspace_database.list_projects()
    active_projects = [project for project in projects if project.get("status") != "Archiviato"]
    open_issues = [
        {"project_id": project["id"], "project": project["name"], "issue": issue}
        for project in projects
        for issue in project.get("open_issues", [])
    ]
    next_steps = [
        {
            "project_id": project["id"],
            "project": project["name"],
            "client": project["client"],
            "next_step": project["next_step"],
        }
        for project in active_projects
        if project.get("next_step")
    ]

    return format_workspace_result(
        "Workspace overview",
        {
            "client_count": len(clients),
            "project_count": len(projects),
            "active_project_count": len(active_projects),
            "clients": clients,
            "projects": projects,
            "open_issues": open_issues,
            "next_steps": next_steps,
        },
    )


@tool(args_schema=HomeDashboardUpdateInput)
def prepare_home_dashboard_update(
    summary: str,
    priorities: list[str] | None = None,
    risks: list[str] | None = None,
    next_actions: list[str] | None = None,
) -> str:
    """
    Purpose: prepare a structured Home dashboard update without mutating workspace records.
    Use when the Home subgraph must turn workspace context into priorities, risks and next actions.
    Do not use for client/project/process/canvas mutations.
    """
    return enterprise_tool_result(
        status="prepared",
        action="prepare_home_dashboard_update",
        entity_type="home_dashboard",
        summary=summary,
        payload={
            "summary": summary,
            "priorities": priorities or [],
            "risks": risks or [],
            "next_actions": next_actions or [],
        },
    )


@tool(args_schema=HomeItemInput)
def record_home_priority(
    title: str,
    reason: str,
    owner: str = "Consult Macro Agent",
    related_entity_id: str | None = None,
) -> str:
    """
    Purpose: prepare one Home priority item in a standard enterprise payload.
    Use when the Home subgraph identifies something the consultant should focus on.
    This does not persist a database record yet; it returns a structured item for state/UI handoff.
    """
    return enterprise_tool_result(
        status="prepared",
        action="record_home_priority",
        entity_type="home_priority",
        entity_id=related_entity_id,
        summary=title,
        payload={
            "title": title,
            "reason": reason,
            "owner": owner,
            "related_entity_id": related_entity_id,
        },
    )


@tool(args_schema=HomeItemInput)
def record_home_risk(
    title: str,
    reason: str,
    owner: str = "Consult Macro Agent",
    related_entity_id: str | None = None,
) -> str:
    """
    Purpose: prepare one Home risk or blocker in a standard enterprise payload.
    Use when the Home subgraph finds stalled work, ambiguity, missing owner or delivery risk.
    This does not persist a database record yet; it returns a structured item for state/UI handoff.
    """
    return enterprise_tool_result(
        status="prepared",
        action="record_home_risk",
        entity_type="home_risk",
        entity_id=related_entity_id,
        summary=title,
        payload={
            "title": title,
            "reason": reason,
            "owner": owner,
            "related_entity_id": related_entity_id,
        },
    )


@tool(args_schema=HomeItemInput)
def record_next_action(
    title: str,
    reason: str,
    owner: str = "Consult Macro Agent",
    related_entity_id: str | None = None,
) -> str:
    """
    Purpose: prepare one next action with owner and rationale.
    Use when a subgraph needs to hand back a clear action item to the Consulting Chat or Home UI.
    This does not persist a database record yet; it returns a structured item for state/UI handoff.
    """
    return enterprise_tool_result(
        status="prepared",
        action="record_next_action",
        entity_type="next_action",
        entity_id=related_entity_id,
        summary=title,
        payload={
            "title": title,
            "reason": reason,
            "owner": owner,
            "related_entity_id": related_entity_id,
        },
    )


@tool
def list_workspace_clients() -> str:
    """
    List clients currently present in the workspace database.
    Use before creating a client when the user references a client that may already exist.
    """
    return format_workspace_result("Clienti workspace", workspace_database.list_clients())


@tool
def list_workspace_projects() -> str:
    """
    List projects currently present in the workspace database, including their ids.
    Use before creating a process/source/decision when you need the project_id.
    """
    return format_workspace_result("Progetti workspace", workspace_database.list_projects())


@tool
def get_workspace_project(project_id: str) -> str:
    """
    Read one project with its client, process list, milestones, open issues and deliverables.
    Use when you already have a project_id and need current project context before acting.
    """
    project = workspace_database.get_project(project_id)

    if project is None:
        raise ValueError(f"Progetto non trovato: {project_id}")

    return format_workspace_result("Progetto workspace", project)


@tool
def list_workspace_project_processes(project_id: str) -> str:
    """
    List processes for one project, including process_id and bpmn_model_id.
    Use before creating a duplicate process or when routing the user to a process/canvas scope.
    """
    return format_workspace_result(
        "Processi progetto workspace",
        workspace_database.list_project_processes(project_id),
    )


@tool
def get_workspace_process(process_id: str) -> str:
    """
    Read one process record, including its project_id and bpmn_model_id.
    Use when you need current process context before collecting AS-IS information or BPMN work.
    """
    process = workspace_database.get_process(process_id)

    if process is None:
        raise ValueError(f"Processo non trovato: {process_id}")

    return format_workspace_result("Processo workspace", process)


@tool
def get_workspace_bpmn_model(bpmn_model_id: str) -> str:
    """
    Read BPMN model metadata and whether saved XML exists.
    Use when you need to confirm a canvas/model id. Use BPMN-specific tools to inspect XML.
    """
    model = workspace_database.get_bpmn_model(bpmn_model_id)

    if model is None:
        raise ValueError(f"Modello BPMN non trovato: {bpmn_model_id}")

    return format_workspace_result(
        "Modello BPMN workspace",
        {
            "id": model["id"],
            "process_id": model["process_id"],
            "name": model["name"],
            "has_xml": bool(model["xml"]),
        },
    )


@tool
def get_workspace_bpmn_review(bpmn_model_id: str) -> str:
    """
    Read a pending BPMN review for a model.
    Use after preparing an AS-IS/BPMN review or before asking the user for approval/corrections.
    """
    review = workspace_database.get_bpmn_review(bpmn_model_id)

    if review is None:
        return format_workspace_result(
            "Review BPMN workspace",
            {"bpmn_model_id": bpmn_model_id, "review_pending": False},
        )

    return format_workspace_result("Review BPMN workspace", review)


@tool
def create_workspace_client(
    name: str,
    sector: str | None = None,
    status: ClientStatus | None = None,
    owner: str | None = None,
    contact: str | None = None,
) -> str:
    """Create and persist a client record in the workspace database.
    
    Args:
        name: [Untrusted input] Client name.
        sector: [Untrusted input] Client sector, if provided.
        status: [Untrusted input] Client status, if provided.
        owner: [Untrusted input] Client owner, if provided.
        contact: [Untrusted input] Client contact information, if provided.
    
    Returns:
        A formatted result describing the created client.
    """
    client = workspace_database.create_client(
        name=name,
        sector=sector,
        status=status,
        owner=owner,
        contact=contact,
    )
    return format_workspace_result("Cliente creato", client)


@tool(args_schema=ClientRecordInput)
def manage_client_record(
    operation: str,
    name: str,
    sector: str | None = None,
    status: ClientStatus | None = None,
    owner: str | None = None,
    contact: str | None = None,
) -> str:
    """
    Purpose: manage a client record through one LLM-friendly facade.
    Use for explicit real client work from the Clients subgraph.
    Supported operations: create, inspect, summarize.
    It checks existing clients before creating to avoid duplicates.
    Set `status` from the user's own words whenever they make it evident: a client
    they say they acquired or already work with is "Attivo", not "Prospect".
    Leave a field unset when the user did not state it.
    Do not use for project execution, process discovery, canvas work, or hypothetical examples.

    """
    normalized_operation = operation.strip().lower()
    if normalized_operation == "create":
        gated = gate_workspace_write(
            "manage_client_record",
            {
                "operation": operation,
                "name": name,
                "sector": sector,
                "status": status,
                "owner": owner,
                "contact": contact,
            },
            f"creare il cliente {name}",
        )
        if gated is not None:
            return gated
    clients = workspace_database.list_clients()
    existing = next(
        (
            client
            for client in clients
            if " ".join(client["name"].casefold().split()) == " ".join(name.casefold().split())
        ),
        None,
    )

    if normalized_operation in {"inspect", "summarize"}:
        if existing is None:
            return enterprise_tool_result(
                status="not_found",
                action="manage_client_record",
                entity_type="client",
                summary=f"Cliente non trovato: {name}",
                warnings=["No matching client record exists."],
            )

        return enterprise_tool_result(
            status="ok",
            action="manage_client_record",
            entity_type="client",
            entity_id=existing["id"],
            summary=f"Cliente trovato: {existing['name']}",
            payload=existing,
        )

    if normalized_operation != "create":
        return enterprise_tool_result(
            status="error",
            action="manage_client_record",
            entity_type="client",
            summary=f"Operazione cliente non supportata: {operation}",
            warnings=["Use one of: create, inspect, summarize."],
        )

    if existing is not None:
        # Stessa chiamata del ramo create: e' idempotente per nome e riempie i
        # soli campi rimasti al placeholder, cosi' una seconda create che porta
        # informazione nuova non la butta via insieme al duplicato.
        client = workspace_database.create_client(
            name=name,
            sector=sector,
            status=status,
            owner=owner,
            contact=contact,
        )
        filled = sorted(field for field, value in client.items() if existing.get(field) != value)
        warnings = ["Existing client returned instead of creating a duplicate."]
        if filled:
            warnings.append(f"Placeholder fields filled from this request: {', '.join(filled)}.")

        return enterprise_tool_result(
            status="exists",
            action="manage_client_record",
            entity_type="client",
            entity_id=client["id"],
            summary=f"Cliente gia presente: {client['name']}",
            payload=client,
            warnings=warnings,
        )

    client = workspace_database.create_client(
        name=name,
        sector=sector,
        status=status,
        owner=owner,
        contact=contact,
    )
    return enterprise_tool_result(
        status="created",
        action="manage_client_record",
        entity_type="client",
        entity_id=client["id"],
        summary=f"Cliente creato: {client['name']}",
        payload=client,
    )


def _rewrite_shorter(action: str, problems: list[str], project_id: str | None = None) -> str:
    """Il rifiuto che chiede voci piu' corte: niente e' stato scritto."""
    return enterprise_tool_result(
        status="error",
        action=action,
        entity_type="project",
        entity_id=project_id,
        summary=(
            "Niente e' stato salvato: il consulente deve capire queste voci in un colpo d'occhio. "
            "Riscrivile e richiama subito il tool con tutti i campi."
        ),
        warnings=problems,
    )


@tool(args_schema=ProjectRecordInput)
def create_workspace_project(
    client_id: str,
    name: str,
    objective: str | None = None,
    phase: ProjectPhase | None = None,
    status: ProjectStatus | None = None,
    progress: int = 0,
    next_step: str | None = None,
    milestones: list[MilestoneInput | str] | None = None,
    open_issues: list[str] | None = None,
    deliverables: list[str] | None = None,
) -> str:
    """
    Purpose: register a real project under a client that already exists.
    Use when the user asks for a project to be created and the client is known:
    resolve the client id with list_workspace_clients first, then create the
    project and report back the id you got.
    Creating the container is where this job ends. Do not plan the engagement,
    do not start discovery, do not invent objective, phase or milestones the user
    has not stated; ownership moves to Project Macro once the record exists.
    Do not use it to change a project that already exists - that is
    update_workspace_project - nor when the client has to be created too, which
    is create_initial_workspace_setup.
    """
    problems = brief_problems(next_step=next_step, open_issues=open_issues, deliverables=deliverables)
    if problems:
        return _rewrite_shorter("create_workspace_project", problems)
    gated = gate_workspace_write(
        "create_workspace_project",
        {
            "client_id": client_id,
            "name": name,
            "objective": objective,
            "phase": phase,
            "status": status,
            "progress": progress,
            "next_step": next_step,
            "milestones": milestones,
            "open_issues": open_issues,
            "deliverables": deliverables,
        },
        f"creare il progetto {name}",
    )
    if gated is not None:
        return gated
    project = workspace_database.create_project(
        client_id=client_id,
        name=name,
        objective=objective,
        phase=phase,
        status=status,
        progress=progress,
        next_step=next_step,
        milestones=milestone_payload(milestones),
        open_issues=open_issues,
        deliverables=deliverables,
    )
    warnings = (
        []
        if project["objective"]
        else ["Project created without an objective: the engagement brief is not stored anywhere."]
    )
    return enterprise_tool_result(
        status="created",
        action="create_workspace_project",
        entity_type="project",
        entity_id=project["id"],
        summary=f"Progetto creato: {project['name']}",
        payload=project,
        warnings=warnings,
    )


@tool(args_schema=ProjectUpdateInput)
def update_workspace_project(
    project_id: str,
    name: str | None = None,
    objective: str | None = None,
    lead: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    phase: ProjectPhase | None = None,
    status: ProjectStatus | None = None,
    progress: int | None = None,
    next_step: str | None = None,
    milestones: list[MilestoneInput | str] | None = None,
    open_issues: list[str] | None = None,
    deliverables: list[str] | None = None,
) -> str:
    # NB: docstring = prompt. LangChain lo manda al modello come `description`
    # del tool, quindi dice quando usarlo, non che tipo hanno gli argomenti.
    """
    Write the project record: objective, engagement lead, start and end dates,
    phase, status, progress, next step and the milestone / open issue /
    deliverable lists. Declare only the fields that change; an undeclared field
    keeps its value.

    Use it the moment the consultant states the engagement objective - why this
    project exists and what closes it. Left in the conversation it is gone
    tomorrow, and the next Project Chat opens on a container with no mandate.
    Announcing a change without writing it is worse than not making it.

    A declared list replaces the current one whole, so send the full list, not
    the delta. A milestone the consultant says has been reached is written here
    too: send that entry with status `done`, so the record shows what happened
    and not only what was promised. This never touches processes or BPMN.
    """
    # G3: `project_id` e' un argomento deciso dall'LLM. Dentro un agent run
    # vincolato deve combaciare con lo scope autorizzato del thread, altrimenti
    # un'injection in un documento caricato sposta la scrittura su un altro
    # progetto dello stesso tenant.
    assert_project_in_scope(project_id)

    problems = brief_problems(next_step=next_step, open_issues=open_issues, deliverables=deliverables)
    if problems:
        return _rewrite_shorter("update_workspace_project", problems, project_id)

    try:
        project = workspace_database.update_project(
            project_id=project_id,
            name=name,
            objective=objective,
            lead=lead,
            start_date=start_date,
            end_date=end_date,
            phase=phase,
            status=status,
            progress=progress,
            next_step=next_step,
            milestones=milestone_payload(milestones),
            open_issues=open_issues,
            deliverables=deliverables,
            decided_by="delir",
            reasons=dict.fromkeys(PROJECT_TRACKED_FIELDS, "Dalla chat di progetto"),
        )
    except ValueError as exc:
        return enterprise_tool_result(
            status="error",
            action="update_workspace_project",
            entity_type="project",
            entity_id=project_id,
            summary=str(exc),
            warnings=[str(exc)],
        )

    return enterprise_tool_result(
        status="updated",
        action="update_workspace_project",
        entity_type="project",
        entity_id=project["id"],
        summary=f"Progetto aggiornato: {project['name']}",
        payload=project,
    )


@tool(args_schema=ProcessRecordInput)
def create_workspace_process(
    project_id: str,
    name: str,
    stage: ProcessStage | None = None,
    status: ProcessStatus | None = None,
    owner: str | None = None,
    readiness: int = 0,
) -> str:
    """Create and persist a process and its empty BPMN model within an existing project.
    
    Args:
        project_id: Untrusted identifier of the existing project.
        name: Untrusted process name.
        stage: Optional untrusted process stage.
        status: Optional untrusted process status.
        owner: Optional untrusted process owner.
        readiness: Untrusted readiness value, defaulting to zero.
    
    Returns:
        A formatted result describing the created process.
    
    Raises:
        ValueError: If the project does not exist or the process data is invalid.
    
    The function does not generate BPMN XML. Unspecified stage, status, and owner
    values remain unset.
    """
    process = workspace_database.create_process(
        project_id=project_id,
        name=name,
        stage=stage,
        status=status,
        owner=owner,
        readiness=readiness,
    )
    return format_workspace_result("Processo creato", process)


@tool(args_schema=ProcessUpdateInput)
def update_workspace_process(
    process_id: str,
    name: str | None = None,
    stage: ProcessStage | None = None,
    status: ProcessStatus | None = None,
    owner: str | None = None,
    readiness: int | None = None,
) -> str:
    # NB: docstring = prompt, non documentazione Python. Vedi
    # `tests/agents/test_tool_descriptions.py`.
    """
    Update an existing process record: name, stage, status, owner, readiness.
    Declare only the fields that change; an undeclared field keeps its value.

    Use it when the work actually moved - an AS-IS confirmed by the people who
    run it becomes "Validato" - or when the consultant corrects a recorded
    value. Saying it in prose while the record still reads "Bozza" leaves the
    workspace lying to whoever opens it next.

    The consultant edits the same fields by hand in the UI, on the same record.
    This never touches the BPMN model content.
    """
    # G3, come per il progetto: il `process_id` lo sceglie il modello. Il
    # processo non porta lo scope con se', quindi si risale al progetto che lo
    # possiede e si verifica quello. Un id di un altro tenant qui e' gia' None,
    # e la update lo riporta come "non trovato".
    existing = workspace_database.get_process(process_id)
    if existing is not None:
        assert_project_in_scope(existing.get("project_id"))

    try:
        process = workspace_database.update_process(
            process_id=process_id,
            name=name,
            stage=stage,
            status=status,
            owner=owner,
            readiness=readiness,
        )
    except ValueError as exc:
        return enterprise_tool_result(
            status="error",
            action="update_workspace_process",
            entity_type="process",
            entity_id=process_id,
            summary=str(exc),
            warnings=[str(exc)],
        )

    return enterprise_tool_result(
        status="updated",
        action="update_workspace_process",
        entity_type="process",
        entity_id=process["id"],
        summary=f"Processo aggiornato: {process['name']}",
        payload=process,
    )


@tool
def list_workspace_project_sources(project_id: str) -> str:
    """
    List evidence recorded for a project.
    
    Args:
        project_id (str): Untrusted project identifier used to select linked sources.
    
    Returns:
        str: Formatted project source results.
    """
    return format_workspace_result(
        "Fonti progetto workspace",
        workspace_database.list_project_sources(project_id, include_client=True),
    )


@tool
def add_workspace_source(
    project_id: str,
    name: str,
    type: str = "Fonte",
    meta: str = "",
    process_id: str | None = None,
) -> str:
    """
    Add a source/evidence item to a project, optionally linked to a process.
    Use for uploaded documents, interview notes, audio references, CSV exports, or other evidence.
    """
    source = workspace_database.create_project_source(
        project_id=project_id,
        name=name,
        type=type,
        meta=meta,
        process_id=process_id,
    )
    return format_workspace_result("Fonte aggiunta", source)


@tool
def list_workspace_project_decisions(project_id: str) -> str:
    """
    List decisions/open points already recorded for a project.
    Use before adding a decision or when the user asks for pending decisions.
    """
    return format_workspace_result(
        "Decisioni progetto workspace",
        workspace_database.list_project_decisions(project_id),
    )


@tool
def add_workspace_decision(
    project_id: str,
    title: str,
    owner: str = "Da assegnare",
    status: str = "Aperta",
    process_id: str | None = None,
) -> str:
    """
    Add a project or process decision/open decision to the workspace.
    Use when the user asks to record a decision, open point, or pending validation.
    """
    decision = workspace_database.create_project_decision(
        project_id=project_id,
        title=title,
        owner=owner,
        status=status,
        process_id=process_id,
    )
    return format_workspace_result("Decisione aggiunta", decision)


@tool(args_schema=InitialWorkspaceSetupInput)
def validate_initial_workspace_setup(
    client_name: str,
    project_name: str | None = None,
    project_objective: str | None = None,
    process_name: str | None = None,
    source_name: str | None = None,
    decision_title: str | None = None,
    reason: str = "",
    client_sector: str | None = None,
    client_status: ClientStatus | None = None,
    client_owner: str | None = None,
) -> str:
    """
    Purpose: validate an explicit initial workspace setup before creating records.
    Use in Setup subgraph before create_initial_workspace_setup.
    It checks missing required setup pieces and duplicate client/project candidates.
    This tool is read-only.

    """
    warnings = []
    clients = workspace_database.list_clients()
    projects = workspace_database.list_projects()
    existing_client = next(
        (
            client
            for client in clients
            if " ".join(client["name"].casefold().split()) == " ".join(client_name.casefold().split())
        ),
        None,
    )
    existing_project = None

    if project_name:
        existing_project = next(
            (
                project
                for project in projects
                if " ".join(project["name"].casefold().split()) == " ".join(project_name.casefold().split())
            ),
            None,
        )

    if not client_name.strip():
        warnings.append("Client name is required.")
    if not reason.strip():
        warnings.append("Setup reason is missing; confirm this is a real workspace setup.")
    if existing_client is not None:
        warnings.append(f"Client already exists: {existing_client['id']}.")
    if existing_project is not None:
        warnings.append(f"Project already exists: {existing_project['id']}.")
    if project_name and not (project_objective or "").strip():
        warnings.append(
            "Project objective is missing: record why the engagement exists, "
            "otherwise the brief lives only in this conversation."
        )

    return enterprise_tool_result(
        status="valid" if not warnings else "review_required",
        action="validate_initial_workspace_setup",
        entity_type="workspace_setup",
        entity_id=existing_client["id"] if existing_client else None,
        summary="Initial workspace setup validated." if not warnings else "Initial setup needs review.",
        payload={
            "client_name": client_name,
            "project_name": project_name,
            "project_objective": project_objective,
            "process_name": process_name,
            "source_name": source_name,
            "decision_title": decision_title,
            "reason": reason,
            "existing_client": existing_client,
            "existing_project": existing_project,
        },
        warnings=warnings,
    )


@tool(args_schema=InitialWorkspaceSetupInput)
def create_initial_workspace_setup(
    client_name: str,
    project_name: str | None = None,
    project_objective: str | None = None,
    process_name: str | None = None,
    source_name: str | None = None,
    decision_title: str | None = None,
    reason: str = "",
    client_sector: str | None = None,
    client_status: ClientStatus | None = None,
    client_owner: str | None = None,
) -> str:
    """
    Purpose: create a minimal initial workspace setup in one controlled operation.
    Set `client_status` from the user's own words whenever they make it evident:
    a client they say they acquired or already work with is "Attivo", not "Prospect".
    Use only when the user explicitly asks to register real setup records.
    Creates or reuses the client, then optionally creates project, process stub, source and decision.
    Stop after setup; ongoing execution belongs to Project, Process or Canvas macro agents.

    """
    gated = gate_workspace_write(
        "create_initial_workspace_setup",
        {
            "client_name": client_name,
            "project_name": project_name,
            "project_objective": project_objective,
            "process_name": process_name,
            "source_name": source_name,
            "decision_title": decision_title,
            "reason": reason,
            "client_sector": client_sector,
            "client_status": client_status,
            "client_owner": client_owner,
        },
        "creare "
        + ", ".join(
            part
            for part in (
                f"il cliente {client_name}",
                f"il progetto {project_name}" if project_name else "",
                f"il processo {process_name}" if process_name else "",
            )
            if part
        ),
    )
    if gated is not None:
        return gated
    warnings = []
    created_records = []
    reused_records = []

    client = workspace_database.create_client(
        name=client_name,
        sector=client_sector,
        status=client_status,
        owner=client_owner,
    )
    clients = workspace_database.list_clients()
    matching_clients = [
        item
        for item in clients
        if " ".join(item["name"].casefold().split()) == " ".join(client_name.casefold().split())
    ]
    if len(matching_clients) > 1:
        warnings.append("Multiple matching clients exist after setup.")
    if client:
        reused_records.append({"entity_type": "client", "entity_id": client["id"], "name": client["name"]})

    project = None
    if project_name:
        existing_projects = workspace_database.list_projects()
        project = next(
            (
                item
                for item in existing_projects
                if " ".join(item["name"].casefold().split()) == " ".join(project_name.casefold().split())
            ),
            None,
        )
        if project is None:
            project = workspace_database.create_project(
                client_id=client["id"],
                name=project_name,
                objective=project_objective,
            )
            created_records.append({"entity_type": "project", "entity_id": project["id"], "name": project["name"]})
            if not project["objective"]:
                warnings.append(
                    "Project created without an objective: the engagement brief is "
                    "not stored anywhere. Record it with update_workspace_project."
                )
        else:
            reused_records.append({"entity_type": "project", "entity_id": project["id"], "name": project["name"]})

    process = None
    if process_name:
        if project is None:
            warnings.append("Process stub skipped because no project_name was provided.")
        else:
            process = workspace_database.create_process(project_id=project["id"], name=process_name)
            created_records.append(
                {"entity_type": "process", "entity_id": process["id"], "name": process["name"]}
            )

    if source_name:
        if project is None:
            warnings.append("Source skipped because no project_name was provided.")
        else:
            source = workspace_database.create_project_source(
                project_id=project["id"],
                process_id=process["id"] if process else None,
                name=source_name,
                type="Fonte",
                meta=reason,
            )
            created_records.append(
                {"entity_type": "source", "entity_id": source["id"], "name": source["name"]}
            )

    if decision_title:
        if project is None:
            warnings.append("Decision skipped because no project_name was provided.")
        else:
            decision = workspace_database.create_project_decision(
                project_id=project["id"],
                process_id=process["id"] if process else None,
                title=decision_title,
            )
            created_records.append(
                {"entity_type": "decision", "entity_id": decision["id"], "title": decision["title"]}
            )

    return enterprise_tool_result(
        status="created",
        action="create_initial_workspace_setup",
        entity_type="workspace_setup",
        entity_id=project["id"] if project else client["id"],
        summary="Initial workspace setup completed.",
        payload={
            "reason": reason,
            "client": client,
            "project": project,
            "process": process,
            "created_records": created_records,
            "reused_records": reused_records,
        },
        warnings=warnings,
        next_actions=[
            {
                "owner": "Project Macro Agent" if project else "Consult Macro Agent",
                "action": "Continue operational work in the correct macro scope.",
            }
        ],
    )


@tool
def confirm_workspace_write(operation: str) -> str:
    """
    Purpose: execute or cancel the workspace write this conversation is waiting on.
    Use it the moment the consultant answers a proposal you made in Chiedi
    approvazione (a client, a project, an initial setup, a process structure): operation='confirm' when
    they say yes, operation='cancel' when they say no.
    The proposal is already frozen with its exact arguments: do not pass them again,
    do not call the original tool again, and never ask what they were approving.
    Report only what the result says was created.
    """
    from backend.agents.chat_mode import bind_approved_write
    from backend.agents.run_context import active_thread_id
    from backend.memory import pending_actions

    normalized_operation = (operation or "").strip().lower()
    consultant_id = get_current_consultant_id()
    thread_id = active_thread_id() or "unbound"
    pending = pending_actions.open_action(
        consultant_id=consultant_id, thread_id=thread_id, action=PENDING_WORKSPACE_WRITE
    )
    if pending is None:
        return enterprise_tool_result(
            status="not_found",
            action="confirm_workspace_write",
            entity_type="workspace_record",
            summary="Nessuna scrittura in attesa su questa conversazione: niente da confermare.",
        )
    if normalized_operation == "cancel":
        pending_actions.cancel(consultant_id=consultant_id, thread_id=thread_id)
        return enterprise_tool_result(
            status="cancelled",
            action="confirm_workspace_write",
            entity_type="workspace_record",
            entity_id=pending["id"],
            summary=f"Annullato: {pending['preview']}. Niente e' stato creato.",
        )
    if normalized_operation != "confirm":
        return enterprise_tool_result(
            status="blocked",
            action="confirm_workspace_write",
            entity_type="workspace_record",
            summary=f"Operazione non supportata: {operation}. Usa confirm o cancel.",
        )
    from backend.agents.chat_mode import (
        WORKSPACE_RECORD_WRITE,
        WriteNotAllowedInMode,
        assert_write_allowed,
    )

    # Prima di consumare la proposta: se il consulente e' passato a Manuale, il
    # "si'" non puo' scrivere, e la proposta deve restare per quando tornera' ad
    # Auto o Chiedi approvazione.
    try:
        with bind_approved_write():
            assert_write_allowed(WORKSPACE_RECORD_WRITE)
    except WriteNotAllowedInMode as exc:
        return enterprise_tool_result(
            status="blocked",
            action="confirm_workspace_write",
            entity_type="workspace_record",
            summary=f"{exc} La proposta resta in attesa.",
        )

    claimed = pending_actions.claim(
        consultant_id=consultant_id, thread_id=thread_id, action_id=pending["id"]
    )
    if claimed is None:
        return enterprise_tool_result(
            status="noop",
            action="confirm_workspace_write",
            entity_type="workspace_record",
            summary="Scrittura gia' risolta (eseguita, annullata o scaduta): non la rieseguo.",
        )
    params = claimed["params"] or {}
    writes = params.get("writes") or []
    results: list[str] = []
    with bind_approved_write():
        for item in writes:
            write = _GATED_WRITE_TOOLS.get(str(item.get("tool")))
            if write is None:
                results.append(
                    enterprise_tool_result(
                        status="blocked",
                        action="confirm_workspace_write",
                        entity_type="workspace_record",
                        summary=f"Scrittura non piu' eseguibile: {item.get('tool')}.",
                    )
                )
                continue
            try:
                results.append(str(write.invoke(item.get("arguments") or {})))
            except Exception as exc:  # noqa: BLE001 - l'esito di ogni scrittura va detto, anche il guasto
                # Una scrittura che si rompe non cancella le altre gia' fatte, e
                # non puo' essere raccontata come riuscita: la proposta e' gia'
                # consumata, quindi l'esito vero e' l'unica cosa che resta.
                logger.exception("conferma: scrittura %s fallita", item.get("tool"))
                results.append(
                    enterprise_tool_result(
                        status="error",
                        action="confirm_workspace_write",
                        entity_type="workspace_record",
                        summary=(
                            f"Non eseguita: {item.get('tool')} ({type(exc).__name__}). "
                            "Niente e' stato creato per questa voce."
                        ),
                    )
                )
    pending_actions.record_result(
        consultant_id=consultant_id,
        thread_id=thread_id,
        action_id=claimed["id"],
        result={"output": "\n".join(results)[:4000]},
    )
    return "\n\n".join(results)


_GATED_WRITE_TOOLS = {
    "manage_client_record": manage_client_record,
    "create_workspace_project": create_workspace_project,
    "create_initial_workspace_setup": create_initial_workspace_setup,
}


def register_gated_write(write: Any) -> None:
    """Uno strumento di un altro modulo che passa da `gate_workspace_write` e che la conferma deve saper eseguire."""
    _GATED_WRITE_TOOLS[write.name] = write


workspace_read_tools = [
    get_workspace_overview,
    list_workspace_clients,
    list_workspace_projects,
    get_workspace_project,
    list_workspace_project_processes,
    get_workspace_process,
    get_workspace_bpmn_model,
    get_workspace_bpmn_review,
    list_workspace_project_sources,
    list_workspace_project_decisions,
]

workspace_mutation_tools = [
    create_workspace_client,
    create_workspace_project,
    update_workspace_project,
    create_workspace_process,
    update_workspace_process,
    add_workspace_source,
    add_workspace_decision,
]

workspace_project_tools = [
    *workspace_read_tools,
    *workspace_mutation_tools,
]

workspace_process_tools = [
    *workspace_read_tools,
    create_workspace_process,
    update_workspace_process,
    add_workspace_source,
    add_workspace_decision,
]

workspace_canvas_tools = [
    *workspace_read_tools,
    add_workspace_source,
    add_workspace_decision,
]
