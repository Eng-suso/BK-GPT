import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace

from backend.api.route_limits import limited
from backend.rate_limits import AI_ACTION, AI_ACTION_SLOTS, FILE_SLOTS, UPLOAD
from backend.schemas.claim_decisions import DecideRelationRequest, RowId
from backend.schemas.consulting_plan import ConsultingPlan, ConsultingRecord
from backend.schemas.impact_review import CreateImpactReviewAction, ImpactReviewAction, ImpactReviewState
from backend.schemas.owner_dashboard import OwnerDashboard, OwnerLinkCreated, OwnerLinkStatus

from fastapi.responses import StreamingResponse
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile

from backend.schemas.workspace import (
    MapLayoutResponse,
    RenameProcessGroupRequest,
    RenameProcessGroupResponse,
    SaveMapLayoutRequest,
    ConformanceStatusResponse,
    AnswerBpmnReviewQuestionRequest,
    ApproveBpmnReviewResponse,
    ArchiveImpactResponse,
    ArchiveRequest,
    ArchiveResponse,
    BpmnDraftResponse,
    BpmnModelResponse,
    BpmnReviewResponse,
    BpmnReviewVersionResponse,
    BpmnVersionResponse,
    ClientResponse,
    CreateClientRequest,
    CreateProcessRequest,
    CreateProjectDecisionRequest,
    CreateProjectRequest,
    CreateProjectSourceRequest,
    ElementReviewRequest,
    MarkNotificationsReadRequest,
    ElementReviewResponse,
    ProcessProvenanceResponse,
    ProjectDecisionResponse,
    ProjectProcessResponse,
    ModelLibraryItem,
    ProjectResponse,
    EvidenceSegmentResponse,
    SourceClaimResponse,
    ClaimRelationResponse,
    ProjectSourceResponse,
    UploadedSourceResponse,
    UpdateSourceRolesRequest,
    RestoreBpmnVersionResponse,
    ReviseBpmnReviewRequest,
    SourceDocumentResponse,
    UpdateBpmnModelRequest,
    UpdateBpmnReviewRequest,
    UpdateClientRequest,
    UpdateProcessRequest,
    UpdateProjectRequest,
    WorkspaceNotification,
    WorkspaceNotificationsResponse,
    WorkspaceSearchHit,
)
from backend.llm import OperationKind, operation
from backend.llm.budget import require_usage_available
from backend.security import AuthPrincipal, require_admin_principal, require_principal
from backend.workspace_services.bpmn_draft import (
    generate_bpmn_draft,
    generate_verified_bpmn_draft,
)
from backend.workspace_database import (
    MAX_LIST_LIMIT,
    answer_bpmn_review_question,
    approve_bpmn_review,
    archive_client,
    archive_process,
    archive_project,
    client_impact,
    count_clients,
    count_projects,
    create_client,
    create_process,
    create_project,
    create_project_decision,
    create_project_source,
    create_ingested_source,
    validate_source_scopes,
    delete_client,
    delete_process,
    delete_project,
    get_bpmn_model,
    get_bpmn_review,
    get_bpmn_review_version,
    list_bpmn_review_versions,
    get_process,
    get_project,
    list_archive,
    list_bpmn_versions,
    get_client_map_layout,
    list_clients,
    rename_process_group,
    save_client_map_layout,
    list_client_processes,
    list_project_decisions,
    list_project_processes,
    RelationNotFound,
    decide_relation,
    forget_relation_decision,
    list_project_sources,
    list_projects,
    process_impact,
    project_impact,
    reset_workspace,
    restore_bpmn_version,
    restore_client,
    restore_process,
    restore_project,
    update_bpmn_model,
    BpmnVersionConflict,
    NO_PRECONDITION,
    revise_bpmn_review,
    update_bpmn_review_brief,
    update_client,
    update_process,
    update_project,
)


router = APIRouter(prefix="/v1/workspace", tags=["workspace"], dependencies=[Depends(require_principal)])


@router.get("/processes/{process_id}/impact-review")
def get_workspace_impact_review(process_id: str) -> ImpactReviewState:
    """Read the saved As-Is and its separately persisted review actions."""
    from backend.workspace_services.impact_review import ReviewNotFound, read_impact_review

    try:
        state: ImpactReviewState = read_impact_review(process_id)
        return state
    except ReviewNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/processes/{process_id}/consulting-plan")
def get_consulting_plan(process_id: str) -> ConsultingRecord:
    from backend.workspace_services.owner_dashboard import DashboardNotFound, consulting_record

    try:
        return consulting_record(process_id)
    except DashboardNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/processes/{process_id}/consulting-plan")
def save_consulting_plan(process_id: str, plan: ConsultingPlan) -> ConsultingRecord:
    from backend.workspace_services.owner_dashboard import DashboardNotFound, PlanConflict, consulting_record

    try:
        return consulting_record(process_id, plan)
    except DashboardNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PlanConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/processes/{process_id}/owner-dashboard")
def get_owner_dashboard_preview(process_id: str) -> OwnerDashboard:
    """L'anteprima del cruscotto: esattamente cio' che vede il cliente dal link."""
    from backend.workspace_services.owner_dashboard import DashboardNotFound, build_owner_dashboard
    try:
        return build_owner_dashboard(process_id)
    except DashboardNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/processes/{process_id}/owner-dashboard/simulation/{run_id}", status_code=204)
def put_delivery_run(process_id: str, run_id: int) -> Response:
    """Sceglie la simulazione mostrata in anteprima e nel link cliente."""
    from backend.workspace_services.owner_dashboard import DashboardNotFound, select_delivery_run

    try:
        select_delivery_run(process_id, run_id)
    except DashboardNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(status_code=204)


@router.delete("/processes/{process_id}/owner-dashboard/simulation", status_code=204)
def delete_delivery_run(process_id: str) -> Response:
    """Torna a mostrare l'ultima simulazione conclusa."""
    from backend.workspace_services.owner_dashboard import DashboardNotFound, clear_delivery_run

    try:
        clear_delivery_run(process_id)
    except DashboardNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(status_code=204)


@router.get("/processes/{process_id}/owner-link")
def get_owner_link(process_id: str) -> OwnerLinkStatus:
    """Se il cliente ha un link attivo, da quando, fino a quando, e se l'ha aperto."""
    from backend.workspace_services.owner_dashboard import DashboardNotFound, owner_link_status
    try:
        return owner_link_status(process_id)
    except DashboardNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/processes/{process_id}/owner-link", status_code=201)
def post_owner_link(
    process_id: str,
    response: Response,
    principal: AuthPrincipal = Depends(require_principal),
) -> OwnerLinkCreated:
    """Un link nuovo per il cliente; quello di prima smette di funzionare."""
    from backend.workspace_services.owner_dashboard import DashboardNotFound, create_owner_link
    try:
        created = create_owner_link(process_id, principal.user_id)
    except DashboardNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    # Il codice compare solo qui: nessuna cache deve conservarlo.
    response.headers["Cache-Control"] = "no-store"
    return created


