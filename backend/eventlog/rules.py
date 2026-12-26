"""Le regole di compliance del consulente, controllate caso per caso sul log reale.

Una regola ha una forma (``RuleKind``) e, se serve, una condizione su una colonna del
file: «prima di «Paga fattura» deve esserci «Registra fattura», solo se l'importo e'
almeno 10.000». Non serve un disegno. Puo' parlare di un tipo di oggetto diverso dal
caso, e di quelli collegati: quelle le controlla ``object_rules``.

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
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.eventlog.coverage import cut_cases, usual_period
from backend.eventlog.mapping import ColumnMapping, parse_number
from backend.eventlog.model import CanonicalEvent, EventLog, last_event
from backend.eventlog.readers import Table

RuleKind = Literal[
    "must_happen", "must_not_happen", "before", "after", "at_most", "different_people", "not_together", "right_after",
    # Hanno bisogno di oggetti collegati, o di uno stato.
    "linked_count", "with_all", "not_while", "linked_amount",
    # La durata intera, senza un passo: lo SLA di un tipo di oggetto.
    "completed_within",
]
#: Le forme che riguardano due passi.
TWO_STEPS: frozenset[RuleKind] = frozenset({"before", "after", "different_people", "not_together", "right_after", "not_while"})
#: Le forme in cui l'altro passo puo' essere sugli oggetti collegati, e quelle che senza non hanno senso.
MAY_LINK: frozenset[RuleKind] = frozenset({"before", "after", "different_people", "not_together", "not_while"})
MUST_LINK: frozenset[RuleKind] = frozenset({"linked_count", "with_all", "linked_amount"})
#: Le forme che possono non avere un passo: parlano di tutti gli oggetti collegati, o della storia intera.
NO_STEP: frozenset[RuleKind] = frozenset({"linked_count", "linked_amount", "completed_within"})
Operator = Literal["at_least", "more_than", "at_most", "less_than", "is", "is_not"]
Outcome = Literal["respected", "violated", "unknown", "not_applicable"]
OUTCOMES: tuple[Outcome, ...] = ("violated", "unknown", "respected", "not_applicable")
Reason = Literal[
    # violata
    "missing", "happened", "wrong_order", "too_few", "late", "overdue", "too_many", "same_person", "both", "not_next",
    "no_linked", "too_few_linked", "too_many_linked", "not_with_all", "in_state", "amount_over", "amount_under",
    # non si puo' sapere
    "still_open", "cut_at_start", "same_time", "no_person", "no_value", "changing_value", "not_a_number", "unclear_link",
]
ProblemCode = Literal["unknown_step", "unknown_column", "no_people_column", "unknown_object", "same_object", "no_links", "step_not_on_object"]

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


class Linked(_Spec):
    """L'altro passo si cerca sugli oggetti di questo tipo collegati a quello della regola."""

    type: str = Field(min_length=1, max_length=200)
    #: Su tutti, o ne basta uno. Conta solo per ``before`` e ``after``.
    every: bool = True


class AmountCheck(_Spec):
    """L'importo dell'oggetto davanti alla somma degli oggetti collegati."""

    column: str = Field(min_length=1, max_length=200)
    linked_column: str = Field(min_length=1, max_length=200)
    #: La somma dei collegati rispetto all'importo dell'oggetto.
    total: Literal["at_most", "equal", "at_least"]
    tolerance_percent: float = Field(default=0, ge=0, le=100, allow_inf_nan=False)


