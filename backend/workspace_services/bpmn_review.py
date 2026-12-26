import json

from pydantic import BaseModel

from backend.agents.evidence_brief import (
    content_tokens,
    is_catch_all_question,
    question_is_grounded,
)
from backend.agents.branching_judge import BranchingJudge, llm_branching_judge
from backend.agents.plan_branchings import apply_branching_answer, read_branchings
from backend.agents.plan_coherence import link_answered_piece, link_question_ids
from backend.bpmn import (
    BPMNSemanticModel,
    build_bpmn_semantic_model,
    semantic_model_to_bpmn_xml,
    validate_bpmn_semantic_model,
)
from backend.process_understanding import (
    ExtractionFailure,
    ProcessUnderstanding,
    ProcessUnderstandingExtractionError,
    ProcessUnderstandingQualityReport,
    ProcessUnderstandingResult,
    ProcessUnknown,
    build_process_understanding,
    evaluate_process_understanding_quality,
    process_open_questions,
    process_understanding_diagnostics,
    raise_for_failed_understanding,
    readiness_from_understanding,
    render_process_review,
    unknown_question_id,
)


class BpmnReviewDraft(BaseModel):
    execution_status: str = "success"
    can_generate_bpmn: bool = True
    extraction_failure: ExtractionFailure | None = None
    source_text: str
    process_understanding: ProcessUnderstanding
    bpmn_semantic_model: BPMNSemanticModel
    bpmn_brief: str
    readiness_score: int
    quality_report: ProcessUnderstandingQualityReport
    missing_information: list[str]

    def process_understanding_json(self) -> str:
        return self.process_understanding.model_dump_json()

    def bpmn_semantic_model_json(self) -> str:
        return self.bpmn_semantic_model.model_dump_json()


def _answered_categories(process: ProcessUnderstanding) -> list[tuple[tuple[str, ...], bool]]:
    """Le categorie di conoscenza che questo piano ha gia' popolato.

    Ogni voce accoppia le parole con cui una domanda nomina la categoria e il
    fatto che il ProcessUnderstanding la contenga davvero. Non e' una lista di
    domande vietate: e' la mappa fra cio' che si chiede e cio' che c'e' gia'.
    """
    boundaries = process.boundaries
    return [
        (("attor", "ruol", "chi partecipa", "chi fa cosa"), bool(process.actors or process.participants)),
        (("attivit", "passaggi", "step", "task", "fase"), bool(process.steps)),
        (("decision", "gateway"), bool(process.decisions)),
        (
            ("trigger", "inizia", "parte", "avvia"),
            bool(boundaries and (boundaries.trigger or boundaries.start_event)),
        ),
        (
            ("finisce", "termina", "fine"),
            bool(boundaries and boundaries.success_end)
            or any(event.type == "end" for event in process.events),
        ),
        (
            ("controll", "regole", "vincoli"),
            bool(process.controls or process.structured_business_rules),
        ),
    ]


def _question_requests_known_fact(process: ProcessUnderstanding, question: str) -> bool:
    """La domanda richiede una categoria che il piano ha gia' riempito.

    Il filtro vale solo per le domande in forma di categoria: "qual e' il
    trigger?", "quali sono gli attori?". Una domanda che nomina un caso
    concreto - "chi regolarizza l'ordine urgente di Paolo?" - non e' ridondante
    perche' il piano ha degli attori, e deve arrivare al consulente. Senza
    questo vincolo il filtro silenzierebbe lacune vere per omonimia di parole.
    """
    if not is_catch_all_question(question):
        return False
    normalized = " ".join(str(question or "").casefold().replace("'", " ").split())
    return any(
        answered and any(term in normalized for term in terms)
        for terms, answered in _answered_categories(process)
    )


def partition_answered_unknowns(
    process: ProcessUnderstanding,
) -> tuple[list[ProcessUnknown], list[ProcessUnknown]]:
    """Toglie dal piano le domande che chiedono cio' che il piano gia' sa.

    Il planner ripartiva da trigger, prima attivita', attori, decisioni e fine
    processo anche dopo tre interviste che quei punti li avevano gia' descritti:
    al consulente arrivava la richiesta di reinserire conoscenza gia' raccolta.

    Args:
        process: Il ProcessUnderstanding proposto.

    Returns:
        `(tenute, gia_risposte)`, nell'ordine originale.
    """
    kept: list[ProcessUnknown] = []
    answered: list[ProcessUnknown] = []
    for unknown in process.unknowns:
        target = answered if _question_requests_known_fact(process, unknown.question) else kept
        target.append(unknown)
    return kept, answered


