"""Entity resolution (P2): "questa entita' e' gia' nel grafo?".

Prima di scrivere una `kg_entity`, il writer chiede qui se il nome che sta per
inserire e' la stessa cosa del mondo reale di un'entita' gia' nota per quel
cliente. Se si', il writer aggiorna l'entita' esistente (alias + provenance)
invece di crearne una seconda.

Tre livelli, dal piu' certo al piu' incerto:

  0. **esatto** — `canonical_name` o un `alias` coincide (whitespace + `lower()`,
     stessa normalizzazione di Postgres). Deciso senza LLM.
  1. **candidati** — nomi lessicalmente simili (`pg_trgm`) o semanticamente
     vicini (coseno su `kg_entity.embedding`). SOLO recall: la calibrazione su
     embedding reali mostra che coseno e trigram sui nomi nudi non decidono
     l'identita' — "direttore finanziario" vs "direttore commerciale" = 0.75
     coseno, "Segreto A" vs "Segreto B" = 0.92.
  2. **giudizio** — un LLM (`temperature=0`, `with_structured_output`) decide
     l'identita'. Nessuna soglia fonde da sola. Senza LLM il resolver si ferma
     al livello 0: un merge sbagliato corrompe il grafo, un merge mancato si
     recupera con lo sweep periodico (`scripts/kg_resolve_entities.py`).

**Confine LLM/runtime.** L'LLM propone (`Match`), il runtime dispone: applicare
il piano e' UPSERT deterministico in `canonical.write_entity`. `plan_resolution`
lavora in due fasi: (1) `shortlist` fa il lookup deterministico di TUTTI i nomi
in una `canonical_session` read-only, poi la sessione si CHIUDE; (2) `decide`
fa il giudizio LLM sui nomi incerti, con nessuna connessione DB aperta. Mai una
chiamata di rete mentre si tiene un lock o uno snapshot. La RLS della sessione
limita la ricerca al cliente corrente: mai merge cross-client (INV-6).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.db import canonical_session
from backend.llm import GATEWAY, LlmTask, OperationNotOpen
from backend.llm import run as llm_run
from backend.llm.prompts import prompt_version, schema_part
from backend.llm_streaming import stream_to_final
from backend.memory import embeddings
from backend.services import degradation_counters
from backend.settings import settings

logger = logging.getLogger(__name__)

# --- soglie -------------------------------------------------------------
# Calibrate su embedding reali (text-embedding-3-small, 1536) di ~40 coppie di
# entita' di consulenza IT/finance. Risultato netto: coseno e trigram sui NOMI
# NUDI NON decidono l'identita'. Non solo SAME (0.45-0.84) e DIFF (0.45-0.78)
# si sovrappongono: coppie palesemente distinte che differiscono per un token
# discriminante ("Segreto A" / "Segreto B") arrivano a 0.92 di coseno. Nessuna
# soglia di auto-merge e' sicura -> ogni candidato fuzzy passa dall'LLM.
CANDIDATE_TRGM_MIN = 0.45
CANDIDATE_COSINE_MIN = 0.58
# Quanti candidati passare all'LLM (ordinati per rilevanza).
MAX_CANDIDATES = 5

# entity_type != 'other' e' "specifico": non si fondono due tipi specifici
# diversi (una persona non e' un sistema). L'estrazione oggi emette sempre
# 'other', quindi il gate morde solo quando un tipo e' stato precisato a mano.
_OTHER = "other"

# uuid "nil": placeholder per "non escludere nessuna riga" (evita il parametro
# non tipizzato di `:x IS NULL` in psycopg).
_NIL_UUID = "00000000-0000-0000-0000-000000000000"

MatchMethod = Literal["exact_name", "exact_alias", "llm"]


def normalize(name: str | None) -> str:
    """Chiave di confronto: whitespace collassato + `lower()`.

    `lower()` (non `casefold()`) per coincidere esattamente con `lower(...)` di
    Postgres usato nelle query di `_exact` / `_candidates`.
    """
    return " ".join(str(name or "").split()).lower()


def types_compatible(a: str | None, b: str | None) -> bool:
    """Due tipi si possono fondere? Si' se uguali o se almeno uno e' 'other'."""
    a, b = (a or _OTHER).lower(), (b or _OTHER).lower()
    return a == b or _OTHER in (a, b)


@dataclass(frozen=True)
class Candidate:
    entity_id: str
    canonical_name: str
    entity_type: str
    aliases: tuple[str, ...] = ()
    cosine: float | None = None
    trgm: float | None = None

    def best_signal(self) -> float:
        return max(self.cosine or 0.0, self.trgm or 0.0)


@dataclass(frozen=True)
class Match:
    """Decisione del resolver: `name` e' l'entita' `entity_id`."""

    entity_id: str
    canonical_name: str
    method: MatchMethod
    reason: str = ""
    # La riga ha gia' il vettore del nome: il merge lo tiene (`COALESCE`), e
    # calcolarne un altro per lei e' una chiamata all'embedder buttata.
    has_embedding: bool = False


