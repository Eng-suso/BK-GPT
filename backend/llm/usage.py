"""Scrivere e leggere il registro dei consumi.

Una regola sola, e vale la pena dirla prima del codice: **il registro non fa
cadere il lavoro.** Se la scrittura dell'evento fallisce - database occupato,
migrazione a meta', disco pieno - il consulente deve comunque avere la sua
risposta. Un sistema di misura che rompe la cosa che misura viene spento al primo
incidente, e allora non misura piu' niente.

Il contrario - perdere l'evento in silenzio - e' altrettanto inaccettabile, ed e'
per questo che il fallimento si conta in `degradation_counters`: il registro puo'
perdere una riga, ma non puo' perderla di nascosto.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from backend.llm.operation import Operation
from backend.llm.prices import estimate_cost
from backend.security import acting_as
from backend.services import degradation_counters

logger = logging.getLogger(__name__)


class Outcome:
    """Com'e' finita una chiamata.

    `CACHE_HIT` non e' un esito del fornitore: e' DeliR che ha evitato la
    chiamata perche' l'artefatto c'era gia'. E' il risultato migliore che
    possiamo avere, quindi ha bisogno di un nome e di una riga.
    """

    OK = "ok"
    TIMEOUT = "timeout"
    ERROR = "error"
    CACHE_HIT = "cache_hit"
    REFUSED = "refused"


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """I token di una chiamata.

    `reasoning` e' un **sottoinsieme** di `output`, non un addendo: il fornitore
    fattura i token di ragionamento come uscita anche quando non li mostra.
    Sommarli a parte gonfierebbe ogni stima.
    """

    input: int = 0
    output: int = 0
    reasoning: int = 0
    cached_input: int = 0
    #: I token scritti in cache. Solo Anthropic li conta e li fa pagare a parte;
    #: come `cached_input`, sono un sottoinsieme di `input`.
    cache_write_input: int = 0


def record(
    *,
    operation: Operation,
    task: str,
    model: str,
    outcome: str,
    tokens: TokenUsage | None = None,
    duration_ms: int = 0,
    prompt_version: str | None = None,
    reasoning_effort: str | None = None,
    error_kind: str | None = None,
    attempt: int = 1,
    context_fingerprint: str | None = None,
    audio_seconds: int = 0,
) -> str | None:
    """Scrive un evento di consumo. Non solleva mai. Restituisce l'id della riga.

    Args:
        operation: L'operazione dentro cui la chiamata e' avvenuta.
        task: Il compito, dal valore di `LlmTask`.
        model: Il modello, come lo nomina il fornitore.
        outcome: Uno dei valori di `Outcome`.
        tokens: I token consumati. Omessi per un `cache_hit` o per un rifiuto,
            dove non c'e' stata nessuna chiamata.
        duration_ms: Durata della chiamata. Per un `cache_hit` e' il tempo
            risparmiato solo in apparenza: si lascia a 0 e non si finge.
        prompt_version: La versione del prompt usato, quando il chiamante la
            conosce. Un cambio di prompt cambia la spesa, e senza questa colonna
            non si riesce a dire quale cambio l'ha cambiata.
        reasoning_effort: Il livello di ragionamento chiesto. Serve a misurare se
            abbassarlo su un compito ha davvero ridotto la spesa.
        error_kind: La classe del guasto, quando `outcome` non e' `ok`.
        attempt: Quale tentativo era. Un secondo tentativo e' una riga sua: e'
            cosi' che «quanto costano i retry» diventa una query.
        context_fingerprint: L'impronta del contesto di scope che il modello ha
            ricevuto. `prompt_version` dice quale prompt fisso ha girato; questa
            dice quale contesto: due turni con la stessa impronta hanno visto la
            stessa cosa, e un turno che costa il doppio si spiega guardando cosa
            gli e' stato mandato.
        audio_seconds: I secondi di audio, per la trascrizione: si paga a
            minuto, e il contatore d'uso li mostra in ore.
    """
    counted = tokens or TokenUsage()
    cost = estimate_cost(
        model,
        input_tokens=counted.input,
        output_tokens=counted.output,
        cached_input_tokens=counted.cached_input,
        cache_write_input_tokens=counted.cache_write_input,
        audio_seconds=audio_seconds,
    )

    row_id = uuid.uuid4().hex
    try:
        from backend.workspace_storage import WorkspaceLlmUsage, workspace_connection

        with acting_as(operation.tenant_id), workspace_connection() as session:
            session.add(
                WorkspaceLlmUsage(
                    id=row_id,
                    tenant_id=operation.tenant_id,
                    user_id=operation.user_id,
                    operation_kind=operation.kind,
                    operation_id=operation.id,
                    parent_operation_id=operation.parent_id,
                    project_id=operation.project_id,
                    process_id=operation.process_id,
                    task=task,
                    model=model,
                    prompt_version=prompt_version,
                    reasoning_effort=reasoning_effort,
                    input_tokens=counted.input,
                    output_tokens=counted.output,
                    reasoning_tokens=counted.reasoning,
                    cached_input_tokens=counted.cached_input,
                    cache_write_input_tokens=counted.cache_write_input,
                    audio_seconds=max(0, int(audio_seconds)),
                    outcome=outcome,
                    error_kind=error_kind,
                    duration_ms=max(0, duration_ms),
                    attempt=attempt,
                    cost_estimate=str(cost) if cost is not None else None,
                    created_at=datetime.now(UTC).isoformat(),
                    context_fingerprint=context_fingerprint,
                )
            )
    except Exception as exc:  # noqa: BLE001
        # Il registro non fa cadere il lavoro. Ma non perde una riga di nascosto:
        # il contatore di degradazione e' il posto dove questo si vede.
        degradation_counters.bump("llm_usage", "ledger_write_failed", detail=str(exc))
        logger.warning("registro dei consumi: evento perso (%s)", type(exc).__name__, exc_info=True)
        return None
    return row_id


def update_audio_seconds(row_id: str | None, seconds: int) -> None:
    """Aggiorna i secondi di audio (e il costo) di una riga gia' scritta. Non solleva mai.

    Serve alla registrazione dal vivo: la riga si apre all'inizio e si aggiorna
    mentre si registra, cosi' un riavvio del server non perde i minuti gia'
    pagati, e il pannello li vede prima della fine.
    """
    if row_id is None:
        return
    try:
        from backend.workspace_storage import WorkspaceLlmUsage, workspace_connection

        with workspace_connection() as session:
            row = session.get(WorkspaceLlmUsage, row_id)
            if row is None:
                return
            row.audio_seconds = max(0, int(seconds))
            cost = estimate_cost(row.model, input_tokens=0, output_tokens=0, audio_seconds=row.audio_seconds)
            row.cost_estimate = str(cost) if cost is not None else None
    except Exception as exc:  # noqa: BLE001
        degradation_counters.bump("llm_usage", "ledger_update_failed", detail=str(exc))
        logger.warning("registro dei consumi: secondi non aggiornati (%s)", type(exc).__name__, exc_info=True)


def classify_failure(exc: BaseException) -> tuple[str, str]:
    """Classifica un guasto in `(outcome, error_kind)`.

    Il timeout ha un esito suo perche' e' l'unico guasto che si paga per intero:
    il fornitore ha lavorato, noi abbiamo buttato il risultato. Tenerlo dentro
    `error` renderebbe invisibile proprio la voce che va sorvegliata. Sta qui e
    non nel gateway perche' anche le chiamate di Mem0 si classificano cosi'.
    """
    name = type(exc).__name__
    if isinstance(exc, TimeoutError) or "timeout" in name.lower():
        return Outcome.TIMEOUT, name
    return Outcome.ERROR, name


def _count(value: object) -> int:
    """Un conteggio di token valido, o 0: mai negativo, mai un booleano."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def extract_tokens(response: object) -> TokenUsage:
    """Legge i token da una risposta langchain.

    `usage_metadata` c'e' gia' su ogni risposta: non serve telemetria nuova,
    serviva soltanto scriverla da qualche parte. La forma e'

        {"input_tokens": n, "output_tokens": n, "total_tokens": n,
         "input_token_details": {"cache_read": n},
         "output_token_details": {"reasoning": n}}

    Un fornitore che non li manda da' una risposta senza `usage_metadata`: si
    registrano zero token con l'esito vero, invece di non registrare niente. Una
    chiamata avvenuta e non contata e' peggio di una contata male: la prima non
    si vede, la seconda si corregge.
    """
    return tokens_from_usage_metadata(getattr(response, "usage_metadata", None))


