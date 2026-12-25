"""Lettura di XES: una riga per evento, con gli attributi del trace come ``case:<nome>``.

Il file si scorre: in memoria sta un caso alla volta, non l'albero XML intero, che pesa venti volte il file. Le
colonne si scoprono strada facendo: una riga puo' essere piu' corta dell'intestazione finale.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import BinaryIO, NoReturn
from xml.parsers import expat

from backend.workspace_services.evidence.canonical import SourceUnreadable

_CHUNK = 256 * 1024
_FORBIDDEN = "Il file XES contiene costrutti XML non ammessi (entità o DTD)."
# La profondita' di ogni parte: log, poi trace, poi event e attributi del caso, poi attributi dell'evento.
_TRACE, _EVENT, _EVENT_ATTRIBUTE = 2, 3, 4


def stream_xes(file: BinaryIO) -> tuple[list[str], Iterator[tuple[str, ...]]]:
    """Le colonne e le righe. L'elenco delle colonne e' completo quando le righe sono finite.

    Raises:
        SourceUnreadable: mentre si scorrono le righe, se il file non e' un XES valido.
    """
    header: list[str] = []
    return header, _rows(file, header)


def _rows(file: BinaryIO, header: list[str]) -> Iterator[tuple[str, ...]]:
    reader = _Reader()
    at: dict[str, int] = {}
    found = False
    ended = False
    with file:
        while not ended:
            chunk = file.read(_CHUNK)
            ended = not chunk
            reader.feed(chunk, ended)
            for case, events in reader.take():
                for event in events:
                    found = True
                    record = case | event
                    for name in record:
                        if name not in at:
                            at[name] = len(header)
                            header.append(name)
                    yield tuple([record.get(name, "") for name in header])
    if not found:
        raise SourceUnreadable("Il file XES non contiene eventi." if reader.traces else "Il file XES non contiene tracce.")


class _Reader:
    """Gli elementi del file man mano che arrivano; i casi finiti aspettano in ``take``."""

    def __init__(self) -> None:
        self.traces = 0
        self._ready: list[tuple[dict[str, str], list[dict[str, str]]]] = []
        self._depth = 0
        self._case: dict[str, str] | None = None
        self._events: list[dict[str, str]] = []
        self._event: dict[str, str] | None = None
        parser = expat.ParserCreate(namespace_separator="}")
        parser.StartElementHandler = self._start
        parser.EndElementHandler = self._end
        # Il file arriva da fuori: niente entita', ne' definite dentro ne' prese da fuori (XXE, billion laughs).
        parser.EntityDeclHandler = parser.UnparsedEntityDeclHandler = _refuse
        parser.ExternalEntityRefHandler = _refuse
        self._parser = parser

    def feed(self, chunk: bytes, ended: bool) -> None:
        try:
            self._parser.Parse(chunk, ended)
        except expat.ExpatError as exc:
            raise SourceUnreadable("Il file XES non è un XML valido.") from exc

    def take(self) -> list[tuple[dict[str, str], list[dict[str, str]]]]:
        ready, self._ready = self._ready, []
        return ready

    def _start(self, name: str, attributes: dict[str, str]) -> None:
        self._depth += 1
        if self._case is None:
            if self._depth == _TRACE and _local(name) == "trace":
                self.traces += 1
                self._case, self._events = {}, []
        elif self._depth == _EVENT and _local(name) == "event":
            self._event = {}
        # Gli attributi dentro altri attributi, o dentro elenchi, non sono colonne.
        elif "key" in attributes and "value" in attributes:
            if self._depth == _EVENT:
                self._case[f"case:{attributes['key']}"] = attributes["value"]
            elif self._depth == _EVENT_ATTRIBUTE and self._event is not None:
                self._event[attributes["key"]] = attributes["value"]

    def _end(self, _name: str) -> None:
        if self._case is not None:
            if self._depth == _EVENT and self._event is not None:
                self._events.append(self._event)
                self._event = None
            elif self._depth == _TRACE:
                self._ready.append((self._case, self._events))
                self._case = None
        self._depth -= 1


def _refuse(*_: object) -> NoReturn:
    raise SourceUnreadable(_FORBIDDEN)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]
