"""L'evidenza portata in chat si riconosce e si conserva senza chiederlo al consulente.

Caso di partenza: quattro interviste incollate una dopo l'altra. DeliR
rispondeva che la persona appena intervistata "non compare tra le voci del
registro", finche' il consulente non scriveva "considerala evidenza".
"""

from __future__ import annotations

import json

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage

from backend.agents.evidence_brief import heard_voices, message_evidence_block, unread_sources
from backend.graphs.process import evidence_intake, report
from backend.graphs.process.evidence_intake import (
    evidence_excerpt,
    numbered_lines,
    register_message_evidence,
    user_texts,
)
from backend.graphs.process.subgraphs.evidence import tools as evidence_tools_module
from backend.graphs.routing_contracts import MessageEvidence
from backend.llm.tasks import LlmTask, profile_for
from backend.memory import provenance
from backend.memory.procedural.skill_loader import load_conversation_rules

MARCO = (
    "Sohayb: Marco, cosa fai quando arriva una richiesta?\n"
    "Marco Bellini: Controllo il centro di costo e poi la giro agli acquisti.\n"
    "Se manca, la rimando indietro."
)
SARA = "Sara Conti: Io emetto l'ordine nel gestionale solo dopo l'approvazione."


def _item(speaker: str, starts: str, ends: str = "", kind: str = "interview") -> MessageEvidence:
    return MessageEvidence(
        kind=kind, title=f"Intervista {speaker}", speakers=[speaker], starts_with=starts, ends_with=ends
    )


MARCO_ITEM = _item("Marco Bellini", "Marco, cosa fai quando arriva", "la rimando indietro.")


# --- il ritaglio -----------------------------------------------------------


def test_the_excerpt_keeps_the_words_of_the_message_and_leaves_the_request_out():
    text = f"Ecco la seconda.\n\n{MARCO}\n\nChe ne pensi?"

    excerpt = evidence_excerpt(MARCO_ITEM, [text])

    assert excerpt.startswith("Marco, cosa fai")
    assert excerpt.endswith("la rimando indietro.")


def test_two_interviews_in_one_message_stay_two():
    first = _item("Marco Bellini", "Marco, cosa fai quando arriva")
    second = _item("Sara Conti", "Sara Conti: Io emetto l'ordine")
    text = f"{MARCO}\n\n{SARA}"

    assert "Sara" not in evidence_excerpt(first, [text], [first, second])
    assert evidence_excerpt(second, [text], [first, second]) == SARA


HEADING = "MECNOVA | Progetto P2P\nTrascrizione"
ELENA_TEXT = f"{HEADING}\nElena: Senza la firma. Non ordino.\nElena: Aspetto sempre la firma."
MARCO_TEXT = f"{HEADING}\nMarco: Controllo il budget."


def _lines(speaker: str, first: int, last: int, starts: str = HEADING, ends: str = "la firma.") -> MessageEvidence:
    return _item(speaker, starts, ends).model_copy(update={"first_line": first, "last_line": last})


def test_interviews_with_the_same_heading_are_cut_by_line():
    """Cercata per parole, l'intestazione comune portava ogni intervista all'inizio del messaggio."""
    text = f"{ELENA_TEXT}\n\n{MARCO_TEXT}"
    elena, marco = _lines("Elena", 1, 4), _lines("Marco", 6, 8, ends="il budget.")

    assert evidence_excerpt(elena, [text], [elena, marco]) == ELENA_TEXT
    assert evidence_excerpt(marco, [text], [elena, marco]) == MARCO_TEXT


def test_a_declared_end_never_enters_the_next_interview():
    text = f"{ELENA_TEXT}\n\n{MARCO_TEXT}"
    elena, marco = _lines("Elena", 1, 8), _lines("Marco", 6, 8)

    assert "Marco" not in evidence_excerpt(elena, [text], [elena, marco])


