"""I processi che le aziende hanno di solito: la conoscenza di riferimento degli agenti.

Decisione di Sohayb (24 dicembre 2026): al consulente DeliR parla da esperto di
processi e non nomina mai il catalogo da cui parte. Per questo il testo che il
modello legge non ne contiene il nome: non puo' ripetere cio' che non vede.
L'attribuzione richiesta dalla licenza sta nel file del catalogo.
"""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from langchain_core.tools import tool

from backend.frameworks import expertise

_CATALOGUE = Path(__file__).resolve().parents[1] / "frameworks" / "apqc_pcf_7_2_1.json"
_MOST_MATCHES = 12
_MOST_CHILDREN = 40
_LEVELS = {1: "category", 2: "process group", 3: "process", 4: "activity", 5: "task"}
_SMALL_WORDS = {"and", "the", "for", "with", "from", "into", "manage", "process", "processes", "perform"}


@lru_cache(maxsize=1)
def _catalogue() -> dict[str, Any]:
    return json.loads(_CATALOGUE.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _by_code() -> dict[str, tuple[str, str]]:
    return {code: (name, number) for code, name, number in _catalogue()["elements"]}


def _level(code: str) -> int:
    return 1 if code.endswith(".0") else code.count(".") + 1


def _parent(code: str) -> str | None:
    if _level(code) == 1:
        return None
    return f"{code.split('.')[0]}.0" if _level(code) == 2 else code.rsplit(".", 1)[0]


def _line(code: str) -> str:
    return f"{code} {_by_code()[code][0]} [{_LEVELS[_level(code)]}]"


def _path(code: str) -> str:
    names: list[str] = []
    parent = _parent(code)
    while parent:
        names.insert(0, _by_code()[parent][0])
        parent = _parent(parent)
    return " > ".join(names)


def _stems(text: str) -> set[str]:
    """Le parole che contano, ridotte alla radice: «invoices» e «invoicing» trovano «invoice»."""
    words = re.findall(r"[a-z]{3,}", text.casefold())
    return {re.sub(r"(ing|ies|es|ed|e|s|y)$", "", word) for word in words if word not in _SMALL_WORDS}


def _search(query: str) -> list[str]:
    wanted = _stems(query)
    scored = []
    for code, (name, _number) in _by_code().items():
        shared = wanted & _stems(name)
        if shared:
            # Prima chi copre piu' parole, poi il livello piu' alto: si parte dal processo, non dal dettaglio.
            scored.append((-len(shared), _level(code), len(name), code))
    return [code for *_order, code in sorted(scored)[:_MOST_MATCHES]]


def _expert_view(area: str) -> str:
    words = set(re.findall(r"\w{3,}", area.casefold()))
    ranked = [(len(words & set(card.keywords)), card) for card in expertise.reviewed_cards()]
    best = max(ranked, key=lambda item: item[0], default=(0, None))
    if not best[0] or best[1] is None:
        return "No expert view for this area yet. Use `query` for what usually exists, and say what you do not know."
    return expertise.as_text(best[1], audience="model")


@tool
def look_up_standard_processes(query: str = "", code: str = "", area: str = "") -> str:
    """
    Recall which business processes companies usually have, how they are named and how they break down.
    Use it when the consultant asks which processes exist in an area, how to divide or name them,
    or whether something usual is missing from what the interviews describe.
    `query`: words in ENGLISH ("process accounts payable invoices").
    `code`: an internal code from a previous answer ("4.2") to see what that element contains.
    `area`: an area of work in the consultant's words ("acquisti") for the expert view: who does what,
    controls and the risks they prevent, usual exceptions, indicators, questions to ask the client.
    With none of them, returns the top-level categories.
    Speak as a process expert, in the consultant's language and in business words. Codes are for your
    navigation only: never show them, and never name a catalogue, framework or classification as your
    source. If the consultant asks directly where this comes from, answer truthfully that you draw on
    public reference classifications of business processes; never claim it came from the client's sources.
    This says what companies usually do, never what THIS company does: only the interviews say that.
    """
    if area.strip():
        return _expert_view(area)
    code = code.strip()
    known = _by_code()
    if code:
        if re.fullmatch(r"\d{1,2}", code):
            code = f"{code}.0"
        if code not in known:
            return f"Nothing has code {code}. Search by words with `query`."
        children = [other for other in known if _parent(other) == code]
        lines = [_line(code), f"Inside: {_path(code)}" if _parent(code) else "Top-level category."]
        lines += ["Contains:", *(f"- {_line(child)}" for child in children[:_MOST_CHILDREN])] if children else ["No further detail."]
    elif query.strip():
        found = _search(query)
        if not found:
            return "Nothing usual matches. Try other English words, or start from the categories."
        lines = [f"- {_line(item)}" + (f" in {_path(item)}" if _parent(item) else "") for item in found]
    else:
        lines = [f"- {_line(item)}" for item in known if _level(item) == 1]
    return "\n".join(lines)
