"""Che cosa puo' dire una frase del modello a oggetti di un'azienda.

Un fatto non ha codici, date o conteggi: chi parla descrive come funziona, non che cosa e' successo.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from backend.eventlog.names import CODE_WORDS, words

FactKind = Literal["object", "link", "activity", "role", "state", "rule", "exception", "same", "in_data"]
#: Quanti oggetti dell'altro tipo ha ognuno. ``many``: anche piu' di uno, senza dire se puo' mancare.
Quantity = Literal["one", "at_most_one", "at_least_one", "many"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Detail = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]

#: I fatti che servono solo al consulente: due nomi per la stessa cosa, e il tipo del log che le corrisponde.
CONSULTANT_ONLY: frozenset[FactKind] = frozenset(("same", "in_data"))
_ALONE: frozenset[FactKind] = frozenset(("object", "rule", "exception"))
_LINKING_WORDS = frozenset(
    "di del dello della dell dei degli delle da dal dalla a al alla in nel con per il lo la i gli le l d un uno una e of the an and for".split()
)


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: FactKind
    object: Name
    #: L'altro oggetto di un legame, l'attivita', il ruolo o lo stato, secondo ``kind``.
    name: Name | None = None
    #: Solo per ``link``: quanti ``name`` ha ogni ``object``. Vuoto se la frase non lo dice.
    quantity: Quantity | None = None
    #: Per ``role`` che cosa fa, per ``state`` lo stato che viene prima, per ``rule`` ed ``exception`` la frase.
    detail: Detail | None = None

    @model_validator(mode="after")
    def _whole(self) -> Self:
        if (self.name is None) != (self.kind in _ALONE):
            raise ValueError("Il fatto non ha le parti che servono al suo tipo.")
        if self.quantity is not None and self.kind != "link":
            raise ValueError("Solo un legame ha una quantità.")
        if self.detail is not None and self.kind not in ("role", "state", "rule", "exception"):
            raise ValueError("Questo fatto non ha un dettaglio.")
        if self.name is not None and self.kind == "same" and same_name(self.object, self.name):
            raise ValueError("I due nomi sono già lo stesso oggetto.")
        return self

    def about(self) -> tuple[str, ...]:
        """Di che cosa parla: due fatti che ne parlano allo stesso modo si contraddicono o si confermano."""
        parts = [self.kind, name_key(self.object)]
        if self.name is not None and self.kind != "in_data":
            parts.append(name_key(self.name))
        if self.kind in ("rule", "exception"):
            parts.append(self.detail or "")
        return tuple(parts)

    def sentence(self) -> str:
        """Il fatto detto a parole, per chi legge le affermazioni del progetto."""
        about, name, detail = self.object, self.name or "", self.detail or ""
        match self.kind:
            case "object":
                return f"{about} è un oggetto di lavoro."
            case "link":
                many = {"one": "sempre uno solo", "at_most_one": "al massimo uno", "at_least_one": "uno o più", "many": "anche più di uno"}
                return f"Per ogni {about}, {name}: {many[self.quantity] if self.quantity else 'legato, quantità non indicata'}."
            case "activity":
                return f"Attività su {about}: {name}."
            case "role":
                return f"{name} lavora su {about}" + (f": {detail}." if detail else ".")
            case "state":
                return f"{about} può essere «{name}»" + (f", dopo «{detail}»." if detail else ".")
            case "rule" | "exception":
                return detail or f"{'Regola' if self.kind == 'rule' else 'Eccezione'} su {about}."
            case "same":
                return f"{about} e {name} sono lo stesso oggetto."
            case "in_data":
                return f"{about} nei dati si chiama «{name}»."


def spoken(text: str) -> frozenset[str]:
    """Parole e numeri di un testo: «Modulo 1» e «Modulo 2» sono due cose."""
    return words(text) | frozenset(re.findall(r"\d+", text))


def meaning(name: str) -> frozenset[str]:
    """Le parole che distinguono un nome: «gli ordini di acquisto» e «ordine acquisto» hanno le stesse."""
    said = spoken(name)
    return said - _LINKING_WORDS - CODE_WORDS or said


def name_key(name: str) -> str:
    """La chiave di un nome, uguale al singolare e al plurale."""
    return " ".join(sorted(_stem(word) for word in meaning(name))) or name.strip().casefold()


def same_name(one: str, other: str) -> bool:
    return name_key(one) == name_key(other)


def _stem(word: str) -> str:
    """Senza la fine che cambia con il numero: ordine/ordini, pratica/pratiche, invoice/invoices, delivery/deliveries."""
    if len(word) <= 3 or word.isdigit():
        return word
    if word.endswith("ies"):
        return f"{word[:-3]}~"
    for end in ("che", "ghe", "chi", "ghi"):
        if word.endswith(end) and len(word) > 4:
            return f"{word[:-2]}~"
    singular = word.removesuffix("s")
    stem = singular.rstrip("aeiouy") if len(singular) > 3 else singular
    # Il segno distingue «sala» da «SAL».
    return stem if stem == singular else f"{stem}~"
