"""Consegne, fatture e pagamenti: quale va con quale, e che cosa non torna.

Un caso puo' avere piu' consegne, piu' fatture e piu' pagamenti. Il consulente dice
quali passi sono documenti e in che ordine si seguono (due, tre o quattro, di
qualunque processo); qui ogni documento riceve un esito solo rispetto al
successivo, cosi' i conti tornano sempre:

- **associato**, con la forza della prova: lo stesso numero di documento
  (``reference``), l'unica combinazione in cui gli importi tornano (``amount``),
  l'unico possibile nel caso (``only``), o dedotto dall'ordine quando sono tanti
  quanti (``order``);
- **non associabile**, con il motivo (``Unlinked``).

Quando i numeri non tornano e il file non ha un riferimento non si sceglie: due
fatture e un pagamento possono essere un acconto, una fattura cumulativa o un
errore, e il file non lo dice.

Con una colonna di importi o quantita' si confrontano anche i totali di ogni caso,
entro la tolleranza scelta (``Balance``): non serve sapere quale va con quale.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import fsum
from typing import Literal, get_args

from backend.eventlog.amounts import Tolerance, match_amounts
from backend.eventlog.comparisons import Spread, UnknownChoice, spread_of
from backend.eventlog.kpi import percentile
from backend.eventlog.mapping import ColumnMapping, parse_number
from backend.eventlog.model import CanonicalEvent, EventLog
from backend.eventlog.readers import Table

MIN_KINDS = 2
MAX_KINDS = 4
#: Una colonna e' il numero del documento se distingue i documenti di uno stesso caso
#: e torna uguale sul documento successivo, almeno in questa quota di casi.
MIN_REFERENCE_SHARE = 0.5
#: Il numero di un documento sta in un caso solo, almeno in questa quota di numeri.
MIN_OWN_SHARE = 0.9
#: Una colonna numerica e' l'importo del documento se cambia da un documento all'altro dello stesso
#: tipo, almeno in questa quota di casi. Altrimenti puo' descrivere il caso, e sommarla conterebbe due volte: si avverte.
MIN_AMOUNT_SHARE = 0.05

#: Il file "finisce" quando sono passati quasi tutti gli eventi: poche date sbagliate
#: nel futuro farebbero sembrare in ritardo tutto quello che era ancora in corso.
LOG_END_SHARE = 0.999

Linked = Literal["reference", "amount", "only", "order"]
Unlinked = Literal[
    "more_first",  # piu' documenti prima che dopo: quale resta scoperto non si sa
    "more_second",  # piu' documenti dopo che prima
    "no_second",  # il successivo non c'e'
    "recent",  # il successivo non c'e', ma il file finisce prima che sia tardi
    "second_cancelled",  # i successivi c'erano: annullati, ne lasciano scoperti dei precedenti
    "no_first",  # il precedente non c'e'
    "first_cancelled",  # i precedenti c'erano: annullati, ne lasciano scoperti dei successivi
    "other_reference",  # ci sono da entrambe le parti, con numeri diversi
    "several_ways",  # gli importi tornano in piu' di un modo
]
Outcome = Literal[Linked, Unlinked]
OUTCOMES: tuple[Outcome, ...] = (*get_args(Linked), *get_args(Unlinked))
#: ``early``: il documento successivo e' registrato prima del precedente. Si aggiunge all'esito, non lo sostituisce.
#: ``repeated``: lo stesso numero sta su piu' documenti successivi che precedenti, per esempio due pagamenti di una fattura.
#: ``over``, ``under``, ``ahead``: i totali del caso (``Balance``).
Compared = Literal["over", "under", "ahead"]
Finding = Literal[Outcome, "early", "repeated", Compared]

def _begins(*words: str) -> re.Pattern[str]:
    """Una parola che comincia cosi': "paga" non e' in "propaga"."""
    return re.compile(rf"\b(?:{'|'.join(words)})", re.IGNORECASE)


_CANCEL_WORDS = _begins("annull", "storn", "cancel", "revers", "void")
_NOT_A_DOCUMENT = _begins(
    "modific", "change", "s?blocc", "block", "unblock", "indicat", "elimin", "delete", "aggiorn", "update",
    "debit", "credit", "approv", "richie", "request", "promemoria", "remind",
)
#: Le parole con cui si riconosce un documento, nell'ordine in cui si seguono. Il pagamento
#: si prova per primo: "Paga fattura" e' un pagamento.
_KIND_WORDS = (
    _begins("consegn", "merc[ei]", "goods", "deliver", "ddt", "bolla"),
    _begins("fattur", "invoice"),
    _begins("paga", "pay", "paid", "clear invoice", "bonific", "incass"),
)


@dataclass(frozen=True, slots=True)
class DocumentKind:
    step: str
    #: Il passo che annulla l'ultimo documento valido di questo tipo.
    cancelled_by: str | None = None


@dataclass(frozen=True, slots=True)
class KindTotals:
    step: str
    cancelled_by: str | None
    recorded: int
    cancelled: int
    #: Annullamenti senza un documento valido prima: annullano qualcosa che il file non ha.
    stray_cancellations: int


@dataclass(frozen=True, slots=True)
class OutcomeTotals:
    outcome: Outcome
    cases: int
    firsts: int
    seconds: int


@dataclass(frozen=True, slots=True)
class Balance:
    """I totali dei casi che hanno documenti di entrambi i tipi."""

    cases: int
    balanced: int
    #: Il totale dei successivi supera quello dei precedenti, oltre la tolleranza.
    over: int
    under: int
    #: Alla fine torna, ma a un certo punto i successivi superavano i precedenti gia' registrati.
    ahead: int
    #: Casi con un importo mancante o non numerico: non si confrontano.
    unknown: int


@dataclass(frozen=True, slots=True)
class PairReport:
    first: str
    second: str
    #: Documenti validi, annullati esclusi: la somma degli esiti.
    firsts: int
    seconds: int
    outcomes: tuple[OutcomeTotals, ...]
    #: Dal documento al successivo, dove il successivo viene dopo.
    wait: Spread | None
    #: Coppie in cui il successivo e' registrato prima, e in quanti casi.
    early: int
    early_cases: int
    #: Casi con lo stesso numero su piu' documenti successivi che precedenti.
    repeated_cases: int
    #: ``None`` senza una colonna di importi.
    balance: Balance | None


@dataclass(frozen=True, slots=True)
class DocumentsReport:
    cases: int
    steps: tuple[str, ...]
    kinds: tuple[KindTotals, ...]
    pairs: tuple[PairReport, ...]
    #: Le colonne che possono essere il numero del documento.
    references: tuple[str, ...]
    reference: str | None
    #: Le colonne che possono essere l'importo o la quantita' del documento.
    amounts: tuple[str, ...]
    #: Colonne numeriche uguali su tutti i documenti di un caso: non dicono l'importo del singolo.
    flat_amounts: tuple[str, ...]
    amount: str | None
    #: Registrazioni in piu' di un documento gia' contato nel caso: stesso numero e stesso importo.
    #: Possono essere una fattura scritta per ogni consegna o due pagamenti uguali: lo sa il consulente.
    copies: int


@dataclass(frozen=True, slots=True)
class FoundCase:
    case_id: str
    #: Le righe del file che provano l'esito.
    rows: tuple[int, ...]


@dataclass(slots=True)
class _Document:
    end: datetime
    row: int | None
    reference: str
    amount: float | None = None
    #: La riga dell'annullamento.
    cancelled_at: int | None = None


@dataclass(slots=True)
class _Stack:
    """I documenti di un tipo in un caso."""

    valid: list[_Document] = field(default_factory=list)
    cancelled: list[_Document] = field(default_factory=list)
    stray: int = 0

    def cancel(self, reference: str, row: int | None) -> None:
        same = [document for document in self.valid if reference and document.reference == reference]
        target = (same or self.valid)[-1:]
        if not target:
            self.stray += 1
            return
        self.valid = [document for document in self.valid if document is not target[0]]
        target[0].cancelled_at = row
        self.cancelled.append(target[0])


@dataclass(slots=True)
class _Part:
    """Documenti di un caso con lo stesso esito."""

    outcome: Outcome
    firsts: list[_Document]
    seconds: list[_Document]


def suggest_kinds(log: EventLog) -> tuple[DocumentKind, ...]:
    """I documenti che si riconoscono dal nome dei passi; vuoto se sono meno di due."""
    counted = Counter(event.activity for event in log.events)
    kinds: dict[int, str] = {}
    cancels: dict[int, str] = {}
    for step, _ in counted.most_common():
        position = next((i for i in reversed(range(len(_KIND_WORDS))) if _KIND_WORDS[i].search(step)), None)
        if position is None:
            continue
        if _CANCEL_WORDS.search(step):
            cancels.setdefault(position, step)
        elif not _NOT_A_DOCUMENT.search(step):
            kinds.setdefault(position, step)
    if len(kinds) < MIN_KINDS:
        return ()
    return tuple(DocumentKind(kinds[position], cancels.get(position)) for position in sorted(kinds))


def match_documents(
    log: EventLog, table: Table, mapping: ColumnMapping, *,
    kinds: Sequence[DocumentKind] = (), reference: str | None = None,
    amount: str | None = None, tolerance: Tolerance = Tolerance(), once: bool = False,
) -> DocumentsReport:
    """Tutti i documenti del log con il loro esito. Senza scelte, i documenti riconosciuti dal nome.

    Raises:
        UnknownChoice: un passo che il log non ha, o una colonna che non e' il numero o l'importo del documento.
        ValueError: il log non ha eventi validi.
    """
    matcher = _Matcher(log, table, mapping, kinds, reference, amount, tolerance, once)
    return DocumentsReport(
        cases=len(log.cases()),
        steps=matcher.steps,
        kinds=matcher.totals(),
        pairs=tuple(matcher.pair(position) for position in range(len(matcher.kinds) - 1)),
        references=matcher.references,
        reference=reference,
        amounts=matcher.amounts,
        flat_amounts=matcher.flat_amounts,
        amount=amount,
        copies=matcher.copies(),
    )


def document_cases(
    log: EventLog, table: Table, mapping: ColumnMapping, *,
    kinds: Sequence[DocumentKind], reference: str | None, pair: int, finding: Finding, offset: int, limit: int,
    amount: str | None = None, tolerance: Tolerance = Tolerance(), once: bool = False,
) -> tuple[int, list[FoundCase]]:
    """Quanti casi hanno quell'esito fra due documenti, e una pagina di loro."""
    matcher = _Matcher(log, table, mapping, kinds, reference, amount, tolerance, once)
    if pair >= len(matcher.kinds) - 1:
        raise UnknownChoice("Questi due documenti non sono fra quelli scelti.")
    rows: dict[str, list[int]] = {}
    if finding in get_args(Compared):
        for case, state in matcher.balances(pair):
            if state == finding:
                compared = [document.row for stack in matcher.stacks(case, pair) for document in stack.valid]
                rows[case] = sorted(row for row in compared if row is not None)
        return len(rows), [FoundCase(case, tuple(found)) for case, found in list(rows.items())[offset:offset + limit]]
    for case, part in matcher.parts(pair):
        if finding == "early":
            documents = [document for link in _early(part) for document in link]
        elif finding == "repeated":
            documents = [*part.firsts, *part.seconds] if _repeated(part) else []
        elif part.outcome == finding:
            documents = [*part.firsts, *part.seconds, *matcher.voided(case, pair, finding)]
        else:
            continue
        if documents:
            proof = (row for document in documents for row in (document.row, document.cancelled_at))
            rows.setdefault(case, []).extend(row for row in proof if row is not None)
    page = list(rows.items())[offset:offset + limit]
    return len(rows), [FoundCase(case, tuple(sorted(set(found)))) for case, found in page]