def _answered_question_warning(answered: list) -> str:
    questions = "; ".join(
        " ".join(str(item.question or "").split())[:120] for item in answered
    )
    return (
        "Domande di chiarimento scartate perche' chiedono un dato che la "
        f"ProcessUnderstanding contiene gia': {questions}. Se su quel punto resta "
        "un'incertezza, dichiarala sul caso concreto invece che sulla categoria."
    )


def partition_grounded_unknowns(
    process: ProcessUnderstanding, source_text: str
) -> tuple[list[ProcessUnknown], list[ProcessUnknown]]:
    """Separa le domande che citano una lacuna reale da quelle che non lo fanno.

    PROCESS-V2-12/15: le domande bloccanti proponevano "sourcing", "verifica
    budget", "conformita'", "soglie di approvazione" - temi di settore, non
    lacune di questo processo. Consegnate al consulente sembrano il risultato
    della discovery e lo portano a descrivere un processo che non e' il suo.

    Il giudizio e' deterministico: una domanda regge se dichiara la lacuna in
    `grounded_in` con parole che nelle note esistono, o se nomina qualcosa delle
    note. Cade solo se, oltre a non agganciarsi, chiede una categoria intera. Le
    note vuote non producono scarti: la prima passata di discovery deve poter
    fare domande larghe.

    Args:
        process: Il ProcessUnderstanding proposto.
        source_text: Le note su cui e' stato estratto.

    Returns:
        `(tenute, scartate)`, nell'ordine originale.
    """
    vocabulary = content_tokens(source_text)
    kept: list[ProcessUnknown] = []
    dropped: list[ProcessUnknown] = []
    for unknown in process.unknowns:
        grounded = question_is_grounded(
            unknown.question,
            vocabulary,
            grounded_in=getattr(unknown, "grounded_in", ""),
        )
        (kept if grounded else dropped).append(unknown)
    return kept, dropped


def _ungrounded_question_warning(dropped: list) -> str:
    questions = "; ".join(
        " ".join(str(item.question or "").split())[:120] for item in dropped
    )
    return (
        "Domande di chiarimento scartate perche' non citano una lacuna di questo "
        f"processo: {questions}. Riformulale partendo da cio' che le fonti hanno "
        "gia' detto, oppure estrai quella conoscenza invece di richiederla."
    )


def carry_answered_questions(
    process: ProcessUnderstanding, answered: list[ProcessUnknown]
) -> set[str]:
    """Rimette nel piano le domande a cui il consulente ha gia' risposto (L9).

    Le risposte sono la fonte con la precedenza piu' alta, ma la domanda a cui
    rispondono viene dall'estrazione, e una ricostruzione del piano non e'
    tenuta a riporla: basta che l'intervista nuova sposti l'accento, o che il
    modello la formuli in un altro modo. Senza questo passo la risposta restava
    salvata ma non si agganciava piu' a niente, e spariva da tutto cio' che si
    legge - il pannello, lo snapshot dell'agente, il gate di approvazione.

    Una domanda gia' presente nel piano nuovo resta quella del piano nuovo: la
    formulazione e il contesto aggiornati valgono piu' dei vecchi.

    Args:
        process: Il piano appena ricostruito. Modificato sul posto.
        answered: Le domande risposte, com'erano quando il consulente ha risposto.

    Returns:
        Gli id delle domande risposte: chi filtra le domande del piano deve
        lasciarle stare, perche' non vengono piu' chieste a nessuno.
    """
    # La risposta la mette solo chi l'ha registrata: un piano proposto dal
    # modello che la portasse gia' scritta non e' una decisione di nessuno.
    answers = {unknown_question_id(item.question): item.answer for item in answered}
    for unknown in process.unknowns:
        unknown.answer = answers.get(unknown_question_id(unknown.question))
    present = {unknown_question_id(item.question) for item in process.unknowns}
    carried: set[str] = set()
    for unknown in answered:
        question_id = unknown_question_id(unknown.question)
        carried.add(question_id)
        if question_id not in present:
            process.unknowns.append(unknown)
            present.add(question_id)
    return carried


