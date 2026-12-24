"""Le regole di compliance del consulente, controllate caso per caso sul log reale.

Una regola ha una di otto forme (``RuleKind``) e, se serve, una condizione su una
colonna del file: «prima di «Paga fattura» deve esserci «Registra fattura», solo se
l'importo e' almeno 10.000». Non serve un disegno.

Ogni caso ha uno di quattro esiti, e nessuno si indovina:

- ``respected`` / ``violated``: i dati bastano per dirlo;
- ``unknown``: non bastano, e si dice perche' (caso ancora aperto, iniziato prima
  dell'estrazione, due passi alla stessa ora, persona non registrata...);
- ``not_applicable``: la regola non riguarda quel caso.

Una mancanza e' una violazione solo se il caso e' concluso: in un caso aperto il
passo puo' ancora arrivare. Quali passi concludono un caso lo decide il consulente.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.eventlog.coverage import cut_cases, usual_period
from backend.eventlog.mapping import ColumnMapping, parse_number
from backend.eventlog.model import CanonicalEvent, EventLog, last_event
from backend.eventlog.readers import Table

RuleKind = Literal["must_happen", "must_not_happen", "before", "after", "at_most", "different_people", "not_together", "right_after"]
#: Le forme che riguardano due passi.
TWO_STEPS: frozenset[RuleKind] = frozenset({"before", "after", "different_people", "not_together", "right_after"})
Operator = Literal["at_least", "more_than", "at_most", "less_than", "is", "is_not"]
Outcome = Literal["respected", "violated", "unknown", "not_applicable"]
OUTCOMES: tuple[Outcome, ...] = ("violated", "unknown", "respected", "not_applicable")
Reason = Literal[
    # violata
    "missing", "happened", "wrong_order", "too_few", "late", "too_many", "same_person", "both", "not_next",
    # non si puo' sapere
    "still_open", "cut_at_start", "same_time", "no_person", "no_value", "changing_value", "not_a_number",
]
ProblemCode = Literal["unknown_step", "unknown_column", "no_people_column"]

MAX_RULES = 30
#: Le condizioni di una regola oltre alla prima.
MAX_MORE_CONDITIONS = 4
#: Cosi' molti gestionali scrivono «nessuno»: due passi con questo nome non li ha fatti la stessa persona.
NOBODY = frozenset({"none", "null", "n/a", "na", "nan", "nd", "n.d.", "-", "unknown", "sconosciuto", "nessuno"})
#: Colonne con piu' valori di cosi' non si scelgono da un elenco.
MAX_VALUES = 50

Case = list[CanonicalEvent]


class _Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class RuleCondition(_Spec):
    """La regola vale solo per i casi in cui la colonna ha questo valore."""

    column: str = Field(min_length=1, max_length=200)
    operator: Operator
    #: Per ``is`` e ``is_not``.
    value: str | None = Field(default=None, min_length=1, max_length=200)
    #: Per i confronti fra numeri.
    number: float | None = Field(default=None, allow_inf_nan=False)

    @model_validator(mode="after")
    def _one_value(self) -> Self:
        if self.operator in ("is", "is_not"):
            if self.value is None or self.number is not None:
                raise ValueError("indica il valore da cercare")
        elif self.number is None or self.value is not None:
            raise ValueError("indica il numero con cui confrontare")
        return self


class Rule(_Spec):
    kind: RuleKind
    #: Il passo di cui parla la regola; in ``before`` e' quello che deve venire prima.
    step: str = Field(min_length=1, max_length=500)
    other: str | None = Field(default=None, min_length=1, max_length=500)
    #: Solo ``after``: entro quanti giorni di calendario.
    within_days: float | None = Field(default=None, gt=0, le=3650)
    #: Solo ``before``: ogni ``other`` vuole uno ``step`` precedente tutto suo, non basta il primo.
    each: bool = False
    #: Solo ``at_most``.
    times: int | None = Field(default=None, ge=1, le=1000)
    when: RuleCondition | None = None
    #: Altre condizioni: la regola vale solo per i casi che le soddisfano tutte.
    also: tuple[RuleCondition, ...] = Field(default=(), max_length=MAX_MORE_CONDITIONS)

    @model_validator(mode="after")
    def _matches_its_kind(self) -> Self:
        if (self.other is not None) != (self.kind in TWO_STEPS):
            raise ValueError("questa forma di regola riguarda " + ("due passi" if self.kind in TWO_STEPS else "un passo solo"))
        if self.other == self.step:
            raise ValueError("i due passi della regola devono essere diversi")
        if self.within_days is not None and self.kind != "after":
            raise ValueError("i giorni si indicano solo per un passo che deve arrivare dopo")
        if self.also and self.when is None:
            raise ValueError("la prima condizione va in «when»")
        if self.each and self.kind != "before":
            raise ValueError("un passo per ognuno si chiede solo per un passo che deve venire prima")
        if (self.times is not None) != (self.kind == "at_most"):
            raise ValueError("le volte si indicano solo, e sempre, per «al massimo»")
        return self

    @property
    def conditions(self) -> tuple[RuleCondition, ...]:
        return (self.when, *self.also) if self.when else ()


@dataclass(frozen=True, slots=True)
class Verdict:
    outcome: Outcome
    reason: Reason | None = None
    #: Le righe del file che lo dimostrano.
    rows: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class Problem:
    """Perche' una regola non si puo' controllare su questo log."""

    code: ProblemCode
    name: str | None = None


@dataclass(frozen=True, slots=True)
class RuleResult:
    counts: dict[Outcome, int]
    #: Quanti casi per ogni motivo, violazioni e «non si puo' sapere» insieme.
    reasons: dict[Reason, int]
    problem: Problem | None = None


@dataclass(frozen=True, slots=True)
class RulesReport:
    cases: int
    concluded: int
    closed_by: tuple[str, ...]
    #: Gli altri passi a cui si fermano i casi non conclusi, i piu' frequenti prima.
    other_endings: tuple[tuple[str, int], ...]
    steps: tuple[str, ...]
    results: tuple[RuleResult, ...]


@dataclass(frozen=True, slots=True)
class CaseVerdict:
    case_id: str
    outcome: Outcome
    reason: Reason | None
    rows: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class ColumnChoice:
    """Una colonna su cui si puo' mettere una condizione, con cio' che contiene."""

    name: str
    number: bool
    minimum: float | None
    maximum: float | None
    #: Tutti i valori se sono pochi, altrimenti vuoto.
    values: tuple[str, ...]


# --------------------------------------------------------------------------- #
# Le domande
# --------------------------------------------------------------------------- #


def check_rules(
    log: EventLog, table: Table, mapping: ColumnMapping, rules: Sequence[Rule], *,
    closed_by: Sequence[str] = (), known: dict[tuple, RuleResult] | None = None,
) -> RulesReport:
    """Ogni regola su ogni caso. ``closed_by`` sono i passi che concludono un caso; senza, l'ultimo piu' frequente.

    I passi di ``closed_by`` che il log non ha si ignorano: le regole sono del
    processo, e un altro log puo' chiamare i finali in un altro modo.

    ``known`` tiene gli esiti gia' calcolati **su questo stesso log**: aggiungere una regola
    controlla solo quella. Chi lo passa lo butta quando cambia il log o il mapping.
    """
    checker = _Checker(log, table, mapping, closed_by)
    known = {} if known is None else known
    results = []
    for rule in rules:
        key = (checker.closed_by, rule.model_dump_json())
        if key not in known:
            known[key] = _result(checker, rule)
        results.append(known[key])
    open_ends = Counter(last_event(events).activity for case, events in checker.cases.items() if case not in checker.concluded)
    return RulesReport(
        cases=len(checker.cases),
        concluded=len(checker.concluded),
        closed_by=checker.closed_by,
        other_endings=tuple(open_ends.most_common(5)),
        steps=checker.steps,
        results=tuple(results),
    )


def _result(checker: _Checker, rule: Rule) -> RuleResult:
    problem = checker.problem(rule)
    if problem is not None:
        return RuleResult({}, {}, problem)
    verdicts = [verdict for _, verdict in checker.verdicts(rule)]
    counts = Counter(verdict.outcome for verdict in verdicts)
    reasons = Counter(verdict.reason for verdict in verdicts if verdict.reason)
    return RuleResult({outcome: counts[outcome] for outcome in OUTCOMES}, dict(reasons.most_common()))


def rule_cases(
    log: EventLog, table: Table, mapping: ColumnMapping, rule: Rule, *,
    closed_by: Sequence[str], outcome: Outcome, offset: int, limit: int,
) -> tuple[int, list[CaseVerdict]]:
    """Quanti casi hanno quell'esito, e una pagina di loro."""
    checker = _Checker(log, table, mapping, closed_by)
    if checker.problem(rule) is not None:
        return 0, []
    found = [
        CaseVerdict(case, verdict.outcome, verdict.reason, verdict.rows)
        for case, verdict in checker.verdicts(rule) if verdict.outcome == outcome
    ]
    return len(found), found[offset:offset + limit]


