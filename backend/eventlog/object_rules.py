"""Le regole che parlano di piu' oggetti: ogni articolo del pacco prelevato prima della spedizione.

La regola e' sempre di un oggetto (``Rule.object_type``), e ogni oggetto ha un esito solo. Il log si guarda da quel tipo
come lo si guarderebbe scegliendolo come caso (``seen_from``), quindi le forme di ``rules`` valgono senza cambiare.
Con ``Rule.linked`` l'altro passo si cerca nella storia degli oggetti collegati: quali sono lo dice ``linked_objects``,
e dove i dati non lo dicono l'esito e' «non si puo' sapere».

I legami non hanno una data: un oggetto collegato lo e' per tutta la storia.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from math import fsum

from backend.eventlog.amounts import Tolerance
from backend.eventlog.lifecycles import object_names, seen_from
from backend.eventlog.linked_objects import Pair, linked_objects
from backend.eventlog.mapping import apply_mapping, parse_number
from backend.eventlog.model import CanonicalEvent
from backend.eventlog.objects import UnknownObjectType
from backend.eventlog.rules import (
    OUTCOMES,
    Case,
    CaseVerdict,
    Checker,
    ColumnChoice,
    ObjectCases,
    ObjectRulesReport,
    Outcome,
    Problem,
    Reason,
    Rule,
    RuleResult,
    RulesReport,
    Verdict,
    begin,
    check_rules,
    condition_columns,
    count_verdicts,
    person,
    rule_cases,
    rows_of,
    steps_of,
)
from backend.eventlog.workbench import Prepared

#: Oggetti collegati mostrati come prova di un esito.
MAX_PROOFS = 20

Endings = Mapping[str, Sequence[str]]


def check(prepared: Prepared, *, rules: Sequence[Rule], closed_by: Sequence[str] = (), endings: Endings | None = None) -> RulesReport:
    """Ogni regola su ogni oggetto di cui parla.

    ``closed_by``: i passi che concludono il caso del log; ``endings``: quelli degli altri tipi di oggetto. Un tipo senza
    passi scelti usa quelli del caso che ha anche lui, altrimenti il suo ultimo piu' frequente.
    """
    log, mapping, _ = prepared.mapped()
    plain = [rule for rule in rules if _plain(rule)]
    report = check_rules(log, prepared.table, mapping, plain, closed_by=closed_by, known=prepared.answers)
    if len(plain) == len(rules):
        return report
    views = Views(prepared, closed_by, endings or {})
    chosen = (tuple(closed_by), tuple(sorted((name, tuple(steps)) for name, steps in (endings or {}).items())))
    answers = iter(report.results)
    results = []
    for rule in rules:
        if _plain(rule):
            results.append(next(answers))
            continue
        key = ("object_rule", chosen, rule.model_dump_json())
        if key not in prepared.answers:
            prepared.answers[key] = _result(views, rule)
        results.append(prepared.answers[key])
    named = dict.fromkeys(name for rule in rules for name in (rule.object_type, rule.linked and rule.linked.type) if name)
    return ObjectRulesReport(
        cases=report.cases, concluded=report.concluded, closed_by=report.closed_by, other_endings=report.other_endings,
        steps=report.steps, results=tuple(results), objects=tuple(views.described(name) for name in named if views.has(name)),
    )


def cases(
    prepared: Prepared, *, rule: Rule, closed_by: Sequence[str], endings: Endings | None = None, outcome: Outcome, offset: int, limit: int,
) -> tuple[int, list[CaseVerdict]]:
    """Quanti oggetti hanno quell'esito, e una pagina di loro."""
    if _plain(rule):
        log, mapping, _ = prepared.mapped()
        return rule_cases(log, prepared.table, mapping, rule, closed_by=closed_by, outcome=outcome, offset=offset, limit=limit)
    views = Views(prepared, closed_by, endings or {})
    if views.problem(rule) is not None:
        return 0, []
    found = [
        CaseVerdict(case, verdict.outcome, verdict.reason, verdict.rows, verdict.linked)
        for case, verdict in views.verdicts(rule) if verdict.outcome == outcome
    ]
    return len(found), found[offset:offset + limit]


@dataclass(frozen=True, slots=True)
class ObjectWords:
    """Con che cosa si scrive una regola su un tipo di oggetto."""

    name: str
    is_case: bool
    steps: tuple[str, ...]
    columns: tuple[ColumnChoice, ...]