@router.delete("/processes/{process_id}/owner-link", status_code=204)
def delete_owner_link(process_id: str) -> Response:
    """Disattiva il link del cliente."""
    from backend.workspace_services.owner_dashboard import DashboardNotFound, revoke_owner_link
    try:
        revoke_owner_link(process_id)
    except DashboardNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(status_code=204)


@router.post("/processes/{process_id}/impact-review/actions", status_code=201)
def post_workspace_impact_review_action(
    process_id: str,
    payload: CreateImpactReviewAction,
    principal: AuthPrincipal = Depends(require_principal),
) -> ImpactReviewAction:
    """Record a hypothesis or follow-up without modifying the As-Is."""
    from backend.workspace_services.impact_review import (
        ReviewConflict, ReviewNotFound, create_impact_review_action,
    )
    try:
        return create_impact_review_action(process_id, payload, principal.user_id)
    except ReviewNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ReviewConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _edit_error(exc: ValueError) -> HTTPException:
    """Maps database edit errors to HTTP responses.
    
    Args:
        exc (ValueError): Untrusted error input used to determine the response status
            and detail message.
    
    Returns:
        HTTPException: A 404 exception when the error indicates a missing record;
            otherwise, a 400 exception for an invalid modification.
    
    """
    missing = "non trovato" in str(exc).lower()
    return HTTPException(status_code=404 if missing else 400, detail=str(exc))


def set_list_headers(
    response: Response,
    *,
    returned: int,
    total: int,
    limit: int | None,
) -> None:
    """Dice quante righe esistono, oltre a quelle che la risposta contiene.

    Un elenco tagliato senza dirlo e' un elenco che mente: chi lo guarda crede
    di vedere tutto. Le intestazioni restano fuori dal corpo di proposito - il
    corpo e' un array, e cambiarlo in un oggetto avrebbe rotto ogni chiamante
    per un'informazione che e' di trasporto.

    Args:
        response: La risposta da annotare.
        returned: Quante righe stanno nel corpo.
        total: Quante ce ne sono in tutto.
        limit: Il tetto chiesto, se qualcuno lo ha chiesto.
    """
    response.headers["X-DeliR-Total"] = str(total)
    response.headers["X-DeliR-Returned"] = str(returned)
    if limit is not None:
        response.headers["X-DeliR-Limit"] = str(limit)


@router.get("/clients")
def get_workspace_clients(
    response: Response,
    include_archived: bool = False,
    limit: int | None = Query(default=None, ge=1, le=MAX_LIST_LIMIT),
) -> list[ClientResponse]:
    """Retrieve the workspace clients.

    La risposta ha un tetto: senza, una sola richiesta poteva tirare giu'
    l'intero elenco. Quante righe esistono davvero lo dicono le intestazioni
    `X-DeliR-Total` e `X-DeliR-Limit`, cosi' l'elenco a schermo puo' dire che
    non le sta mostrando tutte invece di tacerlo.

    Args:
        response: La risposta, per scriverci sopra il conteggio.
        include_archived: Include closed clients. Off by default: the directory
            shows the work in progress.
        limit: Quante righe al massimo.

    Returns:
        list[ClientResponse]: The workspace clients.
    """
    clients = list_clients(include_archived=include_archived, limit=limit)
    set_list_headers(
        response,
        returned=len(clients),
        total=count_clients(include_archived=include_archived),
        limit=limit,
    )
    return [ClientResponse(**client) for client in clients]


@router.post("/clients")
def create_workspace_client(request: CreateClientRequest) -> ClientResponse:
    """Create and persist a workspace client from the request data.
    
    Args:
        request (CreateClientRequest): Untrusted client data to validate and persist.
    
    Returns:
        ClientResponse: The newly created client.
    
    Raises:
        HTTPException: With status code 400 when the client data is invalid.
    """
    try:
        return ClientResponse(**create_client(**request.model_dump()))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/clients/{client_id}")
def update_workspace_client(client_id: str, request: UpdateClientRequest) -> ClientResponse:
    """
    Partially updates a workspace client's editable fields and persists the changes.
    
    Args:
        client_id (str): Untrusted client identifier.
        request (UpdateClientRequest): Untrusted update payload; omitted fields remain unchanged.
    
    Returns:
        ClientResponse: The updated client.
    
    Raises:
        HTTPException: With status 404 when the client does not exist, or 400 when the update is invalid.
    
    Side Effects:
        Persists the client update.
    """
    try:
        return ClientResponse(**update_client(client_id, **request.model_dump(exclude_unset=True)))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.get("/projects")
def get_workspace_projects(
    response: Response,
    include_archived: bool = False,
    limit: int | None = Query(default=None, ge=1, le=MAX_LIST_LIMIT),
) -> list[ProjectResponse]:
    """List the workspace projects.

    Come per i clienti, la risposta ha un tetto e le intestazioni dicono quante
    righe esistono davvero.

    Args:
        response: La risposta, per scriverci sopra il conteggio.
        include_archived: Include closed projects. Off by default.
        limit: Quante righe al massimo.

    Returns:
        list[ProjectResponse]: The workspace projects.
    """
    projects = list_projects(include_archived=include_archived, limit=limit)
    set_list_headers(
        response,
        returned=len(projects),
        total=count_projects(include_archived=include_archived),
        limit=limit,
    )
    return [
        ProjectResponse(**project)
        for project in projects
    ]


@router.get("/notifications")
def get_workspace_notifications(
    limit: int = Query(default=20, ge=1, le=50),
) -> WorkspaceNotificationsResponse:
    """Cosa e' successo di recente nel workspace, dal piu' recente.

    Args:
        limit: Quanti avvisi restituire.
    """
    from backend.workspace_services.notifications import list_notifications

    result = list_notifications(limit=limit)
    return WorkspaceNotificationsResponse(
        items=[WorkspaceNotification(**item) for item in result["items"]],
        unread=result["unread"],
    )


@router.post("/notifications/read")
def mark_workspace_notifications_read(
    request: MarkNotificationsReadRequest,
    limit: int = Query(default=20, ge=1, le=50),
) -> WorkspaceNotificationsResponse:
    """Segna come letti gli avvisi indicati, o tutti quelli mostrati.

    Returns:
        WorkspaceNotificationsResponse: Gli avvisi aggiornati, cosi' il
        chiamante non deve indovinare il nuovo conteggio.
    """
    from backend.workspace_services.notifications import (
        list_notifications,
        mark_all_read,
        mark_read,
    )

    if request.ids:
        mark_read(request.ids)
    else:
        mark_all_read(limit=limit)

    result = list_notifications(limit=limit)
    return WorkspaceNotificationsResponse(
        items=[WorkspaceNotification(**item) for item in result["items"]],
        unread=result["unread"],
    )


