"""Le affermazioni di un file caricato, ognuna legata alla porzione da cui viene (P1.12).

E' il Semantic Layer della pipeline di ingestione: sopra l'Evidence Bucket,
dove le porzioni hanno gia' un'ancora (`Ordini!B7`, `#/texts/12`), un modello
legge e dice cosa il documento afferma. La regola e' una: **ogni affermazione
cita una porzione**, e senza porzione non esiste.

Il modello vede le porzioni numerate (`[S3]`) e per ogni affermazione risponde
con il numero della porzione e le parole che la sostengono. Il codice, non il
modello, decide cosa tenere:

- un numero che non corrisponde a nessuna porzione mostrata: l'affermazione si
  scarta, perche' citerebbe il vuoto;
- una citazione che non si ritrova parola per parola nella porzione: resta,
  marcata `quote_verified = False`. E' un dato da guardare, non un errore.

Uso:
    from backend.workspace_services.evidence.claims import extract_claims
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from itertools import groupby
from typing import Any

from pydantic import BaseModel, Field

from backend.llm import LlmTask
from backend.llm import run as llm_run
from backend.memory.provenance import exact_span
from backend.workspace_services.evidence.together import read_together
from backend.workspace_services.evidence.xlsx_colors import color_words

# Il documento si legge a tratti (ONB-5): un tratto e' una chiamata, e ognuna puo' dare
# `MAX_CLAIMS` affermazioni. Una porzione lunga (un paragrafo fiume, una cella piena) si
# legge intera, da sola se serve: a 1.200 caratteri se ne perdeva la fine senza dirlo.
MAX_INPUT_CHARS = 30_000
MAX_CLAIMS = 60
# Quanti tratti al massimo: devono stare tutti nel lease della coda
# (`CLAIMS_LEASE_SECONDS`), quattro alla volta e con il timeout piu' lungo. Oltre si dice quante porzioni restano fuori.
MAX_STRETCHES = 16

SYSTEM = """Sei l'analista dei processi di DeliR. Ti do le porzioni di un documento
di un cliente, ognuna con il suo numero [S#] e la sua posizione nel documento.

Estrai le affermazioni che il documento fa su come si lavora: chi fa cosa,
quando, con quali regole, soglie, approvazioni, sistemi, tempi e problemi.

Regole:
- Ogni affermazione e' una frase sola, in italiano, autosufficiente: si capisce
  senza leggere il documento.
- Ogni affermazione cita UNA porzione: il suo numero in `segment`.
- In `quote` copia, parola per parola, il passaggio della porzione che la
  sostiene. Non riassumere e non correggere la citazione.
- Non inventare e non dedurre oltre il testo. Se una porzione non dice niente
  su come si lavora (un indice, un'intestazione, un numero di pagina), saltala.
- Accanto alla posizione puo' esserci il colore della cella. Chi scrive lo usa
  come un segno, ma che cosa significhi lo dice solo il documento (una legenda, una
  frase): se lo dice, l'affermazione ne tiene conto; se non lo dice, non dedurlo.
- Se il documento non afferma niente sul lavoro, restituisci una lista vuota.
"""


class _ExtractedClaim(BaseModel):
    statement: str = Field(description="L'affermazione, una frase autosufficiente.")
    segment: int = Field(description="Il numero [S#] della porzione che la sostiene.")
    quote: str = Field(description="Il passaggio della porzione, copiato parola per parola.")


class ClaimExtraction(BaseModel):
    claims: list[_ExtractedClaim] = Field(default_factory=list, max_length=MAX_CLAIMS)


@dataclass(frozen=True)
class AnchoredClaim:
    statement: str
    segment_ordinal: int
    anchor_ref: str
    quote: str
    quote_verified: bool


@dataclass(frozen=True)
class ClaimsResult:
    claims: list[AnchoredClaim]
    prompt_version: str
    # Porzioni rimaste fuori perche' il documento superava anche l'ultimo tratto.
    segments_left_out: int
    # Affermazioni scartate perche' citavano una porzione inesistente.
    discarded: int


@lru_cache(maxsize=1)
def claims_prompt_version() -> str:
    """La versione del prompt: template di sistema e schema di risposta (L5)."""
    from backend.llm.prompts import prompt_version

    schema = json.dumps(ClaimExtraction.model_json_schema(), sort_keys=True)
    return prompt_version("source_claims", SYSTEM, schema)


@dataclass(frozen=True)
class Stretch:
    """Un tratto continuo del documento: il testo che il modello legge e le sue porzioni, per numero."""

    text: str
    shown: dict[int, dict[str, Any]]


def split_segments(segments: list[dict[str, Any]]) -> tuple[list[Stretch], int]:
    """Il documento in tratti che si leggono uno alla volta, senza buchi fra l'uno e l'altro.

    Una riga di un foglio non si spezza fra due tratti: le sue celle si capiscono insieme.

    Returns:
        I tratti, al piu' `MAX_STRETCHES`, e quante porzioni sono rimaste fuori.
    """
    stretches: list[Stretch] = []
    lines: list[str] = []
    shown: dict[int, dict[str, Any]] = {}
    used = left_out = 0
    for row in _rows(segments):
        written = [_line(segment) for segment in row]
        size = sum(len(line) + 1 for line in written)
        if lines and used + size > MAX_INPUT_CHARS:
            stretches.append(Stretch("\n".join(lines), shown))
            lines, shown, used = [], {}, 0
        if len(stretches) == MAX_STRETCHES:
            left_out += len(row)
            continue
        used += size
        lines += written
        shown.update({int(segment["ordinal"]): segment for segment in row})
    if lines:
        stretches.append(Stretch("\n".join(lines), shown))
    return stretches, left_out


def _rows(segments: list[dict[str, Any]]) -> Iterator[list[dict[str, Any]]]:
    """Le porzioni con un testo: le celle della stessa riga insieme, le altre una alla volta.

    Una riga piu' lunga di un tratto si divide: meglio due letture che una porzione persa.
    """
    readable = (segment for segment in segments if str(segment.get("text") or "").strip())
    for _, group in groupby(readable, key=_row_key):
        row: list[dict[str, Any]] = []
        used = 0
        for segment in group:
            size = len(_line(segment)) + 1
            if row and used + size > MAX_INPUT_CHARS:
                yield row
                row, used = [], 0
            row.append(segment)
            used += size
        yield row


def _row_key(segment: dict[str, Any]) -> tuple[Any, ...]:
    locator = segment.get("locator") or {}
    if "sheet" in locator and "row" in locator:
        return ("row", locator["sheet"], locator["row"])
    return ("segment", segment["ordinal"])


def _line(segment: dict[str, Any]) -> str:
    text = str(segment.get("text") or "").strip()
    color = color_words(segment.get("attributes") or {})
    where = f"{segment.get('ref') or segment.get('anchor_ref')}{f', {color}' if color else ''}"
    return f"[S{segment['ordinal']}] ({where}) {text}"


def extract_claims(
    segments: list[dict[str, Any]],
    *,
    source_name: str,
) -> ClaimsResult:
    """Chiede al modello le affermazioni, un tratto alla volta, e tiene solo quelle ancorate.

    Args:
        segments: Le porzioni della fonte, come `list_evidence_segments`.
        source_name: Il nome del file, per il contesto del modello.

    Raises:
        OperationNotOpen: Se il chiamante non ha aperto un'operazione (L2).
    """
    version = claims_prompt_version()
    stretches, left_out = split_segments(segments)
    claims: list[AnchoredClaim] = []
    seen: set[str] = set()
    discarded = 0
    answers = read_together(
        lambda part: _read(part[1], source_name, part=(part[0], len(stretches)), version=version),
        list(enumerate(stretches, start=1)),
    )
    for stretch, answer in zip(stretches, answers, strict=True):
        for item in answer.claims:
            statement = item.statement.strip()
            segment = stretch.shown.get(item.segment)
            if segment is None or not statement:
                discarded += 1
                continue
            key = statement.casefold()
            if key in seen:
                continue
            seen.add(key)
            claims.append(_anchored(statement, item.quote, segment))
    return ClaimsResult(claims=claims, prompt_version=version, segments_left_out=left_out, discarded=discarded)


def _read(stretch: Stretch, source_name: str, *, part: tuple[int, int], version: str) -> ClaimExtraction:
    from langchain_core.messages import HumanMessage, SystemMessage

    number, of = part
    where = f" (parte {number} di {of})" if of > 1 else ""
    user = f"Documento: {source_name}{where}\n\nPorzioni:\n{stretch.text}"
    return llm_run(
        task=LlmTask.SOURCE_CLAIMS,
        messages=[SystemMessage(content=SYSTEM), HumanMessage(content=user)],
        output=ClaimExtraction,
        input_characters=len(user),
        prompt_version=version,
    )


def _anchored(statement: str, quote: str, segment: dict[str, Any]) -> AnchoredClaim:
    # La citazione come sta scritta nella porzione, non come e' stata ricopiata: e' questa la prova.
    grounded = exact_span(quote, str(segment.get("text") or "")) if quote.strip() else ""
    return AnchoredClaim(
        statement=statement,
        segment_ordinal=int(segment["ordinal"]),
        anchor_ref=str(segment.get("ref") or segment.get("anchor_ref") or ""),
        quote=grounded or quote.strip(),
        quote_verified=bool(grounded),
    )
