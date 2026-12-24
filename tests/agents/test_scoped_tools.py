"""H0.2: lo scope delle chiamate a tool lo decide il thread, non il modello."""

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool

from langgraph.graph import START, END, MessagesState, StateGraph

from backend.graphs.scoped_tools import build_scoped_tool_node, scope_refusal

PROJECT_STATE = {"scope_type": "project", "project_id": "p-1"}
CANVAS_STATE = {"scope_type": "canvas", "project_id": "p-1", "process_id": "pr-1", "bpmn_model_id": "m-1"}


def _call(args: dict, name: str = "read_project", call_id: str = "c1") -> dict:
    return {"name": name, "args": args, "id": call_id, "type": "tool_call"}


def test_same_project_is_allowed():
    assert scope_refusal(PROJECT_STATE, _call({"project_id": "p-1"})) is None


def test_other_project_is_refused():
    reason = scope_refusal(PROJECT_STATE, _call({"project_id": "p-2"}))

    assert reason is not None
    assert "p-2" in reason and "p-1" in reason


def test_ids_are_compared_without_spaces():
    assert scope_refusal(PROJECT_STATE, _call({"project_id": " p-1 "})) is None


def test_canvas_binds_process_and_model():
    assert scope_refusal(CANVAS_STATE, _call({"process_id": "pr-9"})) is not None
    assert scope_refusal(CANVAS_STATE, _call({"bpmn_model_id": "m-9"})) is not None
    assert scope_refusal(CANVAS_STATE, _call({"bpmn_model_id": "m-1", "process_id": "pr-1"})) is None


OWNERS = {
    ("process_id", "pr-1"): {"project_id": "p-1", "process_id": "pr-1"},
    ("process_id", "pr-x"): {"project_id": "p-2", "process_id": "pr-x"},
    ("bpmn_model_id", "m-1"): {"project_id": "p-1", "process_id": "pr-1"},
    ("bpmn_model_id", "m-x"): {"project_id": "p-2", "process_id": "pr-x"},
    ("bpmn_model_id", "m-2"): {"project_id": "p-1", "process_id": "pr-2"},
}


def _owners(key, row_id):
    return OWNERS.get((key, row_id))


def test_project_scope_allows_its_own_processes_and_models():
    assert scope_refusal(PROJECT_STATE, _call({"process_id": "pr-1"}), owners=_owners) is None
    assert scope_refusal(PROJECT_STATE, _call({"bpmn_model_id": "m-2"}), owners=_owners) is None


def test_project_scope_refuses_processes_and_models_of_other_projects():
    assert "non appartiene" in scope_refusal(PROJECT_STATE, _call({"process_id": "pr-x"}), owners=_owners)
    assert "non appartiene" in scope_refusal(PROJECT_STATE, _call({"bpmn_model_id": "m-x"}), owners=_owners)


def test_unknown_ids_cannot_be_proven_in_scope():
    assert scope_refusal(PROJECT_STATE, _call({"process_id": "di-un-altro-tenant"}), owners=_owners) is not None


def test_process_scope_refuses_a_model_of_another_process():
    state = {"scope_type": "process", "project_id": "p-1", "process_id": "pr-1"}

    assert scope_refusal(state, _call({"bpmn_model_id": "m-1"}), owners=_owners) is None
    assert scope_refusal(state, _call({"bpmn_model_id": "m-2"}), owners=_owners) is not None


def test_lists_of_ids_are_checked_one_by_one():
    call = _call({"affected_process_ids": ["pr-1", "pr-x"]})

    assert scope_refusal(PROJECT_STATE, call, owners=_owners) is not None


def test_an_unreadable_owner_is_refused():
    def broken(key, row_id):
        raise RuntimeError("database giu'")

    assert scope_refusal(PROJECT_STATE, _call({"process_id": "pr-1"}), owners=broken) is not None


