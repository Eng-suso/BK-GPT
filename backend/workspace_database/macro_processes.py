"""I macroprocessi di un'azienda: gerarchia, ordine e processi che contengono (ADR-002, D1 e D2).

Contenere non e' un flusso: qui si dice che il «Procure to pay» comprende richieste, ordini
e ricevimento, non chi avvia chi. Un processo puo' stare in piu' macroprocessi.

Ogni scrittura blocca prima la riga del cliente: due spostamenti insieme, ognuno giusto da
solo, potrebbero chiudere un ciclo.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.workspace_database._common import normalize_name, tenant_id, tenant_row
from backend.workspace_database.map_layout import rename_group
from backend.workspace_storage import (
    WorkspaceClient,
    WorkspaceMacroProcess,
    WorkspaceMacroProcessMember,
    WorkspaceProcess,
    WorkspaceProject,
    workspace_connection,
)


class MacroProcessNotFound(ValueError):
    """Il macroprocesso, o il cliente, non c'e' in questo spazio di lavoro."""


class MacroProcessConflict(ValueError):
    """La modifica non puo' stare con quello che c'e' gia': nome preso o gerarchia che si chiude su se stessa."""


def list_macro_processes(client_id: str) -> list[dict[str, Any]]:
    """I macroprocessi del cliente nell'ordine in cui si leggono: ognuno seguito da quelli che contiene.

    ``process_ids`` sono i processi attivi, nel loro ordine.
    """
    with workspace_connection() as session:
        client = tenant_row(session, WorkspaceClient, client_id)
        # Come `list_client_processes`: un'azienda archiviata non mostra i suoi processi.
        if client is None or client.archived_at is not None:
            return []
        return _tree(session, client_id)


def create_macro_process(client_id: str, name: str, **fields: Any) -> dict[str, Any]:
    """Aggiunge un macroprocesso in fondo ai suoi pari.

    Raises:
        MacroProcessNotFound: il cliente o il macroprocesso che lo contiene non c'e'.
        MacroProcessConflict: il cliente ha gia' un macroprocesso con questo nome.
        ValueError: il nome manca, o un processo e' ripetuto, archiviato o di un'altra azienda.
    """
    with workspace_connection() as session:
        lock_companies(session, client_id)
        macros = _macros_of(session, client_id)
        macro = _new_macro(client_id, _free_name(name, macros), position=_next_position(macros.values()))
        session.add(macro)
        _apply(session, macro, {"parent_id": None, **fields}, macros)
        session.flush()
        return _one(session, macro)


def update_macro_process(macro_id: str, **fields: Any) -> dict[str, Any]:
    """Cambia solo i campi dichiarati; ``parent_id=None`` lo porta al primo livello.

    ``position`` e' il posto fra i macroprocessi con lo stesso padre, da zero; ``process_ids`` i
    processi che contiene, nel loro ordine. Con ``previous_process_ids``, l'elenco da cui e' partito
    chi scrive, un processo aggiunto o tolto da altri nel frattempo non si perde: si rifiuta.

    Raises:
        MacroProcessNotFound: il macroprocesso o il nuovo padre non c'e'.
        MacroProcessConflict: nome gia' preso, il padre sta dentro questo macroprocesso, o i
            processi non sono piu' quelli di ``previous_process_ids``.
        ValueError: il nome manca, o un processo e' ripetuto, archiviato o di un'altra azienda.
    """
    with workspace_connection() as session:
        macro, macros = _locked(session, macro_id)
        if "name" in fields:
            name = _free_name(fields.pop("name") or "", {key: one for key, one in macros.items() if key != macro.id})
            _rename(session, macro, name)
        _apply(session, macro, fields, macros)
        session.flush()
        return _one(session, macro)


def delete_macro_process(macro_id: str) -> None:
    """Toglie il contenitore e basta: i processi restano, e quelli che conteneva salgono di un livello."""
    with workspace_connection() as session:
        macro, macros = _locked(session, macro_id)
        for child in macros.values():
            if child.parent_id == macro.id:
                child.parent_id = macro.parent_id
        session.flush()
        session.delete(macro)


# --------------------------------------------------------------------------- #
# Dal lato del processo: i macroprocessi si chiamano per nome
# --------------------------------------------------------------------------- #


def macro_process_names(process: WorkspaceProcess) -> list[str]:
    macros = sorted(
        (member.macro_process for member in process.macro_memberships), key=lambda macro: (macro.position, macro.name)
    )
    return [macro.name for macro in macros]


def place_in_macro_processes(session: Session, process: WorkspaceProcess, client_id: str, names: Iterable[str]) -> None:
    """Mette il processo nei macroprocessi con questi nomi e lo toglie dagli altri. Un nome nuovo ne crea uno."""
    wanted: dict[str, str] = {}
    for name in map(_clean, names):
        if name:
            wanted.setdefault(normalize_name(name), name)
    lock_companies(session, client_id)
    # Riletti dopo il blocco: intanto un altro puo' averlo messo o tolto.
    session.refresh(process, ["macro_memberships"])
    macros = {macro.name_key: macro for macro in _macros_of(session, client_id).values()}
    for key, name in wanted.items():
        if key not in macros:
            macros[key] = _new_macro(client_id, name, position=_next_position(macros.values()))
            session.add(macros[key])
    session.flush()
    chosen = {macros[key].id for key in wanted}
    placed = {member.macro_process_id for member in process.macro_memberships}
    last = {
        macro_id: max((member.position for member in _members_of(session, [macro_id])), default=-1)
        for macro_id in chosen - placed
    }
    process.macro_memberships = [
        *(member for member in process.macro_memberships if member.macro_process_id in chosen),
        *(_new_member(macro_id, process.id, position + 1) for macro_id, position in last.items()),
    ]
    session.flush()
    session.refresh(process, ["macro_memberships"])


def place_parts_in_macro_process(
    session: Session, origin: WorkspaceProcess, macro_id: str | None, part_ids: list[str]
) -> WorkspaceMacroProcess:
    """Il macroprocesso che raccoglie le parti di un processo diviso, nell'ordine in cui si svolgono.

    E' quello scelto la volta prima, se c'e' ancora; altrimenti quello che porta il nome del
    processo, che nasce dentro il macroprocesso in cui il processo stava. Chi chiama ha gia'
    preso il blocco sull'azienda.
    """
    client_id = origin.project.client_id
    macros = _macros_of(session, client_id)
    macro = macros.get(macro_id or "") or next(
        (one for one in macros.values() if one.name_key == normalize_name(origin.name)), None
    )
    if macro is None:
        macro = _new_macro(client_id, _clean(origin.name), position=_next_position(macros.values()))
        macro.parent_id = next((member.macro_process_id for member in origin.macro_memberships), None)
        session.add(macro)
        session.flush()
    _put_last(session, macro, part_ids)
    return macro


def set_up_macro_processes(
    session: Session, client_id: str, wanted: Iterable[Mapping[str, Any]]
) -> tuple[list[str], list[str]]:
    """Crea o completa questi macroprocessi. Chi chiama ha gia' preso il blocco sull'azienda.

    Ognuno porta ``name``, ``owner``, ``inside`` (il nome di quello che lo contiene) e ``process_ids``
    nel loro ordine. Quello che non e' detto resta com'era, e i processi che c'erano gia' restano, davanti.

    Returns:
        I nomi di quelli nuovi e di quelli che c'erano gia'.

    Raises:
        MacroProcessNotFound: quello che deve contenerlo non c'e' e non e' fra questi.
        MacroProcessConflict: uno finirebbe dentro se stesso.
    """
    macros = _macros_of(session, client_id)
    by_name = {macro.name_key: macro for macro in macros.values()}
    created, completed = [], []
    items = list(wanted)
    for item in items:
        name = _clean(item["name"])
        if normalize_name(name) in by_name:
            completed.append(by_name[normalize_name(name)].name)
            continue
        macro = _new_macro(client_id, name, position=_next_position(macros.values()))
        session.add(macro)
        macros[macro.id] = by_name[macro.name_key] = macro
        created.append(name)
    session.flush()
    for item in items:
        macro = by_name[normalize_name(item["name"])]
        if item.get("owner"):
            macro.owner = _clean(item["owner"])
        if item.get("inside"):
            above = by_name.get(normalize_name(item["inside"]))
            if above is None:
                raise MacroProcessNotFound(f"Il macroprocesso «{item['inside']}» non c'è: va registrato anche lui.")
            macro.parent_id = _parent(macro, above.id, macros)
        _put_last(session, macro, item["process_ids"])
    session.flush()
    return created, completed


def _put_last(session: Session, macro: WorkspaceMacroProcess, process_ids: list[str]) -> None:
    """Mette questi processi in fondo, in quest'ordine; gli altri restano davanti."""
    members = {member.process_id: member for member in _members_of(session, [macro.id])}
    others = [process_id for process_id in members if process_id not in process_ids]
    for position, process_id in enumerate([*others, *process_ids]):
        if process_id in members:
            members[process_id].position = position
        else:
            session.add(_new_member(macro.id, process_id, position))
    session.flush()


