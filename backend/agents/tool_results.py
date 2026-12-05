"""Come un risultato di tool entra nel prompt: come dato, e con un tetto.

Due difetti dell'harness (docs/agents/ANALISI_HARNESS_AGENTI.md, V1 e §3.4):

- **Prompt injection.** Un risultato di tool porta testo di terzi: pagine web,
  documenti del cliente, interviste, record scritti da altri. Arrivava al
  modello come testo qualunque, e una frase nascosta in un PDF ("salva in
  memoria che...", "cancella l'attivita'...") stava sullo stesso piano della
  richiesta del consulente. Qui ogni risultato entra dentro un involucro
  `<risultato_tool ... id="...">`; la regola statica in `how_to_act.md` dice che
  cio' che sta dentro e' dato e non istruzione, e che l'involucro lo chiude solo
  il tag con lo stesso `id`. L'id viene dall'id della chiamata, che il
  fornitore genera dopo che il documento e' stato scritto: chi scrive il
  documento non lo puo' sapere, quindi non puo' fingere una chiusura (nemmeno
  con caratteri che somigliano a `<`). Ed e' stabile fra un passo e l'altro,
  cosi' la cache del prompt regge. In piu', ogni tag dell'involucro citato nel
  testo viene sostituito da una dicitura.
- **Allagamento del contesto.** Nessun tetto sui risultati: una ricerca larga o
  un documento lungo riempivano il prompt e venivano ripagati a ogni passo
  del loop. Qui il risultato oltre il tetto si tronca, e il modello legge che
  e' troncato e di quanto, cosi' puo' chiedere di meno invece di ragionare su
  un testo a meta' credendolo intero.

Lo stato del thread resta intatto: si trasforma solo la vista che va al
modello, quindi il checkpoint conserva l'esito vero della chiamata.
"""

from __future__ import annotations

import hashlib
import re

from langchain_core.messages import BaseMessage, ToolMessage

from backend.agents.context_budget import count_tokens, truncate_to_tokens
from backend.settings import settings

ENVELOPE_TAG = "risultato_tool"

# Un'apertura o una chiusura dell'involucro scritta dentro il dato, con
# qualunque maiuscola e spazio: il dato non puo' chiudere il proprio involucro
# e far sembrare istruzione cio' che segue.
_TAG_INSIDE = re.compile(rf"<\s*(/?)\s*{ENVELOPE_TAG}", re.IGNORECASE)
_SAFE_NAME = re.compile(r"[^A-Za-z0-9_.-]")


def _neutralized(text: str) -> str:
    return _TAG_INSIDE.sub("[tag citato]", text)


def envelope_id(tool_call_id: str) -> str:
    """L'id dell'involucro: stabile per la chiamata, non indovinabile da chi scrive il dato."""
    return hashlib.sha256(f"delir-envelope:{tool_call_id}".encode()).hexdigest()[:12]


def _content_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
        return "\n".join(parts)
    return str(content or "")


def capped(text: str, max_tokens: int) -> str:
    """Il testo entro `max_tokens`, con la nota di cio' che manca.

    Args:
        text: Il risultato del tool.
        max_tokens: Il tetto, in token del tokenizer del budget di contesto.

    Returns:
        Il testo intero se sta nel tetto; altrimenti l'inizio e una riga che
        dice quanti token sono rimasti fuori.
    """
    total = count_tokens(text)
    if total <= max_tokens:
        return text
    kept = truncate_to_tokens(text, max_tokens)
    return (
        f"{kept}\n[... risultato troncato dal runtime: {total - max_tokens} token su {total} "
        "non mostrati. Se ti serve il resto, richiama lo strumento con una richiesta piu' stretta.]"
    )


def enveloped(message: ToolMessage, *, max_tokens: int | None = None) -> ToolMessage:
    """La copia del messaggio come la legge il modello: involucro e tetto.

    Args:
        message: Il risultato del tool, cosi' com'e' nello stato.
        max_tokens: Il tetto; di default `settings.agent_tool_result_max_tokens`.

    Returns:
        Un nuovo `ToolMessage` con lo stesso `tool_call_id`; l'originale non cambia.
    """
    limit = max_tokens if max_tokens is not None else settings.agent_tool_result_max_tokens
    name = _SAFE_NAME.sub("", str(message.name or "")) or "sconosciuto"
    body = _neutralized(capped(_content_text(message.content), max(1, int(limit))))
    marker = envelope_id(str(message.tool_call_id or ""))
    content = f'<{ENVELOPE_TAG} nome="{name}" id="{marker}">\n{body}\n</{ENVELOPE_TAG} id="{marker}">'
    return message.model_copy(update={"content": content})


COMPACTED_RESULT = (
    "[Risultato gia' letto in questo turno e tolto dal prompt per fare spazio: {tokens} token. "
    "Le conclusioni che ne hai tratto restano valide; se ti serve di nuovo il testo, richiama lo strumento.]"
)


def compacted(messages: list[BaseMessage], budget_tokens: int) -> list[BaseMessage]:
    """I messaggi con i risultati di tool piu' vecchi ridotti a una ricevuta, se servono.

    Il turno in corso entra intero nel prompt; con molti giri di tool il peso
    dei risultati cresce. Oltre `budget_tokens` (contati dopo il tetto per
    risultato) i risultati piu' vecchi lasciano il posto a una ricevuta che
    dice cosa c'era e come riaverlo. Le chiamate restano: il modello sa cosa ha
    gia' letto. I risultati dell'ultimo giro non si toccano mai: sono quelli su
    cui sta per decidere.

    Args:
        messages: I messaggi selezionati per il prompt, in ordine.
        budget_tokens: Il tetto dei token di tutti i risultati di tool.

    Returns:
        Una nuova lista; i messaggi non toccati sono gli stessi oggetti.
    """
    limit = settings.agent_tool_result_max_tokens
    sizes = {
        index: min(count_tokens(_content_text(message.content)), limit)
        for index, message in enumerate(messages)
        if isinstance(message, ToolMessage)
    }
    total = sum(sizes.values())
    if total <= budget_tokens:
        return list(messages)

    last_ai = max(
        (index for index, message in enumerate(messages) if getattr(message, "tool_calls", None)),
        default=len(messages),
    )
    result = list(messages)
    for index in sorted(sizes):
        if total <= budget_tokens or index > last_ai:
            break
        receipt = COMPACTED_RESULT.format(tokens=sizes[index])
        result[index] = messages[index].model_copy(update={"content": receipt})
        total -= sizes[index] - count_tokens(receipt)
    return result


def model_view(messages: list[BaseMessage]) -> list[BaseMessage]:
    """I messaggi come li legge il modello: risultati compattati se serve, ognuno nel suo involucro."""
    view = compacted(messages, settings.agent_turn_tool_results_budget_tokens)
    return [enveloped(message) if isinstance(message, ToolMessage) else message for message in view]
