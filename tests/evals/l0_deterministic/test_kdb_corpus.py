"""Il corpus del KDB: chi sta dove, e cosa resta chiuso."""

from __future__ import annotations

import json
from collections import Counter

import pytest

from tests.evals.kdb import corpus, families

SPLITS = json.loads(corpus.SPLITS_FILE.read_text(encoding="utf-8"))
MEMBERS = {member: name for name, family in SPLITS["families"].items() for member in family["members"]}


def cached(dataset: str) -> list[corpus.Instance]:
    try:
        return corpus.load(dataset)
    except corpus.DatasetMissing as missing:
        pytest.skip(str(missing))


def test_the_holdout_stays_closed_without_an_explicit_opening() -> None:
    with pytest.raises(corpus.HoldoutSealed):
        corpus.load("pmo", splits={"C"})
    with pytest.raises(corpus.HoldoutSealed):
        corpus.load("pmo", splits={"A", "B", "C"})
    assert {item.split for item in corpus.load("pmo")} == {"A", "B"}
    assert {item.split for item in corpus.load("pmo", splits={"C"}, open_holdout=True)} == {"C"}


def test_every_process_has_one_family_and_one_split() -> None:
    listed = [member for family in SPLITS["families"].values() for member in family["members"]]
    assert max(Counter(listed).values()) == 1
    pmo = {f"pmo:{number:02}" for number in range(1, 56)}
    assert pmo <= set(listed)
    assert {family["split"] for family in SPLITS["families"].values()} == {"A", "B", "C"}


def test_descriptions_of_the_same_process_are_never_split_apart() -> None:
    texts = {
        f"pmo:{name}": sources[0].content for name, _, _, sources, _, _ in corpus.raw_instances("pmo")
    }
    links = [(left, right) for left, right, _, _ in families.text_links(texts)]
    links += families.declared_links(MEMBERS)
    assert links
    for left, right in links:
        assert MEMBERS[left] == MEMBERS[right], (left, right)


def test_the_split_is_a_fixed_lottery_nobody_chooses() -> None:
    members = {name: family["members"] for name, family in SPLITS["families"].items()}
    assert SPLITS["salt"] == families.SALT
    assert families.assign(members) == {name: family["split"] for name, family in SPLITS["families"].items()}
    for name, family in SPLITS["families"].items():
        if name.startswith("golden:"):
            assert family["split"] == "A", "i casi golden sono noti: non sono una prova indipendente"


def test_copied_and_reworded_texts_are_linked_and_unrelated_ones_are_not() -> None:
    order = "The clerk checks the order and then ships the goods to the customer within two days"
    texts = {
        "a": order,
        "b": f"Every morning starts the same way. {order}. After that the office closes.",
        "c": "A nurse measures blood pressure before the doctor visits the patient in the ward",
        "d": "Students upload homework, teachers grade it and publish marks on the portal",
    }
    assert {(left, right) for left, right, _, _ in families.text_links(texts)} == {("a", "b")}


def test_a_dimension_the_reference_does_not_draw_is_not_scored() -> None:
    drawn = {item.id: item.dimensions for item in corpus.load("pmo")}
    assert any("lane" not in dimensions for dimensions in drawn.values())
    plain = '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"><process id="p">{}</process></definitions>'
    lane = '<laneSet id="s"><lane id="l" name="lane"/></laneSet>'
    assert "lane" not in corpus.annotated_dimensions("pmo", plain.format('<task id="t" name="lane x"/>'))
    assert "lane" in corpus.annotated_dimensions("pmo", plain.format(lane))


def test_sources_never_carry_the_reference() -> None:
    for item in [*corpus.load("pmo"), *corpus.load("golden")]:
        for source in item.sources:
            assert "<bpmn" not in source.content and "sequenceFlow" not in source.content
            assert "expected_claims" not in source.content


@pytest.mark.parametrize(("dataset", "instances"), [("pet", 45), ("kourani", 60), ("mangler", 24), ("ambiguity", 71)])
def test_downloaded_datasets_load_whole(dataset: str, instances: int) -> None:
    cached(dataset)
    everything = corpus.load(dataset, splits={"A", "B", "C"}, open_holdout=True)
    assert len(everything) == instances
    assert all(item.sources[0].content for item in everything)


def test_the_frozen_split_is_what_the_code_produces() -> None:
    for dataset in corpus.DATASETS:
        cached(dataset)
    assert families.main([]) == 0
