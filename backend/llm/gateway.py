"""Il punto di passaggio unico per le chiamate al modello.

Chi chiama dichiara **un compito**, non un modello:

    from backend.llm import LlmTask, run

    piano = run(
        task=LlmTask.PLAN_EXTRACTION,
        messages=[SystemMessage(...), HumanMessage(...)],
        output=ProcessUnderstanding,
        input_characters=len(source_text),
    )

Quello che il gateway garantisce, e che prima non era garantito da nessuno:

- **L2**: nessuna chiamata senza un'operazione aperta. Non e' pedanteria: una
  chiamata senza operazione e' spesa non attribuibile, ed e' il difetto per cui
  il credito e' finito senza che si sapesse dove;
- **L4**: ogni chiamata lascia un evento di consumo, anche se fallisce;
- un solo livello di retry, deciso dal profilo del compito.

Un dettaglio che vale la pena conoscere, perche' non e' ovvio e costa tutta la
misura: `with_structured_output()` restituisce l'oggetto parsato e **perde**
`usage_metadata`, che vive sull'`AIMessage` grezzo. Siccome quasi tutte le nostre
chiamate sono strutturate, misurarle cosi' avrebbe dato zero token su tutto. Per
questo il gateway usa `include_raw=True` e tiene entrambi: restituisce il parsato
a chi chiama, e conta i token dal grezzo.
"""

from __future__ import annotations

import time
from functools import lru_cache
from typing import Any, TypeVar, overload

import anthropic
import openai
from pydantic import BaseModel

from backend.llm import spend_cap
from backend.llm.operation import current_operation
from backend.llm.providers import Provider
from backend.llm.tasks import LlmTask, TaskProfile, profile_for
from backend.llm.usage import (
    Outcome,
    classify_failure,
    extract_audio_seconds,
    TokenUsage,
    extract_embedding_tokens,
    extract_tokens,
    extract_transcription_tokens,
    record,
    tokens_from_usage_metadata,
)
from backend.llm.egress import Destination, EgressBlocked, require, route
from backend.llm.local_tracer import local_callbacks
from backend.llm_config import MissingProviderKey, chat_openai_kwargs, prompt_cache_body, timeout_for_input
from backend.private_logs import Plain
from backend.services import degradation_counters
from backend.settings import settings

_Output = TypeVar("_Output", bound=BaseModel)


class _Gateway:
    """Segnaposto per «il giudizio lo fa il gateway».

    Non e' un client e non si costruisce niente: il gateway sceglie il modello
    dal profilo del compito quando la chiamata parte. Esiste perche' diversi
    moduli distinguono «c'e' un modello disponibile» (un oggetto) da «no»
    (`None`), e da quella distinzione dipende se un lavoro best-effort si tenta.

    Stava scritto uguale in due moduli: ora e' uno solo, perche' due segnaposti
    che devono comportarsi allo stesso modo sono due cose che possono divergere.
    """

    __slots__ = ()

    def __repr__(self) -> str:  # pragma: no cover - solo diagnostica
        return "<gateway>"


GATEWAY = _Gateway()


class OperationNotOpen(RuntimeError):
    """Una chiamata al modello fuori da qualunque operazione (L2).

    Non e' un errore di configurazione ne' un guasto: e' un punto d'ingresso che
    si e' dimenticato di dichiarare cosa sta facendo. Si risolve aprendo
    l'operazione dove il lavoro comincia, non passandola di mano in mano.

    Se succede dentro un `ThreadPoolExecutor`, la causa e' quasi sempre un'altra:
    i thread non ereditano i `ContextVar`. Vedi `operation.inherit_operation`.
    """


# I guasti del provider che passano da soli: rete, timeout, 429, 5xx. Chi ha
# un ripiego lo usa solo per questi; un 4xx o un difetto nostro (`TypeError`,
# `KeyError`) non sono un guasto del provider e si propagano. Il 429 copre
# anche il credito finito: il ripiego regge il lavoro accessorio, e la
# chiamata principale del turno lo dira' comunque.
TRANSIENT_PROVIDER_ERRORS: tuple[type[BaseException], ...] = (
    openai.APIConnectionError,  # comprende APITimeoutError
    openai.RateLimitError,
    openai.InternalServerError,
    anthropic.APIConnectionError,
    anthropic.RateLimitError,
    anthropic.InternalServerError,
    # 529: Anthropic e' sovraccarico. Passa da solo, come un 503.
    anthropic.OverloadedError,
    TimeoutError,
    ConnectionError,
)