def tokens_from_usage_metadata(metadata: object) -> TokenUsage:
    """Gli stessi token, quando chi chiama ha gia' il dizionario e non la risposta.

    E' il caso della chat: il runtime somma gli `usage_metadata` dei pezzi
    mentre li manda al frontend, e alla fine ha la somma, non un messaggio.
    """
    if not isinstance(metadata, dict):
        return TokenUsage()

    input_details = metadata.get("input_token_details")
    inputs = input_details if isinstance(input_details, dict) else {}
    output_details = metadata.get("output_token_details")

    return TokenUsage(
        input=_count(metadata.get("input_tokens")),
        output=_count(metadata.get("output_tokens")),
        reasoning=_count((output_details or {}).get("reasoning") if isinstance(output_details, dict) else 0),
        cached_input=_count(inputs.get("cache_read")),
        # langchain-anthropic mette le scritture in `cache_creation`, oppure, quando
        # Anthropic le divide per durata, nelle due voci per TTL (e allora
        # `cache_creation` vale 0): la somma le conta una volta sola.
        cache_write_input=sum(
            _count(inputs.get(key))
            for key in ("cache_creation", "ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")
        ),
    )


def extract_embedding_tokens(response: object) -> TokenUsage:
    """Legge i token da una risposta di embedding dell'SDK OpenAI.

    Forma diversa da quella di langchain, ed e' la ragione per cui questa
    funzione esiste invece di riusare `extract_tokens`: qui i token stanno in
    `response.usage.prompt_tokens`, non in `usage_metadata`. Leggere la risposta
    dell'embedding col lettore della chat avrebbe dato zero token su tutto il
    volume dell'ingestione, cioe' proprio dove il volume sta.

    Un embedding non produce token in uscita: `output` resta 0, e non e' un dato
    mancante.
    """
    usage = getattr(response, "usage", None)
    prompt_tokens = getattr(usage, "prompt_tokens", None)
    if not isinstance(prompt_tokens, int) or prompt_tokens < 0:
        return TokenUsage()
    return TokenUsage(input=prompt_tokens)


