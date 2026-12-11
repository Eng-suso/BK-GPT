"""H1.4: le skill le sceglie il router dello scope, non una chiamata in piu'.

Prima di ogni turno girava un classificatore (una chiamata al modello) solo per
scegliere fra sette skill procedurali; poi il router dello scope ne faceva
un'altra per decidere la rotta. Ora il router fa tutte e due le cose nella
chiamata che fa gia', e il runtime tiene solo cio' che esiste nel registro.
"""

from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage

from backend.graphs.routing_contracts import (
    ProcessRoutingDecision,
    resolve_routing_decision,
    selected_skills_state,
    skill_menu_block,
)
from backend.memory.procedural.skill_loader import MAX_SKILLS_PER_TURN, load_skill_registry


def test_the_router_is_offered_every_skill_of_the_registry():
    menu = skill_menu_block()

    for skill in load_skill_registry():
        assert skill.name in menu
    assert "skills" in menu and str(MAX_SKILLS_PER_TURN) in menu


def test_the_runtime_keeps_only_skills_that_exist_and_no_more_than_the_cap():
    names = [skill.name for skill in load_skill_registry()]
    decision = ProcessRoutingDecision(skills=["inventata", *names])

    state = selected_skills_state(decision)

    assert "inventata" not in state["active_skill_names"]
    assert state["active_skill_names"] == names[:MAX_SKILLS_PER_TURN]
    assert all(f"{name}" in state["active_skill_context"] for name in state["active_skill_names"])


def test_no_skill_means_no_skill_context():
    assert selected_skills_state(ProcessRoutingDecision()) == {
        "active_skill_names": [],
        "active_skill_context": "",
    }


def test_the_router_call_carries_the_skill_menu_after_the_request():
    # Il menu sta in coda, dopo la richiesta: la testa del prompt del router
    # resta quella di sempre per la cache.
    seen: list = []

    class _Router:
        def with_structured_output(self, *_args, **_kwargs):
            return self

        def invoke(self, messages, config=None):
            seen.extend(messages)
            return ProcessRoutingDecision(route="direct", skills=["process_discovery"])

        def stream(self, messages, config=None, **_kwargs):
            seen.extend(messages)
            yield ProcessRoutingDecision(route="direct", skills=["process_discovery"])

    try:
        resolve_routing_decision(
            owner="process",
            llm=_Router(),
            model=ProcessRoutingDecision,
            messages=[SystemMessage(content="router"), HumanMessage(content="chi approva?")],
            config={},
            invalid_factory=lambda reason: ProcessRoutingDecision(reason=reason),
            state={"chat_mode": "agent"},
        )
    except Exception:  # noqa: BLE001 - qui conta il prompt, non l'autorizzazione
        pass

    assert seen, "il router non e' stato chiamato"
    assert isinstance(seen[-1], SystemMessage) and "process_discovery" in seen[-1].content
    assert seen[0].content == "router"


def test_a_new_turn_does_not_inherit_the_skills_of_the_last_one(monkeypatch):
    from backend.agent import TURN_CONTEXT_NODE, build_agent
    from backend.settings import settings

    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    graph = build_agent("gpt-5.6-luna")
    node = graph.builder.nodes[TURN_CONTEXT_NODE].runnable

    result = node.invoke({
        "messages": [HumanMessage(content="ciao")],
        "active_skill_names": ["process_modeling"],
        "active_skill_context": "skill del turno prima",
    })

    assert result["active_skill_names"] == [] and result["active_skill_context"] == ""