# Il fornitore rifiuta la richiesta per come e' fatta (400): il segnale con cui
# l'output strutturato passa al JSON libero, con qualunque dei due fornitori.
_BAD_REQUEST_ERRORS: tuple[type[BaseException], ...] = (
    openai.BadRequestError,
    anthropic.BadRequestError,
)


def _client(profile: TaskProfile, input_characters: int | None):
    """Il client per un compito, costruito dal suo profilo.

    `max_retries` si passa al **costruttore**, non con `bind`: `bind` aggiunge
    kwargs alla chiamata API, e il fornitore rifiuterebbe un parametro che non
    conosce. E' una policy del client, non un argomento della richiesta.

    Il freno d'emergenza sta qui, prima di costruire il client: chi chiama tratta
    `SpendCapReached` come una chiave mancante, e la riga dice `refused`.
    """
    spend_cap.check()
    if profile.provider is Provider.ANTHROPIC:
        from backend.llm.claude_client import claude_client

        return claude_client(
            model=profile.model,
            max_tokens=profile.output_cap,
            timeout=timeout_for_input(input_characters if profile.scales_with_input else None),
            max_retries=_max_retries(profile),
            effort=profile.reasoning_effort,
        )

    from langchain_openai import ChatOpenAI

    kwargs = chat_openai_kwargs(
        max_tokens=profile.max_output_tokens,
        reasoning_effort=profile.reasoning_effort,
        # Un compito che legge poco non guadagna niente da un timeout lungo:
        # lo allunga soltanto il tempo che ci vuole ad accorgersi del guasto.
        input_characters=input_characters if profile.scales_with_input else None,
        # Il modello del compito, che puo' non essere quello di conversazione
        # (`LLM_TASK_MODELS_JSON`).
        model=profile.model,
    )
    kwargs["max_retries"] = _max_retries(profile)
    cache_body = prompt_cache_body(profile.task.value)
    if cache_body:
        kwargs["extra_body"] = cache_body
    # Quando LangSmith e' spento - nei test, sempre - la traccia la scriviamo
    # noi su file. Senza, «cosa e' stato mandato e cosa e' tornato» resterebbe
    # senza risposta proprio dove serve di piu': dentro un test che fallisce.
    callbacks = local_callbacks()
    if callbacks:
        kwargs["callbacks"] = callbacks
    return ChatOpenAI(**kwargs)


def _max_retries(profile: TaskProfile) -> int:
    """Quanti tentativi concede l'SDK a questo compito: vedi `TaskProfile.max_retries`."""
    return profile.max_retries


# Un solo modo di classificare un guasto, condiviso con le chiamate di Mem0.
_error_kind = classify_failure


@overload
def run(
    *,
    task: LlmTask,
    messages: Any,
    output: type[_Output],
    input_characters: int | None = ...,
    prompt_version: str | None = ...,
) -> _Output: ...


@overload
def run(
    *,
    task: LlmTask,
    messages: Any,
    output: None = ...,
    input_characters: int | None = ...,
    prompt_version: str | None = ...,
) -> Any: ...


