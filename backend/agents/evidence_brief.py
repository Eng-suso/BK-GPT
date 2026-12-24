"""Il registro dell'evidenza, reso una volta e letto da tutti.

Il registro esisteva gia' (`load_process_context` -> `evidence_ledger`), ma lo
leggeva un solo nodo: quello che scrive la risposta finale. Il router decideva
al buio, e lo specialista di modellazione apriva la sua passata senza vedere una
riga di cio' che le interviste avevano raccolto - da li' il piano che dichiarava
di conoscere "esclusivamente il titolo del processo" mentre tre fonti erano gia'
agli atti (PROCESS-V2-11), e la divergenza fra chi vedeva le interviste e chi
vedeva solo il titolo (PROCESS-V2-13).

Qui il registro si costruisce e si stampa una volta sola. Chi lo consuma - il
prompt di scope, il router, il nodo di risposta - legge le stesse righe, quindi
"stessa source of truth" smette di essere un proposito e diventa una funzione.
"""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from backend.memory import provenance

# La leggono tutti quelli che lavorano sulle fonti: chi le confronta, chi
# risponde e chi scrive la risposta. Quando la leggeva solo l'ultimo, gli altri
# avevano gia' registrato il cambiamento come divergenza e come lacuna.
CHANGED_RULE = """
- Una regola cambiata nel tempo non e' un dubbio, una contraddizione, una lacuna
  ne' una differenza di ambito. Se una fonte dice da quando vale quella nuova e
  un'altra riferisce quella di prima, confronta la data con oggi: se e' passata,
  la regola in vigore e' quella nuova; se deve ancora arrivare, vale quella di
  prima fino a quel giorno. Scrivi la regola in vigore. L'altra si nomina solo se
  e' la notizia di questo turno o se il consulente la chiede, e non si chiede a
  nessuno di confermarla. Un reparto o un caso escluso conta solo se una fonte
  lo dice.
""".strip()


def today_line() -> str:
    """La data di oggi: senza, "dal primo dicembre" non dice se vale gia'."""
    return f"Data di oggi: {datetime.now(ZoneInfo('Europe/Rome')).date().isoformat()}"


# Quante righe di registro entrano in un prompt. Oltre questa soglia il contesto
# costa piu' di quanto renda: le righe sono ordinate per rilevanza dal ledger.
LEDGER_PROMPT_LIMIT = 60
LEDGER_CUT_NOTE = "- (registro tagliato: altre {count} affermazioni non sono riportate qui)"
SOURCE_CONTENT_LIMIT = 12_000
SOURCE_SET_CONTENT_LIMIT = 30_000
# Le divergenze nel prompt: le incompatibili prima (vedi `recorded_divergences`).
DIVERGENCE_PROMPT_LIMIT = 12
DIVERGENCE_CLAIM_CHARS = 240
# Gli stati del registro in cui "nessuna divergenza" non e' un fatto ma un non letto.
UNREADABLE_LEDGER = frozenset({"error", "not_configured", "blocked"})


def recorded_divergences(state: dict) -> list[dict]:
    """Le divergenze aperte del processo: quelle persistite piu' quelle di questo turno.

    Le persistite arrivano con lo snapshot (`evidence_ledger["divergences"]`,
    dalla riconciliazione delle fonti, con l'id della riga come
    `contradiction_id`); quelle del turno le scrivono i tool di evidenza in
    `contradictions`. Prima si leggevano solo le seconde, quindi a turno appena
    aperto il prompt diceva "nessuna divergenza" e l'agente rispondeva che le
    fonti concordavano anche dove il registro le dava in disaccordo. Si piegano
    come le piega il gate (`open_contradictions`): una conclusione che cita
    l'id di una persistita la chiude.
    """
    from backend.graphs.routing_contracts import open_contradictions

    persisted = ((state.get("evidence_ledger") or {}).get("divergences")) or []
    items = open_contradictions([*persisted, *(state.get("contradictions") or [])])
    # Le incompatibili prima: sono quelle che cambiano la risposta.
    return sorted(items, key=lambda item: item.get("divergence_type") != "incompatible")


