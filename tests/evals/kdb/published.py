"""I risultati pubblicati su PET, ricalcolati dalle risposte grezze degli autori.

Serve a due cose: verificare che il nostro conto con il loro protocollo dia i
loro numeri, e averli documento per documento, cioe' anche sul solo A+B.

Protocollo (Neuberger et al. 2024): una menzione e' giusta se coincidono le
parole esatte, la frase e il tipo; una relazione se coincidono tipo ed estremi,
con le menzioni date. F1 micro su tutti i documenti.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from tests.evals.kdb.scores import Counts


def _span(tokens: list[dict], text: str, sentence: int, taken: set[tuple[int, ...]]) -> tuple[int, ...] | None:
    """La prima occorrenza ancora libera di queste parole in quella frase."""
    words = text.split()
    inside = [token for token in tokens if token["sentenceIndex"] == sentence]
    for start in range(len(inside) - len(words) + 1):
        window = inside[start : start + len(words)]
        span = tuple(token["indexInDocument"] for token in window)
        if [token["text"].casefold() for token in window] == [word.casefold() for word in words] and span not in taken:
            return span
    return None


def mentions(document: dict, answer: str) -> Counts:
    expected = {(m["type"].casefold(), tuple(sorted(m["tokenDocumentIndices"]))) for m in document["mentions"]}
    found: set[tuple] = set()
    taken: dict[str, set[tuple[int, ...]]] = defaultdict(set)
    for line in answer.splitlines():
        parts = [part.strip() for part in line.split("\t") if part.strip()]
        if len(parts) < 3 or not parts[2].isdigit():
            continue
        kind = parts[1].casefold()
        span = _span(document["tokens"], parts[0], int(parts[2]), taken[kind])
        if span is not None:  # come gli autori: parole che nella frase non ci sono si scartano
            taken[kind].add(span)
            found.add((kind, span))
    return Counts(len(found & expected), len(found), len(expected))


def relations(document: dict, answer: str) -> Counts:
    expected = {(r["type"], r["headMentionIndex"], r["tailMentionIndex"]) for r in document["relations"]}
    found = set()
    for line in answer.splitlines():
        parts = [part.strip() for part in line.split("\t") if part.strip()]
        if len(parts) >= 3 and parts[1].isdigit() and parts[2].isdigit():
            found.add((parts[0].casefold(), int(parts[1]), int(parts[2])))
    return Counts(len(found & expected), len(found), len(expected))


def rescore(answers: Path, documents: dict[str, dict], task: str) -> dict[str, Counts]:
    """I conteggi di ogni documento da un file di risposte pubblicato."""
    rule = {"pet-md": mentions, "pet-re": relations}[task]
    found = {}
    for run in json.loads(answers.read_text(encoding="utf-8")):
        for result in run["results"]:
            found[result["original_id"]] = rule(documents[result["original_id"]], "\n".join(result["answers"]))
    return found
