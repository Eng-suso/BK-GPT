"""Con che cosa un disegno comincia e finisce: i nomi dei suoi eventi di inizio e di fine.

Le stesse regole di `processBoundaries.ts`, che disegna le frecce della mappa: contano gli
eventi del processo, non quelli dentro i suoi sottoprocessi, e due nomi sono uguali a meno
di maiuscole e spazi.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from xml.etree.ElementTree import Element, ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring

_BPMN = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"


@dataclass(frozen=True, slots=True)
class Boundaries:
    """Dalla forma confrontabile di ogni nome al nome com'e' scritto."""

    starts: dict[str, str]
    ends: dict[str, str]
    #: Anche le fini dentro le fasi: nella vista d'insieme «Prosegue in ...» sta nella fase che lo dice.
    ends_inside: frozenset[str]


def read_boundaries(xml: str | None) -> Boundaries | None:
    """Inizi e fini del disegno; ``None`` se il disegno non c'e' o non si legge."""
    if not xml:
        return None
    try:
        root = fromstring(xml)
    except (ParseError, DefusedXmlException):
        return None
    processes = list(root.iter(f"{_BPMN}process"))
    if not processes:
        return None
    return Boundaries(
        starts=_named(event for process in processes for event in process.findall(f"{_BPMN}startEvent")),
        ends=_named(event for process in processes for event in process.findall(f"{_BPMN}endEvent")),
        ends_inside=frozenset(_named(root.iter(f"{_BPMN}endEvent"))),
    )


def _named(events: Iterable[Element]) -> dict[str, str]:
    return {event_key(name): name for event in events if (name := (event.get("name") or "").strip())}


def event_key(name: str) -> str:
    return " ".join(unicodedata.normalize("NFC", name).split()).lower()
