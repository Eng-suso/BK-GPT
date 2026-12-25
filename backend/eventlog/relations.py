"""Quali tabelle parlano degli stessi oggetti: la colonna del codice, i legami e quanto sono provati.

Un gestionale esporta tabelle che si richiamano con un codice, ma non dice quali colonne. Qui lo dicono i valori:
una colonna porta a un'altra tabella se i suoi codici sono fra quelli che la' identificano le righe.

Due prove diverse, e una regola sola per dire **certo**:

- i **valori**: quasi tutti i codici si trovano, in una tabella sola, e trovarli per caso e' improbabile. «4500017» fra
  gli ordini e' una prova; «12» no, perche' ogni tabella numerata da 1 ha una riga 12;
- i **nomi**: la colonna si chiama come la tabella («id ordine» e «Ordini»). Servono quando i valori non bastano.

Il resto e' da scegliere: si restituisce ogni tabella possibile, e non si sceglie al posto del consulente.
Non si conoscono ordini ne' fatture: solo le parole con cui si dice «codice» in un'intestazione.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from itertools import pairwise
from typing import Literal

from backend.eventlog.codes import CODE_SHARE, LONGEST, MIN_SHARED, could_be_codes, looks_like_codes, same_code

#: Quota dei codici che si devono trovare nell'altra tabella perche' il legame sia certo: gli altri sono codici che mancano.
CERTAIN_SHARE = 0.9
#: Sotto, non e' nemmeno una possibilita' da mostrare.
OFFERED_SHARE = 0.5
#: Righe ripetute ammesse in una tabella: oltre, la colonna non identifica le righe.
MAX_REPEATED = 0.05
#: Righe che possono non avere il codice.
MAX_WITHOUT_CODE = 0.05
#: Un numero scelto a caso con quelle cifre cadrebbe fra i codici con questa probabilita': oltre, trovarlo non prova niente.
MAX_CHANCE = 0.05
#: Un progressivo che percorre almeno questa parte dei codici dell'altra tabella non e' una quantita'.
MIN_SPREAD = 0.5
#: «numero» o «id», senza altro: e' il codice della sua tabella, ma lo dice meno di «numero ordine» fra gli ordini.
MIN_NAMED = 0.1
_EXAMPLES = 5

#: Come si dice «codice» in un'intestazione: da sole non dicono di che cosa.
_CODE_WORDS = frozenset("id ids codice cod code key chiave numero num number nr no n rif ref riferimento reference".split())
#: Queste dicono «codice» di qualcos'altro: non sono il nome del codice della propria tabella.
_REFERENCE_WORDS = frozenset(("rif", "ref", "riferimento", "reference"))
_WORD = re.compile(r"[^\W\d_]+")
_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")

Doubt = Literal[
    "several",  # i codici si trovano in piu' tabelle
    "small_numbers",  # progressivi: si trovano per caso, e il nome della colonna non dice di che cosa
    "few",  # troppo pochi codici per escludere una coincidenza
    "missing",  # una parte dei codici non si trova
    "either_way",  # le due tabelle elencano gli stessi codici, e niente dice quale delle due li descrive
    "other_name",  # la colonna si chiama come un'altra tabella
]


@dataclass(frozen=True, slots=True)
class SourceTable:
    name: str
    header: tuple[str, ...]
    rows: Sequence[tuple[str, ...]]


@dataclass(frozen=True, slots=True)
class Key:
    """Le colonne che identificano una riga: una, o due se il numero di riga riparte per ogni oggetto."""

    columns: tuple[str, ...]
    #: Righe con un codice gia' visto, e quante di queste dicono altro.
    repeated: int
    conflicting: int
    #: I codici ripetuti con dati diversi.
    examples: tuple[str, ...]
    without_code: int
    #: I valori sono codici, la colonna si chiama come la tabella, o un'altra tabella li usa. Altrimenti e' solo una colonna senza ripetizioni.
    certain: bool


@dataclass(frozen=True, slots=True)
class Relation:
    """Le colonne di una tabella che portano alla riga di un'altra. ``rows = trovate + missing_rows``."""

    table: int
    columns: tuple[str, ...]
    target: int
    #: Righe con un codice, e quante ne hanno uno che nell'altra tabella non c'e'.
    rows: int
    missing_rows: int
    #: I codici che mancano.
    examples: tuple[str, ...]
    #: Piu' righe portano allo stesso oggetto (molti a uno); altrimenti uno a uno.
    many: bool
    #: ``None``: provato. Altrimenti perche' non basta.
    doubt: Doubt | None

    @property
    def certain(self) -> bool:
        return self.doubt is None


