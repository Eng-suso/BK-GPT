"""La struttura di un progetto scritta tutta insieme: processi, macroprocessi, passaggi (ONB-2).

O entra tutta o non entra niente. Chi la ripete non duplica: un nome gia' presente si completa
con quello che e' stato detto, e quello che non e' stato detto resta com'era.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.schemas.process_structure import ProcessStructure, StructureLink, StructureProcess
from backend.workspace_database._common import normalize_name, tenant_id, tenant_row
from backend.workspace_database.macro_processes import lock_companies, set_up_macro_processes
from backend.workspace_database.process_handoffs import record_content, record_decision
from backend.workspace_database.registry import add_process
from backend.workspace_storage import (
    WorkspaceHandoffContent,
    WorkspaceProcess,
    WorkspaceProject,
    workspace_connection,
)


class StructureProblem(ValueError):
    """La struttura non si puo' scrivere cosi' com'e'. Il testo dice tutto quello che non va, in una volta."""


def set_up_process_structure(project_id: str, structure: ProcessStructure, *, preview: bool = False) -> dict[str, Any]:
    """Registra processi, macroprocessi e passaggi di un progetto, in una transazione sola.

    Args:
        preview: Dice che cosa cambierebbe e non scrive niente.

    Returns:
        ``created`` e ``completed`` (nomi dei processi), ``macro_created`` e ``macro_completed``,
        ``links`` con nomi e id di ogni passaggio, ``processes`` (nome -> id), ``client_id``.

    Raises:
        StructureProblem: nomi ripetuti, sconosciuti o ambigui, un processo collegato a se stesso,
            un passaggio descritto senza dire che cosa passa.
        ValueError: il progetto non c'e', o un macroprocesso finirebbe dentro se stesso.
    """
    with workspace_connection() as session:
        project = tenant_row(session, WorkspaceProject, project_id)
        if project is None or project.archived_at is not None:
            raise ValueError(f"Progetto non trovato: {project_id}")
        lock_companies(session, project.client_id)
        processes = _by_name(session, project_id)
        _check(session, structure, processes)

        created, completed = _write_processes(session, project, structure.processes, processes)
        ids = {key: rows[0].id for key, rows in processes.items() if len(rows) == 1}
        macro_created, macro_completed = set_up_macro_processes(session, project.client_id, [
            {**macro.model_dump(exclude={"processes"}), "process_ids": [ids[normalize_name(name)] for name in macro.processes]}
            for macro in structure.macro_processes
        ])
        links = []
        for link in structure.links:
            source, target = (processes[normalize_name(name)][0] for name in (link.from_process, link.to_process))
            record_decision(session, source.id, target.id, "confirmed")
            if content := link.content():
                record_content(session, source.id, target.id, **content)
            # La frase successiva deve vedere questo passaggio: un ritorno si riconosce dagli altri.
            session.flush()
            links.append({
                "from": source.name, "to": target.name, "from_process_id": source.id, "to_process_id": target.id,
            })
        result = {
            "client_id": project.client_id,
            "created": created, "completed": completed,
            "macro_created": macro_created, "macro_completed": macro_completed,
            "links": links,
            "processes": {row.name: row.id for rows in processes.values() for row in rows},
        }
        if preview:
            session.rollback()
        return result


# --------------------------------------------------------------------------- #


def _by_name(session: Session, project_id: str) -> dict[str, list[WorkspaceProcess]]:
    found: dict[str, list[WorkspaceProcess]] = {}
    for row in session.scalars(
        select(WorkspaceProcess).where(
            WorkspaceProcess.project_id == project_id, WorkspaceProcess.tenant_id == tenant_id(),
            WorkspaceProcess.archived_at.is_(None),
        ).order_by(WorkspaceProcess.name, WorkspaceProcess.id)
    ):
        found.setdefault(normalize_name(row.name), []).append(row)
    return found


def _check(session: Session, structure: ProcessStructure, processes: dict[str, list[WorkspaceProcess]]) -> None:
    problems: list[str] = []
    if not (structure.processes or structure.macro_processes or structure.links):
        problems.append("Non c'è niente da registrare.")
    problems += [f"Il processo «{name}» è scritto due volte." for name in _repeated(p.name for p in structure.processes)]
    problems += [
        f"Il macroprocesso «{name}» è scritto due volte." for name in _repeated(m.name for m in structure.macro_processes)
    ]
    known = {*processes, *(normalize_name(one.name) for one in structure.processes)}
    named = [one.name for one in structure.processes]
    for macro in structure.macro_processes:
        named += macro.processes
        problems += [
            f"«{name}» compare due volte in «{macro.name}»." for name in _repeated(macro.processes)
        ]
    for link in structure.links:
        named += [link.from_process, link.to_process]
    for name in dict.fromkeys(named):
        if normalize_name(name) not in known:
            problems.append(f"«{name}» non è fra i processi del progetto né fra quelli da registrare.")
        elif len(processes.get(normalize_name(name), [])) > 1:
            problems.append(f"Il progetto ha più processi che si chiamano «{name}»: vanno distinti prima.")
    problems += _link_problems(session, structure.links, processes)
    if problems:
        raise StructureProblem(" ".join(dict.fromkeys(problems)))


def _link_problems(
    session: Session, links: list[StructureLink], processes: dict[str, list[WorkspaceProcess]]
) -> list[str]:
    problems = []
    seen: set[tuple[str, str]] = set()
    for link in links:
        pair = (normalize_name(link.from_process), normalize_name(link.to_process))
        where = f"da «{link.from_process}» a «{link.to_process}»"
        if pair[0] == pair[1]:
            problems.append(f"«{link.from_process}» non può passare il lavoro a se stesso.")
        if pair in seen:
            problems.append(f"Il passaggio {where} è scritto due volte.")
        seen.add(pair)
        content = link.content()
        if content and not content.get("what") and not _described(session, *(processes.get(key, []) for key in pair)):
            problems.append(f"Nel passaggio {where} manca che cosa passa.")
        elif content.get("what") == "":
            problems.append(f"Nel passaggio {where} manca che cosa passa.")
    return problems


def _described(session: Session, sources: list[WorkspaceProcess], targets: list[WorkspaceProcess]) -> bool:
    return bool(sources and targets) and session.get(WorkspaceHandoffContent, (sources[0].id, targets[0].id)) is not None


def _repeated(names: Iterable[str]) -> list[str]:
    written: dict[str, str] = {}
    counted: Counter[str] = Counter()
    for name in names:
        written.setdefault(normalize_name(name), name)
        counted[normalize_name(name)] += 1
    return [written[key] for key, times in counted.items() if times > 1]


def _write_processes(
    session: Session, project: WorkspaceProject, wanted: list[StructureProcess], processes: dict[str, list[WorkspaceProcess]]
) -> tuple[list[str], list[str]]:
    created, completed = [], []
    for one in wanted:
        rows = processes.get(normalize_name(one.name))
        if rows is None:
            row = add_process(session, project, one.name, owner=one.owner, process_area=one.area)
            processes[normalize_name(one.name)] = [row]
            created.append(row.name)
            continue
        row = rows[0]
        before = (row.process_area, row.owner)
        # Un campo vuoto non e' un'informazione: non cancella quello che c'e'.
        row.process_area = one.area or row.process_area
        row.owner = one.owner or row.owner
        if (row.process_area, row.owner) != before:
            completed.append(row.name)
    # Come `create_process`: conta anche quelli archiviati.
    project.process_count = (project.process_count or 0) + len(created)
    return created, completed
