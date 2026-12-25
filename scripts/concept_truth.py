"""Quanto del modello a oggetti si ritrova nelle interviste sintetiche (OC-M4).

Le interviste stanno in ``tests/golden/oggetti/<caso>/sources``, la verita' in ``verita.json``, che il motore
non riceve. Con ``--ideal`` misura la lettura scritta a mano (``ideal_reading.json``), senza spesa: prova il
metro, non il modello. Senza, legge le interviste con il modello vero e quindi spende.

    python -m scripts.concept_truth --ideal
    python -m scripts.concept_truth
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path

from backend.concepts import reading
from backend.concepts.facts import Fact, name_key
from backend.concepts.model import ConceptModel, Statement, build

CASES = Path(__file__).parents[1] / "tests/golden/oggetti"


@dataclass(frozen=True, slots=True)
class Score:
    objects_precision: float
    objects_recall: float
    links_precision: float
    links_recall: float
    #: Fatti che le interviste non dicono e che un modello tende ad aggiungere.
    forbidden: tuple[str, ...]


def score(model: ConceptModel, truth: dict) -> Score:
    found = {one.key for one in model.objects}
    wanted, tolerated = ({name_key(name) for name in truth[kind]} for kind in ("objects", "optional_objects"))
    judged = found - tolerated
    said = {(side.object, side.other, side.quantity) for link in model.links for side in link.sides if side.quantity}
    links = {(name_key(one), name_key(other), quantity) for one, other, quantity in truth["links"]}
    # Un legame con un oggetto facoltativo non e' ne' giusto ne' sbagliato.
    judged_links = {one for one in said if not tolerated.intersection(one[:2])}
    forbidden = [name for name in truth["forbidden_objects"] if name_key(name) in found]
    forbidden += [f"{one} -> {other}: {quantity}" for one, other, quantity in truth["forbidden_links"] if (name_key(one), name_key(other), quantity) in said]
    return Score(_share(judged & wanted, judged), _share(judged & wanted, wanted),
                 _share(judged_links & links, judged_links), _share(judged_links & links, links), tuple(forbidden))


def _share(part: set, whole: set) -> float:
    return len(part) / len(whole) if whole else 1.0


def ideal(case: Path) -> list[Statement]:
    return [
        Statement(str(n), one["text"], one["quote"], True, one["source"], "", tuple(Fact.model_validate(fact) for fact in one["facts"]))
        for n, one in enumerate(json.loads((case / "ideal_reading.json").read_text(encoding="utf-8")))
    ]


def read(case: Path) -> list[Statement]:
    """Le due letture del prodotto, una dopo l'altra: affermazioni dal testo, poi fatti dalle affermazioni."""
    from backend.llm import OperationKind, operation
    from backend.workspace_services.evidence.claims import extract_claims

    said: list[Statement] = []
    for source in sorted((case / "sources").glob("*.md")):
        parts = [part.strip() for part in re.split(r"\n\s*\n", source.read_text(encoding="utf-8")) if part.strip()]
        with operation(OperationKind.EVAL):
            claims = extract_claims([{"ordinal": n, "ref": f"§{n}", "text": part} for n, part in enumerate(parts)], source_name=source.name).claims
        said += [Statement(f"{source.name}#{n}", one.statement, one.quote, one.quote_verified, source.name, "", ()) for n, one in enumerate(claims)]
    facts: dict[str, tuple[Fact, ...]] = {}
    for start in range(0, len(said), reading.BATCH):
        facts |= reading.read("eval", said[start:start + reading.BATCH])
    return [Statement(one.id, one.text, one.quote, one.quote_verified, one.source, one.said_by, facts[one.id]) for one in said]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ideal", action="store_true")
    only_ideal = parser.parse_args().ideal
    for case in sorted(CASES.iterdir()):
        if only_ideal and not (case / "ideal_reading.json").exists():
            continue
        found = score(build(ideal(case) if only_ideal else read(case), []), json.loads((case / "verita.json").read_text(encoding="utf-8")))
        print(f"{case.name:24} oggetti P {found.objects_precision:.2f} R {found.objects_recall:.2f}  "
              f"cardinalità P {found.links_precision:.2f} R {found.links_recall:.2f}  vietati {list(found.forbidden)}")


if __name__ == "__main__":
    main()
