"""Quando due nomi scritti da persone diverse dicono la stessa cosa: «id ordine» e «Ordini», «Order_ID» e «order»."""

from __future__ import annotations

import re
import unicodedata

#: Come si dice «codice» in un'intestazione: da sole non dicono di che cosa.
CODE_WORDS = frozenset("id ids codice cod code key chiave numero num number nr no n rif ref riferimento reference".split())
_WORD = re.compile(r"[^\W\d_]+")
_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")


def words(text: str) -> frozenset[str]:
    plain = unicodedata.normalize("NFKD", _CAMEL.sub(" ", text)).encode("ascii", "ignore").decode()
    return frozenset(_WORD.findall(plain.casefold().replace("_", " ")))


def same_word(one: str, other: str) -> bool:
    """«ordine» e «ordini», «ord» e «ordine»: la fine cambia con il numero o si taglia."""
    shared = 0
    for here, there in zip(one, other, strict=False):
        if here != there:
            break
        shared += 1
    return shared >= 3 and shared >= min(len(one), len(other)) - 1


def likeness(one: frozenset[str], other: frozenset[str]) -> float:
    """Quanto due nomi sono lo stesso: 1 se dicono la stessa cosa, 0 se niente."""
    said, wanted = one - CODE_WORDS, other - CODE_WORDS
    if not said or not wanted:
        return 0.0
    matched = sum(any(same_word(a, b) for b in wanted) for a in said)
    return matched / (len(said) + len(wanted) - matched)