def test_missing_bound_id_fails_closed():
    state = {"scope_type": "process", "project_id": "p-1"}

    assert scope_refusal(state, _call({"process_id": "pr-1"})) is not None


def test_consultant_scope_is_not_bound_here():
    assert scope_refusal({"scope_type": "consultant"}, _call({"project_id": "p-2"})) is None


def test_calls_without_scope_args_pass():
    assert scope_refusal(CANVAS_STATE, _call({"query": "x"})) is None


executed: list[str] = []


@tool
def read_project(project_id: str) -> str:
    """Legge un progetto."""
    executed.append(project_id)
    return f"progetto {project_id}"


class _State(MessagesState):
    scope_type: str
    project_id: str


def _run(calls: list[dict]) -> dict:
    """Il nodo dentro un grafo vero, come gira nei sottografi."""
    workflow = StateGraph(_State)
    workflow.add_node("tools", build_scoped_tool_node([read_project]))
    workflow.add_edge(START, "tools")
    workflow.add_edge("tools", END)
    result = workflow.compile().invoke(_state(calls))
    return {"messages": result["messages"][2:]}


def _state(calls: list[dict]) -> dict:
    return {
        **PROJECT_STATE,
        "messages": [HumanMessage(content="leggi"), AIMessage(content="", tool_calls=calls)],
    }


def test_node_refuses_out_of_scope_and_runs_the_rest():
    executed.clear()
    result = _run([_call({"project_id": "p-1"}, call_id="ok"), _call({"project_id": "p-2"}, call_id="ko")])

    by_id = {message.tool_call_id: message for message in result["messages"]}
    assert executed == ["p-1"]
    assert by_id["ok"].content == "progetto p-1"
    assert isinstance(by_id["ko"], ToolMessage)
    assert by_id["ko"].status == "error"
    assert "rifiutata dal runtime" in by_id["ko"].content


def test_node_with_only_refused_calls_runs_nothing():
    executed.clear()
    result = _run([_call({"project_id": "p-2"})])

    assert executed == []
    assert [message.tool_call_id for message in result["messages"]] == ["c1"]


def test_node_in_scope_behaves_like_tool_node():
    executed.clear()
    result = _run([_call({"project_id": "p-1"})])

    assert executed == ["p-1"]
    assert result["messages"][0].content == "progetto p-1"


def test_refusal_is_added_to_command_results():
    from typing import Annotated

    from langchain_core.tools import InjectedToolCallId
    from langgraph.types import Command

    @tool
    def save_note(project_id: str, tool_call_id: Annotated[str, InjectedToolCallId] = "") -> Command:
        """Salva una nota e aggiorna lo stato."""
        return Command(update={"messages": [ToolMessage(content="salvata", tool_call_id=tool_call_id)]})

    workflow = StateGraph(_State)
    workflow.add_node("tools", build_scoped_tool_node([save_note]))
    workflow.add_edge(START, "tools")
    workflow.add_edge("tools", END)
    calls = [_call({"project_id": "p-1"}, name="save_note", call_id="ok"), _call({"project_id": "p-2"}, name="save_note", call_id="ko")]

    result = workflow.compile().invoke(_state(calls))

    by_id = {message.tool_call_id: message.content for message in result["messages"][2:]}
    assert by_id["ok"] == "salvata"
    assert "rifiutata dal runtime" in by_id["ko"]


def test_owners_reads_the_real_workspace():
    import uuid

    from backend import workspace_database
    from backend.graphs.scoped_tools import _owners

    client = workspace_database.create_client(name=f"Cliente {uuid.uuid4().hex[:6]}")
    project = workspace_database.create_project(client_id=client["id"], name="Progetto scope")
    process = workspace_database.create_process(project_id=project["id"], name="Processo scope")

    assert _owners("process_id", process["id"]) == {
        "project_id": project["id"],
        "process_id": process["id"],
        # Il modello del processo: la delega lo passa ai tool della simulazione.
        "bpmn_model_id": process["bpmn_model_id"],
    }
    assert _owners("bpmn_model_id", process["bpmn_model_id"])["process_id"] == process["id"]
    assert _owners("process_id", "non-esiste") is None
    assert _owners("bpmn_model_id", "non-esiste") is None