@router.get("/search")
def search_workspace_records(
    q: str = Query(..., max_length=200),
    limit: int = Query(default=20, ge=1, le=50),
) -> list[WorkspaceSearchHit]:
    """Cerca clienti, progetti, processi e fonti del workspace.

    Args:
        q: Il testo cercato. Vuoto restituisce una lista vuota, non tutto.
        limit: Quanti risultati restituire.

    Returns:
        list[WorkspaceSearchHit]: I risultati, i piu' pertinenti per primi.
    """
    from backend.workspace_services.global_search import search_workspace

    return [WorkspaceSearchHit(**hit) for hit in search_workspace(q, limit=limit)]


@router.get("/models")
def get_workspace_models() -> list[ModelLibraryItem]:
    """La libreria dei modelli BPMN dei processi attivi, dal piu' recente.

    Returns:
        list[ModelLibraryItem]: Un modello per processo, con lo stato del
        disegno, della review e del confronto con le fonti.
    """
    from backend.workspace_services.model_library import list_models

    return [ModelLibraryItem(**model) for model in list_models()]


# ---------------------------------------------------------------------------
# Ciclo di vita dei record
#
# Tre verbi distinti, perche' sono tre decisioni distinte: archiviare chiude un
# incarico e lo lascia leggibile, ripristinare lo riapre, eliminare lo perde.
# L'endpoint di impatto esiste perche' una conferma deve dire cosa succede, e
# quel numero lo conosce solo il database.
# ---------------------------------------------------------------------------


@router.get("/archive")
def get_workspace_archive() -> ArchiveResponse:
    """Everything that has been closed: clients, projects and processes."""
    archive = list_archive()
    return ArchiveResponse(
        clients=[ClientResponse(**client) for client in archive["clients"]],
        projects=[ProjectResponse(**project) for project in archive["projects"]],
        processes=[ProjectProcessResponse(**process) for process in archive["processes"]],
    )


@router.get("/clients/{client_id}/impact")
def get_client_impact(client_id: str) -> ArchiveImpactResponse:
    """What closing or deleting this client would take with it."""
    try:
        return ArchiveImpactResponse(**client_impact(client_id))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.post("/clients/{client_id}/archive")
def archive_workspace_client(client_id: str, request: ArchiveRequest) -> ClientResponse:
    """Close a client, and with it its projects and processes."""
    try:
        return ClientResponse(**archive_client(client_id, request.reason))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.post("/clients/{client_id}/restore")
def restore_workspace_client(client_id: str) -> ClientResponse:
    """Reopen a client and whatever was closed together with it."""
    try:
        return ClientResponse(**restore_client(client_id))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.delete("/clients/{client_id}")
def delete_workspace_client(
    client_id: str,
    _principal: AuthPrincipal = Depends(require_admin_principal),
) -> ArchiveImpactResponse:
    """Delete a client and everything under it. Not reversible."""
    try:
        return ArchiveImpactResponse(**delete_client(client_id))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.get("/projects/{project_id}/impact")
def get_project_impact(project_id: str) -> ArchiveImpactResponse:
    """What closing or deleting this project would take with it."""
    try:
        return ArchiveImpactResponse(**project_impact(project_id))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.post("/projects/{project_id}/archive")
def archive_workspace_project(project_id: str, request: ArchiveRequest) -> ProjectResponse:
    """Close a project and its processes."""
    try:
        return ProjectResponse(**archive_project(project_id, request.reason))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.post("/projects/{project_id}/restore")
def restore_workspace_project(project_id: str) -> ProjectResponse:
    """Reopen a project, and its client when that was closed too."""
    try:
        return ProjectResponse(**restore_project(project_id))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.delete("/projects/{project_id}")
def delete_workspace_project(
    project_id: str,
    _principal: AuthPrincipal = Depends(require_admin_principal),
) -> ArchiveImpactResponse:
    """Delete a project, its processes, sources and decisions. Not reversible."""
    try:
        return ArchiveImpactResponse(**delete_project(project_id))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.get("/processes/{process_id}/impact")
def get_process_impact(process_id: str) -> ArchiveImpactResponse:
    """What closing or deleting this process would take with it."""
    try:
        return ArchiveImpactResponse(**process_impact(process_id))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.post("/processes/{process_id}/archive")
def archive_workspace_process(process_id: str, request: ArchiveRequest) -> ProjectProcessResponse:
    """Close a process, leaving its project open."""
    try:
        return ProjectProcessResponse(**archive_process(process_id, request.reason))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.post("/processes/{process_id}/restore")
def restore_workspace_process(process_id: str) -> ProjectProcessResponse:
    """Reopen a process, and its project when that was closed too."""
    try:
        return ProjectProcessResponse(**restore_process(process_id))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.delete("/processes/{process_id}")
def delete_workspace_process(
    process_id: str,
    _principal: AuthPrincipal = Depends(require_admin_principal),
) -> ArchiveImpactResponse:
    """Delete a process, its BPMN model, versions and simulation runs. Not reversible."""
    try:
        return ArchiveImpactResponse(**delete_process(process_id))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.post("/projects")
def create_workspace_project(request: CreateProjectRequest) -> ProjectResponse:
    try:
        return ProjectResponse(**create_project(**request.model_dump()))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/projects/{project_id}")
def get_workspace_project(project_id: str) -> ProjectResponse:
    """Retrieve a workspace project by its identifier.
    
    Args:
        project_id: Untrusted project identifier used to locate the project.
    
    Returns:
        The project response.
    
    Raises:
        HTTPException: With status code 404 when the project does not exist.
    
    This function does not modify or persist data.
    """
    project = get_project(project_id)

    if project is None:
        raise HTTPException(status_code=404, detail="Progetto non trovato.")

    return ProjectResponse(**project)


@router.patch("/projects/{project_id}")
def update_workspace_project(project_id: str, request: UpdateProjectRequest) -> ProjectResponse:
    """Partially update a workspace project and persist the changes.
    
    Args:
        project_id: Untrusted project identifier.
        request: Untrusted update payload containing fields to modify. Unset fields
            remain unchanged.
    
    Returns:
        The updated project.
    
    Raises:
        HTTPException: With status 404 when the project does not exist, or 400
            when the requested update is invalid.
    
    Side effects:
        Persists the project changes.
    """
    try:
        # Cio' che cambia da qui l'ha scelto il consulente: DeliR non lo tocca piu'
        # finche' non glielo restituisce.
        return ProjectResponse(
            **update_project(project_id, **request.model_dump(exclude_unset=True), decided_by="consultant")
        )
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.get("/clients/{client_id}/map-layout")
def get_workspace_map_layout(client_id: str) -> MapLayoutResponse:
    """Dove il consulente ha messo i riquadri della mappa dei processi del cliente."""
    try:
        return MapLayoutResponse(views=get_client_map_layout(client_id))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.put("/clients/{client_id}/map-layout")