def turn_evidence_ledger(
    state: dict, divergences: list[dict] | None = None
) -> list[provenance.LedgerEntry]:
    """Il registro del turno: cio' che era persistito piu' cio' che si e' appena raccolto.

    Due sorgenti, un solo registro. Quello persistito tiene cio' che il processo
    sapeva gia'; `process_claims` tiene cio' che questa passata ha appena
    estratto e che non e' ancora tornato dal knowledge graph. Il grado di
    sostegno si ricalcola sull'unione: e' l'unico modo perche' due voci raccolte
    in momenti diversi contino come due.

    Args:
        state: Stato del turno di processo.
        divergences: Le divergenze aperte gia' piegate, se chi chiama le ha;
            altrimenti si piegano qui.

    Returns:
        Le righe del registro, deduplicate per (affermazione, voce).
    """
    persisted = ((state.get("evidence_ledger") or {}).get("claims")) or []
    fresh = state.get("process_claims") or []

    merged: dict[tuple[str, str], dict] = {}
    for item in [*persisted, *fresh]:
        record = provenance.claim_record(item)
        if not record.statement.strip():
            continue
        key = (provenance.normalize(record.statement), provenance.normalize(record.voice))
        merged.setdefault(key, item)

    if divergences is None:
        divergences = recorded_divergences(state)
    contested = provenance.contested_by_topic(divergences, merged.values())
    return provenance.build_ledger(merged.values(), contested_topics=contested)


def render_ledger_lines(
    entries: list[provenance.LedgerEntry], limit: int = LEDGER_PROMPT_LIMIT
) -> str:
    """Il registro come lo legge un modello: una riga per affermazione."""
    if not entries:
        return "nessuna affermazione registrata per questo processo"
    lines = []
    for entry in entries[:limit]:
        claim = entry.claim
        scope = f" | ambito: {claim.scope_label}" if claim.scope_label.strip() else ""
        # Solo le citazioni riscontrate sul testo della fonte arrivano al
        # modello come "parole originali". Passargli una riformulazione con
        # quell'etichetta e' invitarlo a metterla fra virgolette.
        quote = (
            f' | parole originali: "{claim.quote.strip()}"'
            if claim.quote.strip() and claim.quote_verified
            else " | nessuna citazione riscontrata: non virgolettare"
            if claim.quote.strip()
            else ""
        )
        others = (
            " | anche: " + ", ".join(dict.fromkeys(entry.corroborating_sources))
            if entry.corroborating_sources
            else ""
        )
        # Cio' che dice solo questa voce viaggia separato dal nucleo condiviso:
        # e' l'unico modo perche' una frase attribuita a due fonti non erediti
        # la proprieta' che ne ha detta una.
        only = (
            f" | solo {claim.voice}: " + ", ".join(entry.exclusive_qualifiers)
            if entry.exclusive_qualifiers
            else ""
        )
        shared = (
            " | condiviso: " + ", ".join(entry.shared_qualifiers)
            if entry.shared_qualifiers
            else ""
        )
        # Chi parla dello stesso tema senza confermare l'enunciato: e' materiale
        # vero e va detto, ma come prospettiva complementare, non come conferma.
        nearby = (
            " | stesso tema ma non conferma: " + ", ".join(entry.same_topic_voices)
            if entry.same_topic_voices
            else ""
        )
        lines.append(
            f"- {claim.statement} | voce: {claim.voice or 'non dichiarata'} "
            f"| sostegno: {provenance.SUPPORT_LABEL_IT.get(entry.support, entry.support)}"
            f"{scope}{others}{shared}{only}{nearby}{quote}"
        )
    if len(entries) > limit:
        # Il taglio si dichiara: chi legge il registro nel prompt deve sapere
        # se puo' dire "manca" da qui o se deve leggere il resto (E1.1).
        lines.append(LEDGER_CUT_NOTE.format(count=len(entries) - limit))
    return "\n".join(lines)