def name_macro_process(client_id: str, current: str, label: str) -> int:
    """Rinomina il macroprocesso con questo nome; senza nome, raccoglie i processi che non stanno in nessuno.

    Returns:
        Quanti processi riguarda.

    Raises:
        MacroProcessNotFound: il cliente o il macroprocesso non c'e'.
        MacroProcessConflict: il nome nuovo e' gia' di un altro. Unirli farebbe sparire un responsabile.
    """
    with workspace_connection() as session:
        lock_companies(session, client_id)
        macros = _macros_of(session, client_id)
        if not current.strip():
            placed = select(WorkspaceMacroProcessMember.process_id).where(WorkspaceMacroProcessMember.tenant_id == tenant_id())
            loose = session.scalars(
                select(WorkspaceProcess)
                .where(WorkspaceProcess.id.in_(_active_processes(client_id)), WorkspaceProcess.id.not_in(placed))
                .order_by(WorkspaceProcess.name, WorkspaceProcess.id)
            ).all()
            for process in loose:
                place_in_macro_processes(session, process, client_id, [label])
            if loose:
                rename_group(session.get_one(WorkspaceClient, client_id), ("macro",), "", label)
            return len(loose)
        macro = next((one for one in macros.values() if one.name_key == normalize_name(current)), None)
        if macro is None:
            raise MacroProcessNotFound("Macroprocesso non trovato.")
        _rename(session, macro, _free_name(label, {key: one for key, one in macros.items() if key != macro.id}))
        return len(_members_of(session, [macro.id]))