def apply_link_answers(process: ProcessUnderstanding, judge: BranchingJudge | None) -> ProcessUnderstanding | None:
    """Il piano con i pezzi agganciati, e le strade divise, dove e come ha detto il consulente.

    Vale anche dopo una ricostruzione dalle fonti: le fonti continuano a non dire
    dove si innesta quel pezzo o come si dividono quelle strade, e il consulente non deve ripeterlo.

    Returns:
        Il piano nuovo, o ``None`` quando nessuna risposta cambia il flusso.
    """
    linked: ProcessUnderstanding | None = None
    waiting = [unknown for unknown in process.unknowns if unknown.answer]
    # Una risposta puo' nominare un punto che esiste solo dopo un'altra: si
    # ripassa finche' qualcuna aggancia. Ogni giro ne consuma almeno una.
    while waiting:
        still: list[ProcessUnknown] = []
        for unknown in waiting:
            current = linked or process
            changed = link_answered_piece(current, unknown.question, unknown.answer or "") or apply_branching_answer(current, unknown, judge)
            if changed is None:
                still.append(unknown)
            else:
                linked = changed
        if len(still) == len(waiting):
            break
        waiting = still
    return linked


def build_bpmn_review_draft(
    bpmn_process_id: str,
    process_name: str,
    source_text: str,
    process_understanding: ProcessUnderstanding | ProcessUnderstandingResult | dict | None = None,
    answered_questions: list[ProcessUnknown] | None = None,
    judged: bool = False,
) -> BpmnReviewDraft:
    """Il piano con il suo disegno, le domande aperte e il giudizio sulla qualita'.

    Args:
        judged: Il piano e' un pezzo, o un altro modo di mostrare, di uno gia'
            valutato: il giudizio e' quello prudente, senza chiedere al modello.
    """
    process_model: ProcessUnderstanding
    if process_understanding is None:
        process_model = raise_for_failed_understanding(
            build_process_understanding(process_name, source_text)
        )
    elif isinstance(process_understanding, ProcessUnderstandingResult):
        process_model = raise_for_failed_understanding(process_understanding)
    elif isinstance(process_understanding, dict) and "status" in process_understanding:
        process_model = raise_for_failed_understanding(
            ProcessUnderstandingResult.model_validate(process_understanding)
        )
    else:
        process_model = ProcessUnderstanding.model_validate(process_understanding)
    process_model.schema_version = "process_understanding.v1"
    # Le domande passano di qui prima di diventare le "domande del piano" che il
    # consulente legge: e' l'unico punto attraversato sia dall'estrazione LLM sia
    # dal ProcessUnderstanding che l'agente propone gia' strutturato. Due filtri
    # distinti, perche' i difetti sono distinti: chiedere un dato che il piano ha
    # gia' non e' la stessa cosa che chiedere di un tema che le fonti non hanno
    # mai nominato, e al consulente vanno spiegati per quello che sono.
    #
    # Le domande a cui il consulente ha gia' risposto passano senza filtro: i
    # filtri esistono per non *chiedergli* cio' che il piano sa o che le fonti
    # non nominano, e queste non si chiedono piu' a nessuno. Sono la traccia di
    # una sua decisione, e scartarle la cancellerebbe (L9).
    decided = carry_answered_questions(process_model, answered_questions or [])
    kept_anyway = decided | link_question_ids(process_model)
    branching_judge = llm_branching_judge()
    if not judged:
        # Un pezzo, o un altro modo di mostrare il piano, tiene le domande che ha: non se ne aggiungono.
        process_model = read_branchings(process_model, source_text, branching_judge)
    kept_anyway |= {item.question_id for item in process_model.unknowns if item.about}
    process_model.unknowns, answered_unknowns = partition_answered_unknowns(process_model)
    kept_unknowns, ungrounded_unknowns = partition_grounded_unknowns(
        process_model, source_text
    )
    spared = [
        item
        for item in [*answered_unknowns, *ungrounded_unknowns]
        if unknown_question_id(item.question) in kept_anyway
    ]
    answered_unknowns = [item for item in answered_unknowns if item not in spared]
    ungrounded_unknowns = [item for item in ungrounded_unknowns if item not in spared]
    process_model.unknowns = [*kept_unknowns, *spared]
    if (changed := apply_link_answers(process_model, branching_judge)) is not None:
        process_model = changed
        if not judged:
            # Una risposta sposta frecce: le strade da chiedere sono quelle di adesso.
            process_model = read_branchings(process_model, source_text, branching_judge)
    bpmn_semantic_model = build_bpmn_semantic_model(
        process_id=bpmn_process_id,
        process_name=process_name,
        process=process_model,
    )
    _ensure_review_artifacts(process_model, bpmn_semantic_model)
    semantic_warnings = validate_bpmn_semantic_model(bpmn_semantic_model)
    process_model.quality_report = evaluate_process_understanding_quality(
        process_model,
        source_text=source_text,
        bpmn_warnings=semantic_warnings,
        use_llm=not judged,
    )
    bpmn_semantic_model = build_bpmn_semantic_model(
        process_id=bpmn_process_id,
        process_name=process_name,
        process=process_model,
    )
    missing_information = process_open_questions(process_model)
    diagnostics = process_understanding_diagnostics(process_model)
    missing_information.extend(diagnostics.blocking)
    missing_information.extend(
        warning for warning in semantic_warnings if warning not in missing_information
    )
    if process_model.quality_report is None:
        raise ValueError("Quality report mancante dopo la valutazione ProcessUnderstanding.")
    missing_information.extend(
        issue.message
        for issue in process_model.quality_report.blocking_issues
        if issue.message not in missing_information
    )
    # Lo scarto e' visibile: resta nel piano come cosa da sistemare, cosi'
    # l'agente sa che quelle domande non sono passate e perche'. Sparire in
    # silenzio le riproporrebbe identiche al giro dopo.
    if answered_unknowns:
        missing_information.append(_answered_question_warning(answered_unknowns))
    if ungrounded_unknowns:
        missing_information.append(_ungrounded_question_warning(ungrounded_unknowns))

    return BpmnReviewDraft(
        source_text=source_text,
        process_understanding=process_model,
        bpmn_semantic_model=bpmn_semantic_model,
        bpmn_brief=render_process_review(process_model),
        readiness_score=readiness_from_understanding(process_model),
        quality_report=process_model.quality_report,
        missing_information=missing_information,
    )


