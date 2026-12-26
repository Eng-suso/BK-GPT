"""La struttura di un progetto detta tutta insieme: processi, macroprocessi, passaggi (ONB-2).

E' quello che il consulente racconta in chat. I processi si chiamano per nome, perche' quando
parla non hanno ancora un identificatore.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from backend.schemas.process_handoffs import MAX_WAIT_MINUTES
from backend.schemas.text_input import LongText, ShortText

MAX_PROCESSES = 60
MAX_MACRO_PROCESSES = 20
MAX_LINKS = 120


def _named(value: str) -> str:
    if not value:
        raise ValueError("Il nome manca.")
    return value


Name = Annotated[ShortText, AfterValidator(_named)]


class StructureProcess(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name = Field(description="Process name as the consultant said it.")
    area: ShortText | None = Field(
        default=None, description="Company area or office that runs it, when stated. Null keeps what is recorded."
    )
    owner: ShortText | None = Field(
        default=None, description="Person or role responsible, when stated. Null keeps what is recorded."
    )


class StructureMacroProcess(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name = Field(description="Macro process name, for example Order to cash.")
    owner: ShortText | None = Field(default=None, description="Person or role responsible, when stated.")
    inside: ShortText | None = Field(
        default=None, description="Name of the macro process that contains it, when the consultant said so."
    )
    processes: list[Name] = Field(
        default_factory=list, max_length=MAX_PROCESSES,
        description="Names of the processes it contains, in the order the work flows.",
    )


class StructureLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_process: Name = Field(description="Name of the process that hands the work over.")
    to_process: Name = Field(description="Name of the process that receives it.")
    what: LongText | None = Field(
        default=None, description="Information or document that passes, in the consultant's words. Null when not stated."
    )
    channel: ShortText | None = Field(
        default=None, description="How it travels: email, phone, shared sheet, ERP. Null when not stated."
    )
    wait_minutes: int | None = Field(
        default=None, ge=0, le=MAX_WAIT_MINUTES,
        description="Usual wait before someone picks it up, in calendar minutes (one day is 1440). Null when not stated.",
    )
    incomplete_percent: int | None = Field(
        default=None, ge=0, le=100,
        description="How many times out of 100 it comes back because something is missing. Null when not stated.",
    )
    note: LongText | None = Field(default=None, description="Anything else said about this handoff.")

    def content(self) -> dict[str, str | int]:
        """Solo quello che il consulente ha detto: un testo vuoto non cancella quello gia' scritto."""
        said = self.model_dump(exclude={"from_process", "to_process"}, exclude_none=True)
        return {name: value for name, value in said.items() if value != ""}


class ProcessStructure(BaseModel):
    model_config = ConfigDict(extra="forbid")

    processes: list[StructureProcess] = Field(
        default_factory=list, max_length=MAX_PROCESSES,
        description="Processes to register or complete. One already recorded under the same name is updated, not duplicated.",
    )
    macro_processes: list[StructureMacroProcess] = Field(
        default_factory=list, max_length=MAX_MACRO_PROCESSES, description="Macro processes that group them."
    )
    links: list[StructureLink] = Field(
        default_factory=list, max_length=MAX_LINKS,
        description="Which process hands work to which other one, and what passes. A return is a link in the other direction.",
    )