def condition_columns(log: EventLog, table: Table, mapping: ColumnMapping) -> tuple[ColumnChoice, ...]:
    """Le colonne su cui si puo' mettere una condizione: non quelle di caso, passo e tempi."""
    first_rows = [table.rows[events[0].source_row - 2] for events in log.cases().values() if events[0].source_row]
    choices = []
    for position, name in enumerate(table.header):
        if name in mapping.structure():
            continue
        values = {row[position].strip() for row in first_rows} - {""}
        if not values:
            continue
        numbers = [number for value in values if (number := parse_number(value, mapping.numbers)) is not None]
        is_number = len(numbers) == len(values)
        choices.append(ColumnChoice(
            name=name,
            number=is_number,
            minimum=min(numbers) if is_number else None,
            maximum=max(numbers) if is_number else None,
            values=tuple(sorted(values)) if len(values) <= MAX_VALUES else (),
        ))
    return tuple(choices)


def count_outcomes(log: EventLog, rule: Rule) -> Counter[Outcome]:
    """Gli esiti di una regola sui casi di una simulazione: tutti arrivano in fondo, nessuno e' tagliato.

    Un passo che la simulazione non fa non e' un errore: e' un passo che non c'e'. La
    condizione della regola non si guarda, perche' un caso simulato non ha quelle colonne.
    """
    checker = _Checker(log, Table((), ()), None, (), whole=True)
    return Counter(verdict.outcome for _, verdict in checker.verdicts(rule.model_copy(update={"when": None, "also": ()})))