def words(prepared: Prepared) -> tuple[ObjectWords, ...]:
    """I tipi di oggetto del log, il caso per primo. Con un tipo solo non c'e' niente da scegliere: vuoto."""
    known = prepared.answers.get(("object_words",))
    if known is None:
        known = prepared.answers["object_words",] = _words(prepared)
    return known


def _words(prepared: Prepared) -> tuple[ObjectWords, ...]:
    log, mapping, _ = prepared.mapped()
    names = list(object_names(prepared))
    if len(names) < 2:
        return ()
    linked = prepared.table.linked
    found = []
    for name in names:
        view = seen_from(mapping, prepared.table, name)
        seen = log if view is mapping else apply_mapping(prepared.table, view)[0]
        if not seen.events:
            continue
        # Una colonna che descrive un altro tipo di oggetto qui elenca valori di oggetti diversi.
        foreign = {prepared.table.header[at] for at, column in linked.columns.items() if column.type != name} if linked else set()
        columns = tuple(one for one in condition_columns(seen, prepared.table, view) if one.name not in foreign)
        found.append(ObjectWords(name, view is mapping, tuple(seen.activities()), columns))
    return tuple(found) if len(found) > 1 else ()


def _plain(rule: Rule) -> bool:
    return not rule.about_objects and rule.kind != "not_while"


def _result(views: Views, rule: Rule) -> RuleResult:
    problem = views.problem(rule)
    return RuleResult({}, {}, problem) if problem else count_verdicts(verdict for _, verdict in views.verdicts(rule))


class Views:
    """Lo stesso log guardato da piu' tipi di oggetto, ognuno letto una volta."""

    def __init__(self, prepared: Prepared, closed_by: Sequence[str], endings: Endings) -> None:
        self._prepared, self._closed_by, self._endings = prepared, closed_by, endings
        self._case = prepared.mapped()[1].case_type()
        self._views: dict[str, Checker | None] = {}

    def of(self, name: str) -> Checker | None:
        """Il log da quel tipo; ``None`` se non ne ha oggetti con almeno un evento."""
        if name not in self._views:
            self._views[name] = self._read(name)
        return self._views[name]

    def has(self, name: str) -> bool:
        return name != self._case and self.of(name) is not None

    def _read(self, name: str) -> Checker | None:
        log, mapping, _ = self._prepared.mapped()
        table = self._prepared.table
        if name == self._case:
            return Checker(log, table, mapping, self._closed_by)
        try:
            view = seen_from(mapping, table, name)
        except UnknownObjectType:
            return None
        seen, _ = apply_mapping(table, view)
        if not seen.events:
            return None
        whole = self.of(self._case)
        # Gli eventi di un tipo raro possono finire prima del file: un termine scaduto lo dicono anche quelli del caso.
        return Checker(seen, table, view, self._endings.get(name) or self._closed_by, until=whole.log_end if whole else None)

    def described(self, name: str) -> ObjectCases:
        view = self.of(name)
        assert view is not None
        return ObjectCases(name, len(view.cases), len(view.concluded), view.closed_by, view.other_endings(), view.steps)

    def problem(self, rule: Rule) -> Problem | None:
        """Perche' la regola non si puo' controllare su questo log."""
        mine_name = rule.object_type or self._case
        if rule.linked is not None and rule.linked.type == mine_name:
            return Problem("same_object", mine_name)
        for name in (mine_name, rule.linked and rule.linked.type):
            if name is not None and self.of(name) is None:
                return Problem("unknown_object", name)
        # Senza nemmeno un legame nei dati, «nessun oggetto collegato» direbbe di tutti cio' che il file non registra.
        if rule.linked is not None and not self._pair(rule).known:
            return Problem("no_links", rule.linked.type, mine_name)
        mine, theirs = self._sides(rule)
        steps = {"mine": (rule.step,), "theirs": (rule.other, rule.until)}
        if rule.kind == "before":
            steps = {"mine": (rule.other,), "theirs": (rule.step,)}
        for view, name, wanted in (
            (mine, mine_name, steps["mine"]), (theirs, rule.linked.type if rule.linked else mine_name, steps["theirs"]),
        ):
            for step in wanted:
                if step is not None and step not in view.steps:
                    return Problem("step_not_on_object", step, name)
        columns = [condition.column for condition in rule.conditions]
        if rule.amount is not None:
            columns += [rule.amount.column, rule.amount.linked_column]
        for column in columns:
            if column not in self._prepared.table.header:
                return Problem("unknown_column", column)
        if rule.kind == "different_people" and self._prepared.mapped()[1].resource is None:
            return Problem("no_people_column")
        return None

    def verdicts(self, rule: Rule) -> list[tuple[str, Verdict]]:
        mine, theirs = self._sides(rule)
        if rule.linked is None and rule.kind != "not_while":
            return mine.verdicts(rule)
        check = _Across(rule, mine, theirs, self._pair(rule))
        return [
            (case, mine.concerns(rule.conditions, events) or check.verdict(case, events)) for case, events in mine.cases.items()
        ]

    def _sides(self, rule: Rule) -> tuple[Checker, Checker]:
        mine = self.of(rule.object_type or self._case)
        theirs = self.of(rule.linked.type) if rule.linked else mine
        assert mine is not None and theirs is not None
        return mine, theirs

    def _pair(self, rule: Rule) -> Pair:
        if rule.linked is None:
            return Pair()
        return linked_objects(self._prepared).pair(rule.object_type or self._case, rule.linked.type)