class Rule(_Spec):
    kind: RuleKind
    #: Il passo di cui parla la regola; in ``before`` e' quello che deve venire prima. Manca solo in ``NO_STEP``.
    step: str | None = Field(default=None, min_length=1, max_length=500)
    other: str | None = Field(default=None, min_length=1, max_length=500)
    #: Solo ``after`` e ``completed_within``: entro quanti giorni di calendario.
    within_days: float | None = Field(default=None, gt=0, le=3650)
    #: Solo ``before``: ogni ``other`` vuole uno ``step`` precedente tutto suo, non basta il primo.
    each: bool = False
    #: ``at_most``, e il massimo di ``linked_count``.
    times: int | None = Field(default=None, ge=1, le=1000)
    #: Solo ``linked_count``.
    minimum: int | None = Field(default=None, ge=1, le=1000)
    #: Solo ``not_while``: il passo che chiude lo stato aperto da ``other``. Senza, lo stato non finisce.
    until: str | None = Field(default=None, min_length=1, max_length=500)
    amount: AmountCheck | None = None
    #: L'oggetto di cui parla la regola; senza, il caso del log.
    object_type: str | None = Field(default=None, min_length=1, max_length=200)
    linked: Linked | None = None
    when: RuleCondition | None = None
    #: Altre condizioni: la regola vale solo per i casi che le soddisfano tutte.
    also: tuple[RuleCondition, ...] = Field(default=(), max_length=MAX_MORE_CONDITIONS)

    @model_validator(mode="after")
    def _matches_its_kind(self) -> Self:
        if self.step is None and self.kind not in NO_STEP:
            raise ValueError("indica l'attività della regola")
        self._matches_its_objects()
        if (self.other is not None) != (self.kind in TWO_STEPS):
            raise ValueError("questa forma di regola riguarda " + ("due passi" if self.kind in TWO_STEPS else "un passo solo"))
        if self.other is not None and self.other == self.step and self.linked is None:
            raise ValueError("i due passi della regola devono essere diversi")
        if self.within_days is not None and self.kind not in ("after", "completed_within"):
            raise ValueError("i giorni si indicano solo per un passo che deve arrivare dopo, o per la durata intera")
        if self.kind == "completed_within" and (self.within_days is None or self.step is not None):
            raise ValueError("la durata intera vuole i giorni, e nessuna attività")
        if self.also and self.when is None:
            raise ValueError("la prima condizione va in «when»")
        if self.each and self.kind != "before":
            raise ValueError("un passo per ognuno si chiede solo per un passo che deve venire prima")
        if self.kind != "linked_count" and (self.times is not None) != (self.kind == "at_most"):
            raise ValueError("le volte si indicano solo, e sempre, per «al massimo»")
        return self

    def _matches_its_objects(self) -> None:
        if self.linked is None and self.kind in MUST_LINK:
            raise ValueError("indica l'oggetto collegato")
        if self.linked is not None and self.kind not in MAY_LINK | MUST_LINK:
            raise ValueError("questa forma di regola riguarda un oggetto solo")
        if self.linked is not None and self.each:
            raise ValueError("un passo per ognuno si conta sullo stesso oggetto, non su quelli collegati")
        if (self.amount is not None) != (self.kind == "linked_amount"):
            raise ValueError("gli importi si indicano solo, e sempre, per il confronto fra importi")
        if self.kind == "linked_amount" and self.step is not None:
            raise ValueError("il confronto fra importi non riguarda un'attività")
        if self.until is not None and (self.kind != "not_while" or self.until == self.other):
            raise ValueError("la fine di uno stato si indica solo per un'attività vietata in uno stato, diversa dall'inizio")
        if self.kind != "linked_count":
            if self.minimum is not None:
                raise ValueError("il minimo si indica solo per il numero di oggetti collegati")
        elif self.minimum is None and self.times is None:
            raise ValueError("indica un minimo, un massimo o tutti e due")
        elif self.minimum is not None and self.times is not None and self.minimum > self.times:
            raise ValueError("il minimo non può superare il massimo")

    @property
    def about_objects(self) -> bool:
        """Se serve guardare il log da un oggetto diverso dal caso, o gli oggetti collegati."""
        return self.object_type is not None or self.linked is not None

    @property
    def conditions(self) -> tuple[RuleCondition, ...]:
        return (self.when, *self.also) if self.when else ()


@dataclass(frozen=True, slots=True)
class Verdict:
    outcome: Outcome
    reason: Reason | None = None
    #: Le righe del file che lo dimostrano.
    rows: tuple[int, ...] = ()
    #: Gli oggetti collegati che lo dimostrano: codici del tipo ``Rule.linked``.
    linked: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Problem:
    """Perche' una regola non si puo' controllare su questo log."""

    code: ProblemCode
    name: str | None = None
    #: Il tipo di oggetto in cui manca.
    object: str | None = None


@dataclass(frozen=True, slots=True)
class RuleResult:
    counts: dict[Outcome, int]
    #: Quanti casi per ogni motivo, violazioni e «non si puo' sapere» insieme.
    reasons: dict[Reason, int]
    problem: Problem | None = None


@dataclass(frozen=True, slots=True)
class ObjectCases:
    """Un tipo di oggetto: quanti ne ha il log, quanti sono conclusi e da quali passi."""

    name: str
    objects: int
    concluded: int
    closed_by: tuple[str, ...]
    other_endings: tuple[tuple[str, int], ...]
    steps: tuple[str, ...]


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
class ObjectRulesReport(RulesReport):
    """L'esito quando qualche regola parla di oggetti: con gli altri tipi di cui parlano."""

    objects: tuple[ObjectCases, ...] = ()