@dataclass(frozen=True, slots=True)
class Relations:
    #: Per ogni tabella la sua chiave; ``None`` se le righe raccontano solo oggetti di altre tabelle.
    keys: tuple[Key | None, ...]
    relations: tuple[Relation, ...]


def discover(tables: Sequence[SourceTable]) -> Relations:
    """Chiavi e legami fra le tabelle. L'ordine delle tabelle conta solo fra due che elencano gli stessi codici."""
    profiles = [_Profile(number, table) for number, table in enumerate(tables)]
    keys = _keys(profiles)
    relations = [one for profile in profiles for one in _relations(profile, profiles, keys)]
    rivals = [(one.table, one.columns[0], one.target) for one in relations if one.doubt == "either_way"]
    offered = {(one.table, one.columns, one.target) for one in relations}
    relations = [
        every for one in relations for every in _with_rivals(one, rivals, profiles, keys)
        # La tabella rivale puo' essere gia' fra le scelte, per un altro dubbio.
        if every.target == one.target or (every.table, every.columns, every.target) not in offered
    ]
    # Un numero di riga gia' spiegato non e' anche il codice di una spedizione.
    lines = {(one.table, one.columns[1]) for one in relations if one.certain and len(one.columns) == 2}
    lines |= {(number, key.columns[1]) for number, key in enumerate(keys) if key is not None and len(key.columns) == 2}
    relations = [one for one in relations if one.certain or (one.table, one.columns[0]) not in lines]
    unsure = {target for _, _, target in rivals}
    used = {one.target for one in relations if one.certain}
    return Relations(
        tuple(
            key.described(profile.number not in unsure and (profile.number in used or len(key.positions) > 1 or profile.tells(key))) if key is not None else None
            for profile, key in zip(profiles, keys, strict=True)
        ),
        tuple(relations),
    )


# --------------------------------------------------------------------------- #
# Una tabella
# --------------------------------------------------------------------------- #


class _Codes:
    """Una o due colonne lette come codice; vuoto dove ne manca uno."""

    def __init__(self, table: SourceTable, positions: tuple[int, ...]) -> None:
        self.table = table
        self.positions = positions
        self.columns = tuple(table.header[at] for at in positions)
        # Milioni di celle, pochi codici diversi: ogni scrittura si riduce una volta sola.
        known: dict[str, str] = {}
        read = [[known[cell] if cell in known else known.setdefault(cell, same_code(cell)) for cell in (row[at] for row in table.rows)]
                for at in positions]
        self.values: list[str] = read[0] if len(read) == 1 else ["\t".join(parts) if all(parts) else "" for parts in zip(*read, strict=True)]
        #: Quante righe porta ogni codice.
        self.rows = Counter(self.values)
        self.rows.pop("", None)
        self.distinct = self.rows.keys()
        self.filled = len(self.values) - self.values.count("")

    @property
    def identifies(self) -> bool:
        rows = len(self.values)
        return rows > 1 and self.filled >= rows * (1 - MAX_WITHOUT_CODE) and len(self.distinct) >= self.filled * (1 - MAX_REPEATED)

    @cached_property
    def chance(self) -> float:
        """La probabilita' che un numero qualunque, lungo uguale, sia fra questi codici."""
        numbers = [int(one) for one in self.distinct if len(one) <= LONGEST and one.isdecimal()]
        if len(numbers) < len(self.distinct) * CERTAIN_SHARE:
            return 0.0
        return (max(numbers) - min(numbers) + 1) / 10 ** len(str(max(numbers)))

    def share_in(self, other: _Codes) -> float:
        """Quota delle righe, non dei codici: cento codici sbagliati, uno per riga, non cancellano quindici clienti giusti."""
        return sum(rows for code, rows in self.rows.items() if code in other.rows) / self.filled if self.filled else 0.0

    def written(self, row: int) -> str:
        return " / ".join(self.table.rows[row][at].strip() for at in self.positions)

    def described(self, certain: bool) -> Key:
        first: dict[str, int] = {}
        repeated = 0
        conflicting: dict[str, int] = {}
        for number, code in enumerate(self.values):
            if not code:
                continue
            before = first.setdefault(code, number)
            if before == number:
                continue
            repeated += 1
            here, there = self.table.rows[number], self.table.rows[before]
            if here != there and any(same_code(one) != same_code(other) for one, other in zip(here, there, strict=True)):
                conflicting[code] = conflicting.get(code, 0) + 1
        examples = tuple(self.written(first[code]) for code in list(conflicting)[:_EXAMPLES])
        return Key(self.columns, repeated, sum(conflicting.values()), examples, len(self.values) - self.filled, certain)


