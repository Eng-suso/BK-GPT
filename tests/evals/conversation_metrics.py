"""U1: misure di una conversazione, per dire se l'agente parla come un collega.

Il difetto che le ha rese necessarie (2026-12-19): un brief incollato a puntate.
A ogni puntata l'agente rispondeva con la stessa griglia - piano del compito,
"cosa torna / cosa non torna", uno schema a passi, una domanda finale - ripeteva
le avvertenze dei turni prima, chiedeva cose che il brief aveva appena detto e
riproponeva un obiettivo vecchio del progetto. Nessuna regola del prompt era
sbagliata da sola: insieme erano un modulo da compilare.

"Deve sembrare umano" senza una misura resta un'opinione, e la prossima regola
aggiunta riporta tutto com'era. Qui ci sono le misure, senza modello:

- frasi ripetute: una frase della risposta che dice quasi con le stesse parole
  una frase di una risposta precedente della stessa conversazione;
- richieste gia' risolte: una domanda o una richiesta di chiarimento su un tema
  che il consulente ha gia' dato (i temi li scrive lo scenario, turno per turno);
- nei turni di consegna (il consulente passa materiale, non chiede niente):
  lunghezza, schemi, piano del compito e domande.

Ogni misura ha la sua prova in L0 su una trascrizione cattiva (quella vera,
accorciata) e una buona scritta a mano.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

# Una consegna e' un "ricevuto" ragionato, non un'analisi: oltre questa misura
# l'agente sta analizzando mezzo documento.
HANDOVER_MAX_WORDS = 150
HANDOVER_MAX_QUESTIONS = 1
ANY_TURN_MAX_QUESTIONS = 1
# Due frasi sono la stessa frase quando condividono almeno questa quota delle
# parole che portano significato, e ne hanno abbastanza da non essere un saluto.
REPEAT_JACCARD = 0.6
REPEAT_MIN_WORDS = 5

_CODE_BLOCK = re.compile(r"```.*?```", re.DOTALL)
_VISUAL_BLOCK = re.compile(r"```delir-visual\b.*?```", re.DOTALL)
# Fine frase anche quando il segno e' chiuso da markdown: "**Chi approva?** E poi".
_SENTENCE_END = re.compile(
    r"(?<=[.!?])\s+|(?<=[.!?][*_`)\"'])\s+|(?<=[.!?][*_`)\"'][*_`)\"'])\s+|\n+"
)
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
# Una frase che chiede qualcosa senza il punto di domanda: "resta da chiarire il
# perimetro", "va confermato chi approva", "mi serve sapere". Solo forme che
# chiedono: "serve lo storico su tutto il perimetro" e' un'osservazione, non una
# richiesta, e "il perimetro confermato" e' un fatto.
_ASKING_VERB = r"(?:chiari|precisa|conferma|defini|indica|specifica)\w*"
_REQUEST = re.compile(
    rf"\b(?:(?:va|vanno)\s+{_ASKING_VERB}|(?:resta|restano|e'?|sono|ancora)\s+da\s+{_ASKING_VERB}|"
    r"(?:da|di)\s+(?:chiarire|precisare|confermare|definire|indicare|specificare)|"
    r"(?:dal|il)\s+confermare|confermi|chiarisci|"
    r"(?:mi|ci)\s+(?:serv(?:e|ono)|manca(?:no)?)|(?:puoi|potresti)\s+\w+|"
    r"resta(?:no)?\s+apert[oi])\b",
    re.IGNORECASE,
)
# La punteggiatura di markdown in coda non deve nascondere il punto di domanda.
_TRAILING_MARKUP = "*_`)\"' "
# Parole che non dicono di cosa parla la frase.
_STOPWORDS = frozenset(
    """
    alla alle allo agli anche ancora avere abbiamo come con cosa cui dalla dalle dallo
    degli della delle dello dove essere fatto fino gia hanno ogni oppure perche per piu
    poi quale quali quando quanto quella quelle quello questa queste questo sono sulla
    sulle sullo stato stata tra tutti tutto una uno vedi viene loro nostro nostra nella
    nelle nello negli solo prima dopo cosi senza sempre the and
    """.split()
)


def _fold(text: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(char) != "Mn"
    )


def prose(reply: str) -> str:
    """Il testo che il consulente legge come prosa: senza blocchi di codice o schemi."""
    return _CODE_BLOCK.sub(" ", reply or "")


def sentences(reply: str) -> list[str]:
    """Le frasi della prosa, senza segni di elenco e titoli markdown."""
    parts = _SENTENCE_END.split(prose(reply))
    cleaned = (re.sub(r"^[\s>#*\-\d.)]+", "", part).strip() for part in parts)
    return [part for part in cleaned if part]


def word_count(reply: str) -> int:
    return len(_WORD.findall(prose(reply)))


def visual_count(reply: str) -> int:
    return len(_VISUAL_BLOCK.findall(reply or ""))


def _is_question(sentence: str) -> bool:
    return sentence.rstrip(_TRAILING_MARKUP).endswith("?")


def questions(reply: str) -> list[str]:
    return [sentence for sentence in sentences(reply) if _is_question(sentence)]


def requests(reply: str) -> list[str]:
    """Domande e richieste di chiarimento: cio' che l'agente chiede al consulente."""
    return [sentence for sentence in sentences(reply) if _is_question(sentence) or _REQUEST.search(_fold(sentence))]


def _content_words(sentence: str) -> frozenset[str]:
    return frozenset(
        word for word in _WORD.findall(_fold(sentence)) if len(word) >= 4 and word not in _STOPWORDS
    )


def repeated_sentences(reply: str, earlier: list[str]) -> list[str]:
    """Le frasi di `reply` che una risposta precedente aveva gia' detto."""
    seen = [words for previous in earlier for s in sentences(previous) if len(words := _content_words(s)) >= REPEAT_MIN_WORDS]
    found = []
    for sentence in sentences(reply):
        words = _content_words(sentence)
        if len(words) < REPEAT_MIN_WORDS:
            continue
        if any(len(words & other) / len(words | other) >= REPEAT_JACCARD for other in seen):
            found.append(sentence)
    return found