def save_workspace_map_layout(client_id: str, request: SaveMapLayoutRequest) -> MapLayoutResponse:
    """Salva la disposizione di una vista; senza riquadri torna quella automatica."""
    boxes = {key: box.model_dump() for key, box in request.boxes.items()}
    try:
        return MapLayoutResponse(views=save_client_map_layout(client_id, request.view, boxes))
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.post("/clients/{client_id}/process-groups/rename")
def rename_workspace_process_group(client_id: str, request: RenameProcessGroupRequest) -> RenameProcessGroupResponse:
    """Rinomina un'area o un macroprocesso su tutti i processi del cliente."""
    try:
        return RenameProcessGroupResponse(
            changed=rename_process_group(client_id, request.kind, request.current, request.label)
        )
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.get("/clients/{client_id}/processes")
def get_workspace_client_processes(client_id: str) -> list[ProjectProcessResponse]:
    return [ProjectProcessResponse(**process) for process in list_client_processes(client_id)]


@router.get("/projects/{project_id}/processes")
def get_workspace_project_processes(project_id: str) -> list[ProjectProcessResponse]:
    """List the processes associated with a project.
    
    Args:
        project_id: Untrusted identifier of the project whose processes are requested.
    
    Returns:
        The project's processes as response models.
    """
    return [ProjectProcessResponse(**process) for process in list_project_processes(project_id)]


@router.post("/projects/{project_id}/processes")
def create_workspace_process(
    project_id: str,
    request: CreateProcessRequest,
) -> ProjectProcessResponse:
    try:
        return ProjectProcessResponse(**create_process(project_id=project_id, **request.model_dump()))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/projects/{project_id}/sources")
def get_workspace_project_sources(project_id: str) -> list[ProjectSourceResponse]:
    return [ProjectSourceResponse(**source) for source in list_project_sources(project_id, include_client=True)]


@router.get("/sources/{source_id}/document")
def get_workspace_source_document(source_id: str) -> SourceDocumentResponse:
    """L'intervista o il documento per intero, con la sua sintesi.

    Il pannello Fonti mostrava solo la nota di due righe: per verificare
    un'affermazione serve il testo originale, non l'etichetta.
    """
    from backend.workspace_services.source_document import source_document

    document = source_document(source_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"Fonte non trovata: {source_id}")
    return SourceDocumentResponse(**document)


@router.post("/projects/{project_id}/sources")
def create_workspace_project_source(
    project_id: str,
    request: CreateProjectSourceRequest,
) -> ProjectSourceResponse:
    try:
        return ProjectSourceResponse(**create_project_source(project_id=project_id, **request.model_dump()))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post(
    "/projects/{project_id}/sources/upload",
    response_model=UploadedSourceResponse,
    status_code=201,
    dependencies=[Depends(limited(UPLOAD, FILE_SLOTS))],
)
def upload_workspace_project_source(
    project_id: str,
    response: Response,
    file: UploadFile = File(...),
    roles: str = Form(...),
    retention: str = Form(...),
    scopes: str = Form("[]"),
) -> UploadedSourceResponse:
    """Carica una fonte, conserva l'originale e la mette in coda per la lettura."""
    return _ingest_upload(
        response, file, roles, retention, scopes, project_id=project_id, client_id=None
    )


@router.get("/clients/{client_id}/sources")
def list_workspace_client_sources(client_id: str) -> list[ProjectSourceResponse]:
    """Le fonti del cliente: quelle che valgono per tutti i suoi progetti (P1.16)."""
    from backend.workspace_database import list_client_sources

    sources = list_client_sources(client_id)
    if sources is None:
        raise HTTPException(status_code=404, detail=f"Cliente non trovato: {client_id}")
    return [ProjectSourceResponse(**source) for source in sources]


@router.post(
    "/clients/{client_id}/sources/upload",
    response_model=UploadedSourceResponse,
    status_code=201,
    dependencies=[Depends(limited(UPLOAD, FILE_SLOTS))],
)
def upload_workspace_client_source(
    client_id: str,
    response: Response,
    file: UploadFile = File(...),
    roles: str = Form(...),
    retention: str = Form(...),
) -> UploadedSourceResponse:
    """Carica un file per tutto il cliente: compare nelle Fonti di ogni suo progetto."""
    return _ingest_upload(
        response, file, roles, retention, "[]", project_id=None, client_id=client_id
    )


def _ingest_upload(
    response: Response,
    file: UploadFile,
    roles: str,
    retention: str,
    scopes: str,
    *,
    project_id: str | None,
    client_id: str | None,
) -> UploadedSourceResponse:
    """Il caricamento, per un progetto o per il cliente: stesse regole, stessa coda."""
    from backend.workspace_database.storage_quota import ensure_storage_room
    from backend.workspace_services.source_ingestion import (
        MAX_FILE_BYTES,
        SourceFileError,
        READ_IN_REQUEST,
        SourceFileTooLarge,
        suggest_roles,
        inspect_upload,
        store_original,
    )

    try:
        role_values = json.loads(roles)
        scope_values = json.loads(scopes)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Ruoli o ambiti non sono validi.") from exc
    allowed_roles = {"context", "process_evidence", "policy", "operational_data"}
    if not isinstance(role_values, list) or not role_values or len(role_values) > 4 or any(
        not isinstance(role, str) or role not in allowed_roles for role in role_values
    ):
        raise HTTPException(status_code=400, detail="Scegli almeno un uso valido per la fonte.")
    if retention != "persistent":
        raise HTTPException(
            status_code=400,
            detail="Il caricamento temporaneo sarà disponibile nel flusso di contesto, non in Fonti.",
        )
    if not isinstance(scope_values, list) or len(scope_values) > 100 or any(
        not isinstance(scope, dict)
        or scope.get("type") not in {"client", "project", "process"}
        or not isinstance(scope.get("id"), str)
        or not scope["id"].strip()
        for scope in scope_values
    ):
        raise HTTPException(status_code=400, detail="Gli ambiti scelti non sono validi.")

    payload = file.file.read(MAX_FILE_BYTES + 1)
    source_name = (file.filename or "Documento").replace("\\", "/").rsplit("/", 1)[-1]
    source_name = "".join(character for character in source_name if character.isprintable())[:255]
    if not source_name:
        source_name = "Documento"
    try:
        # Dentro la richiesta solo cio' che costa millisecondi: ambito, formato,
        # integrita', e la lettura del testo semplice. PDF, Office ed Excel li
        # legge `source_worker`, e la fonte dice che e' in lettura
        # (`acquisition_status == "pending"`) finche' non ha finito.
        if project_id is not None:
            validate_source_scopes(project_id, scope_values)
        upload = inspect_upload(source_name, payload)
        ensure_storage_room(upload.byte_size, content_hash=upload.content_hash)
        storage_key = store_original(upload, payload)
        source, created = create_ingested_source(
            project_id=project_id,
            client_id=client_id,
            name=source_name,
            roles=role_values,
            retention=retention,
            scopes=scope_values,
            content_hash=upload.content_hash,
            byte_size=upload.byte_size,
            mime_type=upload.mime_type,
            storage_key=storage_key,
        )
    except SourceFileTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except SourceFileError as exc:
        # Formato non accettato o contenuto che non e' quello dichiarato.
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if upload.extension in READ_IN_REQUEST and source.get("acquisition_status") == "pending":
        from backend.workers.source_worker import acquire_in_request

        source = acquire_in_request(source["id"], source_name, payload) or source
    if not created:
        response.status_code = 200
    return UploadedSourceResponse(**source, created=created, suggested_roles=suggest_roles(source_name))