@dataclass(frozen=True, slots=True)
class CaseVerdict:
    case_id: str
    outcome: Outcome
    reason: Reason | None
    rows: tuple[int, ...]
    linked: tuple[str, ...] = ()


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
    checker = Checker(log, table, mapping, closed_by)
    known = {} if known is None else known
    results = []
    for rule in rules:
        key = (checker.closed_by, rule.model_dump_json())
        if key not in known:
            known[key] = _result(checker, rule)
        results.append(known[key])
    return RulesReport(
        cases=len(checker.cases),
        concluded=len(checker.concluded),
        closed_by=checker.closed_by,
        other_endings=checker.other_endings(),
        steps=checker.steps,
        results=tuple(results),
    )


def _result(checker: Checker, rule: Rule) -> RuleResult:
    problem = checker.problem(rule)
    if problem is not None:
        return RuleResult({}, {}, problem)
    return count_verdicts(verdict for _, verdict in checker.verdicts(rule))


def count_verdicts(found: Iterable[Verdict]) -> RuleResult:
    verdicts = list(found)
    counts = Counter(verdict.outcome for verdict in verdicts)
    reasons = Counter(verdict.reason for verdict in verdicts if verdict.reason)
    return RuleResult({outcome: counts[outcome] for outcome in OUTCOMES}, dict(reasons.most_common()))


def rule_cases(
    log: EventLog, table: Table, mapping: ColumnMapping, rule: Rule, *,
    closed_by: Sequence[str], outcome: Outcome, offset: int, limit: int,
) -> tuple[int, list[CaseVerdict]]:
    """Quanti casi hanno quell'esito, e una pagina di loro."""
    checker = Checker(log, table, mapping, closed_by)
    if checker.problem(rule) is not None:
        return 0, []
    found = [
        CaseVerdict(case, verdict.outcome, verdict.reason, verdict.rows)
        for case, verdict in checker.verdicts(rule) if verdict.outcome == outcome
    ]
    return len(found), found[offset:offset + limit]


def condition_columns(log: EventLog, table: Table, mapping: ColumnMapping) -> tuple[ColumnChoice, ...]:
    """Le colonne su cui si puo' mettere una condizione: non quelle di caso, passo e tempi."""
    first_events = [events[0] for events in log.cases().values()]
    choices = []
    for position, name in enumerate(table.header):
        if name in mapping.structure():
            continue
        values = table.values(first_events, position)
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
    checker = Checker(log, Table((), ()), None, (), whole=True)
    return Counter(verdict.outcome for _, verdict in checker.verdicts(rule.model_copy(update={"when": None, "also": ()})))


# --------------------------------------------------------------------------- #
# Il controllo di un caso
# --------------------------------------------------------------------------- #