class _Matcher:
    def __init__(
        self, log: EventLog, table: Table, mapping: ColumnMapping, kinds: Sequence[DocumentKind], reference: str | None,
        amount: str | None = None, tolerance: Tolerance = Tolerance(), once: bool = False,
    ) -> None:
        if not log.events:
            raise ValueError("Il log non contiene eventi validi: non ci sono documenti da associare.")
        self.steps = tuple(name for name, _ in Counter(event.activity for event in log.events).most_common())
        self.kinds = tuple(kinds) or suggest_kinds(log)
        self._check_kinds()
        self._table = table
        self._cases = log.cases()
        own, flat, decimals = self._amount_columns(mapping)
        # Il numero scelto per riconoscere il documento non e' un importo.
        self.amounts, self.flat_amounts = (tuple(name for name in names if name != reference) for names in (own, flat))
        self.references = tuple(name for name in self._reference_columns(mapping) if name not in decimals)
        if reference is not None and reference not in self.references:
            raise UnknownChoice(f"La colonna «{reference}» non distingue un documento dall'altro.")
        if amount is not None and amount not in (*self.amounts, *self.flat_amounts):
            raise UnknownChoice(f"La colonna «{amount}» non contiene importi o quantità.")
        self._mapping = mapping
        self._tolerance = tolerance
        self._once = once
        self._amount = table.header.index(amount) if amount is not None else None
        column = table.header.index(reference) if reference is not None else None
        self._stacks = {case: self._read(events, column) for case, events in self._cases.items()}
        moments = sorted(event.end for event in log.events)
        self._log_end = moments[int((len(moments) - 1) * LOG_END_SHARE)]

    def _check_kinds(self) -> None:
        chosen = [kind.step for kind in self.kinds]
        cancels = [kind.cancelled_by for kind in self.kinds if kind.cancelled_by]
        for step in (*chosen, *cancels):
            if step not in self.steps:
                raise UnknownChoice(f"Il passo «{step}» non è nel log.")
        if self.kinds and not MIN_KINDS <= len(self.kinds) <= MAX_KINDS:
            raise UnknownChoice(f"Scegli da {MIN_KINDS} a {MAX_KINDS} documenti.")
        if len({*chosen, *cancels}) < len(chosen) + len(cancels):
            raise UnknownChoice("Ogni passo può comparire una volta sola: un documento diverso dall'altro e dal suo annullamento.")

    def _cell(self, event: CanonicalEvent, column: int | None) -> str:
        if column is None or not event.source_row:
            return ""
        return self._table.rows[event.source_row - 2][column].strip()

    def _read(self, events: list[CanonicalEvent], column: int | None) -> tuple[_Stack, ...]:
        stacks = tuple(_Stack() for _ in self.kinds)
        records = {kind.step: stack for kind, stack in zip(self.kinds, stacks, strict=True)}
        cancels = {kind.cancelled_by: stack for kind, stack in zip(self.kinds, stacks, strict=True) if kind.cancelled_by}
        for event in events:
            if (stack := records.get(event.activity)) is not None:
                stack.valid.append(_Document(
                    event.end, event.source_row, self._cell(event, column),
                    parse_number(self._cell(event, self._amount), self._mapping.numbers) if self._amount is not None else None,
                ))
            elif (stack := cancels.get(event.activity)) is not None:
                stack.cancel(self._cell(event, column), event.source_row)
        return stacks

    def _reference_columns(self, mapping: ColumnMapping) -> tuple[str, ...]:
        """Un numero d'ordine e' uguale su tutto il caso, un utente non torna sul documento dopo: nessuno dei due lega."""
        skipped = mapping.structure() | {mapping.resource, mapping.role, mapping.cost}
        columns = [position for position, name in enumerate(self._table.header) if name not in skipped]
        order = {kind.step: position for position, kind in enumerate(self.kinds)}
        several, apart = 0, Counter[int]()
        both, shared = Counter[int](), Counter[int]()
        for events in self._cases.values():
            by_kind: dict[int, list[CanonicalEvent]] = defaultdict(list)
            for event in events:
                if event.activity in order:
                    by_kind[order[event.activity]].append(event)
            repeated = [group for group in by_kind.values() if len(group) > 1]
            if not repeated:
                continue
            several += 1
            for column in columns:
                values = {kind: {self._cell(event, column) for event in group} - {""} for kind, group in by_kind.items()}
                apart[column] += any(len(values[kind]) > 1 for kind, group in by_kind.items() if len(group) > 1)
                pairs = [(values[kind], values[kind + 1]) for kind in values if values[kind] and values.get(kind + 1)]
                both[column] += bool(pairs)
                shared[column] += any(first & second for first, second in pairs)
        linking = [column for column in columns if both[column] and shared[column] >= both[column] * MIN_REFERENCE_SHARE]
        telling = [column for column in linking if apart[column] >= several * MIN_REFERENCE_SHARE]
        own = self._only_on_documents([column for column in linking if column not in telling])
        return tuple(self._table.header[column] for column in (*telling, *own))

    def _only_on_documents(self, columns: list[int]) -> list[int]:
        """Le colonne uguali su tutto il caso che sono comunque il numero di un documento: una fattura sola, scritta piu' volte.

        Il numero d'ordine sta su ogni passo; quello del documento manca su qualcuno, e non torna in altri casi.
        """
        filled: dict[int, set[str]] = {column: set() for column in columns}
        cases_of: dict[int, dict[str, set[str]]] = {column: defaultdict(set) for column in columns}
        for case, events in self._cases.items():
            for event in events:
                for column in columns:
                    if value := self._cell(event, column):
                        filled[column].add(event.activity)
                        cases_of[column][value].add(case)
        return [
            column for column in columns
            if len(filled[column]) < len(self.steps)
            and sum(len(cases) == 1 for cases in cases_of[column].values()) >= len(cases_of[column]) * MIN_OWN_SHARE
        ]

    def _amount_columns(self, mapping: ColumnMapping) -> tuple[tuple[str, ...], tuple[str, ...], set[str]]:
        """Le colonne numeriche: quelle che cambiano da un documento all'altro, quelle uguali su tutto il caso, e quali hanno decimali.

        Un numero con i decimali e' un importo: due documenti con lo stesso importo non hanno per questo lo stesso numero.
        """
        skipped = mapping.structure() | {mapping.resource, mapping.role}
        chosen = {kind.step for kind in self.kinds}
        repeated: list[list[CanonicalEvent]] = []
        values: dict[int, set[str]] = {position: set() for position, name in enumerate(self._table.header) if name not in skipped}
        for events in self._cases.values():
            by_kind: dict[str, list[CanonicalEvent]] = defaultdict(list)
            for event in events:
                if event.activity in chosen and event.source_row:
                    by_kind[event.activity].append(event)
                    row = self._table.rows[event.source_row - 2]
                    for position, seen in values.items():
                        seen.add(row[position])
            repeated += [group for group in by_kind.values() if len(group) > 1]
        own: list[str] = []
        flat: list[str] = []
        decimals: set[str] = set()
        for position, seen in values.items():
            texts = {text.strip() for text in seen} - {""}
            if len(texts) < 2 or any(parse_number(text, mapping.numbers) is None for text in texts):
                continue
            if any(mapping.numbers.decimal in text for text in texts):
                decimals.add(self._table.header[position])
            differ = sum(len({self._cell(event, position) for event in group}) > 1 for group in repeated)
            (own if differ >= len(repeated) * MIN_AMOUNT_SHARE else flat).append(self._table.header[position])
        return tuple(own), tuple(flat), decimals

    def stacks(self, case: str, position: int) -> tuple[_Stack, _Stack]:
        return self._stacks[case][position], self._stacks[case][position + 1]

    def balances(self, position: int) -> Iterator[tuple[str, Literal["balanced", "unknown", Compared]]]:
        """Caso per caso, se i totali dei due documenti tornano. Solo dove ci sono entrambi."""
        if self._amount is None:
            return
        for case in self._stacks:
            first, second = self.stacks(case, position)
            if first.valid and second.valid:
                counted = _distinct if self._once else list
                yield case, _balance(counted(first.valid), counted(second.valid), self._tolerance)

    def copies(self) -> int:
        if self._amount is None:
            return 0
        return sum(len(stack.valid) - len(_distinct(stack.valid)) for stacks in self._stacks.values() for stack in stacks)

    def _balance_report(self, position: int) -> Balance | None:
        if self._amount is None:
            return None
        found = Counter(state for _, state in self.balances(position))
        return Balance(
            cases=found.total(), balanced=found["balanced"], over=found["over"], under=found["under"],
            ahead=found["ahead"], unknown=found["unknown"],
        )

    def totals(self) -> tuple[KindTotals, ...]:
        return tuple(
            KindTotals(
                step=kind.step,
                cancelled_by=kind.cancelled_by,
                recorded=sum(len(stacks[i].valid) + len(stacks[i].cancelled) for stacks in self._stacks.values()),
                cancelled=sum(len(stacks[i].cancelled) for stacks in self._stacks.values()),
                stray_cancellations=sum(stacks[i].stray for stacks in self._stacks.values()),
            )
            for i, kind in enumerate(self.kinds)
        )

    def pair(self, position: int) -> PairReport:
        cases: Counter[Outcome] = Counter()
        firsts: Counter[Outcome] = Counter()
        seconds: Counter[Outcome] = Counter()
        waits: list[float] = []
        early, early_cases, repeated_cases = 0, set[str](), set[str]()
        seen: set[tuple[str, Outcome]] = set()
        for case, part in self.parts(position):
            if (case, part.outcome) not in seen:
                seen.add((case, part.outcome))
                cases[part.outcome] += 1
            firsts[part.outcome] += len(part.firsts)
            seconds[part.outcome] += len(part.seconds)
            waits += [wait for first, second in _links(part) if (wait := (second.end - first.end).total_seconds()) >= 0]
            if _repeated(part):
                repeated_cases.add(case)
            if before := len(list(_early(part))):
                early += before
                early_cases.add(case)
        return PairReport(
            first=self.kinds[position].step,
            second=self.kinds[position + 1].step,
            firsts=firsts.total(),
            seconds=seconds.total(),
            outcomes=tuple(
                OutcomeTotals(outcome, cases[outcome], firsts[outcome], seconds[outcome])
                for outcome in OUTCOMES if cases[outcome]
            ),
            wait=spread_of(waits),
            early=early,
            early_cases=len(early_cases),
            repeated_cases=len(repeated_cases),
            balance=self._balance_report(position),
        )

    def parts(self, position: int) -> Iterator[tuple[str, _Part]]:
        """Caso per caso, i documenti dei due tipi divisi per esito."""
        found: list[tuple[str, _Part]] = []
        for case, stacks in self._stacks.items():
            first, second = stacks[position], stacks[position + 1]
            found += [(case, part) for part in _match(first, second, self._tolerance)]
        waits = [
            wait for _, part in found for one, other in _links(part) if (wait := (other.end - one.end).total_seconds()) >= 0
        ]
        # Un documento senza il successivo e' in ritardo solo se il file dura abbastanza da vederlo:
        # nove successivi su dieci arrivano entro questo tempo.
        late = timedelta(seconds=percentile(sorted(waits), 0.9)) if waits else timedelta(0)
        for case, part in found:
            if part.outcome != "no_second":
                yield case, part
                continue
            recent = [document for document in part.firsts if document.end + late > self._log_end]
            due = [document for document in part.firsts if document.end + late <= self._log_end]
            if due:
                yield case, _Part("no_second", due, [])
            if recent:
                yield case, _Part("recent", recent, [])

    def voided(self, case: str, position: int, finding: Finding) -> list[_Document]:
        """I documenti annullati che spiegano l'esito."""
        side = {"first_cancelled": position, "second_cancelled": position + 1}.get(finding)
        return self._stacks[case][side].cancelled if side is not None else []