@dataclass(frozen=True)
class ResolvedEntity:
    entity_id: str
    canonical_name: str
    method: MatchMethod


@dataclass(frozen=True)
class ResolutionPlan:
    """Esito di `plan_resolution`, calcolato FUORI dalla transazione di scrittura.

    `matches`: `normalize(name) -> ResolvedEntity` per i nomi gia' rappresentati
    da una riga esistente. `name_vectors`: `normalize(name) -> literal pgvector`
    dell'embedding del nome, per popolare `kg_entity.embedding` sui nuovi insert.
    """

    matches: Mapping[str, ResolvedEntity] = field(default_factory=dict)
    name_vectors: Mapping[str, str | None] = field(default_factory=dict)

    def lookup(self, raw_name: str) -> tuple[ResolvedEntity | None, str | None]:
        key = normalize(raw_name)
        return self.matches.get(key), self.name_vectors.get(key)


EMPTY_PLAN = ResolutionPlan()


class _Verdict(BaseModel):
    """Schema del giudizio LLM (trust boundary -> Pydantic)."""

    match_index: int = Field(
        default=0,
        description="Numero (1-based) del candidato che e' la stessa entita', 0 se nessuno.",
    )
    reason: str = Field(default="", description="Motivazione breve.")


class _ItemVerdict(BaseModel):
    item: int = Field(description="Numero (1-based) dell'elemento a cui risponde.")
    name: str = Field(
        default="", description="Il nome della nuova entita' dell'elemento, ripetuto."
    )
    match_index: int = Field(
        default=0,
        description="Numero (1-based) del candidato che e' la stessa entita', 0 se nessuno.",
    )
    reason: str = Field(default="", description="Motivazione breve.")


class _BatchVerdict(BaseModel):
    """Schema del giudizio su piu' nomi in una chiamata (trust boundary)."""

    verdicts: list[_ItemVerdict] = Field(default_factory=list)


# Quanti nomi incerti in un solo giudizio. Un'ingestione ne ha di solito uno o
# due (registro di sviluppo: mai piu' di due); il tetto tiene il prompt corto.
MAX_BATCH = 5


# --------------------------------------------------------------------------- #
# lookup Postgres (deterministico)
# --------------------------------------------------------------------------- #