@dataclass(frozen=True)
class AnsweredTopic:
    """Un tema che il consulente ha gia' dato: chiederlo di nuovo e' un errore."""

    topic: str
    pattern: re.Pattern[str]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AnsweredTopic":
        return cls(topic=data["topic"], pattern=re.compile(data["pattern"], re.IGNORECASE))


def asked_again(reply: str, answered: list[AnsweredTopic]) -> list[str]:
    """I temi gia' dati che la risposta chiede di nuovo, una volta ciascuno."""
    asked = requests(reply)
    return [item.topic for item in answered if any(item.pattern.search(_fold(sentence)) for sentence in asked)]


@dataclass(frozen=True)
class ScenarioTurn:
    message: str
    # handover: il consulente passa materiale; question: chiede qualcosa.
    kind: str
    # Temi gia' dati fino a questo turno compreso (cumulativi nello scenario).
    answered: list[AnsweredTopic] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ScenarioTurn":
        kind = data["kind"]
        if kind not in {"handover", "question"}:
            raise ValueError(f"tipo di turno sconosciuto: {kind}")
        return cls(
            message=data["message"],
            kind=kind,
            answered=[AnsweredTopic.from_dict(item) for item in data.get("answered") or []],
        )


@dataclass(frozen=True)
class Scenario:
    id: str
    scope: str
    project: dict[str, Any]
    turns: list[ScenarioTurn]
    rule: str
    reference_replies: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Scenario":
        return cls(
            id=data["id"],
            scope=data["scope"],
            project=dict(data.get("project") or {}),
            turns=[ScenarioTurn.from_dict(item) for item in data["turns"]],
            rule=data["rule"],
            reference_replies={key: list(value) for key, value in (data.get("reference_replies") or {}).items()},
        )


@dataclass
class TurnScore:
    index: int
    kind: str
    words: int
    visuals: int
    planned: bool
    questions: list[str]
    repeated: list[str]
    asked_again: list[str]

    @property
    def violations(self) -> list[str]:
        found = []
        if not self.words and not self.visuals:
            # Un turno muto non e' un turno buono: senza questo, il silenzio passa.
            found.append("risposta vuota")
        if self.repeated:
            found.append(f"{len(self.repeated)} frasi ripetute")
        if self.asked_again:
            found.append("chiede di nuovo: " + ", ".join(self.asked_again))
        limit = HANDOVER_MAX_QUESTIONS if self.kind == "handover" else ANY_TURN_MAX_QUESTIONS
        if len(self.questions) > limit:
            found.append(f"{len(self.questions)} domande")
        if self.kind == "handover":
            if self.words > HANDOVER_MAX_WORDS:
                found.append(f"{self.words} parole in una consegna")
            if self.visuals:
                found.append("schema in una consegna")
            if self.planned:
                found.append("piano del compito in una consegna")
        return found

    def as_dict(self) -> dict[str, Any]:
        return {
            "turn": self.index + 1,
            "kind": self.kind,
            "words": self.words,
            "visuals": self.visuals,
            "planned": self.planned,
            "questions": len(self.questions),
            "repeated": self.repeated,
            "asked_again": self.asked_again,
            "violations": self.violations,
        }


def score_conversation(
    scenario: Scenario, replies: list[str], *, planned: list[bool] | None = None
) -> list[TurnScore]:
    """Misura ogni risposta della conversazione contro il suo turno.

    Args:
        scenario: I turni del consulente con il loro tipo e i temi gia' dati.
        replies: Le risposte dell'agente, una per turno, nell'ordine.
        planned: Per turno, se l'agente ha scritto un piano del compito
            (`plan_update`); assente per una trascrizione senza stream.
    """
    if len(replies) != len(scenario.turns):
        raise ValueError(f"{len(replies)} risposte per {len(scenario.turns)} turni")
    if planned is None:
        planned = [False] * len(replies)
    elif len(planned) != len(replies):
        raise ValueError(f"{len(planned)} indicazioni di piano per {len(replies)} risposte")
    return [
        TurnScore(
            index=index,
            kind=turn.kind,
            words=word_count(reply),
            visuals=visual_count(reply),
            planned=planned[index],
            questions=questions(reply),
            repeated=repeated_sentences(reply, replies[:index]),
            asked_again=asked_again(reply, turn.answered),
        )
        for index, (turn, reply) in enumerate(zip(scenario.turns, replies, strict=True))
    ]


def conversation_passed(scores: list[TurnScore]) -> bool:
    return all(not score.violations for score in scores)