# --------------------------------------------------------------------------- #


def _rename(session: Session, macro: WorkspaceMacroProcess, name: str) -> None:
    """Sulla mappa il suo riquadro porta il nome: lo segue, o tornerebbe alla posizione automatica."""
    client = session.get_one(WorkspaceClient, macro.client_id)
    session.refresh(client, ["map_layout_json"])
    rename_group(client, ("macro",), macro.name, name)
    macro.name, macro.name_key = name, normalize_name(name)


def lock_companies(session: Session, *client_ids: str) -> None:
    """Un solo scrittore per volta sui macroprocessi di queste aziende, prese sempre nello stesso ordine.

    ``key_share``: chi intanto aggiunge un progetto all'azienda non aspetta e non blocca.
    """
    for client_id in sorted(set(client_ids)):
        owned = select(WorkspaceClient.id).where(WorkspaceClient.id == client_id, WorkspaceClient.tenant_id == tenant_id())
        if session.scalar(owned.with_for_update(key_share=True)) is None:
            raise MacroProcessNotFound(f"Cliente non trovato: {client_id}")


def _locked(session: Session, macro_id: str) -> tuple[WorkspaceMacroProcess, dict[str, WorkspaceMacroProcess]]:
    """Il macroprocesso e tutti quelli dell'azienda, riletti dopo il blocco."""
    found = tenant_row(session, WorkspaceMacroProcess, macro_id)
    if found is None:
        raise MacroProcessNotFound("Macroprocesso non trovato.")
    lock_companies(session, found.client_id)
    session.expire_all()
    macros = _macros_of(session, found.client_id)
    if macro_id not in macros:
        raise MacroProcessNotFound("Macroprocesso non trovato.")
    return macros[macro_id], macros


