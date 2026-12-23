"""U1: le misure della conversazione dicono il vero.

La trascrizione cattiva e' quella vera del 2026-12-19, accorciata e con
un'azienda inventata: deve fallire per le ragioni per cui era sbagliata. Quella
buona, scritta a mano, deve passare. Se una misura si allenta o si stringe
troppo, uno dei due lati se ne accorge.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.evals.conversation_metrics import (
    HANDOVER_MAX_WORDS,
    Scenario,
    asked_again,
    AnsweredTopic,
    conversation_passed,
    questions,
    repeated_sentences,
    score_conversation,
    sentences,
    visual_count,
    word_count,
)

SCENARIOS = Path(__file__).resolve().parents[1] / "l3_trajectory" / "fixtures" / "conversations"


def _scenario(name: str = "brief_a_puntate") -> Scenario:
    return Scenario.from_dict(json.loads((SCENARIOS / f"{name}.json").read_text(encoding="utf-8")))


def test_every_scenario_has_both_reference_transcripts():
    for path in SCENARIOS.glob("*.json"):
        scenario = Scenario.from_dict(json.loads(path.read_text(encoding="utf-8")))
        assert scenario.rule, path.name
        for side in ("bad", "good"):
            assert len(scenario.reference_replies[side]) == len(scenario.turns), (path.name, side)


def test_the_good_transcript_passes():
    scenario = _scenario()
    scores = score_conversation(scenario, scenario.reference_replies["good"])
    assert conversation_passed(scores), [score.as_dict() for score in scores]


def test_the_bad_transcript_fails_for_the_reasons_it_was_bad():
    scenario = _scenario()
    scores = score_conversation(scenario, scenario.reference_replies["bad"])
    assert not conversation_passed(scores)
    first, second, third, fourth = scores
    # Una consegna trattata come un'analisi: lunga e con lo schema.
    assert first.words > HANDOVER_MAX_WORDS and first.visuals == 1
    assert second.visuals == 1
    # La stessa avvertenza detta di nuovo nei turni dopo.
    assert third.repeated and fourth.repeated
    # Il perimetro appena dato chiesto di nuovo, e l'obiettivo superato riproposto.
    assert "perimetro, inizio e fine" in third.asked_again
    assert "obiettivo superato: i due interventi" in third.asked_again
    assert "fonti previste" in fourth.asked_again


def test_a_handover_with_a_task_plan_is_a_violation():
    scenario = _scenario()
    planned = [True] + [False] * (len(scenario.turns) - 1)
    scores = score_conversation(scenario, scenario.reference_replies["good"], planned=planned)
    assert scores[0].violations == ["piano del compito in una consegna"]


def test_prose_ignores_visual_blocks():
    reply = 'Due parole.\n\n```delir-visual\n{"type":"stats","items":[{"value":"1","label":"uno due tre"}]}\n```'
    assert word_count(reply) == 2
    assert visual_count(reply) == 1
    assert sentences(reply) == ["Due parole."]


def test_questions_are_sentences_ending_with_a_question_mark():
    assert questions("Ricevuto. Chi approva? Poi vediamo. E chi paga?") == ["Chi approva?", "E chi paga?"]


def test_a_paraphrase_counts_as_a_repetition_and_a_new_point_does_not():
    earlier = ["Non emergono incoerenze tra fonti: al momento non ci sono fonti indipendenti da confrontare."]
    assert repeated_sentences(
        "Quindi non emergono incoerenze tra fonti, perche' non ci sono ancora fonti indipendenti da confrontare.",
        earlier,
    )
    assert not repeated_sentences(
        "Lo storico delle richieste dira' quante pratiche tornano indietro dall'approvazione.", earlier
    )


def test_short_sentences_never_count_as_repetitions():
    assert not repeated_sentences("Ricevuto, vai avanti.", ["Ricevuto, vai avanti."])


@pytest.mark.parametrize(
    "reply",
    [
        "Restano da precisare il trigger e la chiusura operativa.",
        "Quali sono i confini del processo?",
    ],
)
def test_a_request_on_a_given_topic_is_asked_again(reply):
    topic = AnsweredTopic.from_dict({"topic": "perimetro", "pattern": "\\b(confini|trigger)\\b"})
    assert asked_again(reply, [topic]) == ["perimetro"]


def test_mentioning_a_given_topic_without_asking_is_fine():
    topic = AnsweredTopic.from_dict({"topic": "perimetro", "pattern": "\\b(confini|trigger)\\b"})
    assert asked_again("Il trigger e' la nascita del fabbisogno, come da brief.", [topic]) == []


def test_an_empty_reply_fails_the_turn():
    scenario = _scenario()
    replies = list(scenario.reference_replies["good"])
    replies[-1] = ""
    scores = score_conversation(scenario, replies)
    assert scores[-1].violations == ["risposta vuota"]
    assert not conversation_passed(scores)


def test_a_question_wrapped_in_markdown_still_counts():
    assert len(questions("Ricevuto. **Chi e' il process owner?** E chi approva?**")) == 2


def test_an_observation_on_a_given_topic_is_not_a_request():
    topic = AnsweredTopic.from_dict({"topic": "perimetro", "pattern": "\\bperimetro\\b"})
    assert asked_again("Serve lo storico delle richieste su tutto il perimetro per misurare i tempi.", [topic]) == []
    assert asked_again("Partirei dal confermare il perimetro con il management.", [topic]) == ["perimetro"]
    assert asked_again("E' ancora da chiarire il perimetro.", [topic]) == ["perimetro"]


def test_plan_flags_must_match_the_replies():
    scenario = _scenario()
    with pytest.raises(ValueError):
        score_conversation(scenario, scenario.reference_replies["good"], planned=[True])
