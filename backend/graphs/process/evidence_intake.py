"""L'evidenza che arriva dentro un messaggio di chat entra agli atti da sola.

Difetto osservato (MECNOVA, dicembre 2026): il consulente incolla la seconda,
la terza e la quarta intervista e DeliR risponde "Marco non compare tra le voci
del registro", "le osservazioni di Sara non possono essere trattate come
evidenza". L'intervista era nel messaggio; agli atti non c'era, perche' il
salvataggio dipendeva da una chiamata che lo specialista poteva non fare, o fare
ricopiando a memoria pagine di trascrizione. Il consulente doveva dire ogni
volta "considerala evidenza".

Qui le due responsabilita' sono separate:

- **capire** se un messaggio porta evidenza e' lettura, e la fa il router, che
  quel messaggio lo legge gia' (`MessageEvidence` nella sua decisione: nessuna
  chiamata in piu');
- **conservarla** e' una garanzia, e la da' il runtime: ritaglia il testo dal
  messaggio con le parole originali e lo registra prima che qualunque
  specialista parta.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from typing import Literal, TypedDict

from backend.graphs.common import is_user_message, message_text
from backend.graphs.process.nodes import load_evidence_ledger
from backend.graphs.process.state import ProcessState
from backend.graphs.routing_contracts import MessageEvidence
from backend.memory import provenance
from backend.services import degradation_counters
from backend.toolsets.process_memory import register_process_source_text

logger = logging.getLogger(__name__)

# Dove il consulente ha affidato a DeliR la raccolta. In Manuale e nei compiti
# delegati (sola lettura) l'evidenza si usa per rispondere ma non si salva.
INTAKE_MODES = frozenset({"plan", "edit", "agent"})
# Dove, dopo averla registrata, si passa a leggerla: le stesse modalita' della
# capability `process.evidence`.
EXTRACTION_MODES = frozenset({"plan", "agent"})
# Una precisazione ("Marco e' il secondo intervistato") puo' riferirsi a
# un'intervista incollata qualche messaggio prima.
LOOKBACK_MESSAGES = 6
MAX_TITLE_CHARS = 160

IntakeStatus = Literal["registered", "already_registered", "not_saved", "failed"]


class IntakeRecord(TypedDict):
    """Cosa ne e' stato di un'evidenza trovata nel messaggio."""

    title: str
    kind: str
    speakers: list[str]
    status: IntakeStatus


def user_texts(messages: Iterable[object]) -> list[str]:
    """I messaggi recenti del consulente, dal piu' nuovo."""
    texts = [message_text(message) for message in messages if is_user_message(message)]
    return [text for text in reversed(texts) if text][:LOOKBACK_MESSAGES]


def numbered_lines(text: str) -> str:
    """Il messaggio come lo legge il router: ogni riga scritta porta il suo numero."""
    return "\n".join(f"[{number}] {line}" if line.strip() else line for number, line in enumerate(text.split("\n"), 1))


def _last_end(quote: str, line: str) -> int:
    """Dove finisce l'ultima volta che la riga dice queste parole; 0 se non le dice."""
    end = 0
    while found := provenance.locate_span(quote, line[end:]):
        end += found[1]
    return end


def _by_lines(item: MessageEvidence, text: str, siblings: Sequence[MessageEvidence]) -> str:
    """Il testo fra le righe dichiarate, o stringa vuota se le righe non reggono.

    Piu' interviste incollate insieme hanno la stessa intestazione e finali che
    si somigliano ("la firma"): cercate per parole, il testo di una persona
    finiva sotto il nome di un'altra. Le righe non sono ambigue. Le parole
    servono solo a togliere, sulla prima e sull'ultima riga, cio' che il
    consulente ha scritto accanto.
    """
    lines = text.split("\n")
    first, last = item.first_line, item.last_line
    if first is None or last is None or not 1 <= first <= last <= len(lines):
        return ""
    others = [other for other in siblings if other is not item]
    if any(other.first_line == first for other in others):
        return ""
    # Un fatto riferito sta spesso dentro l'intervista: non ne segna la fine.
    next_sources = [other.first_line for other in others if other.first_line and other.kind != "statement"]
    last = min([last, *(line - 1 for line in next_sources if line > first)])

    chosen = lines[first - 1 : last]
    end = _last_end(item.ends_with, chosen[-1])
    if end:
        chosen[-1] = chosen[-1][:end]
    start = provenance.locate_span(item.starts_with, chosen[0])
    if start:
        chosen[0] = chosen[0][start[0] :]
    return "\n".join(chosen).strip()


def _start_of(item: MessageEvidence, text: str) -> int | None:
    found = provenance.locate_span(item.starts_with, text)
    return found[0] if found else None