# --------------------------------------------------------------------------- #
# Il controllo di un caso
# --------------------------------------------------------------------------- #


class _Checker:
    def __init__(
        self, log: EventLog, table: Table, mapping: ColumnMapping | None, closed_by: Sequence[str], *, whole: bool = False
    ) -> None:
        self.cases = log.cases()
        self.steps = tuple(name for name, _ in Counter(event.activity for event in log.events).most_common())
        self._table = table
        self._mapping = mapping
        endings = Counter(last_event(events).activity for events in self.cases.values())
        known = tuple(step for step in dict.fromkeys(closed_by) if step in self.steps)
        self.closed_by = known or tuple(step for step, _ in endings.most_common(1))
        self.concluded = {
            case for case, events in self.cases.items() if any(event.activity in self.closed_by for event in events)
        }
        period = usual_period(log.events)
        if whole:
            self.concluded = set(self.cases)
        self._cut_at_start = set[str]() if whole else cut_cases(self.cases, period)[0]
        self._log_end = period[1] if period else max((event.end for event in log.events), default=None)

    def problem(self, rule: Rule) -> Problem | None:
        for step in (rule.step, rule.other):
            if step is not None and step not in self.steps:
                return Problem("unknown_step", step)
        for condition in rule.conditions:
            if condition.column not in self._table.header:
                return Problem("unknown_column", condition.column)
        if rule.kind == "different_people" and (self._mapping is None or self._mapping.resource is None):
            return Problem("no_people_column")
        return None

    def verdicts(self, rule: Rule) -> list[tuple[str, Verdict]]:
        check = {
            "must_happen": self._must_happen,
            "must_not_happen": self._must_not_happen,
            "before": self._before,
            "after": self._after,
            "at_most": self._at_most,
            "different_people": self._different_people,
            "not_together": self._not_together,
            "right_after": self._right_after,
        }[rule.kind]
        found = []
        for case, events in self.cases.items():
            verdict = self._concerns(rule.conditions, events)
            found.append((case, verdict or check(rule, case, events)))
        return found

    def _concerns(self, conditions: Sequence[RuleCondition], events: Case) -> Verdict | None:
        """Una condizione falsa basta a escludere il caso, anche se di un'altra non si sa il valore."""
        verdicts = [verdict for condition in conditions if (verdict := self._applies(condition, events))]
        return next((verdict for verdict in verdicts if verdict.outcome == "not_applicable"), verdicts[0] if verdicts else None)

    def _applies(self, condition: RuleCondition, events: Case) -> Verdict | None:
        """``None`` se la regola riguarda il caso; altrimenti l'esito che ne segue."""
        position = self._table.header.index(condition.column)
        values = {self._table.rows[event.source_row - 2][position].strip() for event in events if event.source_row} - {""}
        if not values:
            return Verdict("unknown", "no_value")
        answers: set[bool | None] = {_meets(condition, value, self._mapping) for value in values}
        if None in answers:
            return Verdict("unknown", "not_a_number")
        if len(answers) > 1:
            return Verdict("unknown", "changing_value")
        return None if answers == {True} else Verdict("not_applicable")

    def _unseen(self, case: str, *, before: bool = True, after: bool = True) -> Verdict | None:
        """Se una parte del caso non si vede, quello che manca potrebbe essere li'."""
        if after and case not in self.concluded:
            return Verdict("unknown", "still_open")
        if before and case in self._cut_at_start:
            return Verdict("unknown", "cut_at_start")
        return None

    def _must_happen(self, rule: Rule, case: str, events: Case) -> Verdict:
        done = _of(events, rule.step)
        if done:
            return Verdict("respected", rows=_rows(done[:1]))
        return self._unseen(case) or Verdict("violated", "missing")

    def _must_not_happen(self, rule: Rule, case: str, events: Case) -> Verdict:
        done = _of(events, rule.step)
        if done:
            return Verdict("violated", "happened", _rows(done))
        return self._unseen(case) or Verdict("respected")

    def _at_most(self, rule: Rule, case: str, events: Case) -> Verdict:
        assert rule.times is not None
        done = _of(events, rule.step)
        if len(done) > rule.times:
            return Verdict("violated", "too_many", _rows(done))
        return self._unseen(case) or Verdict("respected", rows=_rows(done))

    def _before(self, rule: Rule, case: str, events: Case) -> Verdict:
        """Alla prima volta di ``other``, ``step`` e' gia' finito. Se ``other`` si rifa', vale a maggior ragione."""
        assert rule.other is not None
        later = _of(events, rule.other)
        if not later:
            return Verdict("not_applicable")
        if rule.each:
            return self._before_each(case, _of(events, rule.step), later)
        first = min(later, key=_begin)
        done = _of(events, rule.step)
        early = [event for event in done if event.end < _begin(first)]
        if early:
            return Verdict("respected", rows=_rows([early[0], first]))
        together = [event for event in done if event.end == _begin(first)]
        if together:
            return Verdict("unknown", "same_time", _rows([together[0], first]))
        unseen = self._unseen(case, after=False)
        if unseen:
            return unseen
        return Verdict("violated", "wrong_order" if done else "missing", _rows([first, *done[:1]]))

    def _before_each(self, case: str, done: Case, later: Case) -> Verdict:
        """Ogni ``later`` consuma uno dei ``done`` finiti prima: due pagamenti chiedono due fatture."""
        uncovered = _uncovered(done, later, together=False)
        if not uncovered:
            return Verdict("respected", rows=_rows([*done, *later]))
        # Quelli scoperti anche contando i passi alla stessa ora lo sono di sicuro.
        surely = _uncovered(done, later, together=True)
        if not surely:
            return Verdict("unknown", "same_time", _rows([*done, *uncovered]))
        unseen = self._unseen(case, after=False)
        if unseen:
            return unseen
        reason: Reason = "missing" if not done else "too_few" if len(done) < len(later) else "wrong_order"
        return Verdict("violated", reason, _rows([*surely, *done]))

    def _after(self, rule: Rule, case: str, events: Case) -> Verdict:
        """Ogni volta che ``step`` finisce, ``other`` arriva dopo, entro i giorni indicati. Vale l'esito peggiore."""
        assert rule.other is not None
        starts = _of(events, rule.step)
        if not starts:
            return Verdict("not_applicable")
        followers = sorted(_of(events, rule.other), key=lambda event: event.end)
        verdicts = [self._followed(rule, case, start, followers) for start in starts]
        return min(verdicts, key=lambda verdict: OUTCOMES.index(verdict.outcome))

    def _followed(self, rule: Rule, case: str, start: CanonicalEvent, followers: Case) -> Verdict:
        limit = start.end + timedelta(days=rule.within_days) if rule.within_days is not None else None
        following = next((event for event in followers if event.end > start.end), None)
        if following is not None and (limit is None or following.end <= limit):
            return Verdict("respected", rows=_rows([start, following]))
        together = next((event for event in followers if event.end == start.end), None)
        if together is not None:
            return Verdict("unknown", "same_time", _rows([start, together]))
        if following is not None:
            return Verdict("violated", "late", _rows([start, following]))
        # Non e' arrivato. Il termine scaduto basta, anche se il caso e' aperto.
        if limit is not None and self._log_end is not None and self._log_end > limit:
            return Verdict("violated", "late" if case not in self.concluded else "missing", _rows([start]))
        return self._unseen(case, before=False) or Verdict("violated", "missing", _rows([start]))

    def _different_people(self, rule: Rule, case: str, events: Case) -> Verdict:
        assert rule.other is not None
        ones, others = _of(events, rule.step), _of(events, rule.other)
        if not ones or not others:
            return Verdict("not_applicable")
        same = next(((a, b) for a in ones for b in others if _person(a) and _person(a) == _person(b)), None)
        if same:
            return Verdict("violated", "same_person", _rows(same))
        if not all(map(_person, [*ones, *others])):
            return Verdict("unknown", "no_person", _rows([event for event in (*ones, *others) if not _person(event)]))
        return Verdict("respected", rows=_rows([ones[0], others[0]]))

    def _not_together(self, rule: Rule, case: str, events: Case) -> Verdict:
        """In un caso c'e' un passo oppure l'altro."""
        assert rule.other is not None
        ones, others = _of(events, rule.step), _of(events, rule.other)
        if ones and others:
            return Verdict("violated", "both", _rows([ones[0], others[0]]))
        if not ones and not others:
            return Verdict("not_applicable")
        return self._unseen(case) or Verdict("respected", rows=_rows([*ones, *others][:1]))

    def _right_after(self, rule: Rule, case: str, events: Case) -> Verdict:
        """Dopo ogni ``step`` il primo evento del caso e' ``other``. Vale l'esito peggiore."""
        starts = _of(events, rule.step)
        if not starts:
            return Verdict("not_applicable")
        return min((self._next(rule, case, start, events) for start in starts), key=lambda verdict: OUTCOMES.index(verdict.outcome))

    def _next(self, rule: Rule, case: str, start: CanonicalEvent, events: Case) -> Verdict:
        """Con la stessa ora l'ordine non si sa: si decide solo se ogni ordine possibile da' lo stesso esito."""
        together = [event for event in events if event is not start and event.end == start.end]
        later = [event for event in events if event.end > start.end]
        moment = min((event.end for event in later), default=None)
        possible = [*together, *(event for event in later if event.end == moment)]
        wanted = [event for event in possible if event.activity == rule.other]
        if possible and len(wanted) == len(possible) and later:
            return Verdict("respected", rows=_rows([start, wanted[0]]))
        if wanted:
            return Verdict("unknown", "same_time", _rows([start, *possible]))
        if later:
            return Verdict("violated", "not_next", _rows([start, *possible]))
        return self._unseen(case, before=False) or Verdict("violated", "missing", _rows([start]))