@router.patch("/sources/{source_id}")
def update_workspace_source_roles(
    source_id: str, request: UpdateSourceRolesRequest
) -> ProjectSourceResponse:
    """Cambia a cosa serve una fonte: dalla card del composer o dal pannello Fonti."""
    from backend.workspace_database import update_source_roles

    source = update_source_roles(source_id, list(request.roles))
    if source is None:
        raise HTTPException(status_code=404, detail=f"Fonte non trovata: {source_id}")
    return ProjectSourceResponse(**source)


@router.post("/sources/{source_id}/verify")
def verify_workspace_source(source_id: str) -> ProjectSourceResponse:
    """Il consulente conferma il file: entra nell'evidenza del processo."""
    from backend.workspace_database import SourceNotVerifiable, verify_project_source

    try:
        source = verify_project_source(source_id)
    except SourceNotVerifiable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if source is None:
        raise HTTPException(status_code=404, detail=f"Fonte non trovata: {source_id}")
    return ProjectSourceResponse(**source)


@router.delete("/sources/{source_id}", status_code=204)
def discard_workspace_source(source_id: str) -> Response:
    """Scarta un file caricato e non ancora confermato (la card tolta prima dell'invio)."""
    from backend.workspace_database import SourceNotDiscardable, discard_uploaded_source

    try:
        found = discard_uploaded_source(source_id)
    except SourceNotDiscardable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not found:
        raise HTTPException(status_code=404, detail=f"Fonte non trovata: {source_id}")
    return Response(status_code=204)


@router.get("/sources/{source_id}/evidence")
def get_workspace_source_evidence(source_id: str) -> list[EvidenceSegmentResponse]:
    """Le porzioni citabili della fonte, ognuna con la sua ancora.

    Vuota finche' la fonte e' in lettura o se non ha un file: lo stato lo dice
    `acquisition_status` sulla fonte.
    """
    from backend.workspace_database import get_project_source_record, list_evidence_segments

    if get_project_source_record(source_id) is None:
        raise HTTPException(status_code=404, detail=f"Fonte non trovata: {source_id}")
    return [EvidenceSegmentResponse(**segment) for segment in list_evidence_segments(source_id)]


@router.get("/sources/{source_id}/relations")
def get_workspace_source_relations(source_id: str) -> list[ClaimRelationResponse]:
    """Le affermazioni della fonte che altri file confermano o contraddicono.

    Ogni relazione porta le due affermazioni con le loro porzioni: un conflitto
    si guarda con le due evidenze davanti.
    """
    from backend.workspace_database import get_project_source_record, list_claim_relations

    if get_project_source_record(source_id) is None:
        raise HTTPException(status_code=404, detail=f"Fonte non trovata: {source_id}")
    return [ClaimRelationResponse(**relation) for relation in list_claim_relations(source_id)]


@router.put("/sources/{source_id}/relations/{relation_id}/decision", status_code=204)
def decide_workspace_source_relation(source_id: str, relation_id: RowId, request: DecideRelationRequest) -> Response:
    """Dice quale delle due versioni vale. Ripeterla con un'altra scelta la cambia."""
    with _known_relation():
        decide_relation(source_id, relation_id, holds=request.holds, note=request.note)
    return Response(status_code=204)


@router.delete("/sources/{source_id}/relations/{relation_id}/decision", status_code=204)
def forget_workspace_source_relation_decision(source_id: str, relation_id: RowId) -> Response:
    """Annulla la scelta: la divergenza torna da decidere."""
    with _known_relation():
        forget_relation_decision(source_id, relation_id)
    return Response(status_code=204)


@contextmanager
def _known_relation() -> Iterator[None]:
    try:
        yield
    except RelationNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/sources/{source_id}/claims")
def get_workspace_source_claims(source_id: str) -> list[SourceClaimResponse]:
    """Le affermazioni della fonte, ognuna con la porzione che la sostiene.

    Vuota finche' l'estrazione non e' finita: lo stato lo dice `claims_status`.
    """
    from backend.workspace_database import get_project_source_record, list_source_claims

    if get_project_source_record(source_id) is None:
        raise HTTPException(status_code=404, detail=f"Fonte non trovata: {source_id}")
    return [SourceClaimResponse(**claim) for claim in list_source_claims(source_id)]