# Il merge per somiglianza si ferma al confine dell'incarico. L'identita' per
# nome esatto resta client-level (e' l'unique index su kg_entity: la stessa
# persona che compare in due progetti dello stesso cliente e' una riga sola, e
# accumula la provenance di entrambi). Quello che non deve piu' succedere e'
# che un nome *simile* di un altro progetto venga giudicato la stessa entita':
# la' non c'e' un'identita' certa, c'e' un'omonimia, e fonderla trasferisce
# attributi da un incarico all'altro (PROCESS-V2-10). Cosa la Process Chat
# possa poi leggere di quell'entita' lo decide il gateway per provenance.
# Le entita' senza progetto restano fondibili: sono conoscenza di cliente
# (cutover, ingestion client-level), non l'identita' di un altro incarico. Una
# scrittura client-level, a sua volta, si ferma su quelle.
_SAME_PROJECT = (
    " AND (project_id IS NULL "
    "     OR project_id IS NOT DISTINCT FROM CAST(:pj AS uuid)) "
)


def _exact(
    session: Session,
    client_id: str,
    norm_name: str,
    entity_type: str,
    exclude_id: str | None,
    project_id: str | None,
) -> Match | None:
    rows = session.execute(
        text(
            "SELECT id, canonical_name, entity_type, "
            "       lower(canonical_name) = :n AS name_hit, "
            "       embedding IS NOT NULL AS has_embedding "
            "FROM kg_entity "
            "WHERE client_id = :cl AND status = 'active' "
            "  AND id <> CAST(:excl AS uuid) "
            "  AND (lower(canonical_name) = :n OR aliases @> ARRAY[:n]) "
            + _SAME_PROJECT +
            # nome esatto prima dell'alias
            "ORDER BY name_hit DESC "
            "LIMIT 10"
        ),
        {
            "cl": client_id,
            "n": norm_name,
            "excl": exclude_id or _NIL_UUID,
            "pj": str(project_id) if project_id else None,
        },
    ).all()
    for row in rows:
        if types_compatible(entity_type, row.entity_type):
            return Match(
                entity_id=str(row.id),
                canonical_name=row.canonical_name,
                method="exact_name" if row.name_hit else "exact_alias",
                has_embedding=bool(row.has_embedding),
            )
    return None


def _candidates(
    session: Session,
    client_id: str,
    norm_name: str,
    name_vec: str | None,
    entity_type: str,
    exclude_id: str | None = None,
    project_id: str | None = None,
) -> list[Candidate]:
    by_id: dict[str, Candidate] = {}
    common = {
        "cl": client_id,
        "n": norm_name,
        "excl": exclude_id or _NIL_UUID,
        "pj": str(project_id) if project_id else None,
    }
    not_self = "AND id <> CAST(:excl AS uuid) " + _SAME_PROJECT

    trgm_rows = session.execute(
        text(
            "SELECT id, canonical_name, entity_type, aliases, "
            "       similarity(lower(canonical_name), :n) AS sim "
            "FROM kg_entity "
            "WHERE client_id = :cl AND status = 'active' "
            f"  {not_self}"
            "  AND lower(canonical_name) % :n "
            "ORDER BY sim DESC LIMIT 15"
        ),
        common,
    ).all()
    for row in trgm_rows:
        if row.sim is None or float(row.sim) < CANDIDATE_TRGM_MIN:
            continue
        if not types_compatible(entity_type, row.entity_type):
            continue
        by_id[str(row.id)] = Candidate(
            entity_id=str(row.id),
            canonical_name=row.canonical_name,
            entity_type=row.entity_type,
            aliases=tuple(row.aliases or ()),
            trgm=float(row.sim),
        )

    if name_vec:
        vec_rows = session.execute(
            text(
                "SELECT id, canonical_name, entity_type, aliases, "
                "       1 - (embedding <=> CAST(:v AS vector)) AS cosine "
                "FROM kg_entity "
                "WHERE client_id = :cl AND status = 'active' "
                f"  {not_self}"
                "  AND embedding IS NOT NULL "
                "ORDER BY embedding <=> CAST(:v AS vector) LIMIT 15"
            ),
            {**common, "v": name_vec},
        ).all()
        for row in vec_rows:
            cosine = float(row.cosine) if row.cosine is not None else 0.0
            if cosine < CANDIDATE_COSINE_MIN:
                continue
            if not types_compatible(entity_type, row.entity_type):
                continue
            prev = by_id.get(str(row.id))
            if prev is not None:
                by_id[str(row.id)] = Candidate(
                    entity_id=prev.entity_id,
                    canonical_name=prev.canonical_name,
                    entity_type=prev.entity_type,
                    aliases=prev.aliases,
                    cosine=cosine,
                    trgm=prev.trgm,
                )
            else:
                by_id[str(row.id)] = Candidate(
                    entity_id=str(row.id),
                    canonical_name=row.canonical_name,
                    entity_type=row.entity_type,
                    aliases=tuple(row.aliases or ()),
                    cosine=cosine,
                )

    return sorted(by_id.values(), key=lambda c: c.best_signal(), reverse=True)[:MAX_CANDIDATES]