def evidence_excerpt(
    item: MessageEvidence, texts: Sequence[str], siblings: Sequence[MessageEvidence] = ()
) -> str:
    """Il testo dell'evidenza, con le parole del messaggio e non del modello.

    Il router dice dove comincia e dove finisce, con il numero delle righe e con
    le prime e le ultime parole; il taglio si fa sull'originale. Contano le righe;
    le parole servono per i messaggi precedenti, che di numeri non ne hanno, e
    per piu' evidenze sulla stessa riga. Senza una fine riconoscibile si
    arriva all'evidenza successiva o alla fine del messaggio: qualche parola in
    piu' si legge, una risposta tagliata no. Senza un inizio riconoscibile si
    prende il messaggio piu' lungo che nomina chi parla.

    Returns:
        Il testo, o stringa vuota se in nessun messaggio recente si ritrova.
    """
    names = [provenance.normalize(name) for name in item.speakers if name.strip()]
    naming = [text for text in texts if any(name in provenance.normalize(text) for name in names)]

    # I numeri sono quelli dell'ultimo messaggio: valgono se le parole stanno
    # li', oppure se non stanno da nessuna parte ma li' si nomina chi parla.
    latest = texts[0] if texts else ""
    holder = next((text for text in texts if _start_of(item, text) is not None), None)
    trusted = holder == latest or (holder is None and (not names or latest in naming))
    if trusted and (by_lines := _by_lines(item, latest, siblings)):
        return by_lines

    for text in texts:
        start = _start_of(item, text)
        if start is None:
            continue
        tail = text[start:]
        end = provenance.locate_span(item.ends_with, tail)
        if end:
            return tail[: end[1]].strip()
        following = [
            other_start
            for other in siblings
            if other is not item and (other_start := _start_of(other, text)) is not None and other_start > start
        ]
        return text[start : min(following, default=len(text))].strip()

    return max(naming, key=len, default="").strip()


def _record(item: MessageEvidence, status: IntakeStatus, title: str = "") -> IntakeRecord:
    return {
        "title": title or item.title,
        "kind": item.kind,
        "speakers": [name for name in item.speakers if name.strip()],
        "status": status,
    }


def _register(item: MessageEvidence, text: str, state: ProcessState) -> IntakeRecord:
    try:
        name, created = register_process_source_text(
            project_id=state["project_id"],
            process_id=state["process_id"],
            episode_type="note" if item.kind == "statement" else item.kind,
            title=" ".join(item.title.split())[:MAX_TITLE_CHARS],
            raw_content=text,
            participants=item.speakers,
            occurred_at=item.occurred_on,
        )
    except Exception as exc:  # noqa: BLE001 - il turno risponde comunque, e l'esito lo dice
        degradation_counters.bump("evidence_intake", "not_registered", detail=exc)
        return _record(item, "failed")
    return _record(item, "registered" if created else "already_registered", name)


def register_message_evidence(state: ProcessState) -> dict:
    """Registra l'evidenza che il router ha riconosciuto nel messaggio.

    Gira una volta per turno, fra il router e chi lavora: da qui in poi tutti
    leggono un registro che contiene gia' cio' che il consulente ha appena
    portato. Un'intervista (non una frase del consulente) manda il turno a
    leggerla, anche se il router aveva scelto una risposta diretta o una domanda.
    """
    if int(state.get("engineering_loop_iteration") or 0) > 0:
        return {}
    items = [MessageEvidence.model_validate(item) for item in state.get("routed_evidence") or []]
    if not items or not state.get("project_id") or not state.get("process_id"):
        return {"message_evidence": []}

    mode = state.get("chat_mode")
    if mode and mode not in INTAKE_MODES:
        return {"message_evidence": [_record(item, "not_saved") for item in items]}

    texts = user_texts(state.get("messages") or [])
    records: list[IntakeRecord] = []
    for item in items:
        text = evidence_excerpt(item, texts, items)
        if not text:
            degradation_counters.bump("evidence_intake", "text_not_found")
            records.append(_record(item, "failed"))
            continue
        records.append(_register(item, text, state))

    update: dict = {"message_evidence": records}
    fresh = [record for record in records if record["status"] == "registered"]
    if not fresh:
        return update

    update["evidence_ledger"] = load_evidence_ledger(
        state["project_id"], state["process_id"], previous=state.get("evidence_ledger")
    )
    to_read = any(record["kind"] != "statement" for record in fresh)
    if to_read and state.get("process_route") in {"direct", "clarification"} and (
        not mode or mode in EXTRACTION_MODES
    ):
        update.update(
            process_route="evidence",
            process_mode="evidence",
            delegation_target="evidence_subgraph",
            authorized_capability="process.evidence",
            needs_clarification=False,
            clarification_question=None,
            routing_trace=[
                {
                    "owner": "process",
                    "event": "evidence_intake",
                    "proposed_route": state.get("process_route"),
                    "route": "evidence",
                    "reason": "Il messaggio porta un'evidenza nuova: va letta prima di rispondere.",
                }
            ],
        )
    return update
