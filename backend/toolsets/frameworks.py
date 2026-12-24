"""I framework di processo che gli agenti possono consultare: il catalogo APQC e chi pubblica gli altri."""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from langchain_core.tools import tool

_CATALOGUE = Path(__file__).resolve().parents[1] / "frameworks" / "apqc_pcf_7_2_1.json"
_MOST_MATCHES = 12
_MOST_CHILDREN = 40
_LEVELS = {1: "category", 2: "process group", 3: "process", 4: "activity", 5: "task"}
_SMALL_WORDS = {"and", "the", "for", "with", "from", "into", "manage", "process", "processes", "perform"}

# Di questi si conosce l'ambito, non il contenuto: sono protetti o su licenza.
OTHER_FRAMEWORKS = {
    "SCOR": "supply chain: plan, source, make, deliver, return (ASCM)",
    "eTOM / Business Process Framework": "telecommunications operators (TM Forum)",
    "BIAN": "banking service landscape (Banking Industry Architecture Network)",
    "ITIL": "IT service management (PeopleCert)",
    "COBIT": "governance and control of enterprise IT (ISACA)",
}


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
    name, number = _by_code()[code]
    return f"{code} {name} [{_LEVELS[_level(code)]}, PCF {number}]"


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


@tool
def look_up_process_framework(query: str = "", code: str = "") -> str:
    """
    Look up standard business processes in the APQC Process Classification Framework (PCF).
    Use it when the consultant asks which processes exist in an area, how a standard framework
    names or divides them, or whether something is missing compared with a reference.
    `query`: words in ENGLISH, because the catalogue is in English ("process accounts payable invoices").
    `code`: a PCF code ("4.2") to see that element with what it contains; "4.0" is a whole category.
    With neither, returns the top-level categories and the other known frameworks.
    Translate names into the consultant's language and cite the PCF code. The framework is a
    reference: it says what companies usually do, never what THIS company does.
    """
    code = code.strip()
    known = _by_code()
    if code:
        if re.fullmatch(r"\d{1,2}", code):
            code = f"{code}.0"
        if code not in known:
            return f"No PCF element has code {code}. Search by words with `query`."
        children = [other for other in known if _parent(other) == code]
        lines = [_line(code), f"Inside: {_path(code)}" if _parent(code) else "Top-level category."]
        lines += ["Contains:", *(f"- {_line(child)}" for child in children[:_MOST_CHILDREN])] if children else ["No further detail."]
    elif query.strip():
        found = _search(query)
        if not found:
            return "Nothing in the PCF matches. Try other English words, or start from the categories."
        lines = [f"- {_line(item)}" + (f" in {_path(item)}" if _parent(item) else "") for item in found]
    else:
        lines = [f"- {_line(item)}" for item in known if _level(item) == 1]
        lines += ["Other frameworks (scope only, content not available here):"]
        lines += [f"- {name}: {scope}" for name, scope in OTHER_FRAMEWORKS.items()]
    source = _catalogue()
    return "\n".join([*lines, "", f"Source: {source['name']}, {source['edition']}. {source['copyright']} {source['attribution']}"])