def run(
    *,
    task: LlmTask,
    messages: Any,
    output: type[_Output] | None = None,
    input_characters: int | None = None,
    prompt_version: str | None = None,
) -> Any:
    """Esegue un compito e lascia un evento di consumo.

    Le due firme dichiarate sopra servono a chi chiama: con `output` si riceve
    quel modello pydantic, senza si riceve il messaggio grezzo. Prima era `Any`
    in entrambi i casi, e un errore di schema al punto di chiamata non lo
    vedeva nessuno fino a runtime.

    Args:
        task: Il compito. Il profilo decide modello, ragionamento, timeout e
            retry: chi chiama non li passa, cosi' non li puo' divergere.
        messages: I messaggi, nella forma che langchain accetta.
        output: Lo schema pydantic della risposta, per i compiti strutturati.
            Omesso, si ottiene l'`AIMessage` grezzo.
        input_characters: Lunghezza dell'input, per i compiti il cui timeout
            scala. Ometterla su un'estrazione lunga rimette il timeout al
            pavimento, ed e' il difetto che il caso Esaote ha mostrato.
        prompt_version: La versione del prompt, che finisce nel registro. Un
            cambio di prompt cambia la spesa: senza questo campo non si riesce a
            dire quale cambio l'ha cambiata.

    Returns:
        L'oggetto `output` quando e' richiesto, altrimenti l'`AIMessage`.

    Raises:
        OperationNotOpen: Se nessun punto d'ingresso ha aperto un'operazione (L2).
        MissingProviderKey: Se non c'e' una chiave configurata.
    """
    operation = current_operation()
    if operation is None:
        raise OperationNotOpen(
            f"il compito {task.value} e' stato chiesto fuori da un'operazione: "
            "apri `llm.operation(...)` nel punto d'ingresso, e usa "
            "`inherit_operation` se il lavoro passa a un thread."
        )

    profile = profile_for(task)
    model = profile.model

    try:
        client = _client(profile, input_characters)
    except MissingProviderKey as exc:
        # Non e' una chiamata: e' una chiamata che non e' partita. Va comunque
        # registrata, altrimenti un'installazione senza chiave sembra
        # un'installazione che non spende perche' e' efficiente.
        record(
            operation=operation,
            task=task.value,
            model=model,
            outcome=Outcome.REFUSED,
            error_kind=type(exc).__name__,
            prompt_version=prompt_version,
            reasoning_effort=profile.reasoning_effort,
        )
        raise

    if output is not None:
        return _run_structured(
            task=task,
            profile=profile,
            client=client,
            messages=messages,
            output=output,
            prompt_version=prompt_version,
        )

    runnable = client

    started = time.perf_counter()
    try:
        from backend.llm_streaming import stream_to_final

        result = stream_to_final(runnable, messages)
    except BaseException as exc:
        outcome, error_kind = _error_kind(exc)
        record(
            operation=operation,
            task=task.value,
            model=model,
            outcome=outcome,
            error_kind=error_kind,
            duration_ms=int((time.perf_counter() - started) * 1000),
            prompt_version=prompt_version,
            reasoning_effort=profile.reasoning_effort,
        )
        raise

    record(
        operation=operation,
        task=task.value,
        model=model,
        outcome=Outcome.OK,
        tokens=extract_tokens(result),
        duration_ms=int((time.perf_counter() - started) * 1000),
        prompt_version=prompt_version,
        reasoning_effort=profile.reasoning_effort,
    )
    return result


# --- L'output strutturato con qualunque provider -----------------------------
#
# `with_structured_output` manda lo schema pydantic come `response_format`
# json_schema. OpenAI lo accetta; gli altri endpoint compatibili accettano
# ognuno un sottoinsieme diverso di JSON Schema. Gemini rifiuta con un 400
# "invalid argument" lo schema di `ProcessUnderstandingResult` (28 KB, 35
# sotto-modelli, `anyOf`), sia come `response_format` sia come tool, e anche
# risolti i `$ref`. Ripulire lo schema per ciascun provider sarebbe una
# rincorsa senza fine. La scala qui sotto regge con qualunque chiave:
#
#   1. schema nativo - quello di sempre, e l'unico che OpenAI vede;
#   2. al primo 400, JSON libero (`json_object`, o testo dove nemmeno quello
#      passa) con lo schema nel prompt, validato da pydantic qui;
#   3. un JSON che non si valida si rimanda indietro una volta con l'errore.
#
# Il 400 sullo schema si paga una volta per provider e modello: poi si va
# diritti al JSON libero. Il ricordo vale solo se il JSON libero ha funzionato,
# cosi' un 400 per un'altra ragione (contesto troppo lungo) non lo inquina.

_NATIVE_SCHEMA_REJECTED: set[tuple[str, str]] = set()

#: Quante volte un JSON non valido torna al modello con l'errore. Una: due
#: correzioni sbagliate di fila dicono che il modello non regge lo schema, e
#: una terza chiamata costerebbe senza cambiare la risposta.
_JSON_REPAIRS = 1