class _Profile:
    def __init__(self, number: int, table: SourceTable) -> None:
        self.number = number
        self.table = table
        self.words = _words(table.name)
        self.codes = {
            at: _Codes(table, (at,)) for at in range(len(table.header)) if could_be_codes(row[at] for row in table.rows)
        }

    def tells(self, key: _Codes) -> bool:
        words = _words(key.columns[0])
        return looks_like_codes(row[key.positions[0]] for row in self.table.rows) or _named(words, self.words) > 0 or not words - _CODE_WORDS

    def lines(self) -> _Codes | None:
        """La chiave di due colonne: un numero di riga che riparte per ogni valore dell'altra."""
        for above, one in self.codes.items():
            if one.filled < len(one.values) * (1 - MAX_WITHOUT_CODE) or len(one.distinct) == one.filled:
                continue
            for at, line in self.codes.items():
                if at == above or not _may_number(one, line) or not _restarts(one.values, line.values):
                    continue
                both = _Codes(self.table, (above, at))
                # Due colonne con gli stessi ordini: di quale sia il numero di riga non si sa.
                twins = (other for number, other in self.codes.items() if number not in (above, at))
                if both.identifies and not any(_same_objects(other, one) for other in twins):
                    return both
        return None


def _same_objects(one: _Codes, other: _Codes) -> bool:
    alike = other.chance <= MAX_CHANCE or _named(_words(one.columns[0]), _words(other.columns[0])) == 1
    return alike and one.share_in(other) >= CERTAIN_SHARE


def _may_number(above: _Codes, line: _Codes) -> bool:
    """Se i soli conteggi permettono che ``line`` numeri le righe di ``above``: una tabella larga ha migliaia di coppie da provare."""
    # Tante coppie diverse quante righe, e il primo numero di riga in quasi tutti i gruppi.
    enough = len(above.distinct) * len(line.distinct) >= len(above.values) * (1 - MAX_WITHOUT_CODE) * (1 - MAX_REPEATED)
    return enough and max(line.rows.values(), default=0) >= len(above.distinct) * CERTAIN_SHARE


def _restarts(above: Sequence[str], lines: Sequence[str]) -> bool:
    """Se le righe di ogni gruppo sono numerate di seguito, e quasi tutti i gruppi partono dallo stesso numero."""
    groups: dict[str, list[int]] = defaultdict(list)
    for group, line in zip(above, lines, strict=True):
        if group and line:
            if not line.isdecimal():
                return False
            groups[group].append(int(line))
    starts = Counter(min(numbers) for numbers in groups.values())
    several = [sorted(numbers) for numbers in groups.values() if len(numbers) > 1]
    # Una riga cancellata lascia un buco: basta che quasi tutti i gruppi non ne abbiano.
    in_a_row = sum(len({after - before for before, after in pairwise(numbers)}) == 1 for numbers in several)
    return (
        len(several) >= MIN_SHARED and in_a_row >= len(several) * CODE_SHARE
        and starts.most_common(1)[0][1] >= len(groups) * CERTAIN_SHARE
    )


# --------------------------------------------------------------------------- #
# I nomi
# --------------------------------------------------------------------------- #


def _words(text: str) -> frozenset[str]:
    plain = unicodedata.normalize("NFKD", _CAMEL.sub(" ", text)).encode("ascii", "ignore").decode()
    return frozenset(_WORD.findall(plain.casefold().replace("_", " ")))


def _same_word(one: str, other: str) -> bool:
    """«ordine» e «ordini», «ord» e «ordine»: la fine cambia con il numero o si taglia."""
    shared = 0
    for here, there in zip(one, other, strict=False):
        if here != there:
            break
        shared += 1
    return shared >= 3 and shared >= min(len(one), len(other)) - 1


def _named(column: frozenset[str], table: frozenset[str]) -> float:
    """Quanto il nome di una colonna e' quello di una tabella: 1 se dicono la stessa cosa, 0 se niente."""
    said, wanted = column - _CODE_WORDS, table - _CODE_WORDS
    if not said or not wanted:
        return 0.0
    matched = sum(any(_same_word(one, other) for other in wanted) for one in said)
    return matched / (len(said) + len(wanted) - matched)


# --------------------------------------------------------------------------- #
# Le chiavi
# --------------------------------------------------------------------------- #