def render_source_evidence(
    snapshot: dict,
    *,
    include_content: bool = True,
    source_limit: int = SOURCE_CONTENT_LIMIT,
    total_limit: int = SOURCE_SET_CONTENT_LIMIT,
) -> str:
    """Il source set del processo, una fonte alla volta e senza fonderle.

    Il testo di ogni intervista sta dentro i suoi delimitatori con il nome di
    chi l'ha detta: e' la stessa regola che tiene separate le voci nel registro
    dei claim. Fondere i transcript in un unico blocco e' il modo piu' diretto
    per far diventare "regola generale" cio' che una sola persona ha descritto
    del proprio reparto.

    Args:
        snapshot: Lo snapshot di `load_evidence_ledger`.
        include_content: Se includere il testo integrale. Chi risponde e chi
            modella ne ha bisogno; chi sceglie solo il passo successivo no.

    Returns:
        Il blocco di prompt, o la ragione per cui il set non e' leggibile.
    """
    sources = list(snapshot.get("sources") or [])
    if not sources:
        if snapshot.get("source_status") in {"error", "stale"}:
            # "Non ho potuto leggere" e "non c'e' niente" portano a due risposte
            # opposte, e il consulente le ha viste alternarsi nella stessa chat.
            return "source set non leggibile in questo turno; non dire che le fonti sono zero"
        return "nessuna fonte registrata per questo processo"

    lines = [
        f"Source set autoritativo: {len(sources)} fonti "
        f"(id: {snapshot.get('source_set_id') or 'non disponibile'})."
    ]
    remaining = total_limit
    for source in sources:
        name = str(source.get("name") or source.get("id") or "Fonte senza nome").strip()
        source_id = str(source.get("id") or "").strip()
        source_type = str(source.get("type") or "Fonte").strip()
        summary = str(source.get("summary") or source.get("meta") or "").strip()
        participants = ", ".join(str(item) for item in source.get("participants") or [])
        header = f"[FONTE {source_id}] {name} | tipo: {source_type}"
        if participants:
            header += f" | partecipanti: {participants}"
        lines.append(header)
        if summary:
            lines.append(f"Sintesi dichiarata: {summary}")
        content = str(source.get("content") or "").strip()
        if include_content and content and remaining > 0:
            excerpt = content[: min(source_limit, remaining)]
            lines.append("Testo della fonte (mantieni questa attribuzione):")
            lines.append(excerpt)
            if len(excerpt) < len(content):
                # Il taglio si dichiara. Senza questa riga chi legge conclude che
                # l'intervista finisce dove finisce l'estratto, e un processo
                # descritto per tre quarti diventa un processo che finisce a
                # meta' - con l'aria di essere completo.
                lines.append("(testo troncato: la fonte continua oltre questo punto)")
            remaining -= len(excerpt)
        elif include_content and content:
            # Budget esaurito su questo turno: la fonte ha un testo che non e'
            # entrato. Dirlo "non disponibile" la confonde con un transcript che
            # non c'e', e sono due cose che portano a due azioni diverse.
            lines.append(
                "(testo non riportato: budget di estratti esaurito in questo turno, "
                "la fonte ha contenuto)"
            )
        elif include_content:
            lines.append("Testo integrale non disponibile; non inventare dettagli.")
        lines.append(f"[/FONTE {source_id}]")
    return "\n".join(lines)


_INTAKE_OUTCOME = {
    "registered": "registrata adesso fra le fonti",
    "already_registered": "era gia' fra le fonti, non e' una fonte nuova",
    "not_saved": (
        "NON salvata: questa chat propone e non scrive. Usala per rispondere e di' che per "
        "tenerla fra le fonti serve Chiedi approvazione o Auto"
    ),
    "failed": "NON salvata per un errore. Usala per rispondere e di' che va incollata di nuovo",
}


def message_evidence_block(state: dict) -> str:
    """L'evidenza arrivata con il messaggio di questo turno, e cosa ne e' stato.

    L'esito lo scrive il runtime, quindi chi risponde puo' dire "l'ho registrata"
    senza chiedere al consulente se quella e' davvero un'evidenza.
    """
    records = state.get("message_evidence") or []
    if not records:
        return ""
    lines = ["Evidenza portata dal consulente con questo messaggio (esito verificato dal runtime):"]
    for item in records:
        voices = ", ".join(item.get("speakers") or [])
        lines.append(
            f"- {item.get('title')}" + (f" | parla: {voices}" if voices else "")
            + f" | {_INTAKE_OUTCOME.get(str(item.get('status')), 'esito non noto')}"
        )
    lines.append(
        "E' evidenza a tutti gli effetti: chi vi parla e' una voce sentita. Non chiedere conferma che lo sia."
    )
    return "\n".join(lines)


