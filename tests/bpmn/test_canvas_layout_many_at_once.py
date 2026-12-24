"""I conti fatti su molti segmenti e molte forme insieme danno lo stesso esito di quelli fatti uno alla volta."""
from __future__ import annotations

import random

from backend.bpmn.canvas_layout.geometry import Box
from backend.bpmn.canvas_layout.labels import _hit, _widened
from backend.bpmn.canvas_layout.router import (
    _blocked,
    _cross,
    _edges,
    _overlap,
    meetings,
    segment_hits_box,
    segments_of,
)


def _segments(rng: random.Random, count: int) -> list[list[tuple[float, float]]]:
    """Segmenti orizzontali, verticali e di lunghezza zero, su poche coordinate: cosi' si toccano spesso."""
    found = []
    for _ in range(count):
        x, y, other = rng.randrange(8) * 5, rng.randrange(8) * 5, rng.randrange(8) * 5
        found.append([(x, y), (other, y) if rng.random() < 0.5 else (x, other)])
    return found


def _boxes(rng: random.Random, count: int) -> list[Box]:
    return [Box(rng.randrange(8) * 5, rng.randrange(8) * 5, rng.randint(1, 20), rng.randint(1, 20)) for _ in range(count)]


def test_crossings_and_shared_stretches_match_the_pair_formulas() -> None:
    rng = random.Random(7)
    some, others = _segments(rng, 60), _segments(rng, 60)
    for gap in (0.0, 5.0, 7.5):
        crossed, shared = meetings(segments_of(some), segments_of(others), gap)
        assert crossed.tolist() == [[_cross(*one, *other) for other in others] for one in some]
        assert shared.tolist() == [[_overlap(*one, *other, gap) for other in others] for one in some]


def test_paths_and_labels_hit_the_same_boxes_as_one_at_a_time() -> None:
    rng = random.Random(11)
    paths, boxes = _segments(rng, 80), _boxes(rng, 40)
    for path in paths:
        assert _blocked(path, _edges(boxes)) == any(segment_hits_box(*path, box) for box in boxes)
        assert not _blocked(path, _edges([]))
    for place in boxes:
        x, y = segments_of([[(place.x, place.y), (place.x, place.y)]])[:2]
        hit = _hit(_widened(x, y, place.width, place.height, 4), segments_of(paths))
        assert hit.tolist() == [any(segment_hits_box(*path, place.expanded(4)) for path in paths)]


def test_nothing_drawn_yet_meets_nothing() -> None:
    crossed, shared = meetings(segments_of([[(0, 0), (10, 0)]]), segments_of([]))
    assert not crossed.any() and not shared.any()