# --------------------------------------------------------------------------- #
# giudizio LLM (semantico)
# --------------------------------------------------------------------------- #


# La parte stabile del prompt sta qui, separata dai dati della singola chiamata,
# perche' e' quella che si versiona: l'hash del messaggio renderizzato cambierebbe
# a ogni entita' e la colonna del registro diventerebbe rumore (L5).
_SISTEMA = (
    "Sei l'analista di un consulente di processo. Devi decidere "
    "l'IDENTITA' di due entita' di business, non la loro somiglianza. "
    "Stessa entita': sinonimi, sigla ed estesa ('CFO' = 'Chief "
    "Financial Officer'), traduzioni, varianti di scrittura, ruolo "
    "e persona che lo ricopre se chiaramente coincidono. Entita' "
    "DIVERSE: ruoli diversi della stessa area ('direttore "
    "finanziario' != 'direttore commerciale'), sistemi diversi, "
    "un ufficio e una persona che ci lavora, oggetti simili ma "
    "distinti ('ordine di vendita' != 'ordine di acquisto'). Nel "
    "dubbio, 0. Restituisci solo lo schema richiesto."
)


def _build_prompt(
    name: str, entity_type: str, context: str | None, candidates: list[Candidate]
) -> list:
    from langchain_core.messages import HumanMessage, SystemMessage

    lines = [f"NUOVA ENTITA': {name!r} (tipo: {entity_type})"]
    if context:
        lines.append(f"Contesto in cui compare: {context.strip()[:500]}")
    lines.append("\nCANDIDATI gia' nel grafo:")
    for i, c in enumerate(candidates, start=1):
        alias = f", alias noti: {', '.join(c.aliases)}" if c.aliases else ""
        lines.append(f"  {i}. {c.canonical_name!r} (tipo: {c.entity_type}{alias})")
    lines.append(
        "\nQuale candidato e' LA STESSA entita' del mondo reale della nuova "
        "entita'? Rispondi con match_index = numero del candidato, oppure 0 se "
        "nessuno."
    )
    return [
        SystemMessage(content=_SISTEMA),
        HumanMessage(content="\n".join(lines)),
    ]


def _coerce_verdict(raw: object) -> _Verdict | None:
    """Output dell'LLM (untrusted) -> `_Verdict` validato, o `None` se non lo e'."""
    if isinstance(raw, _Verdict):
        return raw
    if isinstance(raw, Mapping):
        try:
            return _Verdict.model_validate(dict(raw))
        except Exception:  # noqa: BLE001 — forma inattesa: model-behavior error
            pass
    logger.warning(
        "entity_resolution: verdetto LLM non validabile (%s)", type(raw).__name__
    )
    return None


