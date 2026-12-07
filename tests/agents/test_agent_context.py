from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from backend.agent import recent_context_messages


def test_recent_context_messages_drops_orphan_tool_messages():
    messages = [
        HumanMessage(content="prima richiesta"),
        ToolMessage(content="orphan tool result", tool_call_id="call_missing"),
        HumanMessage(content="nuova richiesta"),
    ]

    result = recent_context_messages(messages)

    assert [message.type for message in result] == ["human", "human"]
    assert all(getattr(message, "tool_call_id", None) != "call_missing" for message in result)


def test_recent_context_messages_keeps_valid_tool_call_group():
    messages = [
        HumanMessage(content="dammi overview"),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "call_1",
                    "name": "get_workspace_overview",
                    "args": {},
                }
            ],
        ),
        ToolMessage(content="Workspace overview {}", tool_call_id="call_1"),
    ]

    result = recent_context_messages(messages)

    assert [message.type for message in result] == ["human", "ai", "tool"]
    assert result[-1].tool_call_id == "call_1"


def test_recent_context_messages_does_not_cut_into_tool_group():
    messages = [
        HumanMessage(content=f"old {index}")
        for index in range(10)
    ]
    messages.extend(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_1",
                        "name": "get_workspace_overview",
                        "args": {},
                    }
                ],
            ),
            ToolMessage(content="Workspace overview {}", tool_call_id="call_1"),
        ]
    )

    result = recent_context_messages(messages, limit=1)

    # Il gruppo resta intero, preceduto dall'ultima richiesta dell'utente; i
    # turni precedenti stanno nella loro finestra di `limit` messaggi.
    assert [message.type for message in result] == ["human", "human", "ai", "tool"]
    assert [message.content for message in result[:2]] == ["old 8", "old 9"]


def _tool_round(round_index: int) -> list:
    call_ids = [f"call_{round_index}_a", f"call_{round_index}_b"]
    return [
        AIMessage(
            content="",
            tool_calls=[{"id": call_id, "name": "get_workspace_overview", "args": {}} for call_id in call_ids],
        ),
        *(ToolMessage(content="Workspace overview {}", tool_call_id=call_id) for call_id in call_ids),
    ]


def test_recent_context_messages_keeps_the_request_after_many_tool_rounds():
    # Tre giri da due tool riempiono la finestra: la richiesta del turno non
    # deve uscire dal prompt, o l'agente prosegue senza sapere cosa gli e'
    # stato chiesto.
    messages = [HumanMessage(content="turno vecchio"), AIMessage(content="risposta vecchia")]
    messages.append(HumanMessage(content="richiesta del turno"))
    for round_index in range(4):
        messages.extend(_tool_round(round_index))

    result = recent_context_messages(messages)

    # H0.4: il turno in corso entra intero e i turni precedenti restano nella
    # loro finestra, che non si accorcia quando il turno si allunga.
    assert result[2].content == "richiesta del turno"
    assert [message.content for message in result[:2]] == ["turno vecchio", "risposta vecchia"]
    assert [message.type for message in result[-3:]] == ["ai", "tool", "tool"]


def test_recent_context_messages_keeps_the_request_beyond_the_scan_window():
    messages = [HumanMessage(content="richiesta del turno")]
    for round_index in range(10):
        messages.extend(_tool_round(round_index))

    result = recent_context_messages(messages)

    assert result[0].content == "richiesta del turno"
    assert result[1].type == "ai"


def test_the_current_turn_stays_whole_after_many_tool_rounds():
    # H0.4: dopo molti giri l'agente vede ancora i risultati del primo giro.
    messages = [HumanMessage(content="richiesta del turno")]
    for round_index in range(10):
        messages.extend(_tool_round(round_index))

    result = recent_context_messages(messages)

    assert len(result) == 31
    assert result[1].tool_calls[0]["id"] == "call_0_a"


def test_each_step_extends_the_previous_prompt():
    # Dentro il turno la storia si appende soltanto: il prompt di un passo e'
    # il prefisso del passo successivo, cosi' la cache del provider lavora.
    messages = [HumanMessage(content="vecchio"), AIMessage(content="ok"), HumanMessage(content="richiesta")]
    previous = recent_context_messages(messages)
    for round_index in range(6):
        messages.extend(_tool_round(round_index))
        current = recent_context_messages(messages)
        assert current[: len(previous)] == previous
        previous = current


def test_earlier_turns_keep_their_own_window():
    messages = [HumanMessage(content=f"vecchio {index}") for index in range(5)]
    messages.append(HumanMessage(content="richiesta"))

    result = recent_context_messages(messages, limit=2)

    assert [message.content for message in result] == ["vecchio 3", "vecchio 4", "richiesta"]


