from backend.graphs.common import build_tool_chat_subgraph
from backend.graphs.consulting.skill_context import tool_prompt_block
from backend.graphs.canvas_edit.state import CanvasState
from backend.graphs.canvas_edit.subgraphs.patch_edit.tools import PATCH_EDIT_TOOL_POLICY, patch_edit_tools


PATCH_EDIT_SUBGRAPH_CONTRACT = """
Canvas Patch/Edit subgraph contract.

{tool_policy}

Treat effective_bpmn_xml as the live source of truth. If the user references an
element by label, read the compact map first; inspect details only when needed.
Keep changes local and validate
after mutation when possible. If the request requires remodelling a significant
process section, explain that Construction must own it instead of replacing XML.
For delete requests, act deterministically on the mapped BPMN model: use
operation="clear_canvas" for "all/everything/empty the canvas" requests, and use the exact
mapped BPMN element id for a single named element. Do not ask for confirmation
after the user has explicitly asked to delete; ask only if the target is missing
or ambiguous in the mapped model.

Answer in business language for a non-technical process owner. Say passaggio,
ruolo responsabile, collegamento, punto da verificare. Do not expose XML, ids,
sourceRef, targetRef, node, gateway or sequenceFlow unless explicitly requested.

{tool_prompts}
""".format(
    tool_policy=PATCH_EDIT_TOOL_POLICY,
    tool_prompts=tool_prompt_block(patch_edit_tools),
).strip()


def build_patch_edit_subgraph(llm_with_tools, build_context_messages):
    """
    Build the tool-enabled subgraph for localized canvas patch and edit operations.
    
    The subgraph uses ``CanvasState`` and enforces the patch-edit contract, including
    live BPMN inspection, local mutations, validation when available, deterministic
    deletion handling, and delegation of major remodelling.
    
    Args:
        llm_with_tools: Language model configured with the patch-edit tools.
        build_context_messages: Callable that builds the context messages supplied
            to the subgraph.
    
    Returns:
        The configured patch-edit tool chat subgraph.
    
    This function configures the subgraph but does not persist canvas changes.
    """
    return build_tool_chat_subgraph(
        state_schema=CanvasState,
        tools=patch_edit_tools,
        llm_with_tools=llm_with_tools,
        build_context_messages=build_context_messages,
        subgraph_contract=PATCH_EDIT_SUBGRAPH_CONTRACT,
        agent_node_name="canvas_patch_edit_agent",
        tool_node_name="canvas_patch_edit_tools",
    )