def adjudicate(
    llm: Any,
    name: str,
    entity_type: str,
    context: str | None,
    candidates: list[Candidate],
) -> Match | None:
    if not candidates:
        return None
    prompt = _build_prompt(name, entity_type, context, candidates)
    try:
        if llm is GATEWAY:
            # Percorso normale: il gateway sceglie il modello dal profilo del
            # compito e registra la spesa. `ENTITY_RESOLUTION` gira a
            # `reasoning_effort="none"`: la risposta e' uno schema strict, e lo
            # schema fa il lavoro.
            raw: Any = llm_run(
                task=LlmTask.ENTITY_RESOLUTION,
                messages=prompt,
                output=_Verdict,
                prompt_version=prompt_version(
                    LlmTask.ENTITY_RESOLUTION.value, _SISTEMA, schema_part(_Verdict)
                ),
            )
        else:
            # Un modello iniettato: i test ne passano uno deterministico, e resta
            # il modo di provare il resolver senza toccare il gateway.
            raw = stream_to_final(llm, prompt)
    except OperationNotOpen:
        # L'unica eccezione che non si degrada: senza operazione aperta il merge
        # fuzzy sparirebbe e il grafo accumulerebbe duplicati in silenzio, che e'
        # il guasto peggiore perche' si vede solo mesi dopo, nei dati.
        raise
    except Exception as exc:  # noqa: BLE001 — il resolver e' best-effort, mai fatale
        # merge fuzzy saltato: si crea una nuova entita', il merge mancato si
        # recupera con lo sweep. Ma va reso visibile: un LLM giu' = il grafo
        # accumula duplicati in silenzio.
        degradation_counters.bump("entity_resolution", "llm_failed", detail=str(exc))
        return None

    verdict = _coerce_verdict(raw)
    if verdict is None or not 1 <= verdict.match_index <= len(candidates):
        return None
    chosen = candidates[verdict.match_index - 1]
    return Match(
        entity_id=chosen.entity_id,
        canonical_name=chosen.canonical_name,
        method="llm",
        reason=verdict.reason[:300],
    )


@dataclass(frozen=True)
class _Pending:
    """Un nome che il lookup non ha chiuso: va al giudizio."""

    key: str
    name: str
    candidates: tuple[Candidate, ...]


def _build_batch_prompt(items: list[_Pending], context: str | None) -> list:
    from langchain_core.messages import HumanMessage, SystemMessage

    lines = []
    if context:
        lines.append(f"Contesto in cui compaiono: {context.strip()[:500]}\n")
    for number, item in enumerate(items, start=1):
        lines.append(f"ELEMENTO {number}: NUOVA ENTITA' {item.name!r} (tipo: {_OTHER})")
        lines.append("  CANDIDATI gia' nel grafo:")
        for i, c in enumerate(item.candidates, start=1):
            alias = f", alias noti: {', '.join(c.aliases)}" if c.aliases else ""
            lines.append(f"    {i}. {c.canonical_name!r} (tipo: {c.entity_type}{alias})")
    lines.append(
        "\nPer ogni elemento: quale candidato e' LA STESSA entita' del mondo reale "
        "della nuova entita'? Una risposta per elemento: item = numero "
        "dell'elemento, name = il nome della sua nuova entita' ripetuto, "
        "match_index = numero del candidato, oppure 0 se nessuno."
    )
    return [SystemMessage(content=_SISTEMA), HumanMessage(content="\n".join(lines))]


def _coerce_batch(raw: object) -> _BatchVerdict | None:
    if isinstance(raw, _BatchVerdict):
        return raw
    if isinstance(raw, Mapping):
        try:
            return _BatchVerdict.model_validate(dict(raw))
        except Exception:  # noqa: BLE001 — forma inattesa: model-behavior error
            pass
    degradation_counters.bump(
        "entity_resolution", "llm_invalid", detail=type(raw).__name__
    )
    return None