def _macros_of(session: Session, client_id: str) -> dict[str, WorkspaceMacroProcess]:
    rows = session.scalars(
        select(WorkspaceMacroProcess)
        .where(WorkspaceMacroProcess.client_id == client_id, WorkspaceMacroProcess.tenant_id == tenant_id())
        .order_by(WorkspaceMacroProcess.position, WorkspaceMacroProcess.name)
    )
    return {macro.id: macro for macro in rows}


def _members_of(session: Session, macro_ids: Iterable[str]) -> list[WorkspaceMacroProcessMember]:
    return list(session.scalars(
        select(WorkspaceMacroProcessMember)
        .where(
            WorkspaceMacroProcessMember.macro_process_id.in_(list(macro_ids)),
            WorkspaceMacroProcessMember.tenant_id == tenant_id(),
        )
        .order_by(WorkspaceMacroProcessMember.position, WorkspaceMacroProcessMember.process_id)
    ))


def _active_processes(client_id: str):
    return (
        select(WorkspaceProcess.id)
        .join(WorkspaceProject, WorkspaceProcess.project_id == WorkspaceProject.id)
        .where(
            WorkspaceProject.client_id == client_id,
            WorkspaceProcess.tenant_id == tenant_id(),
            WorkspaceProject.archived_at.is_(None),
            WorkspaceProcess.archived_at.is_(None),
        )
    )


def _clean(value: str) -> str:
    return " ".join(value.split())


def _next_position(macros: Iterable[WorkspaceMacroProcess]) -> int:
    return max((macro.position for macro in macros), default=-1) + 1


def _new_macro(client_id: str, name: str, *, position: int) -> WorkspaceMacroProcess:
    return WorkspaceMacroProcess(
        id=f"macro-{uuid.uuid4().hex}", tenant_id=tenant_id(), client_id=client_id,
        name=name, name_key=normalize_name(name), owner="", position=position,
    )


def _new_member(macro_id: str, process_id: str, position: int) -> WorkspaceMacroProcessMember:
    return WorkspaceMacroProcessMember(
        macro_process_id=macro_id, process_id=process_id, tenant_id=tenant_id(), position=position
    )


def _free_name(name: str, macros: Mapping[str, WorkspaceMacroProcess]) -> str:
    clean = _clean(name)
    if not clean:
        raise ValueError("Il nome del macroprocesso è obbligatorio.")
    if any(macro.name_key == normalize_name(clean) for macro in macros.values()):
        raise MacroProcessConflict(f"«{clean}» c'è già fra i macroprocessi di questa azienda.")
    return clean