class Checker:
    def __init__(
        self, log: EventLog, table: Table, mapping: ColumnMapping | None, closed_by: Sequence[str], *, whole: bool = False,
        until: datetime | None = None,
    ) -> None:
        """``until``: fin dove arriva il file, se altri eventi lo dicono. Senza, fin dove arrivano questi."""
        self.log = log
        self.log_events = log.events
        self.cases = log.cases()
        self.steps = tuple(name for name, _ in Counter(event.activity for event in log.events).most_common())
        self.table = table
        self.mapping = mapping
        endings = Counter(last_event(events).activity for events in self.cases.values())
        known = tuple(step for step in dict.fromkeys(closed_by) if step in self.steps)
        self.closed_by = known or tuple(step for step, _ in endings.most_common(1))
        self.concluded = {
            case for case, events in self.cases.items() if any(event.activity in self.closed_by for event in events)
        }
        period = usual_period(log.events)
        if whole:
            self.concluded = set(self.cases)
        self.cut_at_start = set[str]() if whole else cut_cases(self.cases, period)[0]
        ends = [moment for moment in (until, period[1] if period else max((event.end for event in log.events), default=None)) if moment]
        self.log_end = max(ends, default=None)

    def other_endings(self) -> tuple[tuple[str, int], ...]:
        open_ends = Counter(last_event(events).activity for case, events in self.cases.items() if case not in self.concluded)
        return tuple(open_ends.most_common(5))

    def problem(self, rule: Rule) -> Problem | None:
        for step in (rule.step, rule.other):
            if step is not None and step not in self.steps:
                return Problem("unknown_step", step)
        for condition in rule.conditions:
            if condition.column not in self.table.header:
                return Problem("unknown_column", condition.column)
        if rule.kind == "different_people" and (self.mapping is None or self.mapping.resource is None):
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
            "completed_within": self._completed_within,
        }[rule.kind]
        found = []
        for case, events in self.cases.items():
            verdict = self.concerns(rule.conditions, events)
            found.append((case, verdict or check(rule, case, events)))
        return found

    def concerns(self, conditions: Sequence[RuleCondition], events: Case) -> Verdict | None:
        """Una condizione falsa basta a escludere il caso, anche se di un'altra non si sa il valore."""
        verdicts = [verdict for condition in conditions if (verdict := self._applies(condition, events))]
        return next((verdict for verdict in verdicts if verdict.outcome == "not_applicable"), verdicts[0] if verdicts else None)

    def _applies(self, condition: RuleCondition, events: Case) -> Verdict | None:
        """``None`` se la regola riguarda il caso; altrimenti l'esito che ne segue."""
        position = self.table.header.index(condition.column)
        values = self.table.values(events, position)
        if not values:
            return Verdict("unknown", "no_value")
        answers: set[bool | None] = {_meets(condition, value, self.mapping) for value in values}
        if None in answers:
            return Verdict("unknown", "not_a_number")
        if len(answers) > 1:
            return Verdict("unknown", "changing_value")
        return None if answers == {True} else Verdict("not_applicable")

    def unseen(self, case: str, *, before: bool = True, after: bool = True) -> Verdict | None:
        """Se una parte del caso non si vede, quello che manca potrebbe essere li'."""
        if after and case not in self.concluded:
            return Verdict("unknown", "still_open")
        if before and case in self.cut_at_start:
            return Verdict("unknown", "cut_at_start")
        return None

    def _must_happen(self, rule: Rule, case: str, events: Case) -> Verdict:
        done = steps_of(events, rule.step)
        if done:
            return Verdict("respected", rows=rows_of(done[:1]))
        return self.unseen(case) or Verdict("violated", "missing")

    def _must_not_happen(self, rule: Rule, case: str, events: Case) -> Verdict:
        done = steps_of(events, rule.step)
        if done:
            return Verdict("violated", "happened", rows_of(done))
        return self.unseen(case) or Verdict("respected")

    def _completed_within(self, rule: Rule, case: str, events: Case) -> Verdict:
        """La durata dall'inizio alla fine. Quella che si vede e' un minimo: se supera gia' il limite, basta."""
        assert rule.within_days is not None
        concluded = case in self.concluded
        first, last = min(events, key=begin), last_event(events)
        until = last.end if concluded or self.log_end is None else max(last.end, self.log_end)
        if until - begin(first) > timedelta(days=rule.within_days):
            return Verdict("violated", "late" if concluded else "overdue", rows_of([first, last]))
        return self.unseen(case) or Verdict("respected", rows=rows_of([first, last]))

    def _at_most(self, rule: Rule, case: str, events: Case) -> Verdict:
        assert rule.times is not None
        done = steps_of(events, rule.step)
        if len(done) > rule.times:
            return Verdict("violated", "too_many", rows_of(done))
        return self.unseen(case) or Verdict("respected", rows=rows_of(done))

    def _before(self, rule: Rule, case: str, events: Case) -> Verdict:
        """Alla prima volta di ``other``, ``step`` e' gia' finito. Se ``other`` si rifa', vale a maggior ragione."""
        assert rule.other is not None
        later = steps_of(events, rule.other)
        if not later:
            return Verdict("not_applicable")
        if rule.each:
            return self._before_each(case, steps_of(events, rule.step), later)
        return self.preceded(case, steps_of(events, rule.step), min(later, key=begin))

    def preceded(self, case: str, done: Case, first: CanonicalEvent) -> Verdict:
        """Se uno dei ``done`` del caso e' finito prima che ``first`` cominci."""
        early = [event for event in done if event.end < begin(first)]
        if early:
            return Verdict("respected", rows=rows_of([early[0], first]))
        together = [event for event in done if event.end == begin(first)]
        if together:
            return Verdict("unknown", "same_time", rows_of([together[0], first]))
        unseen = self.unseen(case, after=False)
        if unseen:
            return unseen
        return Verdict("violated", "wrong_order" if done else "missing", rows_of([first, *done[:1]]))

    def _before_each(self, case: str, done: Case, later: Case) -> Verdict:
        """Ogni ``later`` consuma uno dei ``done`` finiti prima: due pagamenti chiedono due fatture."""
        uncovered = _uncovered(done, later, together=False)
        if not uncovered:
            return Verdict("respected", rows=rows_of([*done, *later]))
        # Quelli scoperti anche contando i passi alla stessa ora lo sono di sicuro.
        surely = _uncovered(done, later, together=True)
        if not surely:
            return Verdict("unknown", "same_time", rows_of([*done, *uncovered]))
        unseen = self.unseen(case, after=False)
        if unseen:
            return unseen
        reason: Reason = "missing" if not done else "too_few" if len(done) < len(later) else "wrong_order"
        return Verdict("violated", reason, rows_of([*surely, *done]))

    def _after(self, rule: Rule, case: str, events: Case) -> Verdict:
        """Ogni volta che ``step`` finisce, ``other`` arriva dopo, entro i giorni indicati. Vale l'esito peggiore."""
        assert rule.other is not None
        starts = steps_of(events, rule.step)
        if not starts:
            return Verdict("not_applicable")
        followers = sorted(steps_of(events, rule.other), key=lambda event: event.end)
        verdicts = [self.followed(rule, case, start, followers) for start in starts]
        return min(verdicts, key=lambda verdict: OUTCOMES.index(verdict.outcome))

    def followed(self, rule: Rule, case: str, start: CanonicalEvent, followers: Case) -> Verdict:
        limit = start.end + timedelta(days=rule.within_days) if rule.within_days is not None else None
        following = next((event for event in followers if event.end > start.end), None)
        if following is not None and (limit is None or following.end <= limit):
            return Verdict("respected", rows=rows_of([start, following]))
        together = next((event for event in followers if event.end == start.end), None)
        if together is not None:
            return Verdict("unknown", "same_time", rows_of([start, together]))
        if following is not None:
            return Verdict("violated", "late", rows_of([start, following]))
        # Non e' arrivato. Il termine scaduto basta, anche se il caso e' aperto.
        if limit is not None and self.log_end is not None and self.log_end > limit:
            return Verdict("violated", "late" if case not in self.concluded else "missing", rows_of([start]))
        return self.unseen(case, before=False) or Verdict("violated", "missing", rows_of([start]))

    def _different_people(self, rule: Rule, case: str, events: Case) -> Verdict:
        assert rule.other is not None
        ones, others = steps_of(events, rule.step), steps_of(events, rule.other)
        if not ones or not others:
            return Verdict("not_applicable")
        same = next(((a, b) for a in ones for b in others if person(a) and person(a) == person(b)), None)
        if same:
            return Verdict("violated", "same_person", rows_of(same))
        if not all(map(person, [*ones, *others])):
            return Verdict("unknown", "no_person", rows_of([event for event in (*ones, *others) if not person(event)]))
        return Verdict("respected", rows=rows_of([ones[0], others[0]]))

    def _not_together(self, rule: Rule, case: str, events: Case) -> Verdict:
        """In un caso c'e' un passo oppure l'altro."""
        assert rule.other is not None
        ones, others = steps_of(events, rule.step), steps_of(events, rule.other)
        if ones and others:
            return Verdict("violated", "both", rows_of([ones[0], others[0]]))
        if not ones and not others:
            return Verdict("not_applicable")
        return self.unseen(case) or Verdict("respected", rows=rows_of([*ones, *others][:1]))

    def _right_after(self, rule: Rule, case: str, events: Case) -> Verdict:
        """Dopo ogni ``step`` il primo evento del caso e' ``other``. Vale l'esito peggiore."""
        starts = steps_of(events, rule.step)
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
            return Verdict("respected", rows=rows_of([start, wanted[0]]))
        if wanted:
            return Verdict("unknown", "same_time", rows_of([start, *possible]))
        if later:
            return Verdict("violated", "not_next", rows_of([start, *possible]))
        return self.unseen(case, before=False) or Verdict("violated", "missing", rows_of([start]))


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


def steps_of(events: Case, step: str | None) -> Case:
    return [event for event in events if event.activity == step]


def _uncovered(done: Case, later: Case, *, together: bool) -> Case:
    """I ``later`` a cui non resta un ``done`` finito prima; ``together`` conta anche la stessa ora."""
    ends = sorted(event.end for event in done)
    used, left = 0, []
    for event in sorted(later, key=begin):
        if used < len(ends) and (ends[used] < begin(event) or (together and ends[used] == begin(event))):
            used += 1
        else:
            left.append(event)
    return left


def begin(event: CanonicalEvent) -> datetime:
    return event.start or event.end


def person(event: CanonicalEvent) -> str | None:
    name = (event.resource or "").strip()
    return name if name and name.casefold() not in NOBODY else None


def rows_of(events: Sequence[CanonicalEvent]) -> tuple[int, ...]:
    return tuple(event.source_row for event in events if event.source_row)