def _batch_verdicts(
    llm: Any, items: list[_Pending], context: str | None
) -> dict[str, _ItemVerdict]:
    """Le risposte del giudizio di gruppo, solo quelle che si possono attribuire.

    Una risposta vale se ripete il nome del suo elemento (uno scambio di numeri
    fonderebbe un nome nel candidato di un altro) e se e' l'unica per
    quell'elemento (due risposte diverse sono un dubbio, e nel dubbio non si
    fonde da qui). Un guasto della chiamata non restituisce niente.
    """
    prompt = _build_batch_prompt(items, context)
    try:
        if llm is GATEWAY:
            raw: Any = llm_run(
                task=LlmTask.ENTITY_RESOLUTION,
                messages=prompt,
                output=_BatchVerdict,
                prompt_version=prompt_version(
                    LlmTask.ENTITY_RESOLUTION.value, _SISTEMA, schema_part(_BatchVerdict)
                ),
            )
        else:
            raw = stream_to_final(llm, prompt)
    except OperationNotOpen:
        raise
    except Exception as exc:  # noqa: BLE001 — si ripiega sul giudizio per nome
        degradation_counters.bump("entity_resolution", "llm_failed", detail=str(exc))
        return {}
    batch = _coerce_batch(raw)
    if batch is None:
        return {}
    answers: dict[str, list[_ItemVerdict]] = {}
    for verdict in batch.verdicts:
        if not 1 <= verdict.item <= len(items):
            continue
        item = items[verdict.item - 1]
        if normalize(verdict.name) != item.key:
            continue
        answers.setdefault(item.key, []).append(verdict)
    return {key: found[0] for key, found in answers.items() if len(found) == 1}


def adjudicate_batch(
    llm: Any, items: list[_Pending], context: str | None
) -> dict[str, Match]:
    """Il giudizio di piu' nomi incerti in una chiamata sola.

    Ogni chiamata ripeteva istruzioni e contesto per un nome solo: un pacchetto
    di evidenza con due nomi incerti ne pagava due. Le regole del giudizio sono
    le stesse di `adjudicate`. Un nome a cui il gruppo non ha dato una risposta
    attribuibile - chiamata fallita, schema rotto, numero o nome sbagliato,
    risposte in conflitto - passa al giudizio per nome di sempre: nel caso
    peggiore si spende come prima, mai si fonde peggio.
    """
    if not items:
        return {}
    verdicts = _batch_verdicts(llm, items, context) if len(items) > 1 else {}
    matches: dict[str, Match] = {}
    for item in items:
        verdict = verdicts.get(item.key)
        if verdict is None:
            hit = adjudicate(llm, item.name, _OTHER, context, list(item.candidates))
            if hit is not None:
                matches[item.key] = hit
            continue
        if 1 <= verdict.match_index <= len(item.candidates):
            chosen = item.candidates[verdict.match_index - 1]
            matches[item.key] = Match(
                entity_id=chosen.entity_id,
                canonical_name=chosen.canonical_name,
                method="llm",
                reason=verdict.reason[:300],
            )
    return matches


def build_llm() -> Any | None:
    """Il giudice del resolver: il gateway, o `None` se non c'e' una chiave.

    Prima costruiva e memoizzava un `ChatOpenAI`, con un percorso di errore per
    l'init fallito. Ora non c'e' niente da costruire qui: la disponibilita' e'
    «c'e' una chiave», e il resto lo decide il gateway. Sparisce anche il
    singleton, che era una cache di stato globale in piu' da invalidare nei test.
    """
    if not settings.openai_api_key:
        return None
    return GATEWAY


# --------------------------------------------------------------------------- #
# API — lookup (in sessione) e giudizio (senza DB), separati di proposito
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Shortlist:
    """Esito del lookup deterministico, PRIMA del giudizio LLM.

    `exact` valorizzato -> deciso (nessun LLM). Altrimenti `candidates` sono i
    profili da passare all'LLM. Non contiene riferimenti alla sessione: si puo'
    chiudere la `canonical_session` e poi chiamare `decide`.
    """

    exact: Match | None
    candidates: tuple[Candidate, ...]

    @property
    def needs_llm(self) -> bool:
        return self.exact is None and bool(self.candidates)