def _distinct(documents: list[_Document]) -> list[_Document]:
    """La prima registrazione di ogni documento: senza numero o senza importo ognuna vale per se'."""
    seen: set[tuple[str, float]] = set()
    kept = []
    for document in documents:
        if document.reference and document.amount is not None:
            if (key := (document.reference, document.amount)) in seen:
                continue
            seen.add(key)
        kept.append(document)
    return kept


def _balance(firsts: list[_Document], seconds: list[_Document], tolerance: Tolerance) -> Literal["balanced", "unknown", Compared]:
    before = [(document.end, document.amount) for document in firsts if document.amount is not None]
    after = [(document.end, document.amount) for document in seconds if document.amount is not None]
    if len(before) < len(firsts) or len(after) < len(seconds):
        return "unknown"
    due = fsum(amount for _, amount in before)
    gap = fsum(amount for _, amount in after) - due
    if abs(gap) > tolerance.of(due):
        return "over" if gap > 0 else "under"
    for moment, _ in after:
        so_far = fsum(amount for end, amount in before if end <= moment)
        if fsum(amount for end, amount in after if end <= moment) - so_far > tolerance.of(due):
            return "ahead"
    return "balanced"


def _by_amount(firsts: list[_Document], seconds: list[_Document], tolerance: Tolerance) -> Iterator[_Part]:
    """Le parti che gli importi dimostrano; se ne manca uno, un'altra combinazione potrebbe essere quella giusta."""
    ones = [document.amount for document in firsts if document.amount is not None]
    others = [document.amount for document in seconds if document.amount is not None]
    if len(ones) < len(firsts) or len(others) < len(seconds):
        return
    found = match_amounts(ones, others, tolerance)
    outcomes: tuple[tuple[Outcome, tuple], ...] = (("amount", found.certain), ("order", found.by_order), ("several_ways", found.ambiguous))
    for outcome, groups in outcomes:
        for before, after in groups:
            yield _Part(outcome, [firsts[position] for position in before], [seconds[position] for position in after])