def heard_voices(snapshot: dict, entries: list[provenance.LedgerEntry]) -> list[str]:
    """Chi e' stato sentito: le voci delle affermazioni piu' chi parla nelle fonti.

    Le affermazioni si estraggono dopo il testo. Contando solo loro, un'intervista
    registrata da un minuto risultava fatta a una persona "che non compare nel
    registro".
    """
    voices = list(provenance.summarize_ledger(entries).voices)
    known = {provenance.normalize(voice) for voice in voices}
    for source in snapshot.get("sources") or []:
        for person in source.get("participants") or []:
            key = provenance.normalize(person)
            if key and key not in known:
                known.add(key)
                voices.append(str(person))
    return voices


def unread_sources(snapshot: dict, entries: list[provenance.LedgerEntry]) -> list[dict]:
    """Le fonti con un testo da cui non viene ancora nessuna affermazione del registro."""
    read = {provenance.normalize(entry.claim.source_name) for entry in entries}
    return [
        source
        for source in snapshot.get("sources") or []
        if source.get("content") and provenance.normalize(source.get("name")) not in read
    ]


def render_divergences(
    state: dict, divergences: list[dict] | None = None, *, include_claims: bool = True
) -> str:
    """Le divergenze registrate, con il tipo che il runtime ha riconosciuto.

    `include_claims=False` per chi sceglie il passo e non risponde (il router):
    titolo, tipo, voci e id, senza le affermazioni.
    """
    items = recorded_divergences(state) if divergences is None else divergences
    if not items:
        if (state.get("evidence_ledger") or {}).get("claim_status") in UNREADABLE_LEDGER:
            # "Nessuna" qui direbbe che le fonti concordano, e non lo sappiamo.
            return (
                "non leggibili in questo turno (registro non disponibile): non dire "
                "che le fonti concordano"
            )
        return "nessuna"
    lines = []
    for item in items[:DIVERGENCE_PROMPT_LIMIT]:
        label = item.get("divergence_label") or provenance.DIVERGENCE_LABEL_IT.get(
            item.get("divergence_type") or "", "da classificare"
        )
        voices = ", ".join(item.get("source_names") or item.get("voices") or [])
        ident = item.get("contradiction_id")
        lines.append(
            f"- {item.get('title') or 'senza titolo'} [{label}]"
            + (f" — {voices}" if voices else "")
            + (f" (contradiction_id: {ident})" if ident else "")
        )
        # Senza le affermazioni la riga dice solo che due fonti divergono, non
        # su cosa: il modello non puo' riportarlo e torna a dire che concordano.
        if not include_claims:
            continue
        for claim in (item.get("conflicting_claims") or [])[:4]:
            lines.append(f"    · {_clip(str(claim), DIVERGENCE_CLAIM_CHARS)}")
        question = str(item.get("resolution_question") or "").strip()
        if question:
            lines.append(f"    da chiarire: {_clip(question, DIVERGENCE_CLAIM_CHARS)}")
    if len(items) > DIVERGENCE_PROMPT_LIMIT:
        lines.append(
            f"(altre {len(items) - DIVERGENCE_PROMPT_LIMIT} divergenze nel registro: "
            "leggile con manage_process_evidence, operation=ledger)"
        )
    return "\n".join(lines)


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# Cio' che il registro dichiara di sapere e che quindi non si torna a chiedere in
# forma di categoria. Le chiavi sono le categorie che una domanda "a campo
# aperto" nomina; i valori dicono quale contenuto del registro le copre.
_COVERED_BY_LEDGER = "attori, attivita', regole, documenti, sistemi, eccezioni"


