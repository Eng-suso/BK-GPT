"""Lo strumento con cui la chat di progetto prepara tutta la struttura in una volta (ONB-2)."""

from __future__ import annotations

from typing import Any

from langchain_core.tools import tool
from pydantic import Field

from backend import workspace_database
from backend.agents.scope_guard import assert_project_in_scope
from backend.schemas.process_structure import (
    ProcessStructure,
    StructureLink,
    StructureMacroProcess,
    StructureProcess,
)
from backend.toolsets.workspace import enterprise_tool_result, gate_workspace_write, register_gated_write

ACTION = "set_up_process_structure"
#: Quanti nomi si leggono in una frase prima che diventi un elenco illeggibile.
_NAMES_SHOWN = 12


class ProcessStructureInput(ProcessStructure):
    project_id: str = Field(description="Current project id.")


@tool(ACTION, args_schema=ProcessStructureInput)
def set_up_process_structure(
    project_id: str,
    processes: list[StructureProcess] | None = None,
    macro_processes: list[StructureMacroProcess] | None = None,
    links: list[StructureLink] | None = None,
) -> str:
    # NB: questo docstring e' il prompt con cui il modello sceglie lo strumento.
    """
    Set up how the work of this project is organised, in one call: the processes
    with their company area and owner, the macro processes that group them, and
    which process hands work to which other one with what passes between them.

    Use it when the consultant describes more than one process, an area, a macro
    process or a handoff between offices. For a single process with a stated
    perimeter use create_project_process. Gather everything already said and send
    it together: it is written whole or not at all.

    Write only what was stated. An area, an owner, a waiting time or a share of
    incomplete handoffs nobody mentioned stays null, and you say it is missing.
    Work that goes back, for example an order returned for correction, is one more
    link in the opposite direction. Names already recorded are completed, never
    duplicated, and what is not mentioned keeps its value. It does not start
    discovery and does not draw any process.
    """
    assert_project_in_scope(project_id)
    structure = ProcessStructure(
        processes=processes or [], macro_processes=macro_processes or [], links=links or []
    )
    try:
        # Prima di chiedere un si': una proposta che poi non si puo' scrivere e' una promessa falsa.
        planned = workspace_database.set_up_process_structure(project_id, structure, preview=True)
    except (workspace_database.StructureProblem, workspace_database.MacroProcessConflict,
            workspace_database.MacroProcessNotFound) as problem:
        return enterprise_tool_result(
            status="blocked", action=ACTION, entity_type="project", entity_id=project_id,
            summary=f"Niente è stato registrato. {problem}",
            warnings=["Correct the names or ask the consultant, then send the whole structure again."],
        )
    text = describe(planned)
    if (waiting := gate_workspace_write(ACTION, {"project_id": project_id, **structure.model_dump()}, text)) is not None:
        return waiting

    from backend.eventlog import process_links

    done = workspace_database.set_up_process_structure(project_id, structure)
    for link in done["links"]:
        # Come dalla pagina: «non sono collegati», detto sui due file, non puo' restare accanto alla conferma.
        process_links.rejoin(done["client_id"], link["from_process_id"], link["to_process_id"])
    return enterprise_tool_result(
        status="saved", action=ACTION, entity_type="project", entity_id=project_id,
        summary=f"Struttura registrata: {describe(done)}.",
        payload={"project_id": project_id, **done},
        warnings=_missing(structure),
    )


def describe(result: dict[str, Any]) -> str:
    """Che cosa e' cambiato, in una frase che il consulente approva o corregge."""
    parts = [
        _listed("processo nuovo", "processi nuovi", result["created"]),
        _listed("processo completato", "processi completati", result["completed"]),
        _listed("macroprocesso nuovo", "macroprocessi nuovi", result["macro_created"]),
        _listed("macroprocesso aggiornato", "macroprocessi aggiornati", result["macro_completed"]),
        _listed("passaggio", "passaggi", [f"{link['from']} → {link['to']}" for link in result["links"]]),
    ]
    return "; ".join(part for part in parts if part) or "nessun cambiamento"


def _listed(one: str, many: str, names: list[str]) -> str:
    if not names:
        return ""
    more = len(names) - _NAMES_SHOWN
    shown = ", ".join(names[:_NAMES_SHOWN]) + (f" e altri {more}" if more > 0 else "")
    return f"{len(names)} {one if len(names) == 1 else many} ({shown})"


def _missing(structure: ProcessStructure) -> list[str]:
    """Quello che nessuno ha detto: l'agente lo dichiara invece di riempirlo."""
    without_area = [one.name for one in structure.processes if not one.area]
    without_content = [f"{one.from_process} → {one.to_process}" for one in structure.links if not one.what]
    return [
        *([f"Area not stated for: {', '.join(without_area)}."] if without_area else []),
        *([f"What passes is not stated for: {', '.join(without_content)}."] if without_content else []),
    ]


register_gated_write(set_up_process_structure)