@router.get("/sources/{source_id}/original")
def get_workspace_source_original(source_id: str) -> StreamingResponse:
    """Scarica il file originale solo se appartiene al tenant corrente."""
    from urllib.parse import quote

    from backend.workspace_database import get_project_source_record
    from backend.workspace_services.source_ingestion import SourceFileError, stream_original

    source = get_project_source_record(source_id)
    if source is None or not source.storage_key:
        raise HTTPException(status_code=404, detail="File originale non disponibile.")
    try:
        chunks = stream_original(source.storage_key)
    except SourceFileError as exc:
        raise HTTPException(status_code=404, detail="File originale non disponibile.") from exc
    return StreamingResponse(
        chunks,
        media_type=source.mime_type,
        headers={
            "Content-Disposition": f"attachment; filename*=utf-8''{quote(source.name)}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/projects/{project_id}/decisions")
def get_workspace_project_decisions(project_id: str) -> list[ProjectDecisionResponse]:
    return [ProjectDecisionResponse(**decision) for decision in list_project_decisions(project_id)]


@router.post("/projects/{project_id}/decisions")
def create_workspace_project_decision(
    project_id: str,
    request: CreateProjectDecisionRequest,
) -> ProjectDecisionResponse:
    """Create a decision for a project and persist it.
    
    Args:
        project_id (str): Untrusted project identifier.
        request (CreateProjectDecisionRequest): Untrusted decision data.
    
    Returns:
        ProjectDecisionResponse: The newly created project decision.
    
    Raises:
        HTTPException: With status code 400 when the decision data is invalid.
    """
    try:
        return ProjectDecisionResponse(**create_project_decision(project_id=project_id, **request.model_dump()))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/processes/{process_id}")
def update_workspace_process(process_id: str, request: UpdateProcessRequest) -> ProjectProcessResponse:
    """
    Update editable fields of a workspace process and persist the changes.
    
    Args:
        process_id (str): Untrusted process identifier.
        request (UpdateProcessRequest): Untrusted partial update containing editable process fields.
    
    Returns:
        ProjectProcessResponse: The updated process.
    
    Raises:
        HTTPException: A 404 response if the process is not found, or a 400 response if the update is invalid.
    """
    try:
        return ProjectProcessResponse(
            **update_process(process_id, **request.model_dump(exclude_unset=True))
        )
    except ValueError as exc:
        raise _edit_error(exc) from exc


@router.get("/processes/{process_id}")
def get_workspace_process(process_id: str) -> ProjectProcessResponse:
    """Retrieve a workspace process by ID.
    
    Args:
        process_id: Untrusted process identifier used to locate the process.
    
    Returns:
        The process represented as a `ProjectProcessResponse`.
    
    Raises:
        HTTPException: With status code 404 if the process does not exist.
    """
    process = get_process(process_id)

    if process is None:
        raise HTTPException(status_code=404, detail="Processo non trovato.")

    return ProjectProcessResponse(**process)


@router.get("/bpmn-models/{bpmn_model_id}")
def get_workspace_bpmn_model(bpmn_model_id: str) -> BpmnModelResponse:
    model = get_bpmn_model(bpmn_model_id)

    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")

    return BpmnModelResponse(**model)


@router.put("/bpmn-models/{bpmn_model_id}")
def update_workspace_bpmn_model(
    bpmn_model_id: str,
    request: UpdateBpmnModelRequest,
) -> BpmnModelResponse:
    try:
        model = update_bpmn_model(
            bpmn_model_id,
            request.xml,
            # Assente = nessuna precondizione (client vecchi); `null` esplicito =
            # "il modello non aveva versioni quando l'ho aperto".
            expected_version_id=(
                request.expected_version_id
                if "expected_version_id" in request.model_fields_set
                else NO_PRECONDITION
            ),
        )
    except BpmnVersionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if model is None:
        raise HTTPException(status_code=404, detail="Modello BPMN non trovato.")

    return BpmnModelResponse(**model)


def _provenance_response(process_id: str, snapshot) -> ProcessProvenanceResponse:
    """Il rapporto di provenance dello snapshot, nella forma dell'API."""
    from backend.agents.plan_element_removal import REMOVABLE_KINDS

    report = snapshot.provenance
    if report is None:
        # Nessun piano: "niente da verificare", che non e' "zero elementi verificati".
        return ProcessProvenanceResponse(
            process_id=process_id,
            snapshot_id=snapshot.snapshot_id,
            snapshot_label=snapshot.label,
            has_plan=False,
        )
    return ProcessProvenanceResponse(
        process_id=process_id,
        snapshot_id=snapshot.snapshot_id,
        snapshot_label=snapshot.label,
        has_plan=True,
        total=len(report.elements),
        verified=report.count("verified"),
        paraphrased=report.count("paraphrased"),
        label_grounded=report.count("label_grounded"),
        unverified=report.count("unverified"),
        awaiting_confirmation=len(report.awaiting_confirmation),
        grounded_ratio=report.grounded_ratio,
        sources_checked=report.sources_checked,
        unused_sources=list(report.unused_sources),
        elements=[
            {
                **item.model_dump(mode="json"),
                "mark_status": item.mark_status,
                "removable": item.kind in REMOVABLE_KINDS,
            }
            for item in report.elements
        ],
    )


@router.get("/processes/{process_id}/provenance")
def get_workspace_process_provenance(process_id: str) -> ProcessProvenanceResponse:
    """Il piano del processo confrontato con le fonti, elemento per elemento.

    Per ogni attore, passaggio, decisione, eccezione ed evento: se l'evidenza
    dichiarata compare nelle interviste (`verified`), se una frase ne porta le
    parole (`paraphrased`, `label_grounded`) o se nessuna fonte lo regge
    (`unverified`), con la decisione del consulente quando l'ha rivisto.
    Calcolato a ogni lettura sulle fonti intere, senza modello.

    Args:
        process_id: Identificatore del processo, non affidabile.

    Returns:
        ProcessProvenanceResponse: I conteggi, le fonti da cui il piano non prende
        niente e l'esito di ogni elemento con il passaggio della fonte.

    Raises:
        HTTPException: 404 quando il processo non esiste.
    """
    from backend.agents.process_snapshot import build_process_snapshot

    snapshot = build_process_snapshot(process_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail=f"Processo non trovato: {process_id}")
    return _provenance_response(process_id, snapshot)


@router.post("/processes/{process_id}/provenance/decisions")
def review_workspace_process_element(
    process_id: str, request: ElementReviewRequest
) -> ElementReviewResponse:
    """Il consulente conferma o rifiuta un elemento che nessuna fonte regge.

    Conferma: il piano resta com'e', la decisione si registra e il segno sul
    canvas salvato si aggiorna senza ridisegnarlo. Rifiuto: l'elemento esce dal
    piano (solo passaggi, eventi ed eccezioni), il flusso si ricuce, la review
    sale di versione e il disegno si rigenera.

    Args:
        process_id: Identificatore del processo, non affidabile.
        request: Riferimento dell'elemento, decisione e nota.

    Returns:
        ElementReviewResponse: L'esito, con il rapporto riletto dopo la
        scrittura. Un esito non riuscito risponde 200 con la sua causa: una
        decisione puo' essere registrata e il disegno non aggiornato, e il
        gestore degli errori HTTP cancellerebbe proprio quella distinzione.

    Raises:
        HTTPException: 404 quando il processo non esiste.
    """
    from backend.workspace_services.element_review import review_plan_element

    result = review_plan_element(
        process_id,
        source_ref=request.source_ref,
        decision=request.decision,
        note=request.note,
    )
    if result.reason_code == "process_not_found":
        raise HTTPException(status_code=404, detail=result.reason)
    return ElementReviewResponse(
        ok=result.ok,
        reason_code=result.reason_code,
        reason=result.reason,
        provenance=_provenance_response(process_id, result.snapshot) if result.snapshot else None,
        draft_status=result.draft.status if result.draft else None,
        pending_verification=list(result.draft.pending_verification) if result.draft else [],
    )


@router.post("/processes/{process_id}/bpmn-draft", dependencies=[Depends(limited(AI_ACTION, AI_ACTION_SLOTS)), Depends(require_usage_available)])
def generate_workspace_bpmn_draft(process_id: str) -> BpmnDraftResponse:
    """Genera la bozza BPMN di un processo dal piano gia' materializzato.

    E' un comando, non una conversazione: compila il piano, valida, ripara al
    massimo una volta, dispone il diagramma, salva e rilegge. Nessuna chiamata al
    modello quando il piano c'e' gia', nessuna dipendenza da Mem0 o dal
    knowledge graph.

    La richiesta e' gia' l'autorizzazione alla bozza: le lacune aperte tornano in
    `pending_verification` accanto al disegno, non al posto del disegno.

    Args:
        process_id: Identificatore del processo, non affidabile.

    Returns:
        BpmnDraftResponse: L'esito, con il modello salvato quando la bozza e'
        stata prodotta, le cause tecniche quando no (`status="failed"` o
        `"refused_by_mode"`, con `reason_code` e `issues`), e sempre le metriche
        di fase. Un comando eseguito che non ha prodotto un disegno risponde 200
        con il proprio esito: e' un risultato, non un errore di trasporto.

    Raises:
        HTTPException: 404 quando il processo o il suo modello BPMN non esistono.

    Side effects:
        Scrive il modello BPMN e una sua versione.
    """
    # Il disegno e basta: il confronto con le fonti parte da solo alla
    # scrittura del canvas e gira nel worker, cosi' chi ha premuto il
    # bottone vede il processo in pochi secondi invece di aspettare una
    # chiamata per fonte.
    # Se le fonti sono cambiate il piano si rilegge col modello: quella spesa
    # appartiene a questo comando.
    with operation(OperationKind.BPMN_DRAFT, process_id=process_id):
        result = generate_bpmn_draft(process_id)

    if result.reason_code in {"process_not_found", "missing_bpmn_model", "model_disappeared"}:
        raise HTTPException(status_code=404, detail=result.reason)

    # Ogni altro esito e' un risultato del comando, non un errore di trasporto, e
    # torna con 200 insieme alla sua causa. Il gestore di HTTPException riduce il
    # `detail` a una stringa generica quando non e' testo, quindi un 422 qui
    # cancellerebbe proprio cio' che serve leggere: `reason_code`, le issue
    # tecniche e le metriche di fase. Un guasto raccontato come "richiesta non
    # valida" e' un guasto mascherato.
    model = get_bpmn_model(result.bpmn_model_id) if result.ok else None
    return BpmnDraftResponse(
        status=result.status,
        reason_code=result.reason_code,
        process_id=result.process_id,
        bpmn_model_id=result.bpmn_model_id,
        snapshot_id=result.snapshot_id,
        snapshot_label=result.snapshot_label,
        bpmn_model=BpmnModelResponse(**model) if model else None,
        pending_verification=result.pending_verification,
        issues=result.issues,
        reason=result.reason,
        metrics=dict(result.metrics or {}),
        conformance=result.conformance.model_dump(mode="json") if result.conformance else None,
    )


@router.get("/processes/{process_id}/conformance")
def get_workspace_process_conformance(process_id: str) -> ConformanceStatusResponse:
    """L'ultima verifica disegno-piano-fonti, e se vale ancora.

    Il rapporto registrato porta lo snapshot del processo e l'impronta del canvas
    su cui e' stato fatto: se nel frattempo il piano, le fonti o il canvas sono
    cambiati, `is_current` e' falso e il verdetto non descrive piu' cio' che il
    consulente vede.

    Raises:
        HTTPException: 404 quando il processo non esiste.
    """
    from backend.agents.conformance_audit import signature_digest
    from backend.agents.process_snapshot import build_process_snapshot

    snapshot = build_process_snapshot(process_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail=f"Processo non trovato: {process_id}")
    review = get_bpmn_review(snapshot.bpmn_model_id, include_approved=True) if snapshot.bpmn_model_id else None
    state = (review or {}).get("conformance") or {}
    report = state.get("report")
    model = get_bpmn_model(snapshot.bpmn_model_id) if snapshot.bpmn_model_id else None
    is_current = bool(
        report
        and report.get("snapshot_id") == snapshot.snapshot_id
        and report.get("canvas_signature") == signature_digest((model or {}).get("xml"))
    )
    return ConformanceStatusResponse(
        process_id=process_id,
        snapshot_id=snapshot.snapshot_id,
        snapshot_label=snapshot.label,
        # In coda o in corso: il pannello lo dice, invece di mostrare come
        # attuale un esito che descrive il disegno di prima.
        running=state.get("status") in {"pending", "running"},
        is_current=is_current,
        report=report,
    )


@router.post("/processes/{process_id}/conformance/repair", dependencies=[Depends(limited(AI_ACTION, AI_ACTION_SLOTS)), Depends(require_usage_available)])
def repair_workspace_process_from_conformance(process_id: str) -> BpmnDraftResponse:
    """Riporta nel piano i punti che le fonti dicono e il disegno non mostra.

    E' l'azione esplicita del consulente sui rilievi del confronto: il piano
    viene ricostruito rileggendo le fonti con quei punti segnalati, il disegno
    rifatto e riverificato. Non avviene da sola: cambiare il disegno mentre
    qualcuno lo sta leggendo e' una sorpresa, non un miglioramento.

    Args:
        process_id: Identificatore del processo, non affidabile.

    Returns:
        BpmnDraftResponse: L'esito del nuovo disegno, con il confronto rifatto.

    Raises:
        HTTPException: 404 quando il processo non esiste.

    Side effects:
        Nuova versione del piano e del canvas; chiamate al modello.
    """
    with operation(OperationKind.BPMN_DRAFT, process_id=process_id):
        result = generate_verified_bpmn_draft(process_id)
    if result.repair_failure:
        # Il disegno c'e' ancora, ma e' quello di prima: dirlo riuscito farebbe
        # cercare al consulente dei punti che nessuno ha integrato.
        result = replace(result, status="failed", reason_code="plan_synthesis_failed", reason=result.repair_failure)
    if result.reason_code in {"process_not_found", "missing_bpmn_model", "model_disappeared"}:
        raise HTTPException(status_code=404, detail=result.reason)
    model = get_bpmn_model(result.bpmn_model_id) if result.ok else None
    return BpmnDraftResponse(
        status=result.status,
        reason_code=result.reason_code,
        process_id=result.process_id,
        bpmn_model_id=result.bpmn_model_id,
        snapshot_id=result.snapshot_id,
        snapshot_label=result.snapshot_label,
        bpmn_model=BpmnModelResponse(**model) if model else None,
        pending_verification=result.pending_verification,
        issues=result.issues,
        reason=result.reason,
        metrics=dict(result.metrics or {}),
        conformance=result.conformance.model_dump(mode="json") if result.conformance else None,
    )


@router.post(
    "/processes/{process_id}/conformance-audit",
    dependencies=[Depends(limited(AI_ACTION, AI_ACTION_SLOTS)), Depends(require_usage_available)],
)
def run_workspace_process_conformance_audit(process_id: str) -> ConformanceStatusResponse:
    """Esegue adesso la verifica disegno-piano-fonti sul canvas salvato.

    Raises:
        HTTPException: 404 quando il processo non esiste.
    """
    from backend.agents.conformance_audit import audit_process_conformance

    # Richiesto a mano: si rifa' anche se quello registrato descrive gia' questo
    # stato. E' il bottone «Confronta ora», e deve confrontare.
    with operation(OperationKind.CONFORMANCE_AUDIT, process_id=process_id):
        report = audit_process_conformance(process_id, force=True)
    if report is None:
        raise HTTPException(status_code=404, detail=f"Processo non trovato: {process_id}")
    return ConformanceStatusResponse(
        process_id=process_id,
        snapshot_id=report.snapshot_id,
        snapshot_label=report.snapshot_label,
        running=False,
        is_current=True,
        report=report.model_dump(mode="json"),
    )


@router.get("/bpmn-models/{bpmn_model_id}/versions")
def get_workspace_bpmn_versions(bpmn_model_id: str) -> list[BpmnVersionResponse]:
    return [BpmnVersionResponse(**version) for version in list_bpmn_versions(bpmn_model_id)]


@router.post("/bpmn-models/{bpmn_model_id}/versions/{version_id}/restore")
def restore_workspace_bpmn_version(
    bpmn_model_id: str,
    version_id: int,
) -> RestoreBpmnVersionResponse:
    try:
        result = restore_bpmn_version(bpmn_model_id=bpmn_model_id, version_id=version_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return RestoreBpmnVersionResponse(**result)


@router.get("/bpmn-models/{bpmn_model_id}/review")
def get_workspace_bpmn_review(bpmn_model_id: str) -> BpmnReviewResponse | None:
    review = get_bpmn_review(bpmn_model_id)

    if review is None:
        return None

    return BpmnReviewResponse(**review)


@router.put("/bpmn-models/{bpmn_model_id}/review")
def update_workspace_bpmn_review(
    bpmn_model_id: str,
    payload: UpdateBpmnReviewRequest,
) -> BpmnReviewResponse:
    """Update the BPMN review brief for a model.
    
    Args:
        bpmn_model_id: Untrusted model identifier.
        payload: Untrusted request containing the replacement review brief.
    
    Returns:
        The updated BPMN review.
    
    Raises:
        HTTPException: With status 400 when the review update is invalid.
    
    The update is persisted before the response is returned.
    """
    try:
        review = update_bpmn_review_brief(bpmn_model_id, payload.bpmn_brief)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return BpmnReviewResponse(**review)


@router.get("/bpmn-models/{bpmn_model_id}/review/versions")
def list_workspace_bpmn_review_versions(
    bpmn_model_id: str,
) -> list[BpmnReviewVersionResponse]:
    """List stored review versions for a BPMN model.
    
    Args:
        bpmn_model_id: Untrusted identifier of the BPMN model.
    
    Returns:
        A list of BPMN review version responses. The function performs a
        read-only lookup and does not modify persisted data.
    """
    return [
        BpmnReviewVersionResponse(**version)
        for version in list_bpmn_review_versions(bpmn_model_id)
    ]


@router.get("/bpmn-models/{bpmn_model_id}/review/versions/{version}")
def get_workspace_bpmn_review_version(
    bpmn_model_id: str,
    version: int,
) -> BpmnReviewVersionResponse:
    """
    Retrieve a specific BPMN review version.
    
    Args:
        bpmn_model_id (str): Untrusted BPMN model identifier.
        version (int): Untrusted review version number.
    
    Returns:
        BpmnReviewVersionResponse: The requested review version.
    
    Raises:
        HTTPException: With status 404 when the review version does not exist.
    
    This function performs no persistence or other side effects.
    """
    stored = get_bpmn_review_version(bpmn_model_id, version)
    if stored is None:
        raise HTTPException(status_code=404, detail="Versione review non trovata.")

    return BpmnReviewVersionResponse(**stored)


@router.post("/bpmn-models/{bpmn_model_id}/review/answers")
def answer_workspace_bpmn_review_question(
    bpmn_model_id: str,
    payload: AnswerBpmnReviewQuestionRequest,
) -> BpmnReviewResponse:
    """Record an answer to a question in a BPMN model review.
    
    Args:
        bpmn_model_id (str): Untrusted BPMN model identifier.
        payload (AnswerBpmnReviewQuestionRequest): Untrusted question and answer data.
    
    Returns:
        BpmnReviewResponse: The updated review.
    
    Raises:
        HTTPException: With status code 400 when the answer cannot be recorded.
    
    The operation persists the submitted answer and returns the resulting review.
    An answer that says where a detached part connects redraws the plan, and the
    redrawn plan is judged by the model: that needs an open operation.
    """
    try:
        with operation(OperationKind.BPMN_DRAFT):
            review = answer_bpmn_review_question(
                bpmn_model_id,
                question=payload.question,
                answer=payload.answer,
            )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return BpmnReviewResponse(**review)


@router.post("/bpmn-models/{bpmn_model_id}/review/revise")
def revise_workspace_bpmn_review(
    bpmn_model_id: str,
    payload: ReviseBpmnReviewRequest,
) -> BpmnReviewResponse:
    """Revise the BPMN review's process understanding and change summary.
    
    Args:
        bpmn_model_id (str): Untrusted BPMN model identifier.
        payload (ReviseBpmnReviewRequest): Untrusted revision data to persist.
    
    Returns:
        BpmnReviewResponse: The updated BPMN review.
    
    Raises:
        HTTPException: With status code 400 when the revision is invalid.
    
    Side Effects:
        Persists the revised review data.
    """
    try:
        with operation(OperationKind.BPMN_DRAFT):
            review = revise_bpmn_review(
                bpmn_model_id,
                process_understanding=payload.process_understanding,
                change_summary=payload.change_summary,
            )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return BpmnReviewResponse(**review)


@router.post("/bpmn-models/{bpmn_model_id}/review/approve")
def approve_workspace_bpmn_review(
    bpmn_model_id: str,
    override: bool = False,
) -> ApproveBpmnReviewResponse:
    """Approve a BPMN review and persist its approved state.
    
    Args:
        bpmn_model_id (str): Untrusted BPMN model identifier.
        override (bool): Whether to allow approval despite review constraints.
    
    Returns:
        ApproveBpmnReviewResponse: The approved review details.
    
    Raises:
        HTTPException: With status code 400 when the review cannot be approved.
    """
    try:
        result = approve_bpmn_review(bpmn_model_id, override=override)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return ApproveBpmnReviewResponse(**result)


@router.delete("")
def clear_workspace(_principal: AuthPrincipal = Depends(require_admin_principal)):
    reset_workspace()
    return {"status": "ok"}