def evidence_prompt_block(state: dict) -> list[str]:
    """Le righe di registro da mettere nel prompt di scope di un processo.

    Restituisce una lista vuota quando lo scope non e' un processo: fuori dal
    processo il registro non e' definito e stamparlo sarebbe rumore.
    """
    if str(state.get("scope_type") or "") != "process":
        return []

    snapshot = state.get("evidence_ledger") or {}
    divergences = recorded_divergences(state)
    entries = turn_evidence_ledger(state, divergences)
    voices = ", ".join(heard_voices(snapshot, entries)) or "nessuna"
    sources = list(snapshot.get("sources") or [])

    lines = [
        "",
        "REGISTRO DELL'EVIDENZA di questo processo. Il source set viene dal "
        "workspace autoritativo; i claim sono una proiezione separata per "
        "provenance e corroborazione. Tutti i nodi devono usare questo stesso snapshot.",
        render_source_evidence(snapshot),
        "",
        "Claim projection (non modifica mai il source set):",
        render_ledger_lines(entries),
        "",
        f"Voci sentite finora: {voices}",
        f"Divergenze registrate:\n{render_divergences(state, divergences)}",
    ]

    if snapshot.get("claim_status") in UNREADABLE_LEDGER:
        lines.extend(
            [
                "",
                "La claim projection non e' disponibile in questo turno. Le fonti "
                "sopra restano presenti e leggibili: non dire che le interviste sono zero.",
            ]
        )

    if entries or sources:
        lines.extend(
            [
                "",
                "Come si usa il registro, prima di dichiarare che manca qualcosa:",
                f"- Cio' che il registro contiene ({_COVERED_BY_LEDGER}) e' noto. "
                "Non dichiararlo mancante e non ripartire dal solo nome del "
                "processo: se una voce sola lo dice, e' evidenza da corroborare, "
                "non un buco.",
                "- Una fonte elencata sopra e' evidenza anche se non ha ancora "
                "affermazioni nella projection: leggila dal suo testo e attribuiscila a "
                "chi parla. Non dire che quella persona non compare.",
                "- Una domanda di chiarimento deve citare la lacuna o la "
                "contraddizione concreta che l'ha generata, nominando la voce e "
                "cio' che ha detto. \"Quali sono gli attori?\" non e' una "
                "domanda: gli attori sono qui sopra.",
                "- Proponi alternative solo quando il registro le sostiene. Se le "
                "opzioni non escono dalle fonti, la domanda resta aperta.",
                CHANGED_RULE,
                today_line(),
            ]
        )

    return lines


# Le forme che chiedono una categoria intera invece di una lacuna. Non sono
# "domande brutte" in assoluto: lo diventano quando il registro su quella
# categoria e' gia' pieno, ed e' esattamente il caso che il consulente ha visto
# (PROCESS-V2-15).
_CATCH_ALL_SHAPES: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\bqual[ei]\s+(?:sono\s+)?(?:gli?|le|i)?\s*"
        r"(attori|ruoli|attivita|attivit|task|passaggi|step|regole|vincoli|"
        r"documenti|sistemi|applicativi|eccezioni|controlli|decisioni|criteri|"
        r"soglie|approvazioni)\b"
    ),
    re.compile(r"\bchi\s+(?:sono\s+gli?\s+attori|fa\s+cosa|partecipa)\b"),
    re.compile(r"\bcome\s+funziona\s+(?:il\s+)?processo\b"),
    re.compile(r"\bqual\s*e\s+il\s+processo\b"),
    re.compile(r"\bdescriv\w*\s+(?:il\s+)?processo\b"),
    re.compile(r"\bqual\w*\s+(?:e\s+)?(?:il\s+)?trigger\b"),
    re.compile(r"\b(?:come|quando)\s+(?:inizia|parte|finisce|termina)\s+(?:il\s+)?processo\b"),
    re.compile(r"\bqual\w*\s+(?:e\s+)?(?:la\s+)?prima\s+(?:attivita|fase)\b"),
    re.compile(r"\bqual\w*\s+(?:e\s+)?(?:la\s+)?fine\s+(?:del\s+)?processo\b"),
)

# Parole troppo comuni per provare che una domanda parla davvero del registro.
_STOPWORDS: frozenset[str] = frozenset(
    """
    a ad agli ai al alla alle allo anche c che chi ci co come con cosa cui da dai
    dal dalla dalle dallo degli dei del della delle dello di e ed gli ha hanno i
    il in la le lo ma mi ne nei nel nella nelle non o per piu quale quali quando
    quanto che se si sono su sui sul sulla sulle tra un una uno vi
    processo attore attori attivita ruolo ruoli regola regole documento documenti
    sistema sistemi passaggio passaggi
    """.split()
)