def _apply(
    session: Session, macro: WorkspaceMacroProcess, fields: Mapping[str, Any], macros: Mapping[str, WorkspaceMacroProcess]
) -> None:
    if "owner" in fields:
        macro.owner = _clean(fields["owner"] or "")
    if "framework_code" in fields:
        macro.framework_code = _clean(fields["framework_code"] or "") or None
    if "parent_id" in fields:
        macro.parent_id = _parent(macro, fields["parent_id"], macros)
    if fields.get("position") is not None:
        siblings = [one for one in macros.values() if one.parent_id == macro.parent_id and one.id != macro.id]
        siblings.insert(fields["position"], macro)
        # I posti dei pari si ridistribuiscono fra loro: gli altri rami non si muovono.
        for place, one in zip(sorted(one.position for one in siblings), siblings, strict=True):
            one.position = place
    if fields.get("process_ids") is not None:
        session.flush()
        _place_processes(session, macro, fields["process_ids"], fields.get("previous_process_ids"))


def _place_processes(
    session: Session, macro: WorkspaceMacroProcess, process_ids: list[str], previous: list[str] | None
) -> None:
    """Mette questi processi, in quest'ordine. Quelli archiviati chi ordina non li vede: restano, in fondo."""
    if len(set(process_ids)) != len(process_ids):
        raise ValueError("Un processo compare due volte nello stesso macroprocesso.")
    members = {member.process_id: member for member in _members_of(session, [macro.id])}
    active = set(session.scalars(
        _active_processes(macro.client_id).where(WorkspaceProcess.id.in_([*process_ids, *members]))
    ))
    if not active.issuperset(process_ids):
        raise ValueError("Uno dei processi non è fra quelli attivi di questa azienda.")
    if previous is not None and previous != [process_id for process_id in members if process_id in active]:
        raise MacroProcessConflict(
            f"I processi di «{macro.name}» sono cambiati nel frattempo. Chiudi e riapri la finestra per vederli."
        )
    for process_id in active.intersection(members).difference(process_ids):
        session.delete(members[process_id])
    hidden = [process_id for process_id in members if process_id not in active]
    for position, process_id in enumerate([*process_ids, *hidden]):
        if process_id in members:
            members[process_id].position = position
        else:
            session.add(_new_member(macro.id, process_id, position))


def _parent(macro: WorkspaceMacroProcess, parent_id: str | None, macros: Mapping[str, WorkspaceMacroProcess]) -> str | None:
    if parent_id is None:
        return None
    if parent_id not in macros:
        raise MacroProcessNotFound("Il macroprocesso che lo contiene non è stato trovato.")
    above: str | None = parent_id
    while above is not None:
        if above == macro.id:
            raise MacroProcessConflict(f"«{macros[parent_id].name}» sta già dentro «{macro.name}»: non può contenerlo.")
        above = macros[above].parent_id
    return parent_id


def _tree(session: Session, client_id: str) -> list[dict[str, Any]]:
    macros = _macros_of(session, client_id)
    active = set(session.scalars(_active_processes(client_id)))
    processes: dict[str, list[str]] = {}
    for member in _members_of(session, macros):
        if member.process_id in active:
            processes.setdefault(member.macro_process_id, []).append(member.process_id)
    children: dict[str | None, list[WorkspaceMacroProcess]] = {}
    for macro in macros.values():
        children.setdefault(macro.parent_id, []).append(macro)
    found: list[dict[str, Any]] = []
    waiting = [(macro, 0) for macro in reversed(children.get(None, []))]
    while waiting:
        macro, level = waiting.pop()
        found.append(_to_dict(macro, level, processes.get(macro.id, [])))
        waiting.extend((child, level + 1) for child in reversed(children.get(macro.id, [])))
    return found


def _one(session: Session, macro: WorkspaceMacroProcess) -> dict[str, Any]:
    return next(item for item in _tree(session, macro.client_id) if item["id"] == macro.id)


def _to_dict(macro: WorkspaceMacroProcess, level: int, process_ids: list[str]) -> dict[str, Any]:
    return {
        "id": macro.id,
        "client_id": macro.client_id,
        "parent_id": macro.parent_id,
        "level": level,
        "name": macro.name,
        "owner": macro.owner,
        "framework_code": macro.framework_code,
        "process_ids": process_ids,
    }