def _match(first: _Stack, second: _Stack, tolerance: Tolerance) -> Iterator[_Part]:
    firsts, seconds = first.valid, second.valid
    shared = {document.reference for document in firsts} & {document.reference for document in seconds} - {""}
    for reference in sorted(shared):
        yield _Part(
            "reference",
            [document for document in firsts if document.reference == reference],
            [document for document in seconds if document.reference == reference],
        )
    firsts = [document for document in firsts if document.reference not in shared]
    seconds = [document for document in seconds if document.reference not in shared]
    for part in _by_amount(firsts, seconds, tolerance):
        yield part
        firsts = [document for document in firsts if all(document is not known for known in part.firsts)]
        seconds = [document for document in seconds if all(document is not known for known in part.seconds)]
    if not firsts and not seconds:
        return
    outcome: Outcome
    if not seconds:
        outcome = "second_cancelled" if _could_be(second.cancelled, firsts) else "no_second"
    elif not firsts:
        outcome = "first_cancelled" if _could_be(first.cancelled, seconds) else "no_first"
    elif all(document.reference for document in (*firsts, *seconds)):
        outcome = "other_reference"
    elif len(firsts) == len(seconds):
        outcome = "only" if len(firsts) == 1 else "order"
    elif (missing := len(firsts) - len(seconds)) > 0:
        outcome = "second_cancelled" if _could_be(second.cancelled, firsts) >= missing else "more_first"
    else:
        outcome = "first_cancelled" if _could_be(first.cancelled, seconds) >= -missing else "more_second"
    yield _Part(outcome, firsts, seconds)


def _could_be(cancelled: list[_Document], uncovered: list[_Document]) -> int:
    """Quanti annullati possono essere il compagno di un documento rimasto scoperto: numeri diversi li escludono."""
    numbers = {document.reference for document in uncovered}
    return sum("" in numbers or document.reference in numbers | {""} for document in cancelled)


def _links(part: _Part) -> Iterator[tuple[_Document, _Document]]:
    """Le coppie associate. Con piu' documenti sotto lo stesso numero, ogni successivo parte dal primo."""
    if part.outcome == "amount":
        # Un gruppo ha un documento solo da almeno una delle due parti.
        yield from ((first, second) for first in part.firsts for second in part.seconds)
    elif part.outcome == "reference" and len(part.firsts) != len(part.seconds):
        yield from ((part.firsts[0], second) for second in part.seconds)
    elif part.outcome in get_args(Linked):
        yield from zip(part.firsts, part.seconds, strict=True)


def _early(part: _Part) -> Iterator[tuple[_Document, _Document]]:
    return ((first, second) for first, second in _links(part) if second.end < first.end)


def _repeated(part: _Part) -> bool:
    return part.outcome == "reference" and len(part.seconds) > len(part.firsts)
