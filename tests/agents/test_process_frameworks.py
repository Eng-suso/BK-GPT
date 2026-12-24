"""DeliR sa quali processi esistono: catalogo intero, ricerca utile, fonte sempre dichiarata."""

import pytest

from backend.graphs.consulting.tools import consultant_tools
from backend.graphs.project.tools import project_tools
from backend.toolsets import frameworks
from backend.toolsets.frameworks import look_up_process_framework


def ask(**kwargs) -> str:
    return look_up_process_framework.invoke(kwargs)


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


def test_without_a_question_it_lists_categories_and_other_frameworks():
    answer = ask()
    assert "13.0 Develop and Manage Business Capabilities" in answer
    assert "SCOR" in answer


@pytest.mark.parametrize("kwargs", [{}, {"code": "4.2"}, {"query": "invoice"}])
def test_the_licence_attribution_travels_with_every_answer(kwargs):
    assert "is an open standard developed by APQC" in ask(**kwargs)


def test_unknown_things_are_said_not_invented():
    assert "No PCF element" in ask(code="99.9")
    assert "Nothing in the PCF" in ask(query="zzzz")


@pytest.mark.parametrize("tools", [consultant_tools, project_tools], ids=["consulente", "progetto"])
def test_the_chats_that_choose_processes_can_use_it(tools):
    assert look_up_process_framework in tools
