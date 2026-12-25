"""Il modello a oggetti di un progetto, ricomposto ogni volta dalle frasi e dalle scelte del consulente.

Non si salva: e' la somma dei fatti che stanno nelle affermazioni. Una scelta del consulente vale piu' delle
fonti, ma le frasi restano visibili accanto.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from backend.concepts.facts import Fact, FactKind, Quantity, name_key

#: Quanti al minimo e se piu' di uno: ``None`` dove chi parla non lo dice.
_RANGE: dict[Quantity, tuple[int | None, bool]] = {
    "one": (1, False), "at_most_one": (0, False), "at_least_one": (1, True), "many": (None, True),
}


@dataclass(frozen=True, slots=True)
class Statement:
    """Un'affermazione del grafo, con i fatti che dice."""

    id: str
    text: str
    quote: str
    quote_verified: bool
    source: str
    said_by: str
    facts: tuple[Fact, ...]


@dataclass(frozen=True, slots=True)
class Decision:
    """La scelta del consulente su un fatto: lo conferma (anche se nessuno l'ha detto) o lo toglie."""

    id: str
    fact: Fact
    accepted: bool
    decided_at: datetime


@dataclass(slots=True)
class Item:
    """Un'attivita', un ruolo, uno stato, una regola o un'eccezione di un oggetto."""

    kind: FactKind
    fact: Fact
    statements: list[Statement] = field(default_factory=list)
    decision: Decision | None = None
    #: Persone diverse danno allo stesso ruolo responsabilita' diverse: si tengono tutte.
    details: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Stated:
    quantity: Quantity | None
    statement: Statement


@dataclass(slots=True)
class Side:
    """Quanti oggetti ``other`` ha ogni ``object``."""

    object: str
    other: str
    stated: list[Stated] = field(default_factory=list)
    decision: Decision | None = None

    @property
    def disputed(self) -> bool:
        """Le fonti dicono quantita' che non possono valere insieme, e il consulente non ha scelto."""
        said = {one.quantity for one in self.stated if one.quantity}
        return self._decided is None and any(not agree(a, b) for a in said for b in said)

    @property
    def quantity(self) -> Quantity | None:
        if self._decided is not None:
            return self._decided
        said = Counter(one.quantity for one in self.stated if one.quantity)
        if not said or self.disputed:
            return None
        # «Sempre almeno una» dice piu' di «anche piu' di una».
        return min(said, key=lambda quantity: (_RANGE[quantity][0] is None, -said[quantity]))

    @property
    def _decided(self) -> Quantity | None:
        """Una relazione aggiunta senza dire quanti lascia parlare le fonti."""
        return self.decision.fact.quantity if self.decision else None


@dataclass(slots=True)
class Link:
    sides: tuple[Side, Side]


@dataclass(slots=True)
class ConceptObject:
    key: str
    name: str
    other_names: list[str]
    statements: list[Statement]
    decision: Decision | None
    items: list[Item]
    #: Il tipo di oggetto dei dati che gli corrisponde, se il consulente l'ha scelto.
    in_data: Decision | None
    #: La scelta che gli da' il nome, se non lo da' la fonte.
    named: Decision | None
    #: Le scelte che uniscono due nomi, per poterle togliere.
    joined: list[Decision]


@dataclass(slots=True)
class ConceptModel:
    objects: list[ConceptObject]
    links: list[Link]
    #: Cio' che il consulente ha tolto, per poterlo rimettere.
    removed: list[Decision]


def agree(one: Quantity, other: Quantity) -> bool:
    """Se due quantita' possono valere insieme."""
    (least, more), (other_least, other_more) = _RANGE[one], _RANGE[other]
    return more == other_more and (least is None or other_least is None or least == other_least)


