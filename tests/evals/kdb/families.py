"""Quali descrizioni raccontano lo stesso processo, e in quale split stanno.

Tre prove uniscono due testi nella stessa famiglia, e basta una:

1. provenienza dichiarata: PMo ripubblica Kourani, Mangler e PET con lo stesso
   numero; i documenti PET con lo stesso prefisso vengono dalla stessa fonte e
   piu' volte sono lo stesso processo visto da persone diverse;
2. testo copiato: almeno il 20% delle sequenze di 5 parole del piu' corto sta
   nell'altro;
3. stesso contenuto: coseno TF-IDF di almeno 0.5 sulle radici delle parole.

La famiglia intera va in un solo split: due racconti dello stesso processo non
stanno mai uno in sviluppo e uno in holdout. L'assegnazione e' un ordinamento
per hash con sale fisso, dentro strati omogenei per origine: nessuno sceglie
quale processo finisce dove.

    uv run python -m tests.evals.kdb.families            # controlla splits.json
    uv run python -m tests.evals.kdb.families --write    # lo rigenera
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from itertools import combinations

from tests.evals.bef4llm import parse
from tests.evals.kdb.corpus import DATASETS, SPLITS_FILE, pmo_origin, raw_instances

SALT = "delir-kdb-2026-12"
SHINGLE = 5
COPIED = 0.2
SAME_CONTENT = 0.5
STEM = 6
SHARES = (("A", 0.5), ("B", 0.75), ("C", 1.0))

_STOPWORDS = frozenset(
    """
    the a an of to and or is are in on for with by if it be this that as at from has have been was were then
    when after which not will can their they he she his her its all
    """.split()
)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-zà-ù]+", text.casefold())


def text_links(texts: dict[str, str]) -> list[tuple[str, str, float, float]]:
    """Le coppie di testi che si somigliano: quanto e' copiato, quanto e' lo stesso contenuto."""
    words = {key: _words(text) for key, text in texts.items()}
    shingles = {k: {tuple(w[i : i + SHINGLE]) for i in range(len(w) - SHINGLE + 1)} for k, w in words.items()}
    counts = {k: Counter(word[:STEM] for word in w if word not in _STOPWORDS) for k, w in words.items()}
    documents = Counter(stem for count in counts.values() for stem in count)
    weights = {
        k: {stem: (1 + math.log(n)) * math.log(len(texts) / documents[stem]) for stem, n in count.items()}
        for k, count in counts.items()
    }
    norms = {k: math.sqrt(sum(x * x for x in vector.values())) or 1.0 for k, vector in weights.items()}
    found = []
    for left, right in combinations(sorted(texts), 2):
        copied = len(shingles[left] & shingles[right]) / max(1, min(len(shingles[left]), len(shingles[right])))
        shared = sum(x * weights[right].get(stem, 0.0) for stem, x in weights[left].items())
        cosine = shared / (norms[left] * norms[right])
        if copied >= COPIED or cosine >= SAME_CONTENT:
            found.append((left, right, round(copied, 3), round(cosine, 3)))
    return found


def declared_links(keys: Iterable[str]) -> list[tuple[str, str]]:
    """Le coppie che la documentazione dei dataset dichiara dello stesso processo."""
    groups: dict[str, list[str]] = defaultdict(list)
    for key in sorted(keys):
        dataset, name = key.split(":")
        if dataset == "pet":
            groups["pet " + name.split(".")[0]].append(key)
        elif dataset == "kourani":
            groups["kourani " + name.split("-")[1]].append(key)
        elif dataset == "pmo" and pmo_origin(int(name)) == "kourani":
            groups["kourani " + name].append(key)
    return [(group[0], other) for group in groups.values() for other in group[1:]]


def connected(keys: Iterable[str], links: Iterable[tuple[str, str]]) -> list[list[str]]:
    parent = {key: key for key in keys}

    def root(key: str) -> str:
        while parent[key] != key:
            key = parent[key]
        return key

    for left, right in links:
        first, second = sorted((root(left), root(right)))
        parent[second] = first
    groups: dict[str, list[str]] = defaultdict(list)
    for key in parent:
        groups[root(key)].append(key)
    return sorted(sorted(group) for group in groups.values())


def stratum(members: list[str]) -> str:
    """Lo strato in cui la famiglia si sorteggia: l'origine del suo testo."""
    datasets = {member.split(":")[0] for member in members}
    if "golden" in datasets:
        return "golden"
    if datasets == {"ambiguity"}:
        return "ambiguity"
    if "pet" in datasets:
        return "pet"
    origins = {pmo_origin(int(m.split(":")[1])) for m in members if m.startswith("pmo:")}
    named = origins & {"kourani", "mangler"}
    return min(named) if named else "other"