def bpmn_xml_from_review(
    bpmn_semantic_model_json: str,
) -> str:
    stored_semantic_model = json.loads(bpmn_semantic_model_json or "{}")
    bpmn_semantic_model = _canonical_semantic_model(stored_semantic_model)
    return semantic_model_to_bpmn_xml(bpmn_semantic_model)


def _canonical_semantic_model(value: dict) -> BPMNSemanticModel:
    if not value.get("flowNodes") or not value.get("sequenceFlows"):
        raise ValueError("BPMNSemanticModel canonicale mancante o incompleto.")
    if not value.get("compilationPlan") or not value.get("sourceProcessUnderstanding"):
        raise ValueError("BPMNSemanticModel legacy rifiutato: manca il payload semantico canonicale.")
    return BPMNSemanticModel.model_validate(value)


def _ensure_review_artifacts(
    process_understanding: ProcessUnderstanding,
    bpmn_semantic_model: BPMNSemanticModel,
) -> None:
    if not isinstance(process_understanding, ProcessUnderstanding):
        raise ValueError("ProcessUnderstanding non valido per la review BPMN.")

    if process_understanding.scope and "ProcessUnderstanding non generato" in process_understanding.scope:
        raise ProcessUnderstandingExtractionError(
            ExtractionFailure(
                kind="invalid_structured_output",
                message="Review rifiutata: ProcessUnderstanding placeholder da fallimento tecnico.",
                retryable=False,
                attempt=1,
            )
        )

    if not bpmn_semantic_model.flowNodes or not bpmn_semantic_model.sequenceFlows:
        raise ValueError("BPMNSemanticModel incompleto per la review BPMN.")