def _keys(profiles: Sequence[_Profile]) -> list[_Codes | None]:
    """La chiave di ogni tabella. Una colonna senza ripetizioni puo' anche essere il codice di un'altra tabella."""
    keys: list[_Codes | None] = [None] * len(profiles)
    open_to = {one.number: [codes for codes in one.codes.values() if codes.identifies] for one in profiles}
    for one in profiles:
        if not open_to[one.number] and (lines := one.lines()) is not None:
            open_to[one.number] = [lines]
    while any(open_to.values()):
        number, chosen = max(
            ((number, codes) for number, found in open_to.items() for codes in found),
            key=lambda item: _own(profiles[item[0]], item[1], len(open_to[item[0]]), profiles),
        )
        keys[number] = chosen
        del open_to[number]
        for other, found in open_to.items():
            open_to[other] = [one for one in found if not _belongs(one, profiles[other], chosen, profiles[number])]
    return keys


def _said(profile: _Profile, codes: _Codes, profiles: Sequence[_Profile]) -> float:
    """Che cosa dice il nome: positivo se e' il codice della sua tabella, negativo se e' quello di un'altra, 0 se non dice."""
    words = _words(" ".join(codes.columns))
    if here := _named(words, profile.words):
        return here
    if words and words <= _CODE_WORDS - _REFERENCE_WORDS:
        return MIN_NAMED
    return -max((_named(words, other.words) for other in profiles if other is not profile), default=0.0)


def _own(profile: _Profile, codes: _Codes, rivals: int, profiles: Sequence[_Profile]) -> tuple[float, ...]:
    """Quanto una colonna sembra il codice della sua tabella, e non un riferimento a un'altra."""
    named = _said(profile, codes, profiles)
    return named, rivals == 1, -codes.positions[0], len(codes.distinct), len(profile.table.header), -profile.number


def _belongs(codes: _Codes, profile: _Profile, key: _Codes, owner: _Profile) -> bool:
    """Se la colonna porta il codice dell'altra tabella, e quindi non e' quello della sua."""
    if len(codes.positions) != len(key.positions) or codes.share_in(key) < CERTAIN_SHARE:
        return False
    words = _words(" ".join(codes.columns))
    there, here = _named(words, owner.words), _named(words, profile.words)
    return there > here or (key.chance <= MAX_CHANCE and here <= there)


# --------------------------------------------------------------------------- #
# I legami
# --------------------------------------------------------------------------- #


def _relations(profile: _Profile, profiles: Sequence[_Profile], keys: Sequence[_Codes | None]) -> Iterator[Relation]:
    own = keys[profile.number]
    singles = [(owner, key) for owner, key in zip(profiles, keys, strict=True) if key is not None and len(key.positions) == 1]
    for codes in profile.codes.values():
        if codes.distinct and (own is None or codes.columns != own.columns or not _named(_words(own.columns[0]), profile.words)):
            yield from _targets(profile, codes, own, singles, profiles)
    for owner, key in zip(profiles, keys, strict=True):
        if key is not None and len(key.positions) == 2 and owner is not profile:
            yield from _by_line(profile, own, owner, key)


def _with_rivals(
    relation: Relation, rivals: Sequence[tuple[int, str, int]], profiles: Sequence[_Profile], keys: Sequence[_Codes | None]
) -> Iterator[Relation]:
    """Se non si sa quale tabella descrive quei codici, non lo sa nemmeno chi li cita: si offrono tutte."""
    others = [(table, column) for table, column, target in rivals if target == relation.target and table != relation.table]
    if not others or relation.doubt == "either_way":
        yield relation
        return
    yield replace(relation, doubt=relation.doubt or "either_way")
    profile = profiles[relation.table]
    for table, column in others:
        owner = profiles[table]
        key = next(codes for codes in owner.codes.values() if codes.columns == (column,))
        codes = next(codes for codes in profile.codes.values() if codes.columns == relation.columns)
        yield _relation(profile, codes, keys[relation.table], owner, key, "either_way")