def extract_transcription_tokens(response: object) -> TokenUsage:
    """Legge i token da una risposta di trascrizione, quando ci sono.

    Terza forma dopo quella di langchain e quella degli embedding, e la ragione
    e' il listino: i modelli di trascrizione a token riportano
    `usage.input_tokens` / `usage.output_tokens`, mentre whisper si paga al
    minuto di audio e di token non ne dichiara nessuno. Zero token qui non vuol
    dire "gratis": vuol dire che questo modello non si misura cosi'. La riga
    resta, col modello e l'esito, perche' un'ora di audio senza traccia e'
    spesa invisibile.
    """
    usage = response.get("usage") if isinstance(response, Mapping) else getattr(response, "usage", None)
    if usage is None:
        return TokenUsage()

    def _campo(nome: str) -> object:
        # La rotta della trascrizione tratta gia' la risposta sia come oggetto
        # sia come dizionario (`openai_object_to_dict`): leggerla qui in un modo
        # solo perderebbe i token in silenzio sulla forma sbagliata, che e'
        # esattamente il guasto che questo modulo esiste per evitare.
        if isinstance(usage, Mapping):
            return usage.get(nome)
        return getattr(usage, nome, None)

    return TokenUsage(
        input=_count(_campo("input_tokens")),
        output=_count(_campo("output_tokens")),
    )


def extract_openai_chat_tokens(response: object) -> TokenUsage:
    """Legge i token da una risposta di chat dell'SDK OpenAI (non langchain).

    E' la forma che vedono i client che DeliR non costruisce, come quelli di
    Mem0: `usage.prompt_tokens` / `completion_tokens`, con i dettagli di cache e
    ragionamento in due oggetti annidati.
    """
    usage = getattr(response, "usage", None)
    if usage is None:
        return TokenUsage()
    prompt_details = getattr(usage, "prompt_tokens_details", None)
    completion_details = getattr(usage, "completion_tokens_details", None)
    return TokenUsage(
        input=_count(getattr(usage, "prompt_tokens", 0)),
        output=_count(getattr(usage, "completion_tokens", 0)),
        reasoning=_count(getattr(completion_details, "reasoning_tokens", 0)),
        cached_input=_count(getattr(prompt_details, "cached_tokens", 0)),
    )


def extract_audio_seconds(response: object) -> int:
    """I secondi di audio di una trascrizione, dalla `duration` della risposta.

    La trascrizione si paga a minuto: senza la durata, un'ora di audio sarebbe
    una riga a zero. La risposta arriva come oggetto o come dizionario (vedi
    `extract_transcription_tokens`); una durata assente o storta vale 0.
    """
    def _field(obj: object, name: str) -> object:
        return obj.get(name) if isinstance(obj, Mapping) else getattr(obj, name, None)

    def _seconds(value: object) -> int | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            return None
        return round(value)

    # `duration` c'e' solo nei formati verbose/diarized; i modelli che rispondono
    # in json la dicono come `usage.seconds` (usage di tipo "duration").
    found = _seconds(_field(response, "duration"))
    if found is None:
        found = _seconds(_field(_field(response, "usage"), "seconds"))
    return found or 0
