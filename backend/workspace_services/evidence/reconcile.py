"""Il confronto fra le affermazioni di file diversi (P1.13, Reconciliation Layer).

Un file appena estratto si confronta con le affermazioni degli altri file
confermati dello stesso progetto, anche di altri processi (ONB-6): due uffici che
raccontano lo stesso passaggio in modo diverso stanno quasi sempre in processi diversi. Il modello vede le affermazioni nuove (`[N2]`)
e quelle che c'erano gia' (`[E5]`, con il file da cui vengono) e dice quali
coppie parlano dello stesso fatto: o lo dicono uguale (corroborazione), o
divergono.

Il modello propone, il codice decide:

- una coppia con un numero che non corrisponde a niente si scarta;
- il tipo di divergenza passa da `provenance.classify_divergence`, che puo' solo
  indebolirlo: una parte che dichiara di non sapere fa una lacuna, due ambiti
  diversi fanno una differenza di perimetro, e il modello non riesce a far
  diventare incompatibile cio' che le regole non permettono;
- una divergenza che le regole riducono a "una sola fonte" non e' una
  divergenza, e non si registra.

Nessun conflitto si risolve qui: si registra, con le due affermazioni e le loro
porzioni, e lo guarda il consulente.

Uso:
    from backend.workspace_services.evidence.reconcile import reconcile_claims
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.llm import LlmTask
from backend.llm import run as llm_run
from backend.memory.provenance import classify_divergence
from backend.workspace_services.evidence.together import read_together

# Le affermazioni possono essere tante (un progetto con dieci file, un diario lungo
# un anno): si confrontano a gruppi, ogni gruppo di nuove con ogni gruppo di presenti.
MAX_INPUT_CHARS = 60_000
MAX_NEW_CHARS = 25_000
# Quante chiamate al massimo: devono stare nel lease della coda
# (`RECONCILE_LEASE_SECONDS`), quattro alla volta. Oltre si dice quante affermazioni restano fuori.
MAX_CALLS = 16
MAX_RELATIONS = 120

SYSTEM = """Sei l'analista dei processi di DeliR. Ti do le affermazioni estratte
da un documento nuovo [N#] e quelle gia' estratte da altri documenti dello
stesso progetto [E#], ognuna con il documento da cui viene e, se c'e', il processo
di cui parla quel documento.

Trova le coppie (una nuova, una gia' presente) che parlano dello STESSO fatto
del processo: la stessa attivita', regola, soglia, ruolo, sistema o tempo.

Per ogni coppia:
- `relation` = "same" se dicono la stessa cosa, anche con parole diverse;
  "diverge" se dicono cose diverse sullo stesso fatto.
- Per "diverge", `divergence_type`:
  - "incompatible": non possono essere vere entrambe;
  - "formalization_difference": stessa sostanza, una e' piu' formale o precisa;
  - "scope_difference": valgono per ambiti diversi (reparti, sedi, casi);
  - "knowledge_gap": una delle due dichiara di non sapere;
  - "complementary": si completano, non si escludono. Vale anche per una regola
    cambiata nel tempo: una dice da quando vale quella nuova, l'altra riferisce
    quella di prima;
  - "tension_to_explore": attrito da approfondire, non ancora un conflitto.
- `new_scope` / `existing_scope`: l'ambito che l'affermazione dichiara
  (un reparto, una sede, un tipo di caso), vuoto se non ne dichiara.
- `unknown_side`: "new" o "existing" se quell'affermazione dichiara di non
  sapere, altrimenti "none".
- `explanation`: una frase in italiano che dice in cosa sono uguali o diverse.

Due processi diversi hanno spesso regole diverse, e non e' un errore: accoppia
affermazioni di processi diversi solo se parlano dello stesso punto, per esempio il
passaggio del lavoro da un ufficio all'altro o una regola che vale per entrambi. Se
invece ognuna dice come fa il suo processo, non accoppiarle.

Non accoppiare affermazioni che parlano di fatti diversi solo perche' usano
parole simili. Se nessuna coppia parla dello stesso fatto, lista vuota.
"""

DivergenceDeclared = Literal[
    "incompatible",
    "formalization_difference",
    "scope_difference",
    "knowledge_gap",
    "complementary",
    "tension_to_explore",
]


class _Pair(BaseModel):
    new: int = Field(description="Il numero [N#] dell'affermazione nuova.")
    existing: int = Field(description="Il numero [E#] dell'affermazione gia' presente.")
    relation: Literal["same", "diverge"]
    divergence_type: DivergenceDeclared = Field(
        default="tension_to_explore", description="Solo per diverge."
    )
    new_scope: str = ""
    existing_scope: str = ""
    unknown_side: Literal["none", "new", "existing"] = "none"
    explanation: str = Field(description="Una frase: in cosa sono uguali o diverse.")


class Reconciliation(BaseModel):
    pairs: list[_Pair] = Field(default_factory=list, max_length=MAX_RELATIONS)


@dataclass(frozen=True)
class ClaimRelation:
    """Due affermazioni di file diversi sullo stesso fatto."""

    claim_id: int
    other_claim_id: int
    # `corroboration`: dicono la stessa cosa. `divergence`: dicono altro.
    kind: Literal["corroboration", "divergence"]
    declared_type: str | None
    divergence_type: str | None
    reasons: tuple[str, ...]
    explanation: str


@dataclass(frozen=True)
class ReconcileResult:
    relations: list[ClaimRelation]
    prompt_version: str
    # Affermazioni gia' presenti rimaste fuori dal confronto per la lunghezza.
    existing_left_out: int
    # Coppie scartate: numeri inesistenti, o ridotte a "una sola fonte".
    discarded: int


@lru_cache(maxsize=1)
def reconcile_prompt_version() -> str:
    """La versione del prompt: template di sistema e schema di risposta (L5)."""
    from backend.llm.prompts import prompt_version

    schema = json.dumps(Reconciliation.model_json_schema(), sort_keys=True)
    return prompt_version("source_reconcile", SYSTEM, schema)


def _from(claim: dict[str, Any]) -> str:
    process = claim.get("process_name")
    return f"({claim['source_name']}{f', processo «{process}»' if process else ''})"


def _groups(lines: list[tuple[str, dict[str, Any]]], budget: int) -> list[list[tuple[str, dict[str, Any]]]]:
    """Gruppi consecutivi che stanno ognuno nel tetto; una riga da sola ci sta sempre."""
    groups: list[list[tuple[str, dict[str, Any]]]] = []
    used = budget
    for line, claim in lines:
        if used + len(line) + 1 > budget:
            groups.append([])
            used = 0
        groups[-1].append((line, claim))
        used += len(line) + 1
    return groups


@dataclass(frozen=True)
class Comparison:
    """Un gruppo di affermazioni nuove davanti a un gruppo di presenti."""

    text: str
    new: dict[int, dict[str, Any]]
    existing: dict[int, dict[str, Any]]


def split_claims(new: list[dict[str, Any]], existing: list[dict[str, Any]]) -> tuple[list[Comparison], int]:
    """I confronti da fare, dalle presenti piu' vicine alle piu' lontane.

    Un gruppo di presenti o si confronta con tutte le nuove o resta fuori: mezza
    risposta sembrerebbe una risposta intera.

    Returns:
        I confronti, al piu' `MAX_CALLS`, e quante presenti sono rimaste fuori.
    """
    mine = [(f"[N{n}] {claim['statement']}", {"number": n, "claim": claim}) for n, claim in enumerate(new, start=1)]
    theirs = [
        (f"[E{n}] {_from(claim)} {claim['statement']}", {"number": n, "claim": claim})
        for n, claim in enumerate(existing, start=1)
    ]
    new_groups = _groups(mine, MAX_NEW_CHARS)
    existing_groups = _groups(theirs, MAX_INPUT_CHARS - MAX_NEW_CHARS)
    fit = max(1, MAX_CALLS // max(1, len(new_groups)))
    process = new[0].get("process_name") if new else None
    head = f"Documento nuovo{f' (processo «{process}»)' if process else ''}:"
    comparisons = [
        Comparison(
            "\n".join([head, *(line for line, _ in ours), "", "Gia' presenti:", *(line for line, _ in other)]),
            {item["number"]: item["claim"] for _, item in ours},
            {item["number"]: item["claim"] for _, item in other},
        )
        for other in existing_groups[:fit]
        for ours in new_groups
    ]
    return comparisons, sum(len(group) for group in existing_groups[fit:])


def _stance(claim: dict[str, Any], *, scope: str, unknown: bool) -> dict[str, Any]:
    # La voce e' il file: due file con lo stesso nome restano due voci.
    return {
        "source_name": claim["source_name"],
        "attributed_to": f"{claim['source_name']} [{claim['source_id']}]",
        "statement": claim["statement"],
        "scope_label": scope,
        "epistemic_status": "declared_unknown" if unknown else "reported",
    }


def reconcile_claims(
    new: list[dict[str, Any]],
    existing: list[dict[str, Any]],
) -> ReconcileResult:
    """Confronta le affermazioni di un file con quelle degli altri file.

    Args:
        new: Le affermazioni del file appena estratto: `id`, `statement`,
            `source_id`, `source_name`, `process_name` (se il file e' di un processo).
        existing: Quelle degli altri file confermati, stesse chiavi, dalle piu' vicine.

    Raises:
        OperationNotOpen: Se il chiamante non ha aperto un'operazione (L2).
    """
    version = reconcile_prompt_version()
    if not new or not existing:
        return ReconcileResult(relations=[], prompt_version=version, existing_left_out=0, discarded=0)

    comparisons, left_out = split_claims(new, existing)
    relations: list[ClaimRelation] = []
    seen: set[tuple[int, int]] = set()
    discarded = 0
    answers = read_together(lambda comparison: _compare(comparison, version), comparisons)
    for comparison, answer in zip(comparisons, answers, strict=True):
        for pair in answer.pairs:
            mine, theirs = comparison.new.get(pair.new), comparison.existing.get(pair.existing)
            if mine is None or theirs is None or mine["source_id"] == theirs["source_id"]:
                discarded += 1
                continue
            if (int(mine["id"]), int(theirs["id"])) in seen:
                continue
            seen.add((int(mine["id"]), int(theirs["id"])))
            relation = _relation(pair, mine, theirs)
            if relation is None:
                discarded += 1
            else:
                relations.append(relation)
    return ReconcileResult(
        relations=relations, prompt_version=version, existing_left_out=left_out, discarded=discarded
    )


def _compare(comparison: Comparison, version: str) -> Reconciliation:
    from langchain_core.messages import HumanMessage, SystemMessage

    return llm_run(
        task=LlmTask.SOURCE_RECONCILE,
        messages=[SystemMessage(content=SYSTEM), HumanMessage(content=comparison.text)],
        output=Reconciliation,
        input_characters=len(comparison.text),
        prompt_version=version,
    )


def _relation(pair: _Pair, mine: dict[str, Any], theirs: dict[str, Any]) -> ClaimRelation | None:
    """La relazione che le regole lasciano; ``None`` se la riducono a una fonte sola."""
    ids, explanation = (int(mine["id"]), int(theirs["id"])), pair.explanation.strip()
    if pair.relation == "same":
        return ClaimRelation(*ids, "corroboration", None, None, (), explanation)
    verdict = classify_divergence(
        pair.divergence_type,
        [
            _stance(mine, scope=pair.new_scope, unknown=pair.unknown_side == "new"),
            _stance(theirs, scope=pair.existing_scope, unknown=pair.unknown_side == "existing"),
        ],
    )
    if verdict.effective == "single_source_uncertainty":
        return None
    return ClaimRelation(*ids, "divergence", verdict.declared, verdict.effective, verdict.reasons, explanation)
