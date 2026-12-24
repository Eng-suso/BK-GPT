"""La chat risponde alla persona, tenendo conto della modalita' scelta.

Caso segnalato da Sohayb (2026-12-23): in Scopri, a "ti carico le interviste che
ho fatto" la risposta era un verbale su un processo vuoto ("non risultano
informazioni", "non risultano contraddizioni").
"""

from __future__ import annotations

import pytest

from backend.agents.primary_scope import build_turn_context_prompt
from backend.graphs.process.graph import PROCESS_ROUTER_PROMPT_TEMPLATE
from backend.graphs.process.report import PROCESS_REPORT_PROMPT, build_process_report
from backend.graphs.routing_contracts import POSTURE_GUIDE, POSTURE_WORK
from backend.schemas.chat import POSTURES_BY_SCOPE


def test_every_mode_of_the_chats_says_how_it_works():
    offered = {name for names in POSTURES_BY_SCOPE.values() for name in names}

    assert offered == set(POSTURE_WORK) == set(POSTURE_GUIDE)


@pytest.mark.parametrize("state", [{"posture": "deliver"}, {"posture": "auto", "detected_posture": "deliver"}])
def test_the_turn_prompt_puts_the_message_before_the_mode(state):
    prompt = build_turn_context_prompt(state)

    assert POSTURE_WORK["deliver"] in prompt
    assert "viene prima della modalita'" in prompt


def test_the_report_has_no_fixed_sections_on_an_empty_process():
    assert "non scrivere un rapporto sul vuoto" in PROCESS_REPORT_PROMPT
    assert "Struttura la risposta cosi'" not in PROCESS_REPORT_PROMPT
    assert "only announces or hands over material" in PROCESS_ROUTER_PROMPT_TEMPLATE


def test_the_report_writer_knows_the_mode(monkeypatch):
    from langchain_core.messages import AIMessage, HumanMessage

    seen: list = []

    class _Llm:
        def invoke(self, messages, config=None):
            seen.extend(messages)
            return AIMessage(content="Perfetto, caricale pure qui.")

    build_process_report(_Llm())(
        {
            "messages": [HumanMessage(content="ti carico le interviste che ho fatto")],
            "posture": "discover",
            "specialist_findings": [{"owner": "evidence", "finding": "nessuna fonte"}],
        },
        {},
    )

    assert POSTURE_WORK["discover"] in seen[1].content