def _targets(
    profile: _Profile, codes: _Codes, own: _Codes | None, keys: Sequence[tuple[_Profile, _Codes]], profiles: Sequence[_Profile]
) -> Iterator[Relation]:
    """Le tabelle a cui la colonna puo' portare: una, se e' certo; tutte quelle possibili, se non lo e'."""
    words = _words(codes.columns[0])
    offered = [
        (owner, key, share) for owner, key in keys
        # Fra progressivi se ne trova sempre una parte: meno di quasi tutti non fa pensare a niente.
        if (share := codes.share_in(key)) >= (OFFERED_SHARE if key.chance <= MAX_CHANCE or _named(words, owner.words) else CERTAIN_SHARE)
        and key is not codes
        # Un «id» che conta da 1 e' il codice della sua tabella, non di tutte le altre che contano da 1.
        and (codes is not own or key.chance <= MAX_CHANCE or words - _CODE_WORDS)
    ]
    if not offered:
        return
    names = {owner.number: _named(words, owner.words) for owner, _ in keys}
    best = max(names.values(), default=0.0)
    called = [number for number, name in names.items() if name == best] if best else []
    doubts: dict[int, Doubt | None] = {}
    for owner, key, share in offered:
        doubts[owner.number] = "either_way" if _either_way(profile, codes, own, owner, key, profiles) else _doubt(
            codes, key, share, words=words, owner=owner, called=called,
            alone=sum(other >= CERTAIN_SHARE for _, _, other in offered) == 1,
        )
    sure = [number for number, doubt in doubts.items() if doubt is None]
    for owner, key, _ in offered:
        if not sure or owner.number in sure:
            yield _relation(profile, codes, own, owner, key, doubts[owner.number])


def _either_way(
    profile: _Profile, codes: _Codes, own: _Codes | None, owner: _Profile, key: _Codes, profiles: Sequence[_Profile]
) -> bool:
    """Se la colonna poteva essere il codice della sua tabella quanto lo e' di quell'altra."""
    return (own is None or own is codes) and codes.identifies and _said(profile, codes, profiles) >= _said(owner, key, profiles)


def _doubt(
    codes: _Codes, key: _Codes, share: float, *, words: frozenset[str], owner: _Profile, called: list[int], alone: bool
) -> Doubt | None:
    if share < CERTAIN_SHARE:
        return "missing"
    named = called == [owner.number]
    if called and not named:
        return "other_name"
    found = len(codes.distinct & key.distinct)
    exactly = named and _only_about(words, owner.words)
    if found < MIN_SHARED and not exactly:
        return "few"
    if key.chance > MAX_CHANCE:
        # «ordine priorità» 1, 2, 3 si trova fra gli ordini senza parlarne: percorre solo i primi.
        return None if exactly or (named and found >= len(key.distinct) * MIN_SPREAD) else "small_numbers"
    return None if named or alone else "several"


def _only_about(column: frozenset[str], table: frozenset[str]) -> bool:
    """Se il nome della colonna non dice altro che la tabella: «id ordine» si', «ordine priorità» no."""
    return all(any(_same_word(one, other) for other in table) for one in column - _CODE_WORDS)


def _by_line(profile: _Profile, own: _Codes | None, owner: _Profile, key: _Codes) -> Iterator[Relation]:
    """Due colonne che portano a una riga identificata da due: il padre e il numero di riga."""
    table = owner.table
    above, line = (owner.codes[at] for at in key.positions)
    for at, one in profile.codes.items():
        if one.share_in(above) < CERTAIN_SHARE or len(one.distinct & above.distinct) < MIN_SHARED:
            continue
        for other_at, other in profile.codes.items():
            if other_at == at or other.share_in(line) < CERTAIN_SHARE:
                continue
            both = _Codes(profile.table, (at, other_at))
            if both.share_in(key) < CERTAIN_SHARE or (own is not None and own.columns == both.columns):
                continue
            # Una quantita' somiglia a un numero di riga: lo distingue solo il nome.
            alike = _named(_words(other.columns[0]), _words(table.header[line.positions[0]])) == 1
            parent = above.chance <= MAX_CHANCE or _named(_words(one.columns[0]), _words(table.header[above.positions[0]])) == 1
            yield _relation(profile, both, own, owner, key, None if alike and parent else "small_numbers")


def _relation(
    profile: _Profile, codes: _Codes, own: _Codes | None, owner: _Profile, key: _Codes, doubt: Doubt | None
) -> Relation:
    missing: dict[str, int] = {}
    missing_rows = 0
    seen: dict[str, str] = {}
    many = False
    for number, code in enumerate(codes.values):
        if not code:
            continue
        if code not in key.distinct:
            missing_rows += 1
            missing.setdefault(code, number)
        elif not many:
            # Una riga ripetuta e' lo stesso oggetto, non un secondo.
            row = own.values[number] if own is not None and own.values[number] else str(number)
            many = seen.setdefault(code, row) != row
    return Relation(
        table=profile.number, columns=codes.columns, target=owner.number, rows=codes.filled, missing_rows=missing_rows,
        examples=tuple(codes.written(number) for number in list(missing.values())[:_EXAMPLES]), many=many, doubt=doubt,
    )