def _provider_key(profile: TaskProfile) -> tuple[str, str]:
    """Chi ha rifiutato lo schema: l'endpoint e il modello del compito."""
    if profile.provider is Provider.ANTHROPIC:
        return (Provider.ANTHROPIC.value, profile.model)
    return (settings.openai_base_url or "", profile.model)


def reset_structured_output_memory() -> None:
    """Dimentica quali provider rifiutano lo schema nativo. Per i test."""
    _NATIVE_SCHEMA_REJECTED.clear()


def _run_structured(
    *,
    task: LlmTask,
    profile: TaskProfile,
    client: Any,
    messages: Any,
    output: type[_Output],
    prompt_version: str | None,
) -> _Output:
    """Un compito strutturato: schema nativo, e JSON libero dove non passa."""
    key = _provider_key(profile)
    if key not in _NATIVE_SCHEMA_REJECTED:
        try:
            return _run_native_schema(
                task=task,
                profile=profile,
                client=client,
                messages=messages,
                output=output,
                prompt_version=prompt_version,
            )
        except _BAD_REQUEST_ERRORS:
            # La riga del 400 l'ha gia' lasciata `_run_native_schema`.
            degradation_counters.bump(
                "llm_structured_output", "native_schema_rejected", detail=Plain(key[1] or task.value)
            )

    parsed = _run_free_json(
        task=task,
        profile=profile,
        client=client,
        messages=messages,
        output=output,
        prompt_version=prompt_version,
    )
    _NATIVE_SCHEMA_REJECTED.add(key)
    return parsed


def _run_native_schema(
    *,
    task: LlmTask,
    profile: TaskProfile,
    client: Any,
    messages: Any,
    output: type[_Output],
    prompt_version: str | None,
) -> _Output:
    from backend.llm_streaming import stream_to_final

    operation = current_operation()
    if operation is None:
        raise OperationNotOpen(f"il compito {task.value} richiede un'operazione aperta")
    model = profile.model
    runnable = client.with_structured_output(output, include_raw=True)

    started = time.perf_counter()
    try:
        result = stream_to_final(runnable, messages)
    except BaseException as exc:
        outcome, error_kind = _error_kind(exc)
        record(
            operation=operation,
            task=task.value,
            model=model,
            outcome=outcome,
            error_kind=error_kind,
            duration_ms=int((time.perf_counter() - started) * 1000),
            prompt_version=prompt_version,
            reasoning_effort=profile.reasoning_effort,
        )
        raise

    duration_ms = int((time.perf_counter() - started) * 1000)

    # `include_raw=True`: il grezzo porta i token, il parsato e' cio' che serve a
    # chi chiama. Senza questo, ogni chiamata strutturata - cioe' quasi tutte -
    # risulterebbe da zero token.
    raw = result.get("raw") if isinstance(result, dict) else None
    parsed = result.get("parsed") if isinstance(result, dict) else result
    parsing_error = result.get("parsing_error") if isinstance(result, dict) else None
    tokens = extract_tokens(raw) if raw is not None else TokenUsage()

    if parsing_error is not None or parsed is None:
        # Il fornitore ha risposto e va pagato: l'esito e' un errore *nostro*
        # sullo schema, non una chiamata che non e' avvenuta.
        record(
            operation=operation,
            task=task.value,
            model=model,
            outcome=Outcome.ERROR,
            tokens=tokens,
            error_kind="invalid_structured_output",
            duration_ms=duration_ms,
            prompt_version=prompt_version,
            reasoning_effort=profile.reasoning_effort,
        )
        if parsing_error is not None:
            raise parsing_error
        raise ValueError(f"{task.value}: risposta strutturata vuota")

    record(
        operation=operation,
        task=task.value,
        model=model,
        outcome=Outcome.OK,
        tokens=tokens,
        duration_ms=duration_ms,
        prompt_version=prompt_version,
        reasoning_effort=profile.reasoning_effort,
    )
    return parsed


def _as_message_list(messages: Any) -> list[Any]:
    """I messaggi come lista, qualunque forma langchain accetti in ingresso."""
    from langchain_core.messages import HumanMessage

    if isinstance(messages, list):
        return list(messages)
    to_messages = getattr(messages, "to_messages", None)
    if callable(to_messages):
        return list(to_messages())
    return [HumanMessage(content=str(messages))]