class _Across:
    """Una regola fra un oggetto e quelli collegati (``theirs``); senza ``linked`` l'altro e' l'oggetto stesso."""

    def __init__(self, rule: Rule, mine: Checker, theirs: Checker, pair: Pair) -> None:
        self._rule, self._mine, self._theirs, self._pair = rule, mine, theirs, pair
        checks: dict[str, Callable[[str, Case], Verdict]] = {
            "before": self._before, "after": self._after, "different_people": self._different_people, "not_together": self._not_together,
            "not_while": self._not_while, "linked_count": self._count, "with_all": self._with_all, "linked_amount": self._amount,
        }
        self.verdict = checks[rule.kind]

    @cached_property
    def _touched(self) -> dict[int, set[str]]:
        """Per ogni riga del file, gli oggetti collegabili che tocca."""
        found: dict[int, set[str]] = {}
        for event in self._theirs.log_events:
            if event.source_row:
                found.setdefault(event.source_row, set()).add(event.case_id)
        return found

    def _linked(self, case: str) -> list[str]:
        return sorted(self._pair.of.get(case, ()))

    def _story(self, code: str) -> Case:
        """Gli eventi di un oggetto collegato: nessuno, se il file lo dichiara e basta."""
        return self._theirs.cases.get(code, [])

    def _overall(self, case: str, found: Sequence[tuple[str, Verdict]], *, every: bool = True) -> Verdict | None:
        """Un esito dai collegati, con quelli che lo decidono. ``None`` se non ce ne sono."""
        order: tuple[Outcome, ...] = ("violated", "unknown", "respected") if every else ("respected", "unknown", "violated")
        found = [(code, verdict) for code, verdict in found if verdict.outcome != "not_applicable"]
        outcome = next((one for one in order if any(verdict.outcome == one for _, verdict in found)), None)
        # Un legame incerto puo' solo aggiungere oggetti: non toglie un esito gia' deciso da uno certo.
        if case in self._pair.unclear and outcome != order[0]:
            return Verdict("unknown", "unclear_link")
        if outcome is None:
            return None
        deciding = [(code, verdict) for code, verdict in found if verdict.outcome == outcome][:MAX_PROOFS]
        return Verdict(
            outcome, deciding[0][1].reason, tuple(dict.fromkeys(row for _, verdict in deciding for row in verdict.rows)),
            tuple(dict.fromkeys(code for code, _ in deciding)),
        )

    def _alone(self, *, unseen: Verdict | None = None, rows: Case) -> Verdict:
        """Nessun oggetto collegato: «tutti» vale a vuoto, «almeno uno» no."""
        assert self._rule.linked is not None
        if self._rule.linked.every:
            return Verdict("not_applicable")
        return unseen or Verdict("violated", "no_linked", rows_of(rows))

    def _before(self, case: str, events: Case) -> Verdict:
        assert self._rule.linked is not None
        later = steps_of(events, self._rule.other)
        if not later:
            return Verdict("not_applicable")
        first = min(later, key=begin)
        found = [(code, self._theirs.preceded(code, steps_of(self._story(code), self._rule.step), first)) for code in self._linked(case)]
        return self._overall(case, found, every=self._rule.linked.every) or self._alone(
            unseen=self._mine.unseen(case, after=False), rows=[first],
        )

    def _after(self, case: str, events: Case) -> Verdict:
        assert self._rule.linked is not None
        starts = steps_of(events, self._rule.step)
        if not starts:
            return Verdict("not_applicable")
        stories = [
            (code, sorted(steps_of(self._story(code), self._rule.other), key=lambda event: event.end)) for code in self._linked(case)
        ]
        verdicts = []
        for start in starts:
            found = [(code, self._theirs.followed(self._rule, code, start, followers)) for code, followers in stories]
            verdicts.append(self._overall(case, found, every=self._rule.linked.every) or self._alone(
                unseen=self._mine.unseen(case, before=False), rows=[start],
            ))
        return _worst(verdicts)

    def _different_people(self, case: str, events: Case) -> Verdict:
        ones = steps_of(events, self._rule.step)
        if not ones:
            return Verdict("not_applicable")
        return self._overall(case, [(code, self._people(ones, steps_of(self._story(code), self._rule.other))) for code in self._linked(case)]
                             ) or Verdict("not_applicable")

    def _people(self, ones: Case, others: Case) -> Verdict:
        # Un evento che tocca tutti e due gli oggetti e' un lavoro solo, non due fatti dalla stessa persona.
        pairs = [(a, b) for a in ones for b in others if a.source_row != b.source_row]
        if not pairs:
            return Verdict("not_applicable")
        same = next((pair for pair in pairs if person(pair[0]) and person(pair[0]) == person(pair[1])), None)
        if same:
            return Verdict("violated", "same_person", rows_of(same))
        nobody = [row for row in dict.fromkeys(event.source_row for pair in pairs for event in pair if not person(event)) if row]
        return Verdict("unknown", "no_person", tuple(nobody)) if nobody else Verdict("respected", rows=rows_of(pairs[0]))

    def _not_together(self, case: str, events: Case) -> Verdict:
        ones = steps_of(events, self._rule.step)
        if not ones:
            return Verdict("not_applicable")
        found = []
        for code in self._linked(case):
            others = steps_of(self._story(code), self._rule.other)
            found.append((code, Verdict("violated", "both", rows_of([ones[0], others[0]])) if others
                          else self._theirs.unseen(code) or Verdict("respected", rows=rows_of(ones[:1]))))
        return self._overall(case, found) or Verdict("not_applicable")

    def _not_while(self, case: str, events: Case) -> Verdict:
        """Ogni volta che ``step`` comincia, lo stato aperto da ``other`` non c'e' o e' gia' chiuso da ``until``."""
        done = steps_of(events, self._rule.step)
        if not done:
            return Verdict("not_applicable")
        if self._rule.linked is None:
            return _worst([self._state(self._mine, case, events, event) for event in done])
        verdicts = []
        for event in done:
            found = [(code, self._state(self._theirs, code, self._story(code), event)) for code in self._linked(case)]
            verdicts.append(self._overall(case, found) or Verdict("not_applicable"))
        return _worst(verdicts)

    def _state(self, view: Checker, code: str, story: Case, blocked: CanonicalEvent) -> Verdict:
        moment = begin(blocked)
        opened = [event for event in steps_of(story, self._rule.other) if event.end <= moment]
        closed = [event for event in steps_of(story, self._rule.until) if event.end <= moment]
        if not opened:
            # Lo stato puo' essere cominciato prima dell'estrazione, se niente dice che era gia' chiuso.
            return (None if closed else view.unseen(code, after=False)) or Verdict("respected", rows=rows_of([blocked]))
        last = max(opened, key=lambda event: event.end)
        after = [event for event in closed if event.end >= last.end]
        if not after:
            sure = last.end < moment
            return Verdict("violated" if sure else "unknown", "in_state" if sure else "same_time", rows_of([last, blocked]))
        surely = any(last.end < event.end < moment for event in after)
        return Verdict("respected" if surely else "unknown", None if surely else "same_time", rows_of([last, after[-1], blocked]))

    def _count(self, case: str, events: Case) -> Verdict:
        """Quanti oggetti collegati ha l'oggetto, o quanti ne tocca ogni volta quel passo."""
        rule = self._rule
        if rule.step is None:
            codes = self._linked(case)
            verdict = self._counted(codes, events[:1])
            if verdict.reason == "too_many_linked":
                return verdict
            if case in self._pair.unclear:
                return Verdict("unknown", "unclear_link")
            # Un oggetto aperto puo' ancora averne altri: basta solo se si chiede un minimo gia' raggiunto.
            if verdict.outcome == "respected" and rule.times is None:
                return verdict
            return self._mine.unseen(case) or verdict
        done = steps_of(events, rule.step)
        if not done:
            return Verdict("not_applicable")
        return _worst([self._counted(sorted(self._touched.get(event.source_row or 0, ())), [event]) for event in done])

    def _counted(self, codes: Sequence[str], proof: Case) -> Verdict:
        rule = self._rule
        shown = tuple(codes[:MAX_PROOFS])
        if rule.times is not None and len(codes) > rule.times:
            first = [story[0] for code in shown if (story := self._story(code))] if rule.step is None else proof
            return Verdict("violated", "too_many_linked", rows_of(first), shown)
        if rule.minimum is not None and len(codes) < rule.minimum:
            return Verdict("violated", "too_few_linked", rows_of(proof), shown)
        return Verdict("respected", rows=rows_of(proof), linked=shown)

    def _with_all(self, case: str, events: Case) -> Verdict:
        """Ogni volta che ``step`` accade, tocca insieme tutti gli oggetti collegati."""
        done = steps_of(events, self._rule.step)
        codes = self._linked(case)
        if not done:
            return Verdict("not_applicable")
        verdicts = []
        for event in done:
            there = self._touched.get(event.source_row or 0, set())
            absent = [code for code in codes if code not in there]
            verdicts.append(Verdict("violated", "not_with_all", rows_of([event]), tuple(absent[:MAX_PROOFS])) if absent
                            else Verdict("respected", rows=rows_of([event]), linked=tuple(codes[:MAX_PROOFS])))
        worst = _worst(verdicts)
        if worst.outcome != "violated" and case in self._pair.unclear:
            return Verdict("unknown", "unclear_link")
        return worst if codes else Verdict("not_applicable")

    def _amount(self, case: str, events: Case) -> Verdict:
        """La somma dei collegati davanti all'importo dell'oggetto. Un importo che manca o cambia non si indovina."""
        amount = self._rule.amount
        assert amount is not None
        codes = self._linked(case)
        if case in self._pair.unclear:
            return Verdict("unknown", "unclear_link")
        if not codes:
            return Verdict("not_applicable")
        own = self._number(self._mine, case, events, amount.column)
        if not isinstance(own, float):
            return Verdict("unknown", own, rows_of(events[:1]))
        parts = []
        for code in codes:
            part = self._number(self._theirs, code, self._story(code), amount.linked_column)
            if not isinstance(part, float):
                return Verdict("unknown", part, rows_of(self._story(code)[:1]), (code,))
            parts.append(part)
        more = fsum(parts) - own
        shown = tuple(codes[:MAX_PROOFS])
        proof = rows_of([events[0], *(story[0] for code in shown if (story := self._story(code)))])
        slack = Tolerance(share=amount.tolerance_percent / 100).of(own)
        if more > slack and amount.total != "at_least":
            return Verdict("violated", "amount_over", proof, shown)
        if more < -slack and amount.total != "at_most":
            return self._mine.unseen(case) or Verdict("violated", "amount_under", proof, shown)
        # Finche' l'oggetto e' aperto la somma puo' ancora crescere: un minimo gia' raggiunto non cambia.
        return (None if amount.total == "at_least" else self._mine.unseen(case)) or Verdict("respected", rows=proof, linked=shown)

    def _number(self, view: Checker, code: str, events: Case, column: str) -> float | Reason:
        at = view.table.header.index(column)
        written = view.table.linked.ever(at, code) if view.table.linked else None
        values = view.table.values(events, at) if written is None else written
        if not values:
            return "no_value"
        numbers = {parse_number(value, view.mapping.numbers) if view.mapping else None for value in values}
        if None in numbers:
            return "not_a_number"
        if len(numbers) > 1:
            return "changing_value"
        found = numbers.pop()
        assert found is not None
        return float(found)


def _worst(verdicts: Iterable[Verdict]) -> Verdict:
    return min(verdicts, key=lambda verdict: OUTCOMES.index(verdict.outcome))
