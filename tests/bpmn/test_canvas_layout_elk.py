"""ELK runs inside the Python process (elkjs in an embedded V8, no Node)."""

from backend.bpmn.canvas_layout.elk import ELK_BUNDLE, layout


def test_elk_lays_out_a_fork_inside_python():
    graph = layout(
        {
            "id": "root",
            "layoutOptions": {"elk.algorithm": "layered", "elk.direction": "RIGHT", "elk.edgeRouting": "ORTHOGONAL"},
            "children": [{"id": node, "width": 100, "height": 60} for node in ("a", "b", "c")],
            "edges": [
                {"id": "ab", "sources": ["a"], "targets": ["b"]},
                {"id": "ac", "sources": ["a"], "targets": ["c"]},
            ],
        }
    )

    x = {child["id"]: child["x"] for child in graph["children"]}
    assert x["a"] < x["b"] == x["c"]
    assert all(edge["sections"] for edge in graph["edges"])


def test_the_vendored_bundle_is_elkjs_with_its_licence():
    assert ELK_BUNDLE.exists()
    assert (ELK_BUNDLE.parent / "LICENSE.md").read_text(encoding="utf-8").lstrip("# ").startswith("Eclipse Public License")