def _schema_instruction(output: type[BaseModel]) -> str:
    import json

    schema = json.dumps(output.model_json_schema(), ensure_ascii=False)
    return (
        "Rispondi con un solo oggetto JSON valido, senza testo prima o dopo e senza "
        "blocchi di codice. L'oggetto deve rispettare questo JSON Schema "
        f"(i `$ref` rimandano a `$defs`):\n{schema}"
    )


def _json_payload(text: str) -> str:
    """Il JSON dentro una risposta testuale: senza recinti ``` e senza contorno."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.split("\n", 1)[1] if "\n" in stripped else ""
        stripped = stripped.rsplit("```", 1)[0]
    start, end = stripped.find("{"), stripped.rfind("}")
    if start != -1 and end > start:
        return stripped[start : end + 1]
    return stripped


def _message_text(message: Any) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, list):
        # Alcuni provider rispondono a blocchi: si tiene solo il testo.
        return "".join(
            part.get("text", "") if isinstance(part, dict) else str(part) for part in content
        )
    return str(content or "")


def _run_free_json(
    *,
    task: LlmTask,
    profile: TaskProfile,
    client: Any,
    messages: Any,
    output: type[_Output],
    prompt_version: str | None,
) -> _Output:
    """Lo schema nel prompt e la validazione qui: il ripiego per ogni provider."""
    from langchain_core.messages import AIMessage, HumanMessage
    from pydantic import ValidationError

    from backend.llm_streaming import stream_to_final

    operation = current_operation()
    if operation is None:
        raise OperationNotOpen(f"il compito {task.value} richiede un'operazione aperta")
    model = profile.model
    conversation = [*_as_message_list(messages), HumanMessage(content=_schema_instruction(output))]
    # Claude non ha `json_object`: langchain-anthropic lo rifiuta prima ancora di
    # mandare la richiesta. Si parte dal testo, con lo schema nel prompt.
    if profile.provider is Provider.ANTHROPIC:
        runnable = client
    else:
        runnable = client.bind(response_format={"type": "json_object"})
    last_error: Exception | None = None

    for attempt in range(_JSON_REPAIRS + 1):
        started = time.perf_counter()
        try:
            try:
                message = stream_to_final(runnable, conversation)
            except _BAD_REQUEST_ERRORS as exc:
                if runnable is client:
                    raise
                record(
                    operation=operation,
                    task=task.value,
                    model=model,
                    outcome=Outcome.ERROR,
                    error_kind=type(exc).__name__,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    prompt_version=prompt_version,
                    reasoning_effort=profile.reasoning_effort,
                )
                degradation_counters.bump(
                    "llm_structured_output", "json_object_rejected", detail=Plain(profile.model)
                )
                # Nemmeno `json_object`: resta il testo, e lo schema nel prompt.
                runnable = client
                message = stream_to_final(runnable, conversation)
        except BaseException as exc:
            outcome, error_kind = _error_kind(exc)
            record(
                operation=operation,
                task=task.value,
                model=model,
                outcome=outcome,
                error_kind=error_kind,
                duration_ms=int((time.perf_counter() - started) * 1000),
                prompt_version=prompt_version,
                reasoning_effort=profile.reasoning_effort,
            )
            raise

        duration_ms = int((time.perf_counter() - started) * 1000)
        tokens = extract_tokens(message)
        text = _message_text(message)
        try:
            parsed = output.model_validate_json(_json_payload(text))
        except ValidationError as exc:
            last_error = exc
            record(
                operation=operation,
                task=task.value,
                model=model,
                outcome=Outcome.ERROR,
                tokens=tokens,
                error_kind="invalid_structured_output",
                duration_ms=duration_ms,
                prompt_version=prompt_version,
                reasoning_effort=profile.reasoning_effort,
            )
            if attempt < _JSON_REPAIRS:
                conversation = [
                    *conversation,
                    AIMessage(content=text),
                    HumanMessage(
                        content=(
                            "Il JSON non rispetta lo schema. Errori:\n"
                            f"{str(exc)[:4000]}\n"
                            "Rispondi di nuovo con il solo oggetto JSON corretto."
                        )
                    ),
                ]
            continue

        record(
            operation=operation,
            task=task.value,
            model=model,
            outcome=Outcome.OK,
            tokens=tokens,
            duration_ms=duration_ms,
            prompt_version=prompt_version,
            reasoning_effort=profile.reasoning_effort,
        )
        return parsed

    raise last_error or ValueError(f"{task.value}: risposta strutturata vuota")


@lru_cache(maxsize=1)
def _embedding_client() -> Any:
    """Il client dell'embedding: SDK OpenAI nudo, non langchain.

    Raises:
        MissingProviderKey: Se non c'e' una chiave configurata. Stessa regola di
            `chat_openai_kwargs`: senza chiave l'SDK ricadrebbe su
            `OPENAI_API_KEY` dell'ambiente, e i test tornerebbero a pagare.
    """
    spend_cap.check()
    if not settings.openai_api_key:
        raise MissingProviderKey(
            "OPENAI_API_KEY non configurata: nessun client di embedding puo' "
            "essere costruito."
        )
    destination = require(Destination.LLM_EMBEDDING)
    from openai import OpenAI

    profile = profile_for(LlmTask.EMBEDDING)
    return OpenAI(
        api_key=settings.openai_api_key,
        # Quello autorizzato: senza, l'SDK seguirebbe OPENAI_BASE_URL dell'ambiente.
        base_url=destination.url,
        max_retries=_max_retries(profile),
        timeout=timeout_for_input(None),
    )


def embed(*, texts: list[str], dimensions: int) -> list[list[float]]:
    """Calcola gli embedding di piu' testi, e lascia un evento di consumo.

    Sta qui e non in `memory/embeddings.py` per la stessa ragione di ogni altra
    chiamata: nell'ingestione del knowledge graph il volume sta negli embedding,
    quindi un registro che li salta racconta una spesa che non e' quella vera.

    Args:
        texts: I testi, gia' ripuliti da chi chiama.
        dimensions: La dimensione dei vettori. E' un contratto dello schema del
            database, non una scelta di questa chiamata: la decide
            `memory.embeddings`, che possiede l'invariante.

    Returns:
        Un vettore per testo, nello stesso ordine.

    Raises:
        OperationNotOpen: Se nessun punto d'ingresso ha aperto un'operazione (L2).
        MissingProviderKey: Se non c'e' una chiave configurata.
    """
    operation = current_operation()
    if operation is None:
        raise OperationNotOpen(
            "un embedding e' stato chiesto fuori da un'operazione: apri "
            "`llm.operation(...)` nel punto d'ingresso. Nell'ingestione KG e' "
            "la voce di spesa piu' grossa, e non attribuirla e' il difetto da "
            "cui e' nato il gateway."
        )

    profile = profile_for(LlmTask.EMBEDDING)
    model = profile.model

    try:
        client = _embedding_client()
    except MissingProviderKey as exc:
        record(
            operation=operation,
            task=LlmTask.EMBEDDING.value,
            model=model,
            outcome=Outcome.REFUSED,
            error_kind=type(exc).__name__,
            reasoning_effort=profile.reasoning_effort,
        )
        raise

    started = time.perf_counter()
    try:
        response = client.embeddings.create(model=model, input=texts, dimensions=dimensions)
    except BaseException as exc:
        outcome, error_kind = _error_kind(exc)
        record(
            operation=operation,
            task=LlmTask.EMBEDDING.value,
            model=model,
            outcome=outcome,
            error_kind=error_kind,
            duration_ms=int((time.perf_counter() - started) * 1000),
            reasoning_effort=profile.reasoning_effort,
        )
        raise

    record(
        operation=operation,
        task=LlmTask.EMBEDDING.value,
        model=model,
        outcome=Outcome.OK,
        tokens=extract_embedding_tokens(response),
        duration_ms=int((time.perf_counter() - started) * 1000),
        reasoning_effort=profile.reasoning_effort,
    )
    return [item.embedding for item in response.data]


_transcription_client: Any | None = None
_transcription_client_key: str | None = None


def _transcription_client_for(api_key: str) -> Any:
    """Il client della trascrizione, ricostruito solo se la chiave cambia.

    Riusarlo tiene in piedi il pool di connessioni, che con un upload in corso
    conta. La chiave pero' fa parte dello stato e non e' un parametro qualunque:
    un client costruito prima di una rotazione continuerebbe a presentare la
    chiave vecchia per tutta la vita del processo, e il guasto si vedrebbe come
    un 401 che non passa mai.
    """
    global _transcription_client, _transcription_client_key

    if _transcription_client is None or _transcription_client_key != api_key:
        from openai import AsyncOpenAI

        _transcription_client = AsyncOpenAI(
            api_key=api_key,
            base_url=route(Destination.TRANSCRIPTION).url,
            timeout=settings.openai_transcription_timeout_seconds,
            max_retries=settings.transcription_max_retries,
        )
        _transcription_client_key = api_key
    return _transcription_client


async def transcribe(*, file: Any, options: dict[str, Any]) -> Any:
    """Trascrive un audio e lascia un evento di consumo.

    E' l'unico punto di chiamata `async` che abbiamo, e per questo ha un
    ingresso suo invece di passare da `run()`.

    Sul conteggio: non tutti i modelli di trascrizione fatturano a token -
    whisper si paga al minuto di audio - quindi la riga puo' avere zero token.
    Si scrive lo stesso, con il modello e l'esito: «una trascrizione e'
    avvenuta» e' l'informazione che serve, e un'ora di audio che non lascia
    traccia e' spesa invisibile come lo erano gli embedding.

    Corollario per chi configura: un modello che fattura al minuto **non** va
    messo in `LLM_PRICES_JSON`. A listino, zero token darebbero un costo di
    zero - plausibile e falso, il tipo di numero su cui poi si fanno i budget.
    Fuori listino il costo resta `NULL`, che e' la verita': lo sappiamo dalla
    fattura, non da qui.

    Args:
        file: La tupla `(nome, contenuto, content_type)` che l'SDK si aspetta.
        options: Le opzioni gia' costruite da chi chiama. Dipendono dal modello
            (`response_format` e `chunking_strategy` esistono solo sui modelli
            che diarizzano), quindi chi le costruisce ha gia' dovuto sapere quale
            modello gira e lo lascia qui dentro: il registro scrive **quello**,
            non quello del profilo, cosi' la riga dice cosa e' girato davvero
            anche se le due fonti divergessero. Senza `model` si usa il profilo.

    Raises:
        OperationNotOpen: Se la rotta non ha aperto un'operazione (L2).
        MissingProviderKey: Se non c'e' una chiave configurata.
    """
    operation = current_operation()
    if operation is None:
        raise OperationNotOpen(
            "una trascrizione e' stata chiesta fuori da un'operazione: apri "
            "`llm.operation(OperationKind.TRANSCRIPTION)` nella rotta."
        )

    profile = profile_for(LlmTask.TRANSCRIPTION)
    model = str(options.get("model") or profile.model)
    options = {**options, "model": model}

    if not settings.openai_api_key:
        record(
            operation=operation,
            task=LlmTask.TRANSCRIPTION.value,
            model=model,
            outcome=Outcome.REFUSED,
            error_kind="MissingProviderKey",
            reasoning_effort=profile.reasoning_effort,
        )
        raise MissingProviderKey("OPENAI_API_KEY non configurata: trascrizione non eseguibile.")

    try:
        spend_cap.check()
        require(Destination.TRANSCRIPTION)
    except (EgressBlocked, spend_cap.SpendCapReached) as exc:
        record(
            operation=operation,
            task=LlmTask.TRANSCRIPTION.value,
            model=model,
            outcome=Outcome.REFUSED,
            error_kind=type(exc).__name__,
            reasoning_effort=profile.reasoning_effort,
        )
        raise

    client = _transcription_client_for(settings.openai_api_key)

    started = time.perf_counter()
    try:
        risposta = await client.audio.transcriptions.create(file=file, **options)
    except BaseException as exc:
        outcome, error_kind = _error_kind(exc)
        record(
            operation=operation,
            task=LlmTask.TRANSCRIPTION.value,
            model=model,
            outcome=outcome,
            error_kind=error_kind,
            duration_ms=int((time.perf_counter() - started) * 1000),
            reasoning_effort=profile.reasoning_effort,
        )
        raise

    record(
        operation=operation,
        task=LlmTask.TRANSCRIPTION.value,
        model=model,
        outcome=Outcome.OK,
        tokens=extract_transcription_tokens(risposta),
        duration_ms=int((time.perf_counter() - started) * 1000),
        reasoning_effort=profile.reasoning_effort,
        audio_seconds=extract_audio_seconds(risposta),
    )
    return risposta


def record_streamed_usage(
    task: LlmTask,
    usage_metadata: dict[str, Any] | None,
    *,
    model: str | None = None,
    duration_ms: int = 0,
    prompt_version: str | None = None,
    reasoning_effort: str | None = None,
    context_fingerprint: str | None = None,
) -> None:
    """Registra il consumo di una chiamata **stremata**, a stream finito.

    E' l'altra meta' di `chat_client`: la chat non passa da `run()` perche' il
    modello lo esegue LangGraph e il risultato esce a pezzi verso il frontend.
    I token pero' arrivano lo stesso - `stream_usage=True` li mette
    sull'ultimo pezzo - e il runtime li somma gia' per mandarli al frontend.
    Questa funzione prende quella somma e la scrive nel registro.

    Non solleva: un turno andato a buon fine non si rovina perche' la sua
    contabilita' non e' riuscita. Se manca l'operazione la riga si perde, ma lo
    dice il contatore di degradazione invece di sparire in silenzio.

    Args:
        task: `CHAT_TURN` per il turno, `CONTEXT_ROUTING` per l'instradamento.
            Il runtime li distingue per nodo del grafo: sono due compiti con due
            profili, e sommarli renderebbe invisibile il piu' economico dei due.
        usage_metadata: La somma dei token nella forma di langchain.
        model: Il modello che ha girato davvero. La chat e' l'unico compito in
            cui lo sceglie il consulente, quindi il modello del profilo qui
            sarebbe una supposizione - e il costo stimato verrebbe da un
            listino che non c'entra.
        duration_ms: Quanto e' durato lo stream.
        prompt_version: La versione del prompt che ha girato. Per la chat vale
            piu' che altrove: il suo prompt di sistema e' la memoria procedurale,
            che **cresce da sola** man mano che il prodotto impara. Senza questa
            colonna un turno che costa il doppio di un mese fa sembrerebbe un
            aumento inspiegato, invece che la conseguenza visibile di un file
            piu' lungo.
        context_fingerprint: L'impronta del contesto di scope che il turno ha
            mandato al modello. Solo per `CHAT_TURN`: l'instradamento non lo
            riceve.
    """
    if not usage_metadata:
        return

    operation = current_operation()
    if operation is None:
        degradation_counters.bump(
            "llm_usage",
            "streamed_usage_without_operation",
            detail=Plain(task.value),
        )
        return

    profile = profile_for(task)
    record(
        operation=operation,
        task=task.value,
        model=model or profile.model,
        outcome=Outcome.OK,
        tokens=tokens_from_usage_metadata(usage_metadata),
        duration_ms=duration_ms,
        # Il turno di chat ragiona quanto ha scelto il consulente: il profilo e'
        # solo il default, e scriverlo qui misurerebbe un livello mai usato.
        reasoning_effort=reasoning_effort or profile.reasoning_effort,
        prompt_version=prompt_version,
        context_fingerprint=context_fingerprint,
    )


def record_avoided_call(task: LlmTask, *, prompt_version: str | None = None) -> None:
    """Registra una chiamata **non** fatta perche' l'artefatto c'era gia'.

    E' il numero piu' importante del piano e il piu' facile da dimenticare: senza
    questa riga, il lavoro di P2 - non rileggere le interviste che non sono
    cambiate - risulta come un'assenza di spesa indistinguibile dall'inattivita'.
    Un risparmio che non si misura non si difende.
    """
    operation = current_operation()
    if operation is None:
        raise OperationNotOpen(
            f"colpo di cache per {task.value} fuori da un'operazione: "
            "anche il lavoro evitato appartiene a un lavoro."
        )
    record(
        operation=operation,
        task=task.value,
        model=profile_for(task).model,
        outcome=Outcome.CACHE_HIT,
        prompt_version=prompt_version,
        reasoning_effort=profile_for(task).reasoning_effort,
    )