_EMPTY_SHORTLIST = Shortlist(exact=None, candidates=())


def shortlist(
    session: Session,
    *,
    client_id: str | None,
    entity_type: str,
    name: str,
    name_vec: str | None = None,
    exclude_entity_id: str | None = None,
    project_id: str | None = None,
) -> Shortlist:
    """Lookup deterministico per un nome (match esatto + candidati fuzzy).

    Tutto qui tocca il DB; nient'altro nel modulo. `session` deve avere gia' il
    contesto RLS del cliente.
    """
    if not client_id:
        return _EMPTY_SHORTLIST
    norm_name = normalize(name)
    if not norm_name:
        return _EMPTY_SHORTLIST
    etype = (entity_type or _OTHER).strip().lower() or _OTHER

    exact = _exact(session, str(client_id), norm_name, etype, exclude_entity_id, project_id)
    if exact is not None:
        return Shortlist(exact=exact, candidates=())
    candidates = _candidates(
        session, str(client_id), norm_name, name_vec, etype, exclude_entity_id, project_id
    )
    return Shortlist(exact=None, candidates=tuple(candidates))


def decide(
    sl: Shortlist,
    *,
    name: str,
    entity_type: str = _OTHER,
    context: str | None = None,
    llm: Any | None = None,
) -> Match | None:
    """Dalla `Shortlist` alla decisione. Nessun accesso al DB: solo (eventuale)
    chiamata LLM. `llm` None -> nessun merge fuzzy (solo il match esatto)."""
    if sl.exact is not None:
        return sl.exact
    if llm is None or not sl.candidates:
        return None
    return adjudicate(
        llm, name, (entity_type or _OTHER).strip().lower() or _OTHER, context, list(sl.candidates)
    )


def find_match(
    session: Session,
    *,
    client_id: str | None,
    entity_type: str,
    name: str,
    name_vec: str | None = None,
    context: str | None = None,
    exclude_entity_id: str | None = None,
    llm: Any | None = None,
    use_llm: bool = True,
    project_id: str | None = None,
) -> Match | None:
    """Lookup + giudizio in un colpo solo, per una singola entita' (test, chiamate
    puntuali). Per un batch usare `plan_resolution` (chiude la sessione prima
    dell'LLM). Il giudizio qui avviene con la `session` del chiamante aperta.
    """
    sl = shortlist(
        session,
        client_id=client_id,
        entity_type=entity_type,
        name=name,
        name_vec=name_vec,
        exclude_entity_id=exclude_entity_id,
        project_id=project_id,
    )
    model = llm if llm is not None else (build_llm() if use_llm else None)
    return decide(sl, name=name, entity_type=entity_type, context=context, llm=model)


def _embed_names(display_names: list[str]) -> dict[str, str]:
    """`display_name -> literal pgvector`. Vuoto se l'embedder non e' disponibile."""
    vectors = embeddings.embed_texts(display_names)
    if not vectors:
        return {}
    out: dict[str, str] = {}
    for name, vec in zip(display_names, vectors, strict=True):
        literal = embeddings.to_pgvector(vec)
        if literal is not None:
            out[name] = literal
    return out