def build(statements: Sequence[Statement], decisions: Iterable[Decision]) -> ConceptModel:
    """Ricompone il modello. Un oggetto c'e' se una frase o il consulente ne parlano."""
    decisions = _in_order(decisions)
    names = _Names(decisions)
    latest: dict[tuple[str, ...], Decision] = {names.about(one.fact): one for one in decisions}
    removed = {about for about, one in latest.items() if not one.accepted}
    gone = {about[1] for about in removed if about[0] == "object"}
    #: Una relazione si toglie intera: i due versi sono la stessa.
    cut = {frozenset(about[1:]) for about in removed if about[0] == "link"}

    def left(fact: Fact) -> Iterable[Fact]:
        """Cio' che resta del fatto. Tolto un legame o un dettaglio, gli oggetti che nominava restano."""
        about = names.about(fact)
        if fact.kind == "link" and (frozenset(about[1:]) in cut or gone.intersection(about[1:])):
            ends = {about[1]: fact.object, about[2]: fact.name}
            return [Fact(kind="object", object=name) for key, name in ends.items() if name and key not in gone]
        if about[1] in gone:
            return []
        return [Fact(kind="object", object=fact.object)] if about in removed else [fact]

    said: list[tuple[Fact, Statement | None]] = [
        (rest, one) for one in statements for fact in one.facts for rest in left(_with_words(fact, one))
    ]
    said += [(rest, None) for one in latest.values() if one.accepted and one.fact.kind not in ("same", "in_data") for rest in left(one.fact)]

    spelled: dict[str, Counter[str]] = defaultdict(Counter)
    spoken: dict[str, dict[str, Statement]] = defaultdict(dict)
    items: dict[str, dict[tuple[str, ...], Item]] = defaultdict(dict)
    sides: dict[tuple[str, str], Side] = {}
    for fact, statement in said:
        about = names.about(fact)
        for key, name in _objects_of(fact, names):
            spelled[key][name] += 1
            if statement is not None:
                spoken[key][statement.id] = statement
        if fact.kind == "link":
            pair = (about[1], about[2])
            if pair[0] == pair[1]:
                continue
            side = sides.setdefault(pair, Side(*pair))
            side.decision = latest.get(about)
            if statement is not None:
                side.stated.append(Stated(fact.quantity, statement))
        elif fact.kind != "object":
            item = items[about[1]].setdefault(about, Item(fact.kind, fact, decision=latest.get(about)))
            if fact.detail and fact.detail not in item.details:
                item.details.append(fact.detail)
            if statement is not None:
                item.statements.append(statement)

    objects = [
        ConceptObject(
            key=key,
            name=names.chosen(key) or _best(spelled[key]),
            other_names=sorted(set(spelled[key]) - {names.chosen(key) or _best(spelled[key])}),
            statements=list(spoken[key].values()),
            decision=latest.get(("object", key)),
            items=list(items[key].values()),
            in_data=next((one for about, one in latest.items() if about == ("in_data", key) and one.accepted), None),
            named=names.named(key),
            joined=names.joined(key),
        )
        for key in spelled
    ]
    objects.sort(key=lambda one: (-len(one.statements), one.name.casefold()))
    order = {one.key: position for position, one in enumerate(objects)}
    links = [
        Link((sides.get((a, b)) or Side(a, b), sides.get((b, a)) or Side(b, a)))
        for a, b in sorted({(min(pair, key=order.__getitem__), max(pair, key=order.__getitem__)) for pair in sides},
                           key=lambda pair: (order[pair[0]], order[pair[1]]))
    ]
    return ConceptModel(objects, links, [one for one in latest.values() if not one.accepted])


@dataclass(frozen=True, slots=True)
class Standing:
    """Le scelte gia' prese su un punto."""

    #: Quella che il modello mostra.
    shown: Decision | None
    #: Quelle che una scelta nuova rende inutili.
    replaced: tuple[Decision, ...]


def standing(decisions: Iterable[Decision], fact: Fact, *, adds: bool) -> Standing:
    """Che cosa vale adesso su cio' di cui parla ``fact``, con i nomi unificati come nel modello.

    Con ``adds`` il consulente aggiunge a mano: cio' che era stato tolto torna, compresi gli oggetti che nomina.
    """
    decisions = _in_order(decisions)
    names = _Names(decisions)
    about = names.about(fact)
    alike = [one for one in decisions if names.about(one.fact) == about]
    shown = names.named(names.key(fact.object)) if fact.kind == "same" else alike[-1] if alike else None
    back: set[tuple[str, ...]] = set()
    if adds or fact.kind == "same":
        ends = [fact.object, *([fact.name] if fact.kind in ("link", "same") and fact.name else [])]
        back = {("object", names.key(name)) for name in ends}
    if adds and fact.kind == "link":
        back.add((about[0], about[2], about[1]))
    restored = [one for one in decisions if not one.accepted and names.about(one.fact) in back and one not in alike]
    if adds and shown is not None and not shown.accepted:
        shown = None
    return Standing(shown, (*alike, *restored))


def _in_order(decisions: Iterable[Decision]) -> list[Decision]:
    return sorted(decisions, key=lambda one: (one.decided_at, one.id))


def _with_words(fact: Fact, statement: Statement) -> Fact:
    """Una regola non ha un nome: la distinguono le parole di chi la dice."""
    return fact.model_copy(update={"detail": statement.text[:800].strip()}) if fact.kind in ("rule", "exception") else fact


def _objects_of(fact: Fact, names: _Names) -> list[tuple[str, str]]:
    found = [(names.key(fact.object), fact.object)]
    if fact.kind == "link" and fact.name:
        found.append((names.key(fact.name), fact.name))
    return found


def _best(spelled: Counter[str]) -> str:
    """Il nome usato piu' spesso; a pari merito il piu' corto."""
    return min(spelled, key=lambda name: (-spelled[name], len(name), name))


class _Names:
    """Quali nomi sono lo stesso oggetto: per le parole, o perche' lo ha detto il consulente."""

    def __init__(self, decisions: Iterable[Decision]) -> None:
        self._into: dict[str, str] = {}
        self._named: dict[str, Decision] = {}
        self._joined: dict[str, list[Decision]] = defaultdict(list)
        for one in decisions:
            if not one.accepted or one.fact.kind != "same":
                continue
            source, target = self.key(one.fact.object), self.key(one.fact.name or "")
            if source != target:
                self._into[source] = target
                self._joined[target] += [*self._joined.pop(source, []), one]
            self._named[target] = one

    def key(self, name: str) -> str:
        key = name_key(name)
        while key in self._into:
            key = self._into[key]
        return key

    def chosen(self, key: str) -> str | None:
        named = self._named.get(key)
        return named.fact.name if named else None

    def named(self, key: str) -> Decision | None:
        return self._named.get(key)

    def joined(self, key: str) -> list[Decision]:
        return self._joined.get(key, [])

    def about(self, fact: Fact) -> tuple[str, ...]:
        about = fact.about()
        if fact.kind == "same":
            return about
        about = (about[0], self.key(fact.object), *about[2:])
        return (*about[:2], self.key(fact.name)) if fact.kind == "link" and fact.name else about
