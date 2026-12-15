"""La ricerca nel testo integrale delle fonti di un processo (P2).

Lo specialista di un processo leggeva le fonti in due modi soltanto: dal grafo
della conoscenza (`retrieve_process_*`), che senza grafo configurato torna
vuoto, e dal contesto semantico del processo, che e' la revisione intera (oltre
600k caratteri sul caso Esaote) e arriva al modello troncata dal tetto per
risultato. Una domanda come "cosa ha detto Francesca su come sceglie i
fornitori?" aveva la risposta in una fonte del processo e non la trovava, o la
trovava a caso: dipendeva da dove cadeva il taglio.

Qui la domanda va al testo: le fonti del processo (piu' quelle di progetto che
non sono di nessun processo, lo stesso confine del registro dell'evidenza), i
loro paragrafi, e i paragrafi che condividono piu' parole con la domanda. Senza
modello e senza indice: le fonti di un processo sono poche e corte, e la
ricerca deve funzionare dove il grafo non c'e'.
"""

from __future__ import annotations

import re

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from backend.agents.evidence_brief import content_tokens
from backend.memory import provenance
from backend.toolsets.workspace import enterprise_tool_result
from backend.workspace_database import get_process

MAX_PASSAGES = 8
PASSAGE_CHARS = 1200
# Le parole si confrontano per radice: "sceglie" e "scelta", "fornitori" e
# "fornitore" sono la stessa domanda.
STEM_CHARS = 5

_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
_HEADING = re.compile(r"^\s*(#+\s|\*\*[^*]+\*\*\s*$)")


class SearchProcessSourcesInput(BaseModel):
    process_id: str = Field(description="Id del processo.")
    query: str = Field(
        description="Cosa cerchi, in poche parole: persona e argomento (es. 'Francesca scelta fornitori')."
    )
    limit: int = Field(default=5, ge=1, le=MAX_PASSAGES, description="Quanti passaggi al massimo.")


def stems(text: str) -> set[str]:
    """Le radici delle parole che contano in un testo."""
    return {token[:STEM_CHARS] for token in content_tokens(text)}


def _windows(block: str, budget: int) -> list[str]:
    """Un blocco in finestre di righe intere entro `budget` caratteri.

    Una trascrizione o un PDF estratto vanno a capo senza righe vuote: tutta la
    fonte sarebbe un paragrafo solo, e il taglio a `PASSAGE_CHARS` lascerebbe
    fuori proprio la risposta. Una riga piu' lunga del budget si spezza.
    """
    out: list[str] = []
    current = ""
    for line in block.splitlines():
        while len(line) > budget:
            if current:
                out.append(current)
                current = ""
            out.append(line[:budget])
            line = line[budget:]
        if current and len(current) + 1 + len(line) > budget:
            out.append(current)
            current = ""
        current = f"{current}\n{line}" if current else line
    if current.strip():
        out.append(current)
    return out


def _is_heading(block: str) -> bool:
    return "\n" not in block and bool(_HEADING.match(block))


def passages(text: str) -> list[str]:
    """I paragrafi di una fonte, ognuno con i titoli che lo precedono.

    Un titolo da solo ("**D. Come scegli il fornitore?**") e' la domanda di
    un'intervista: la risposta sta nel paragrafo dopo, e i due vanno insieme.
    Titoli di seguito (il titolo del documento, poi la domanda) si tengono tutti.
    Una riga in grassetto dopo una domanda ("**Nessuno.**") e' la risposta, non
    un titolo: chiude la domanda. Un paragrafo lungo si divide in finestre, e
    ognuna porta i suoi titoli.
    """
    out: list[str] = []
    heading = ""
    for block in (part.strip() for part in _PARAGRAPH_BREAK.split(text or "")):
        if not block:
            continue
        if _is_heading(block):
            if heading.endswith(("?", "?**")) and not block.startswith("#"):
                out.append(f"{heading}\n{block}")
                heading = ""
            else:
                heading = f"{heading}\n{block}" if heading else block
            continue
        budget = max(PASSAGE_CHARS - len(heading) - 1, PASSAGE_CHARS // 3)
        out.extend(f"{heading}\n{window}" if heading else window for window in _windows(block, budget))
        heading = ""
    if heading:
        out.append(heading)
    return out


def ranked_passages(sources: list[dict], query: str, limit: int) -> list[dict]:
    """I passaggi delle fonti che rispondono meglio alla domanda, dal migliore.

    Il punteggio e' il numero di radici della domanda nel passaggio, piu' quelle
    che la fonte porta nel nome o nei presenti: in un'intervista "Francesca"
    sta nel titolo, non in ogni risposta. Un passaggio senza nessuna parola
    della domanda propria non entra, anche se la fonte e' quella giusta.
    """
    wanted = stems(query)
    if not wanted:
        return []
    scored: list[tuple[int, int, str, int, str]] = []
    for source in sources:
        name = str(source.get("name") or "")
        about = stems(" ".join([provenance.normalize(name).replace("_", " "), *source.get("participants", [])]))
        for index, passage in enumerate(passages(str(source.get("content") or ""))):
            own = wanted & stems(passage)
            if not own:
                continue
            score = len(own | (wanted & about))
            scored.append((-score, -len(own), name, index, passage))
    scored.sort()
    return [
        {"fonte": name, "passaggio": index + 1, "testo": passage[:PASSAGE_CHARS]}
        for _, _, name, index, passage in scored[:limit]
    ]


@tool(args_schema=SearchProcessSourcesInput)
def search_process_sources(process_id: str, query: str, limit: int = 5) -> str:
    """Cerca nel testo integrale delle fonti del processo (interviste, note, documenti) i passaggi che rispondono a una domanda.

    Usalo per sapere cosa ha detto una persona o cosa dice una fonte, con le sue
    parole: torna i passaggi con il nome della fonte, da citare. Funziona anche
    quando il grafo della conoscenza non ha risultati.
    """
    from backend.graphs.process.nodes import _authoritative_process_sources

    process = get_process(process_id)
    if process is None:
        raise ValueError(f"Il processo {process_id} non esiste in questo workspace.")
    sources = _authoritative_process_sources(process["project_id"], process_id)
    found = ranked_passages(sources, query, limit)
    return enterprise_tool_result(
        status="ok" if found else "empty",
        action="search_process_sources",
        entity_type="process_sources",
        entity_id=process_id,
        summary=(
            f"{len(found)} passaggi dalle fonti di {process.get('name') or process_id}."
            if found
            else "Nessun passaggio delle fonti contiene le parole cercate: prova con altre parole."
        ),
        payload={"fonti_lette": len(sources), "passaggi": found},
    )