# --- Argomenti che il controllo non deve lasciar passare -------------------------


def test_malformed_args_fail_closed_in_a_bound_scope():
    call = {
        "name": "read_project",
        "args": '{"project_id": "p-2"}',
        "id": "c1",
        "type": "tool_call",
    }

    assert "oggetto" in scope_refusal(PROJECT_STATE, call)


def test_malformed_args_are_not_this_guards_business_in_the_consultant_scope():
    call = {"name": "search", "args": "testo", "id": "c1", "type": "tool_call"}

    assert scope_refusal({"scope_type": "consultant"}, call) is None


def test_nested_ids_are_checked():
    assert (
        scope_refusal(PROJECT_STATE, _call({"target": {"project_id": "p-2"}}))
        is not None
    )
    assert (
        scope_refusal(PROJECT_STATE, _call({"items": [{"project_id": "p-2"}]}))
        is not None
    )
    assert (
        scope_refusal(PROJECT_STATE, _call({"target": {"project_id": "p-1"}})) is None
    )


def test_nested_owned_ids_are_checked():
    call = _call({"changes": [{"process_id": "pr-1"}, {"process_id": "pr-x"}]})

    assert "non appartiene" in scope_refusal(PROJECT_STATE, call, owners=_owners)


def test_plural_names_with_a_single_id_are_checked():
    assert scope_refusal(PROJECT_STATE, _call({"project_ids": "p-2"})) is not None


# --- Id dello scope messi dal runtime (E1.1, decisione 2) ------------------------

from backend.graphs.scoped_tools import (
    RUNTIME_SCOPE_ID_NOTE,
    bind_scope_tools,
    with_scope_ids,
)  # noqa: E402

ACCEPTS_PROJECT = frozenset({"project_id", "query"})


def test_omitted_scope_id_is_filled_from_the_thread():
    call = with_scope_ids(PROJECT_STATE, _call({"query": "x"}), ACCEPTS_PROJECT)

    assert call["args"] == {"query": "x", "project_id": "p-1"}


def test_null_or_empty_scope_id_counts_as_omitted():
    assert (
        with_scope_ids(PROJECT_STATE, _call({"project_id": None}), ACCEPTS_PROJECT)[
            "args"
        ]["project_id"]
        == "p-1"
    )
    assert (
        with_scope_ids(PROJECT_STATE, _call({"project_id": " "}), ACCEPTS_PROJECT)[
            "args"
        ]["project_id"]
        == "p-1"
    )


@pytest.mark.parametrize("placeholder", ["omesso", "Omitted", " null "])
def test_a_placeholder_counts_as_omitted(placeholder: str):
    """Visto dal vivo: "omesso" scritto come id, e l'intervista non salvata."""
    call = with_scope_ids(PROJECT_STATE, _call({"project_id": placeholder}), ACCEPTS_PROJECT)

    assert call["args"]["project_id"] == "p-1"
    assert scope_refusal(PROJECT_STATE, call) is None


def test_a_word_that_only_resembles_a_placeholder_is_an_id():
    call = with_scope_ids(PROJECT_STATE, _call({"project_id": "omesso-2"}), ACCEPTS_PROJECT)

    assert scope_refusal(PROJECT_STATE, call) is not None


def test_a_written_scope_id_is_never_rewritten():
    call = with_scope_ids(PROJECT_STATE, _call({"project_id": "p-2"}), ACCEPTS_PROJECT)

    assert call["args"]["project_id"] == "p-2"
    assert scope_refusal(PROJECT_STATE, call) is not None


