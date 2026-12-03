"""La regola degli schemi vale in ogni chat e non sporca il contatore di lingua."""

from backend.agents.primary_scope import build_scope_system_prompt
from backend.agents.product_language import internal_language_leaks
from backend.agents.visual_output import VISUAL_OUTPUT_CONTRACT, without_diagram_syntax

ANSWER_WITH_GROUPS = """Ecco come si sceglie:

```mermaid
flowchart TD
  subgraph scelta["Scelta"]
    gap["Gap di risorse"] --> interne{"Risorse interne simili?"}
  end
```

La lettura: si parte dal gap."""


def test_every_scope_carries_the_visual_output_contract():
    for scope_type in ("consultant", "project", "process", "canvas"):
        prompt = build_scope_system_prompt({"scope_type": scope_type, "project_id": "p-1"})
        assert VISUAL_OUTPUT_CONTRACT in prompt


def test_the_contract_names_the_format_and_when_not_to_draw():
    assert "```mermaid" in VISUAL_OUTPUT_CONTRACT
    assert "Non disegnare" in VISUAL_OUTPUT_CONTRACT
    assert "canvas BPMN" in VISUAL_OUTPUT_CONTRACT


def test_diagram_keywords_are_not_internal_jargon():
    assert internal_language_leaks(ANSWER_WITH_GROUPS) == []


def test_labels_inside_a_diagram_are_still_prose():
    leaky = "```mermaid\nflowchart LR\n  a[\"Chiamata al tool\"] --> b\n```"
    assert internal_language_leaks(leaky) == ["internal_machinery"]


def test_subgraph_outside_a_diagram_still_counts():
    assert internal_language_leaks("Ho lanciato il subgraph di modeling") == ["internal_machinery"]
    assert without_diagram_syntax("Nessuno schema") == "Nessuno schema"


def test_the_compact_canvas_patch_turn_stays_minimal():
    prompt = build_scope_system_prompt(
        {"scope_type": "canvas", "chat_mode": "edit", "project_id": "p-1"}, compact_canvas_patch=True
    )
    assert VISUAL_OUTPUT_CONTRACT not in prompt