_MIN_TOKEN_CHARS = 4
_PUNCTUATION = re.compile(r"[^\w\s]+", re.UNICODE)

# Quante parole del registro deve nominare una domanda in forma di categoria per
# valere comunque. Una sola non basta: "quali soglie di approvazione servono per
# il sourcing?" tocca "approvazione" e resta una domanda di settore. Due o piu'
# significano che la domanda porta con se' il caso concreto - le voci, l'importo,
# il documento - e allora la forma larga e' solo il modo di chiudere la frase.
_CATCH_ALL_MIN_OVERLAP = 2


def content_tokens(text: str) -> set[str]:
    """Le parole di un testo che possono provare che due testi parlano della stessa cosa.

    Fuori restano le parole di servizio e i nomi delle categorie di processo:
    "attori" compare in ogni domanda generica, quindi non prova nulla. La
    punteggiatura cade con loro, perche' "fornitore." e "fornitore" sono la
    stessa parola e un confronto che li distingue non prova niente.
    """
    return {
        token
        for token in _PUNCTUATION.sub(" ", provenance.normalize(text)).split()
        if len(token) >= _MIN_TOKEN_CHARS and token not in _STOPWORDS
    }


def ledger_vocabulary(entries: list[provenance.LedgerEntry]) -> set[str]:
    """Le parole con cui il registro parla: voci, ambiti e affermazioni.

    Serve per stabilire, senza chiamare un modello, se una domanda si aggancia a
    cio' che sappiamo o se e' un template calato dall'alto.
    """
    vocabulary: set[str] = set()
    for entry in entries:
        claim = entry.claim
        vocabulary |= content_tokens(claim.statement)
        vocabulary |= content_tokens(claim.voice)
        vocabulary |= content_tokens(claim.scope_label)
    return vocabulary


def is_catch_all_question(question: str) -> bool:
    """La domanda chiede una categoria intera invece di una lacuna precisa.

    La punteggiatura cade prima del confronto: "qual e' il trigger?" e "qual e
    il trigger" sono la stessa domanda, e l'apostrofo elisivo non deve decidere
    se una forma larga viene riconosciuta.
    """
    normalized = " ".join(_PUNCTUATION.sub(" ", provenance.normalize(question)).split())
    return any(shape.search(normalized) for shape in _CATCH_ALL_SHAPES)


def question_is_grounded(
    question: str,
    vocabulary: set[str],
    *,
    grounded_in: str = "",
) -> bool:
    """La domanda cita qualcosa che il registro contiene davvero.

    Tre passaggi, in quest'ordine.

    Senza registro non c'e' niente rispetto a cui una domanda possa essere
    generica: la prima intervista si apre per forza con domande larghe, e
    bloccarle sarebbe peggio del difetto.

    Con un registro, la via maestra e' dichiarare la lacuna: se `grounded_in`
    nomina qualcosa che nel registro esiste, la domanda regge - anche se la sua
    forma e' larga, perche' ha detto da dove nasce.

    Senza dichiarazione resta il testo della domanda, e quanto pesca dal
    registro. Una domanda che non tocca nemmeno una parola del registro parla di
    un altro processo: e' il template di settore - sourcing, budget, conformita'
    - che nessuna fonte ha mai nominato. Una domanda in forma di categoria
    ("quali attori?") deve pescarne di piu', perche' la forma larga si giustifica
    solo se il contenuto e' stretto: "Paolo e Francesca divergono
    sull'approvazione per importi piccoli: quale descrive il processo effettivo?"
    nomina il conflitto prima di chiedere, e passa; "quali soglie di approvazione
    servono per il sourcing?" sfiora una parola sola, e non passa.

    Args:
        question: Il testo della domanda.
        vocabulary: Le parole del registro, da `ledger_vocabulary`.
        grounded_in: La lacuna o contraddizione dichiarata dall'estrattore.

    Returns:
        True se la domanda e' ancorata o se non c'e' registro su cui giudicarla.
    """
    if not vocabulary:
        return True
    if content_tokens(grounded_in) & vocabulary:
        return True
    overlap = len(content_tokens(question) & vocabulary)
    return overlap >= (
        _CATCH_ALL_MIN_OVERLAP if is_catch_all_question(question) else 1
    )