def test_ids_the_tool_does_not_accept_are_not_added():
    call = with_scope_ids(CANVAS_STATE, _call({"query": "x"}), ACCEPTS_PROJECT)

    assert call["args"] == {"query": "x", "project_id": "p-1"}


def test_unbound_scopes_fill_nothing():
    consultant = {"scope_type": "consultant", "project_id": "p-1"}

    assert with_scope_ids(consultant, _call({}), ACCEPTS_PROJECT)["args"] == {}


def test_a_scope_without_its_id_fills_nothing():
    state = {"scope_type": "project"}

    assert with_scope_ids(state, _call({}), ACCEPTS_PROJECT)["args"] == {}


class _Recorder:
    def __init__(self):
        self.tools = None

    def bind_tools(self, tools):
        self.tools = tools
        return self


def _spec(bound, name):
    return next(
        t for t in bound if isinstance(t, dict) and t["function"]["name"] == name
    )


def test_bound_scope_ids_become_optional_for_the_model():
    @tool
    def read_process(project_id: str, process_id: str, query: str) -> str:
        """Legge un processo."""
        return query

    bound = bind_scope_tools(_Recorder(), [read_process], "process").tools
    schema = _spec(bound, "read_process")["function"]["parameters"]

    assert schema["required"] == ["query"]
    assert RUNTIME_SCOPE_ID_NOTE in schema["properties"]["process_id"]["description"]
    assert RUNTIME_SCOPE_ID_NOTE in schema["properties"]["project_id"]["description"]


def test_owned_ids_stay_the_models_choice():
    @tool
    def read_process(project_id: str, process_id: str) -> str:
        """Legge un processo del progetto."""
        return process_id

    schema = _spec(
        bind_scope_tools(_Recorder(), [read_process], "project").tools, "read_process"
    )
    parameters = schema["function"]["parameters"]

    assert parameters["required"] == ["process_id"]
    assert RUNTIME_SCOPE_ID_NOTE not in parameters["properties"]["process_id"].get(
        "description", ""
    )


def test_tools_without_scope_ids_and_the_consultant_scope_are_bound_as_they_are():
    assert bind_scope_tools(_Recorder(), [read_project], "consultant").tools == [
        read_project
    ]

    @tool
    def search(query: str) -> str:
        """Cerca."""
        return query

    assert bind_scope_tools(_Recorder(), [search], "canvas").tools == [search]


def test_node_runs_an_omitted_scope_id_on_the_chats_own_scope():
    executed.clear()
    result = _run([_call({}, call_id="omesso")])

    assert executed == ["p-1"]
    assert result["messages"][0].content == "progetto p-1"
    assert result["messages"][0].tool_call_id == "omesso"


def test_node_fills_and_refuses_in_the_same_step():
    executed.clear()
    result = _run(
        [_call({}, call_id="omesso"), _call({"project_id": "p-2"}, call_id="ko")]
    )

    by_id = {message.tool_call_id: message for message in result["messages"]}
    assert executed == ["p-1"]
    assert by_id["omesso"].content == "progetto p-1"
    assert "rifiutata dal runtime" in by_id["ko"].content


def test_omitted_scope_id_reaches_a_command_tool():
    from typing import Annotated

    from langchain_core.tools import InjectedToolCallId
    from langgraph.types import Command

    saved: list[str] = []

    @tool
    def save_note(project_id: str, tool_call_id: Annotated[str, InjectedToolCallId] = "") -> Command:
        """Salva una nota e aggiorna lo stato."""
        saved.append(project_id)
        return Command(update={"messages": [ToolMessage(content="salvata", tool_call_id=tool_call_id)]})

    workflow = StateGraph(_State)
    workflow.add_node("tools", build_scoped_tool_node([save_note]))
    workflow.add_edge(START, "tools")
    workflow.add_edge("tools", END)

    result = workflow.compile().invoke(_state([_call({}, name="save_note", call_id="omesso")]))

    assert saved == ["p-1"]
    assert [message.content for message in result["messages"][2:]] == ["salvata"]