def test_an_oversized_turn_folds_its_oldest_rounds(monkeypatch):
    from backend.settings import settings

    monkeypatch.setattr(settings, "agent_turn_history_max_tokens", 2_000)
    messages = [HumanMessage(content="richiesta del turno")]
    for round_index in range(6):
        call_id = f"call_{round_index}"
        messages.extend(
            [
                AIMessage(
                    content="",
                    tool_calls=[{"id": call_id, "name": "patch_bpmn", "args": {"xml": "x " * 400}}],
                ),
                ToolMessage(content="ok", tool_call_id=call_id),
            ]
        )

    result = recent_context_messages(messages)

    assert result[0].content == "richiesta del turno"
    assert "tolti dal prompt" in result[1].content and "patch_bpmn" in result[1].content
    assert not getattr(result[1], "tool_calls", None)
    # L'ultimo giro c'e' sempre, intero.
    assert result[-2].tool_calls[0]["id"] == "call_5"
    assert result[-1].tool_call_id == "call_5"
    # Ogni chiamata rimasta ha la sua risposta.
    kept_calls = {call["id"] for message in result for call in (getattr(message, "tool_calls", None) or [])}
    kept_results = {message.tool_call_id for message in result if message.type == "tool"}
    assert kept_calls == kept_results


def test_a_turn_under_the_ceiling_is_untouched():
    messages = [HumanMessage(content="richiesta")]
    for round_index in range(3):
        messages.extend(_tool_round(round_index))

    result = recent_context_messages(messages)

    assert result == messages


def _turn_state(**turn) -> dict:
    # Lo stesso processo in due turni diversi: cambia solo cio' che il turno decide.
    return {
        "messages": [HumanMessage(content="richiesta")],
        "scope_type": "process",
        "scope_key": "process:p1",
        "project_id": "pr1",
        "process_id": "p1",
        "process_name": "Ciclo passivo",
        **turn,
    }


def test_two_turns_on_the_same_scope_share_rules_and_scope_as_prefix():
    # H0.4b: con il modello di produzione i messaggi di sistema in testa fanno
    # un blocco solo per la cache, e una parola diversa lo fa ripagare tutto.
    # Classificazione, postura, skill e azione in attesa cambiano a ogni turno:
    # stanno dopo la conversazione, e la testa resta identica.
    from langchain_core.messages import SystemMessage

    from backend.agent import build_context_messages

    first = build_context_messages(_turn_state(
        consultant_context_category="process_knowledge",
        consultant_context_reason="chiede delle fonti",
        detected_posture="discover",
        active_skill_context="skill alfa",
    ))
    second = build_context_messages(_turn_state(
        consultant_context_category="analysis",
        consultant_context_reason="vuole sapere chi approva",
        detected_posture="prepare",
        active_skill_context="skill beta",
        pending_action={"action": "workspace_write", "preview": "rinomina il processo"},
        running_summary="prima si era parlato delle fonti",
    ))

    def head(prompt):
        return [m.content for m in prompt[: next(i for i, m in enumerate(prompt) if not isinstance(m, SystemMessage))]]

    assert head(first) == head(second) and len(head(first)) == 2
    assert "process_name: Ciclo passivo" in head(first)[1]
    assert "postura" not in head(first)[1]
    tail = "\n".join(m.content for m in second[3:])
    assert "postura: prepare" in tail and "AZIONE IN ATTESA" in tail and "skill beta" in tail
    assert "prima si era parlato delle fonti" in tail


def test_the_classification_carries_decisions_not_the_classifier_prose():
    from backend.memory.consultant_context_classifier import format_classification_context

    text = format_classification_context(_turn_state(
        consultant_context_category="process_knowledge",
        consultant_context_reason="chiede delle fonti",
        consultant_context_confidence=0.81,
        skill_selection_reason="perche' si",
    ))

    assert "process_knowledge" in text
    assert "chiede delle fonti" not in text and "0.81" not in text and "perche' si" not in text


def test_the_turn_context_follows_the_request_and_precedes_the_turn_steps():
    # Si paga una volta per turno: i passi del turno lo trovano nel prefisso.
    from langchain_core.messages import SystemMessage

    from backend.agent import build_context_messages

    state = _turn_state(detected_posture="discover")
    state["messages"] = [HumanMessage(content="vecchio"), AIMessage(content="ok"), HumanMessage(content="richiesta"), *_tool_round(0)]

    prompt = build_context_messages(state)

    kinds = [type(m).__name__ for m in prompt]
    request = next(i for i, m in enumerate(prompt) if getattr(m, "content", None) == "richiesta")
    assert isinstance(prompt[request + 1], SystemMessage) and "postura: discover" in prompt[request + 1].content
    assert kinds[request + 2 :] == ["AIMessage", "ToolMessage", "ToolMessage"]
