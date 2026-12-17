"""Lettura in streaming di un log XES grande: solo caso, attivita', risorsa e istante.

Il lettore del prodotto (``backend.eventlog.readers.read_xes``) costruisce l'albero XML
intero e una riga con tutti gli attributi per evento: su BPIC 2019 (728 MB, 1,6 M eventi)
non e' la strada per un banco di scalabilita'. Qui ``iterparse`` di defusedxml (niente
entita' esterne ne' espansioni) libera ogni traccia appena letta.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC
from pathlib import Path

from defusedxml.ElementTree import iterparse

from tests.simulation.benchmark.log_distance import parse_instant


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _attributes(element) -> dict[str, str]:
    return {
        child.get("key"): child.get("value")
        for child in element
        if child.get("key") is not None
    }


def xes_events(path: Path) -> Iterator[tuple[str, str, str, object]]:
    """(caso, attivita', risorsa, fine in UTC) per ogni evento con un istante, nell'ordine del file."""
    for _, element in iterparse(str(path), events=("end",)):
        if _local(element.tag) != "trace":
            continue
        case = _attributes(element).get("concept:name", "")
        for event in (child for child in element if _local(child.tag) == "event"):
            values = _attributes(event)
            instant = values.get("time:timestamp")
            if instant:
                yield (
                    case,
                    values.get("concept:name", ""),
                    values.get("org:resource", ""),
                    parse_instant(instant).astimezone(UTC),
                )
        element.clear()