def test_a_fact_inside_an_interview_does_not_cut_it():
    elena = _lines("Elena", 1, 4)
    fact = _lines("Elena", 3, 3).model_copy(update={"kind": "statement"})

    assert evidence_excerpt(elena, [ELENA_TEXT], [elena, fact]) == ELENA_TEXT


def test_what_the_consultant_writes_next_to_the_interview_is_left_out():
    text = "ecco: Marco: Aspetto la firma. Poi aspetto la firma. e questa era l'ultima"

    excerpt = evidence_excerpt(_lines("Marco", 1, 1, "Marco: Aspetto la firma.", "aspetto la firma."), [text])

    assert excerpt == "Marco: Aspetto la firma. Poi aspetto la firma."


@pytest.mark.parametrize(("first", "last"), [(0, 2), (3, 2), (1, 99)])
def test_impossible_lines_fall_back_to_the_words(first: int, last: int):
    item = MARCO_ITEM.model_copy(update={"first_line": first, "last_line": last})

    assert evidence_excerpt(item, [MARCO]).endswith("la rimando indietro.")


def test_lines_do_not_hide_an_interview_of_an_earlier_message():
    item = MARCO_ITEM.model_copy(update={"first_line": 1, "last_line": 1})

    assert "centro di costo" in evidence_excerpt(item, ["E' un'evidenza.", MARCO])


def test_lines_without_any_matching_words_do_not_save_the_request_itself():
    item = _item("Marco Bellini", "un inizio parafrasato dal modello")
    item = item.model_copy(update={"first_line": 1, "last_line": 1})

    assert evidence_excerpt(item, ["Quella di prima e' un'evidenza.", MARCO]) == MARCO


def test_the_router_reads_the_same_numbers_the_cut_uses():
    assert numbered_lines("uno\n\ntre") == "[1] uno\n\n[3] tre"


def test_an_end_that_is_not_in_the_text_loses_nothing():
    item = _item("Marco Bellini", "Marco, cosa fai quando arriva", "parole mai dette da nessuno qui")

    assert evidence_excerpt(item, [MARCO]).endswith("la rimando indietro.")


def test_a_clarification_reaches_the_interview_of_an_earlier_message():
    messages = [HumanMessage(content=MARCO), AIMessage(content="Chi e'?"), HumanMessage(content="E' un'evidenza.")]

    assert "centro di costo" in evidence_excerpt(MARCO_ITEM, user_texts(messages))


def test_an_unrecognisable_start_falls_back_to_the_message_naming_the_speaker():
    item = _item("Marco Bellini", "un inizio parafrasato dal modello")

    assert evidence_excerpt(item, ["Procedi pure.", MARCO]) == MARCO
    assert evidence_excerpt(item, ["Procedi pure."]) == ""


# --- il nodo ---------------------------------------------------------------