def assign(families: dict[str, list[str]]) -> dict[str, str]:
    """Lo split di ogni famiglia. I casi golden sono noti da mesi: solo sviluppo."""
    strata: dict[str, list[str]] = defaultdict(list)
    for name, members in families.items():
        strata[stratum(members)].append(name)
    result = {}
    for kind, names in strata.items():
        ordered = sorted(names, key=lambda name: hashlib.sha256(f"{SALT}:{name}".encode()).hexdigest())
        for position, name in enumerate(ordered):
            share = (position + 0.5) / len(ordered)
            result[name] = "A" if kind == "golden" else next(split for split, top in SHARES if share <= top)
    return result


def structural_class(bpmn: str) -> str:
    """Che forma ha un processo: i costrutti che il suo riferimento usa."""
    model = parse(bpmn)
    kinds = {gateway.gateway_kind for gateway in model.gateways}
    traits = [name for kind, name in (("XOR", "choice"), ("AND", "parallel"), ("OR", "inclusive")) if kind in kinds]
    successors = model.successors()

    def returns(start: str) -> bool:
        seen, stack = set(), list(successors[start])
        while stack:
            node = stack.pop()
            if node == start:
                return True
            if node not in seen:
                seen.add(node)
                stack.extend(successors[node])
        return False

    if any(returns(node) for node in successors):
        traits.append("loop")
    if len(model.processes) > 1 or model.message_flows:
        traits.append("collaboration")
    return "+".join(traits) or "sequence"


def same_drawing(bpmns: dict[str, str]) -> list[list[str]]:
    """I riferimenti con lo stesso disegno se si tolgono i nomi (Weisfeiler-Lehman)."""
    groups: dict[str, list[str]] = defaultdict(list)
    for key, xml in bpmns.items():
        model = parse(xml)
        color = {node.id: "activity" if node.is_activity else node.tag for node in model.nodes.values()}
        for _ in range(len(color)):
            color = {
                node: hashlib.sha256(
                    repr((color[node], sorted(color[n] for n in model.incoming(node)),
                          sorted(color[n] for n in model.outgoing(node)))).encode()
                ).hexdigest()
                for node in color
            }
        groups[repr(sorted(color.values()))].append(key)
    return sorted(group for group in groups.values() if len(group) > 1)


def build() -> dict:
    texts: dict[str, str] = {}
    bpmns: dict[str, str] = {}
    by_language: dict[str, dict[str, str]] = defaultdict(dict)
    for dataset in DATASETS:
        for name, _, language, sources, truth, _ in raw_instances(dataset):
            texts[f"{dataset}:{name}"] = "\n".join(source.content for source in sources)
            by_language[language][f"{dataset}:{name}"] = texts[f"{dataset}:{name}"]
            if truth.bpmn:
                bpmns[f"{dataset}:{name}"] = truth.bpmn
    # Per lingua: due testi italiani fra cento inglesi si somiglierebbero solo perche' italiani.
    similar = [link for group in by_language.values() for link in text_links(group)]
    links = [(left, right) for left, right, _, _ in similar] + declared_links(texts)
    families = {}
    for members in connected(texts, links):
        # Il nome e' il membro nel repo, se c'e': resta lo stesso anche senza cache.
        families[min(members, key=lambda m: (not m.startswith(("golden:", "pmo:")), m))] = members
    splits = assign(families)
    return {
        "salt": SALT,
        "thresholds": {"copied": COPIED, "same_content": SAME_CONTENT},
        "families": {
            name: {
                "split": splits[name],
                "stratum": stratum(members),
                "structure": sorted({structural_class(bpmns[m]) for m in members if m in bpmns}),
                "members": members,
            }
            for name, members in sorted(families.items())
        },
        "same_drawing": same_drawing(bpmns),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Famiglie e split del KDB.")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    text = json.dumps(build(), indent=1, ensure_ascii=False) + "\n"
    if args.write:
        SPLITS_FILE.write_text(text, encoding="utf-8")
        print(f"scritto {SPLITS_FILE}")
        return 0
    same = SPLITS_FILE.exists() and SPLITS_FILE.read_text(encoding="utf-8") == text
    print("splits.json e' quello che il codice produce" if same else "splits.json e' DIVERSO da cio' che il codice produce")
    return 0 if same else 1


if __name__ == "__main__":
    raise SystemExit(main())
