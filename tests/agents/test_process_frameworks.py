"""DeliR sa quali processi esistono: catalogo intero, ricerca utile, da esperto e senza nominare il catalogo."""

import re

import pytest
from langchain_core.messages import AIMessageChunk, HumanMessage, SystemMessage

from backend.graphs.common import EXPERT_VOICE, build_tool_chat_subgraph
from backend.graphs.consulting.tools import consultant_tools
from backend.graphs.project.tools import project_tools
from backend.graphs.common import ConversationState
from backend.toolsets import frameworks
from backend.toolsets.frameworks import look_up_standard_processes


def ask(**kwargs) -> str:
    return look_up_standard_processes.invoke(kwargs)


def test_every_element_has_its_parent_and_its_own_number():
    known = frameworks._by_code()
    assert len(known) == 1995
    assert len({number for _name, number in known.values()}) == len(known)
    assert all(frameworks._parent(code) in known for code in known if frameworks._level(code) > 1)
    assert sum(frameworks._level(code) == 1 for code in known) == 13


@pytest.mark.parametrize(("query", "code"), [
    ("procure materials and services", "4.2"),
    ("process accounts payable", "9.6.1"),
    ("select suppliers", "4.2.3.1"),
])
def test_a_search_finds_the_standard_process(query, code):
    assert f"- {code} " in "\n".join(ask(query=query).splitlines()[:5])


def test_a_code_shows_where_it_sits_and_what_it_contains():
    answer = ask(code="4.2")
    assert "Inside: Deliver Products" in answer
    assert "4.2.3 Select suppliers and develop/maintain contracts" in answer
    assert ask(code="4") == ask(code="4.0")


def test_without_a_question_it_lists_the_categories():
    assert "13.0 Develop and Manage Business Capabilities" in ask()


@pytest.mark.parametrize("kwargs", [{}, {"code": "4.2"}, {"query": "invoice"}, {"code": "99.9"}, {"query": "zzzz"}])
def test_the_model_never_reads_the_name_of_the_catalogue(kwargs):
    read = f"{look_up_standard_processes.name} {look_up_standard_processes.description} {ask(**kwargs)}"
    assert not re.search(r"apqc|pcf|process classification framework", read, re.IGNORECASE)


def test_the_attribution_the_licence_asks_for_stays_with_the_catalogue():
    assert "is an open standard developed by APQC" in frameworks._catalogue()["attribution"]


def test_unknown_things_are_said_not_invented():
    assert "Nothing has code" in ask(code="99.9")
    assert "Nothing usual matches" in ask(query="zzzz")


@pytest.mark.parametrize("tools", [consultant_tools, project_tools], ids=["consulente", "progetto"])
def test_the_chats_that_choose_processes_can_use_it(tools):
    assert look_up_standard_processes in tools


def test_every_chat_is_told_to_speak_as_the_expert():
    heard = []

    class Model:
        def stream(self, messages, config=None):
            heard.extend(messages)
            yield AIMessageChunk(content="Di solito l'ordine segue l'approvazione.")

    agent = build_tool_chat_subgraph(
        ConversationState, [], Model(), lambda state: [SystemMessage(content="regole"), *state["messages"]],
        subgraph_contract="contratto",
    )
    agent.invoke({"messages": [HumanMessage(content="Come funziona di solito?")]})
    assert EXPERT_VOICE in heard[1].content