def _meets(condition: RuleCondition, value: str, mapping: ColumnMapping | None) -> bool | None:
    """Se il valore soddisfa la condizione; ``None`` se serviva un numero e non lo e'."""
    if condition.value is not None:
        return (value.casefold() == condition.value.casefold()) == (condition.operator == "is")
    number = parse_number(value, mapping.numbers) if mapping else None
    if number is None:
        return None
    limit = condition.number
    assert limit is not None
    if condition.operator == "at_least":
        return number >= limit
    if condition.operator == "more_than":
        return number > limit
    if condition.operator == "at_most":
        return number <= limit
    return number < limit


def _of(events: Case, step: str) -> Case:
    return [event for event in events if event.activity == step]


def _uncovered(done: Case, later: Case, *, together: bool) -> Case:
    """I ``later`` a cui non resta un ``done`` finito prima; ``together`` conta anche la stessa ora."""
    ends = sorted(event.end for event in done)
    used, left = 0, []
    for event in sorted(later, key=_begin):
        if used < len(ends) and (ends[used] < _begin(event) or (together and ends[used] == _begin(event))):
            used += 1
        else:
            left.append(event)
    return left


def _begin(event: CanonicalEvent) -> datetime:
    return event.start or event.end


def _person(event: CanonicalEvent) -> str | None:
    name = (event.resource or "").strip()
    return name if name and name.casefold() not in NOBODY else None


def _rows(events: Sequence[CanonicalEvent]) -> tuple[int, ...]:
    return tuple(event.source_row for event in events if event.source_row)