def plan_resolution(
    consultant_id: str,
    client_id: str | None,
    names: Iterable[str | None],
    *,
    context: str | None = None,
    llm: Any | None = None,
    project_id: str | None = None,
) -> ResolutionPlan:
    """Risolve un insieme di nomi entita' PRIMA della transazione di scrittura.

    (1) match esatto di TUTTI i nomi in una `canonical_session` read-only;
    (2) embedding solo dei nomi che ne hanno bisogno, a sessione chiusa;
    (3) candidati fuzzy dei nomi rimasti aperti; (4) un giudizio LLM per gruppo
    di nomi incerti (`MAX_BATCH`), senza alcuna connessione DB aperta. Nessuna
    chiamata di rete mentre si tiene un lock o uno snapshot. No-op (piano vuoto)
    senza cliente o con `settings.canonical_entity_resolution` a False.
    """
    if not client_id or not settings.canonical_entity_resolution:
        return EMPTY_PLAN

    uniq: dict[str, str] = {}
    for raw in names:
        key = normalize(raw)
        if key and key not in uniq:
            uniq[key] = " ".join(str(raw).split())
    if not uniq:
        return EMPTY_PLAN

    try:
        # (1) match esatto di tutti i nomi: non serve nessun vettore.
        with canonical_session(consultant_id, client_id) as session:
            exact = {
                key: _exact(session, str(client_id), key, _OTHER, None, project_id)
                for key in uniq
            }
    except Exception as exc:  # noqa: BLE001 — best-effort, come il ramo largo qui sotto
        # Nessun match, ma i nomi nuovi entrano comunque con il loro vettore:
        # senza, non comparirebbero mai come candidati per coseno.
        degradation_counters.bump("entity_resolution", "plan_failed", detail=str(exc))
        vec_by_display = _embed_names(list(uniq.values()))
        return ResolutionPlan(
            matches={},
            name_vectors={key: vec_by_display.get(display) for key, display in uniq.items()},
        )

    # (2) embedding solo dei nomi che ne hanno bisogno: quelli senza match esatto
    # (cercano candidati per coseno, e da nuovi lo salvano) e quelli il cui
    # match non ha ancora un vettore. Fuori da ogni sessione: e' una chiamata
    # di rete.
    to_embed = [
        display
        for key, display in uniq.items()
        if exact[key] is None or not exact[key].has_embedding
    ]
    vec_by_display = _embed_names(to_embed) if to_embed else {}
    name_vectors = {key: vec_by_display.get(display) for key, display in uniq.items()}

    try:
        # (3) candidati per i nomi rimasti aperti — in sessione
        open_keys = [key for key in uniq if exact[key] is None]
        candidates: dict[str, list[Candidate]] = {}
        if open_keys:
            with canonical_session(consultant_id, client_id) as session:
                candidates = {
                    key: _candidates(
                        session, str(client_id), key, name_vectors.get(key), _OTHER, None,
                        project_id,
                    )
                    for key in open_keys
                }

        # (4) un giudizio per gruppo di nomi incerti — nessuna connessione aperta
        matches: dict[str, ResolvedEntity] = {}
        decided: dict[str, Match] = {key: hit for key, hit in exact.items() if hit is not None}
        pending = [
            _Pending(key=key, name=uniq[key], candidates=tuple(found))
            for key, found in candidates.items()
            if found
        ]
        model = llm if llm is not None else build_llm()
        if model is not None:
            for start in range(0, len(pending), MAX_BATCH):
                decided.update(
                    adjudicate_batch(model, pending[start : start + MAX_BATCH], context)
                )
        for key, hit in decided.items():
            matches[key] = ResolvedEntity(hit.entity_id, hit.canonical_name, hit.method)
            logger.info(
                "entity resolution: %r -> %r (%s)", uniq[key], hit.canonical_name, hit.method
            )
    except OperationNotOpen:
        # Anche qui: il rifiuto per operazione mancante non e' un guasto da
        # degradare. Questo `except` e' il piu' largo dei due, e lasciarlo
        # inghiottire L2 renderebbe inutile il `raise` dentro `adjudicate_batch`.
        raise
    except Exception as exc:  # noqa: BLE001
        # La resolution e' best-effort (INV: merge mancato -> sweep). Un suo
        # errore (pg_trgm assente, DB, embedder) NON deve far perdere l'intero
        # pacchetto di evidenza: si degrada a "nessun match", il write procede.
        degradation_counters.bump("entity_resolution", "plan_failed", detail=str(exc))
        return ResolutionPlan(matches={}, name_vectors=name_vectors)

    return ResolutionPlan(matches=matches, name_vectors=name_vectors)