@pytest.fixture()
def saved(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    calls: list[dict] = []

    def save(**kwargs):
        known = any(call["raw_content"] == kwargs["raw_content"] for call in calls)
        calls.append(kwargs)
        return kwargs["title"], not known

    monkeypatch.setattr(evidence_intake, "register_process_source_text", save)
    monkeypatch.setattr(evidence_intake, "load_evidence_ledger", lambda *a, **k: {"status": "ok", "fresh": True})
    return calls


def _state(item: MessageEvidence = MARCO_ITEM, **overrides) -> dict:
    return {
        "messages": [HumanMessage(content=MARCO)],
        "project_id": "p", "process_id": "q", "chat_mode": "agent", "process_route": "direct",
        "routed_evidence": [item.model_dump()],
        **overrides,
    }


def test_an_interview_is_saved_and_read_even_if_the_router_chose_a_direct_answer(saved):
    update = register_message_evidence(_state())

    assert "centro di costo" in saved[0]["raw_content"]
    assert update["message_evidence"][0]["status"] == "registered"
    assert update["evidence_ledger"]["fresh"]
    assert update["process_route"] == "evidence"
    assert update["authorized_capability"] == "process.evidence"


def test_a_fact_told_by_the_consultant_is_saved_without_a_reading_pass(saved):
    item = _item("Sohayb", "Marco, cosa fai quando arriva", kind="statement")

    update = register_message_evidence(_state(item))

    assert saved[0]["episode_type"] == "note"
    assert "process_route" not in update


def test_the_same_interview_does_not_restart_the_work(saved):
    register_message_evidence(_state())
    update = register_message_evidence(_state())

    assert update["message_evidence"][0]["status"] == "already_registered"
    assert "process_route" not in update


def test_edit_mode_saves_but_does_not_open_a_capability_it_lacks(saved):
    update = register_message_evidence(_state(chat_mode="edit"))

    assert update["message_evidence"][0]["status"] == "registered"
    assert "process_route" not in update


def test_a_read_only_chat_never_writes_and_says_so(saved):
    update = register_message_evidence(_state(chat_mode="conversation"))

    assert saved == []
    assert update["message_evidence"][0]["status"] == "not_saved"


def test_later_passes_of_the_same_turn_leave_the_outcome_alone(saved):
    assert register_message_evidence(_state(engineering_loop_iteration=1)) == {}
    assert saved == []


def test_a_turn_without_evidence_forgets_the_previous_one():
    assert register_message_evidence(_state(routed_evidence=[])) == {"message_evidence": []}


def test_a_failed_save_is_counted_and_told(monkeypatch: pytest.MonkeyPatch):
    def broken(**_):
        raise RuntimeError("db giu'")

    bumped: list[tuple] = []
    monkeypatch.setattr(evidence_intake, "register_process_source_text", broken)
    monkeypatch.setattr(evidence_intake.degradation_counters, "bump", lambda *a, **k: bumped.append(a))

    update = register_message_evidence(_state())

    assert update["message_evidence"][0]["status"] == "failed"
    assert bumped == [("evidence_intake", "not_registered")]
    assert "NON salvata" in message_evidence_block(update)


# --- chi risponde ----------------------------------------------------------

SNAPSHOT = {
    "status": "ok",
    "claims": [],
    "sources": [{"name": "Intervista Marco Bellini", "participants": ["Marco Bellini"], "content": MARCO}],
}


def test_who_speaks_in_a_source_is_heard_before_any_claim_exists():
    assert heard_voices(SNAPSHOT, []) == ["Marco Bellini"]
    assert [item["name"] for item in unread_sources(SNAPSHOT, [])] == ["Intervista Marco Bellini"]


class _Recording(GenericFakeChatModel):
    seen: list = []

    def invoke(self, input, config=None, **kwargs):  # noqa: A002
        self.seen.append(input)
        return super().invoke(input, config, **kwargs)


def _report(replies: list[AIMessage], **state) -> tuple[str, list]:
    model = _Recording(messages=iter(replies), seen=[])
    result = report.build_process_report(model)(
        {
            "messages": [HumanMessage(content="Che cosa cambia?")],
            "process_name": "Acquisti",
            "specialist_findings": [{"owner": "evidence", "finding": "Letta."}],
            "evidence_ledger": SNAPSHOT,
            **state,
        },
        None,
    )
    return result["messages"][0].content, model.seen


def test_the_report_reads_the_ledger_as_it_is_after_the_work(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(report, "load_evidence_ledger", lambda *a, **k: SNAPSHOT)

    _, seen = _report(
        [AIMessage(content="Fatto.")],
        project_id="p", process_id="q",
        evidence_ledger={"status": "ok", "claims": [], "sources": []},
        message_evidence=[
            {"title": "Intervista Marco Bellini", "kind": "interview", "speakers": ["Marco Bellini"],
             "status": "registered"}
        ],
    )

    brief = seen[0][1].content
    assert "Voci sentite finora: Marco Bellini" in brief
    assert "centro di costo" in brief
    assert "registrata adesso fra le fonti" in brief
    assert load_conversation_rules() in seen[0][0].content


@pytest.mark.parametrize(
    "metadata", [{"finish_reason": "length"}, {"stop_reason": "max_tokens"}, {"status": "incomplete"}]
)
def test_a_cut_answer_is_written_again(metadata: dict):
    answer, seen = _report(
        [AIMessage(content="La soglia e'", response_metadata=metadata), AIMessage(content="La soglia e' 2.000 €.")]
    )

    assert answer == "La soglia e' 2.000 €."
    assert len(seen) == 2


def test_an_answer_that_never_comes_is_said_instead_of_leaving_silence():
    answer, _ = _report([AIMessage(content=""), AIMessage(content="")])

    assert answer == report.UNFINISHED_ANSWER


def test_the_turn_has_room_for_reasoning_and_the_answer():
    assert profile_for(LlmTask.CHAT_TURN).max_output_tokens >= 16_000


# --- le fonti sotto la risposta --------------------------------------------


def _claim(voice: str, statement: str) -> dict:
    return {
        "statement": statement, "source_name": f"Intervista {voice}", "attributed_to": voice,
        "quote": statement, "quote_verified": True,
    }


def test_only_the_claims_the_answer_uses_are_printed_under_it():
    ledger = provenance.build_ledger(
        [
            _claim("Sara Conti", "L'ordine viene emesso nel gestionale dopo l'approvazione."),
            _claim("Elena Riva", "La vecchia soglia di firma era 1.500 euro."),
        ]
    )

    section = provenance.render_answer_sources(
        "L'ordine viene emesso nel gestionale dopo l'approvazione.", ledger
    )

    assert section.startswith(provenance.ANSWER_SOURCES_MARKER)
    assert "Sara Conti" in section
    assert "1.500" not in section
    assert provenance.render_answer_sources("Buongiorno.", ledger) == ""


def test_every_voice_the_answer_uses_gets_a_place_among_the_sources():
    """Chi parla di piu' riempiva la sezione e le altre voci sparivano."""
    topics = ["magazzino", "fattura", "ordine", "catalogo", "fornitore", "centro", "budget", "reparto", "modulo"]
    ledger = provenance.build_ledger(
        [_claim("Elena Riva", f"Elena controlla {topic} ogni mattina.") for topic in topics]
        + [_claim("Sara Conti", "Il ricambio urgente resta fermo.")]
    )
    answer = " ".join(entry.claim.statement for entry in ledger)

    section = provenance.render_answer_sources(answer, ledger)

    assert "**Sara Conti**" in section
    assert section.count("\n- ") == provenance.ANSWER_SOURCES_LIMIT


def test_a_colleague_described_through_someone_is_not_named_by_that_name():
    ledger = provenance.build_ledger(
        [
            _claim("Elena Riva", "La coda e' sulle approvazioni."),
            _claim("Collega di Elena, posizione riportata da Elena Riva", "La coda e' sui fornitori."),
        ]
    )

    assert not provenance.audit_answer("L'intervista con Elena Riva e' fra le fonti: concordano i tempi.", ledger)


# --- cio' che e' nuovo -----------------------------------------------------

THRESHOLD = [
    _claim("Elena Riva", "La finanza interviene oltre 1.500 euro."),
    _claim("Marco Bellini", "Dal primo settembre la finanza approva da 1.000 euro."),
]
MARCO_REGISTERED = [
    {"title": "Intervista Marco Bellini", "kind": "interview", "speakers": ["Marco Bellini"], "status": "registered"}
]


def test_what_just_arrived_is_shown_apart_from_what_was_known():
    _, seen = _report(
        [AIMessage(content="Fatto.")],
        evidence_ledger={**SNAPSHOT, "claims": THRESHOLD},
        message_evidence=MARCO_REGISTERED,
    )

    before, after = seen[0][1].content.split("COSA DICE LA FONTE ARRIVATA ADESSO")
    assert "1.500 euro" in before and "1.000 euro" not in before.split("COSA SI SAPEVA PRIMA")[1]
    assert "1.000 euro" in after


def test_the_answer_waits_for_the_claims_of_the_new_source(monkeypatch: pytest.MonkeyPatch):
    loads = iter([SNAPSHOT, SNAPSHOT, {**SNAPSHOT, "claims": THRESHOLD}])
    monkeypatch.setattr(report, "load_evidence_ledger", lambda *a, **k: next(loads))
    monkeypatch.setattr(report.time, "sleep", lambda _: None)

    _, seen = _report(
        [AIMessage(content="Fatto.")], project_id="p", process_id="q", message_evidence=MARCO_REGISTERED
    )

    assert "1.000 euro" in seen[0][1].content


def test_the_wait_for_the_claims_has_an_end(monkeypatch: pytest.MonkeyPatch):
    naps: list[float] = []
    monkeypatch.setattr(report, "load_evidence_ledger", lambda *a, **k: SNAPSHOT)
    monkeypatch.setattr(report.time, "sleep", naps.append)

    answer, _ = _report(
        [AIMessage(content="Fatto.")], project_id="p", process_id="q", message_evidence=MARCO_REGISTERED
    )

    assert answer == "Fatto."
    assert sum(naps) == report.CLAIMS_WAIT_SECONDS


def test_a_correction_that_drops_the_rest_of_the_answer_is_not_delivered():
    draft = (
        "Elena Riva e Marco Bellini concordano sulla ricerca del fornitore. "
        "Il delegato approva ogni richiesta. Il magazzino registra la ricezione della merce."
    )
    answer, _ = _report(
        [AIMessage(content=draft), AIMessage(content="La soglia e' una.")],
        evidence_ledger={**SNAPSHOT, "claims": THRESHOLD},
    )

    assert answer.startswith(draft)
    assert "Precisazione sull'attribuzione" in answer


def test_a_fact_told_in_chat_does_not_make_the_answer_wait(monkeypatch: pytest.MonkeyPatch):
    naps: list[float] = []
    monkeypatch.setattr(report, "load_evidence_ledger", lambda *a, **k: SNAPSHOT)
    monkeypatch.setattr(report.time, "sleep", naps.append)

    _report(
        [AIMessage(content="Fatto.")],
        project_id="p", process_id="q",
        message_evidence=[{**MARCO_REGISTERED[0], "kind": "statement"}],
    )

    assert naps == []


# --- le affermazioni salvate non si riscrivono -----------------------------


def _save(monkeypatch: pytest.MonkeyPatch, result: dict) -> dict:
    monkeypatch.setattr(evidence_tools_module.stored_process_evidence, "func", lambda **_: f"x\n{json.dumps(result)}")
    monkeypatch.setattr(evidence_tools_module, "_stored_source_text", lambda *_: MARCO)
    call = {
        "type": "tool_call",
        "id": "c1",
        "name": "manage_process_evidence",
        "args": {"operation": "save_interview", "project_id": "p", "process_id": "q", "title": "Marco"},
    }
    return evidence_tools_module.manage_process_evidence.invoke(call).update


def test_saved_claims_reach_the_turn_without_being_extracted_again(monkeypatch: pytest.MonkeyPatch):
    claims = [
        {"claim": "Controlla il centro di costo", "quote": "controllo il centro di costo", "source_name": "Marco"},
        {"claim": "Riformulata", "quote": "parole che non ha detto", "source_name": "Marco"},
    ]
    update = _save(monkeypatch, {"status": "saved", "payload": {"title": "Marco", "claims": claims}})

    first, second = update["process_claims"]
    assert (first["quote"], first["quote_verified"]) == ("Controllo il centro di costo", True)
    assert second["quote_verified"] is False
    assert not report._claims_on_the_way(
        {"message_evidence": [{"title": "Marco", "kind": "interview", "status": "registered"}], **update},
        {"claims": []},
    )


@pytest.mark.parametrize("status", ["blocked", "saved"])
def test_a_result_without_saved_claims_adds_nothing(monkeypatch: pytest.MonkeyPatch, status: str):
    claims = [{"claim": "x"}] if status == "blocked" else []

    update = _save(monkeypatch, {"status": status, "payload": {"title": "Marco", "claims": claims}})

    assert "process_claims" not in update
    assert update["messages"][0].tool_call_id == "c1"
