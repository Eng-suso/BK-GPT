"""Quando il processo e' cambiato, che cosa e' cambiato, e due periodi a confronto.

Gli oggetti di un tipo, in ordine di inizio, sono una serie. Di ognuno si guardano gli stessi segni: attivita' fatte e
ripetute, passaggi, attese, durata, quanti oggetti ha collegati. Un cambiamento e' un punto in cui i segni prima e dopo
differiscono piu' di quanto farebbe la stessa serie mescolata.

Tre cose fanno sembrare cambiato un processo che non lo e', e qui sono tolte prima di contare:

- **chi e' iniziato da poco** ha avuto meno tempo: ogni oggetto si osserva per lo stesso tempo dal suo inizio, e chi non
  l'ha ancora avuto tutto resta fuori;
- **i giorni della settimana**: ogni segno si misura rispetto al solito di quel giorno;
- **i lavori dello stesso giorno si somigliano**: si mescolano blocchi di almeno un giorno, non i singoli oggetti.

La soglia viene dal segno piu' estremo di ogni mescolata, fra tutti i segni e tutti i punti insieme: guardarne tanti non
fa aumentare i falsi allarmi. La ricerca e' una segmentazione binaria su intervalli prefissati (Kovács e altri, 2020), la
soglia un test di permutazione sul massimo (Westfall e Young, 1993).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

import numpy as np

from backend.eventlog.comparisons import UnknownChoice
from backend.eventlog.coverage import usual_period
from backend.eventlog.lifecycles import object_names
from backend.eventlog.model import CanonicalEvent
from backend.eventlog.object_rules import Endings, Views
from backend.eventlog.objects import UnknownObjectType
from backend.eventlog.performers import Performers, Reader, Who, on_log
from backend.eventlog.rules import Checker
from backend.eventlog.workbench import Prepared

SignKind = Literal["activity", "repeat", "step", "wait", "duration", "linked", "performer"]

#: Oggetti di un tratto: con meno non si dice niente.
MIN_OBJECTS = 30
#: Un segno conta se ce l'hanno, e se non ce l'hanno, almeno questa quota di oggetti e questo numero.
MIN_SHARE, MIN_SEEN = 0.01, 20
#: I segni piu' variabili tenuti: oltre, il conto cresce e la soglia si alza senza dire di piu'.
MAX_SIGNS = 300
#: Falsi allarmi ammessi, su tutto il log insieme.
ALPHA = 0.01
_SHUFFLES, _BLOCKS = 200, 250
#: Ogni oggetto si osserva fino alla durata di 9 conclusi su 10, ma non oltre un terzo del log.
_WATCHED_SHARE, _WATCHED_LOG = 0.9, 1 / 3
#: Una differenza vera ma piu' piccola non cambia il lavoro di nessuno: punti di quota, o di probabilita' che un oggetto
#: del secondo tratto superi uno del primo.
MIN_DIFFERENCE = 0.05
#: Errori standard oltre i quali le prime attivita' dei primi oggetti sono diverse da quelle degli altri.
_UNUSUAL = 2.5
_WEEKDAYS_FROM = 28
MAX_DIFFERENCES, MAX_EXAMPLES = 12, 5
NOT_SAID = Performers()
_DAY = 86_400.0


@dataclass(frozen=True, slots=True)
class Sign:
    """Che cosa si guarda di un oggetto. ``performer``: se ci ha lavorato una persona, un bot o un'AI. ``step``: da ``name`` a ``then``; con ``name`` vuoto, l'attivita' con cui comincia."""

    kind: SignKind
    name: str = ""
    then: str = ""

    @property
    def counted(self) -> bool:
        """Se il segno e' una quota di oggetti; altrimenti e' una misura (secondi, o oggetti collegati)."""
        return self.kind in ("activity", "repeat", "step", "performer")


@dataclass(frozen=True, slots=True)
class Difference:
    """Un segno nei due tratti: quota di oggetti, mediana in secondi, o media di oggetti collegati.

    Un valore ``None`` non si conosce: nessun oggetto ce l'ha, o la durata mediana va oltre il tempo di osservazione.
    """

    sign: Sign
    before: float | None
    after: float | None
    #: Dove sta la differenza vera, con il 95% di confidenza; ``None`` se i dati non bastano a dirlo.
    margin: tuple[float, float] | None
    #: ``False``: una differenza cosi' puo' venire dal caso.
    supported: bool
    examples: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Stretch:
    """Un tratto di oggetti iniziati fra due giorni, compresi."""

    since: date
    until: date
    objects: int


@dataclass(frozen=True, slots=True)
class Change:
    at: datetime
    before: Stretch
    after: Stretch
    differences: tuple[Difference, ...]
    #: Differenze sostenute dai dati oltre a quelle elencate.
    more: int


@dataclass(frozen=True, slots=True)
class Changes:
    object_type: str
    choices: tuple[str, ...]
    #: Oggetti confrontati, e quelli lasciati fuori: iniziati prima del log, o da troppo poco.
    objects: int
    cut_at_start: int
    recent: int
    #: Per quanto si osserva ogni oggetto, in secondi; ``None`` se gli oggetti sono troppo pochi per cercare.
    watched: float | None
    changes: tuple[Change, ...]


@dataclass(frozen=True, slots=True)
class PeriodComparison:
    object_type: str
    first: Stretch
    second: Stretch
    #: Oggetti iniziati al giorno.
    first_rate: float
    second_rate: float
    recent: int
    watched: float
    differences: tuple[Difference, ...]
    more: int


class TooFewObjects(UnknownChoice):
    """In uno dei due periodi gli oggetti non bastano per un confronto."""


def changes(
    prepared: Prepared, *, object_type: str | None = None, closed_by: Sequence[str] = (), endings: Endings | None = None,
    performers: Performers = NOT_SAID,
) -> Changes:
    """I cambiamenti del processo visti da un tipo di oggetto; senza, dal caso del log.

    Raises:
        UnknownObjectType: il log non ha oggetti di quel tipo.
    """
    seen = _observe(prepared, object_type, closed_by, endings, performers)
    key = ("changes", *seen.key)
    if key not in prepared.answers:
        prepared.answers[key] = Changes(
            object_type=seen.name, choices=tuple(object_names(prepared)), objects=len(seen.objects), cut_at_start=seen.cut,
            recent=seen.recent, watched=seen.watched if len(seen.objects) >= 2 * MIN_OBJECTS else None, changes=_changes(seen),
        )
    return prepared.answers[key]


# --------------------------------------------------------------------------- #
# Che cosa si guarda di ogni oggetto
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class _Seen:
    """Gli oggetti osservati, in ordine di inizio, e i loro segni."""

    key: tuple
    name: str
    zone: ZoneInfo
    objects: list[str]
    starts: np.ndarray
    cut: int
    recent: int
    watched: float
    signs: list[Sign]
    #: Oggetti per segni: 0 e 1, oppure la misura (``nan`` se l'oggetto non ce l'ha).
    values: np.ndarray
    #: Gli stessi su una scala comune (le misure come posizione fra 0 e 1), tolto il solito del giorno della settimana.
    level: np.ndarray

    def moment(self, at: int) -> datetime:
        return datetime.fromtimestamp(float(self.starts[at]), self.zone)

    def stretch(self, since: int, until: int) -> Stretch:
        return Stretch(self.moment(since).date(), self.moment(until - 1).date(), until - since)


def _observe(prepared: Prepared, object_type: str | None, closed_by: Sequence[str], endings: Endings | None, performers: Performers) -> _Seen:
    _, mapping, _ = prepared.mapped()
    performers = on_log(prepared, performers)
    name = object_type or mapping.case_type()
    chosen = tuple(sorted((kind, tuple(steps)) for kind, steps in (endings or {}).items()))
    key = ("observed", name, tuple(closed_by), chosen, performers.key)
    if key not in prepared.answers:
        views = Views(prepared, closed_by, endings or {})
        view = views.of(name)
        if view is None:
            raise UnknownObjectType(f"Il log non contiene oggetti di tipo «{name}».")
        others = {kind: other for kind in object_names(prepared) if kind != name and (other := views.of(kind)) is not None}
        worked = _workers(prepared, view, performers) if performers.kinds else {}
        prepared.answers[key] = _signs(key, name, view, others, worked, ZoneInfo(mapping.timestamps.timezone))
    return prepared.answers[key]


def _workers(prepared: Prepared, view: Checker, performers: Performers) -> dict[int, Who]:
    reader = Reader(prepared, performers)
    return {event.source_row: reader.who(reader.values(event)) for event in view.log_events if event.source_row is not None}


def _begin(event: CanonicalEvent) -> float:
    return (event.start or event.end).timestamp()


def _signs(key: tuple, name: str, view: Checker, others: dict[str, Checker], worked: dict[int, Who], zone: ZoneInfo) -> _Seen:
    period = usual_period(view.log_events)
    first, last = period or (min(event.start or event.end for event in view.log_events), max(event.end for event in view.log_events))
    begins, ends = {}, {}
    for one, events in view.cases.items():
        begins[one] = _begin(events[0])
        if one in view.concluded:
            ends[one] = min(event.end.timestamp() for event in events if event.activity in view.closed_by)
    lengths = [end - begins[one] for one, end in ends.items()]
    length = last.timestamp() - first.timestamp()
    # Il termine ultimo del file, non del tipo: un oggetto fermo da mesi ha avuto il suo tempo.
    over = max(view.log_end or last, last).timestamp()
    watched = min(float(np.quantile(lengths, _WATCHED_SHARE)) if lengths else length, length * _WATCHED_LOG)
    whole = [one for one, begin in begins.items() if one not in view.cut_at_start and first.timestamp() <= begin]
    since = _since(view, whole, begins, first.timestamp(), watched)
    kept = sorted((one for one in whole if since <= begins[one] <= over - watched), key=lambda one: (begins[one], one))
    linked = _linked_rows(others)

    found: list[dict[Sign, float]] = []
    for one in kept:
        until = begins[one] + watched
        found.append(_one(view.cases[one], begins[one], until, ends.get(one), linked, others, worked))
    signs, values = _table(found)
    starts = np.array([begins[one] for one in kept], dtype=np.float64)
    level = _level(signs, values, starts, zone)
    # Un segno che non varia piu', tolto il giorno, non puo' cambiare.
    varies = level.std(0) > 1e-6 if len(level) else np.zeros(0, dtype=bool)
    return _Seen(
        key=key, name=name, zone=zone, objects=kept, starts=starts, cut=len(begins) - len(whole) + sum(begins[one] < since for one in whole),
        recent=sum(begins[one] > max(since, over - watched) for one in whole), watched=watched,
        signs=[sign for sign, ok in zip(signs, varies, strict=True) if ok], values=values[:, varies], level=level[:, varies],
    )


def _since(view: Checker, whole: list[str], begins: dict[str, float], first: float, watched: float) -> float:
    """Da quando gli oggetti si vedono dall'inizio.

    Un'estrazione per data prende gli oggetti gia' in corso dal loro primo evento dopo quel giorno: per un po' sembrano
    cominciare da attivita' diverse dal solito. Se succede, quel tratto non si confronta.
    """
    early, late = Counter[str](), Counter[str]()
    for one in whole:
        (early if begins[one] < first + watched else late)[view.cases[one][0].activity] += 1
    some, rest = early.total(), late.total()
    if not some or not rest:
        return first
    for activity in early:
        share = (early[activity] + late[activity]) / (some + rest)
        error = (share * (1 - share) * (1 / some + 1 / rest)) ** 0.5
        if early[activity] / some - late[activity] / rest > _UNUSUAL * error > 0:
            return first + watched
    return first


def _linked_rows(others: dict[str, Checker]) -> dict[int, list[tuple[str, str]]]:
    rows: dict[int, list[tuple[str, str]]] = defaultdict(list)
    for kind, view in others.items():
        for event in view.log_events:
            if event.source_row is not None:
                rows[event.source_row].append((kind, event.case_id))
    return rows


def _one(
    events: Sequence[CanonicalEvent], begin: float, until: float, end: float | None, linked: dict[int, list[tuple[str, str]]], others: dict[str, Checker],
    worked: dict[int, Who],
) -> dict[Sign, float]:
    """I segni di un oggetto, su cio' che gli e' successo nel tempo di osservazione."""
    signs: dict[Sign, float] = {}
    seen: Counter[str] = Counter()
    around: dict[str, set[str]] = {kind: set() for kind in others}
    previous, ready = "", None
    for event in events:
        done = event.end.timestamp()
        if done > until:
            continue
        seen[event.activity] += 1
        signs[Sign("step", previous, event.activity)] = 1.0
        if ready is not None:
            signs.setdefault(Sign("wait", event.activity), max(0.0, _begin(event) - ready))
        previous, ready = event.activity, done if ready is None else max(ready, done)
        for kind, code in linked.get(event.source_row or 0, ()):
            around[kind].add(code)
        if (who := worked.get(event.source_row or 0)) in ("person", "bot", "ai"):
            signs[Sign("performer", who)] = 1.0
    for activity, times in seen.items():
        signs[Sign("activity", activity)] = 1.0
        if times > 1:
            signs[Sign("repeat", activity)] = 1.0
    if end is not None:
        # Chi non ha concluso in tempo dura almeno quanto l'osservazione: vale per l'ordine, non come misura.
        signs[Sign("duration")] = min(end - begin, until - begin)
    else:
        signs[Sign("duration")] = until - begin
    for kind, codes in around.items():
        signs[Sign("linked", kind)] = float(len(codes))
    return signs


def _table(found: list[dict[Sign, float]]) -> tuple[list[Sign], np.ndarray]:
    """Gli oggetti per i segni che possono dire qualcosa: ne' di quasi nessuno, ne' di quasi tutti."""
    having = Counter(sign for signs in found for sign in signs)
    least = max(MIN_SEEN, MIN_SHARE * len(found))
    kept = [
        sign for sign, count in having.items()
        if count >= least and (not sign.counted or len(found) - count >= least)
    ]
    if len(kept) > MAX_SIGNS:
        kept.sort(key=lambda sign: (sign.counted, -min(having[sign], len(found) - having[sign]) if sign.counted else -having[sign]))
        kept = kept[:MAX_SIGNS]
    kept.sort(key=lambda sign: (sign.kind, sign.name, sign.then))
    place = {sign: at for at, sign in enumerate(kept)}
    values: np.ndarray = np.zeros((len(found), len(kept)), dtype=np.float64)
    values[:, [at for sign, at in place.items() if not sign.counted]] = np.nan
    for row, signs in enumerate(found):
        for sign, value in signs.items():
            if (at := place.get(sign)) is not None:
                values[row, at] = value
    return kept, values


def _level(signs: list[Sign], values: np.ndarray, starts: np.ndarray, zone: ZoneInfo) -> np.ndarray:
    level: np.ndarray = values.astype(np.float32)
    for at, sign in enumerate(signs):
        if not sign.counted:
            level[:, at] = _places(values[:, at])
    if len(starts) and starts[-1] - starts[0] >= _WEEKDAYS_FROM * _DAY:
        weekday = np.array([datetime.fromtimestamp(start, zone).weekday() for start in starts])
        usual = level.mean(0)
        for day in range(7):
            if (same := weekday == day).any():
                level[same] += usual - level[same].mean(0)
    return level


def _places(values: np.ndarray) -> np.ndarray:
    """La posizione di ogni misura fra 0 e 1; chi non ce l'ha sta a meta', e non sposta niente."""
    places: np.ndarray = np.full(len(values), 0.5, dtype=np.float32)
    known = ~np.isnan(values)
    if known.any():
        _, inverse, counts = np.unique(values[known], return_inverse=True, return_counts=True)
        middle = np.cumsum(counts) - counts / 2
        places[known] = (middle / known.sum())[inverse]
    return places


# --------------------------------------------------------------------------- #
# Dove cambia
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class _Splits:
    """Ogni punto di ogni intervallo in cui si cerca un cambiamento, in blocchi."""

    since: np.ndarray
    until: np.ndarray
    at: np.ndarray
    interval: np.ndarray
    intervals: list[tuple[int, int]]


def _splits(blocks: int, least: int) -> _Splits:
    intervals: set[tuple[int, int]] = set()
    length = blocks
    while length >= 2 * least:
        starts = [*range(0, blocks - length + 1, max(1, length // 4)), blocks - length]
        intervals.update((start, start + length) for start in starts)
        length = int(length / 2**0.5)
    ordered = sorted(intervals, key=lambda one: (one[1] - one[0], one))
    rows = [(since, until, at, number) for number, (since, until) in enumerate(ordered) for at in range(since + least, until - least + 1)]
    columns = np.array(rows, dtype=np.int64).reshape(-1, 4).T
    return _Splits(columns[0], columns[1], columns[2], columns[3], ordered)


def _contrast(totals: np.ndarray, since: np.ndarray, until: np.ndarray, at: np.ndarray, scale: np.ndarray) -> np.ndarray:
    """Quanto differiscono i segni prima e dopo ogni punto, in errori standard."""
    left: np.ndarray = (at - since)[:, None].astype(np.float32)
    right: np.ndarray = (until - at)[:, None].astype(np.float32)
    gap = (totals[at] - totals[since]) / left - (totals[until] - totals[at]) / right
    return np.abs(gap) * np.sqrt(left * right / (left + right)) * scale


def _running(blocks: np.ndarray) -> np.ndarray:
    return np.vstack([np.zeros((1, blocks.shape[1])), np.cumsum(blocks, axis=0, dtype=np.float64)]).astype(np.float32)


def _block_size(starts: np.ndarray) -> int:
    """Oggetti per blocco: almeno quelli di un giorno, finche' restano blocchi a sufficienza per mescolarli."""
    days = max(1.0, (starts[-1] - starts[0]) / _DAY)
    daily = min(len(starts) / days, len(starts) / 40)
    return max(10, int(np.ceil(max(len(starts) / _BLOCKS, daily))))


@dataclass(frozen=True, slots=True)
class _Blocks:
    size: int
    means: np.ndarray
    #: Uno diviso la variabilita' di un blocco, per segno.
    scale: np.ndarray


def _blocks(level: np.ndarray, size: int) -> _Blocks:
    count = len(level) // size
    means = level[: count * size].reshape(count, size, -1).mean(1)
    # La variabilita' si prende fra blocchi vicini: un cambiamento netto non la gonfia.
    near = np.sqrt((np.diff(means, axis=0) ** 2).mean(0) / 2)
    return _Blocks(size, means, 1 / np.maximum(near, level.std(0) / np.sqrt(size) / 2))


def _threshold(blocks: _Blocks, splits: _Splits) -> float:
    draw = np.random.default_rng(0)
    highest = np.sort([
        _contrast(_running(blocks.means[draw.permutation(len(blocks.means))]), splits.since, splits.until, splits.at, blocks.scale).max()
        for _ in range(_SHUFFLES)
    ])
    return float(highest[int(np.ceil((1 - ALPHA) * _SHUFFLES)) - 1])


def _changes(seen: _Seen) -> tuple[Change, ...]:
    if len(seen.objects) < 2 * MIN_OBJECTS or not seen.signs:
        return ()
    size = _block_size(seen.starts)
    blocks = _blocks(seen.level, size)
    splits = _splits(len(blocks.means), max(2, int(np.ceil(MIN_OBJECTS / size))))
    if not len(splits.at):
        return ()
    threshold = _threshold(blocks, splits)
    points = _placed(seen.level, _points(blocks, splits, threshold), size, threshold)
    # Un punto resta se fra i tratti che separa c'e' una differenza sostenuta e non trascurabile.
    while points:
        edges = [0, *points, len(seen.objects)]
        weights = [_strength(seen.level[a:b], seen.level[b:c], blocks, threshold) for a, b, c in zip(edges, edges[1:], edges[2:], strict=False)]
        weakest = int(np.argmin(weights))
        if weights[weakest] > 0:
            break
        del points[weakest]
    edges = [0, *points, len(seen.objects)]
    return tuple(_change(seen, a, b, c, blocks, threshold) for a, b, c in zip(edges, edges[1:], edges[2:], strict=False))


def _points(blocks: _Blocks, splits: _Splits, threshold: float) -> list[int]:
    """Gli intervalli piu' corti con un cambiamento: ognuno ne contiene di solito uno solo."""
    strength = _contrast(_running(blocks.means), splits.since, splits.until, splits.at, blocks.scale).max(1)
    points: list[int] = []
    for number in np.unique(splits.interval[strength > threshold]):
        since, until = splits.intervals[number]
        if not any(since < point < until for point in points):
            inside = np.flatnonzero(splits.interval == number)
            points.append(int(splits.at[inside[strength[inside].argmax()]]))
    return sorted(points)


def _placed(level: np.ndarray, points: list[int], size: int, threshold: float) -> list[int]:
    """Dal blocco all'oggetto: il punto in cui i segni che cambiano si separano meglio."""
    placed = [point * size for point in points]
    for _ in range(2):
        for number, point in enumerate(placed):
            since = placed[number - 1] if number else 0
            until = placed[number + 1] if number + 1 < len(placed) else len(level)
            low, high = max(since + MIN_OBJECTS, point - 3 * size), min(until - MIN_OBJECTS, point + 3 * size)
            if low >= high:
                continue
            part = level[since:until]
            spread = np.maximum(part.std(0), 0.1)
            moved = np.abs(level[since:point].mean(0) - level[point:until].mean(0)) / spread * np.sqrt((point - since) * (until - point) / (until - since))
            chosen = np.flatnonzero(moved > threshold)
            if not len(chosen):
                chosen = np.array([int(moved.argmax())])
            totals = np.cumsum(part[:, chosen], axis=0, dtype=np.float64)
            at = np.arange(low, high + 1)
            left: np.ndarray = (at - since)[:, None]
            right: np.ndarray = (until - at)[:, None]
            gap = totals[at - since - 1] / left - (totals[-1] - totals[at - since - 1]) / right
            placed[number] = int(at[((gap / spread[chosen]) ** 2 * (left * right / (left + right))).sum(1).argmax()])
    return sorted(set(placed))


def _strengths(before: np.ndarray, after: np.ndarray, blocks: _Blocks) -> tuple[np.ndarray, np.ndarray]:
    """Per segno: la differenza, e quanti errori standard vale."""
    gap = after.mean(0) - before.mean(0)
    left, right = len(before) / blocks.size, len(after) / blocks.size
    return gap, np.abs(gap) * blocks.scale * np.sqrt(left * right / (left + right))


def _strength(before: np.ndarray, after: np.ndarray, blocks: _Blocks, threshold: float) -> float:
    if min(len(before), len(after)) < MIN_OBJECTS:
        return 0.0
    gap, strength = _strengths(before, after, blocks)
    real = (strength > threshold) & (np.abs(gap) >= MIN_DIFFERENCE)
    return float(strength[real].max()) if real.any() else 0.0


# --------------------------------------------------------------------------- #
# Che cosa cambia
# --------------------------------------------------------------------------- #


def _change(seen: _Seen, since: int, at: int, until: int, blocks: _Blocks, threshold: float) -> Change:
    gap, strength = _strengths(seen.level[since:at], seen.level[at:until], blocks)
    real = (strength > threshold) & (np.abs(gap) >= MIN_DIFFERENCE)
    found, more = _differences(seen, np.arange(since, at), np.arange(at, until), gap, strength, real, only_real=True)
    return Change(seen.moment(at), seen.stretch(since, at), seen.stretch(at, until), found, more)


def _differences(
    seen: _Seen, before: np.ndarray, after: np.ndarray, gap: np.ndarray, strength: np.ndarray, real: np.ndarray, *, only_real: bool,
) -> tuple[tuple[Difference, ...], int]:
    """Le differenze dalla piu' netta. Un passaggio che cambia perche' e' cambiata la sua attivita' non si ripete."""
    order = sorted(range(len(seen.signs)), key=lambda at: (not real[at], -strength[at]))
    kept: list[int] = []
    for at in order:
        if (only_real and not real[at]) or _follows(seen.signs, at, gap, real):
            continue
        kept.append(at)
    shown = kept[:MAX_DIFFERENCES]
    return tuple(_difference(seen, at, before, after, bool(real[at])) for at in shown), sum(bool(real[at]) for at in kept[MAX_DIFFERENCES:])


def _follows(signs: list[Sign], at: int, gap: np.ndarray, real: np.ndarray) -> bool:
    """Se un passaggio o una ripetizione cambia perche' un'attivita' e' comparsa o sparita: li' accanto, o in mezzo."""
    sign = signs[at]
    if not real[at] or sign.kind not in ("step", "repeat"):
        return False
    for other, one in enumerate(signs):
        if one.kind != "activity" or not real[other] or abs(gap[other]) < abs(gap[at]) / 2:
            continue
        if one.name in (sign.name, sign.then):
            return True
        # Da A a B invece che da A a C a B: il passaggio cresce quando C manca.
        if sign.kind == "step" and gap[other] * gap[at] < 0 and any(
            way.kind == "step" and (way.name, way.then) in ((sign.name, one.name), (one.name, sign.then)) and gap[place] * gap[other] > 0
            for place, way in enumerate(signs)
        ):
            return True
    return False


def _difference(seen: _Seen, at: int, before: np.ndarray, after: np.ndarray, supported: bool) -> Difference:
    sign, values = seen.signs[at], seen.values[:, at]
    one, two = (part[~np.isnan(part)] for part in (values[before], values[after]))
    summary = np.median if sign.kind in ("wait", "duration") else np.mean
    old, new = (float(summary(part)) if len(part) else None for part in (one, two))
    if sign.kind == "duration":
        # Quando meta' degli oggetti non ha concluso in tempo la mediana non si conosce: e' solo oltre l'osservazione.
        old, new = (value if value is not None and value < seen.watched else None for value in (old, new))
    margin = None if old is None or new is None else _margin(sign, one, two)
    return Difference(sign, old, new, margin, supported, _examples(seen, sign, values, before, after))


def _margin(sign: Sign, one: np.ndarray, two: np.ndarray) -> tuple[float, float] | None:
    """Il 95% attorno alla differenza: Newcombe per le quote, la formula di Bonett e Price per le mediane, Welch per le medie."""
    if min(len(one), len(two)) < MIN_OBJECTS:
        return None
    if sign.counted:
        (p, low_p, high_p), (q, low_q, high_q) = _wilson(one), _wilson(two)
        return q - p - np.sqrt((q - low_q) ** 2 + (high_p - p) ** 2).item(), q - p + np.sqrt((high_q - q) ** 2 + (p - low_p) ** 2).item()
    if sign.kind == "linked":
        gap, error = two.mean() - one.mean(), np.sqrt(one.var(ddof=1) / len(one) + two.var(ddof=1) / len(two))
    else:
        gap, error = np.median(two) - np.median(one), np.sqrt(_median_variance(one) + _median_variance(two))
    return float(gap - 1.959964 * error), float(gap + 1.959964 * error)


def _wilson(part: np.ndarray) -> tuple[float, float, float]:
    count, share, z = len(part), float(part.mean()), 1.959964
    middle = (share + z * z / (2 * count)) / (1 + z * z / count)
    half = z / (1 + z * z / count) * float(np.sqrt(share * (1 - share) / count + z * z / (4 * count * count)))
    return share, middle - half, middle + half


def _median_variance(part: np.ndarray) -> float:
    """La varianza di una mediana, dalla distanza fra due valori in ordine attorno a lei (Bonett e Price, 2002)."""
    ordered, count = np.sort(part), len(part)
    step = max(1, int(round((count + 1) / 2 - np.sqrt(count))))
    return float(((ordered[count - step] - ordered[step - 1]) / (2 * 2.0)) ** 2)


def _examples(seen: _Seen, sign: Sign, values: np.ndarray, before: np.ndarray, after: np.ndarray) -> tuple[str, ...]:
    """Qualche oggetto in cui la differenza si vede: chi ha il segno, o chi sta piu' vicino al valore solito dopo."""
    if sign.counted:
        side = after if values[after].mean() >= values[before].mean() else before
        having = side[values[side] > 0]
        return tuple(seen.objects[at] for at in (having if side is after else having[::-1])[:MAX_EXAMPLES])
    known = after[~np.isnan(values[after])]
    if not len(known):
        return ()
    usual = np.median(values[known])
    return tuple(seen.objects[at] for at in known[np.argsort(np.abs(values[known] - usual), kind="stable")[:MAX_EXAMPLES]])


# --------------------------------------------------------------------------- #
# Due periodi
# --------------------------------------------------------------------------- #


def compare_periods(
    prepared: Prepared, *, first: tuple[date | None, date | None], second: tuple[date | None, date | None], object_type: str | None = None,
    closed_by: Sequence[str] = (), endings: Endings | None = None, performers: Performers = NOT_SAID,
) -> PeriodComparison:
    """Gli oggetti iniziati in un periodo contro quelli iniziati in un altro. I giorni sono compresi.

    Raises:
        UnknownObjectType: il log non ha oggetti di quel tipo.
        TooFewObjects: in uno dei due periodi ce ne sono meno di ``MIN_OBJECTS``.
        UnknownChoice: i due periodi hanno oggetti in comune.
    """
    seen = _observe(prepared, object_type, closed_by, endings, performers)
    key = ("periods", *seen.key, first, second)
    if key not in prepared.answers:
        prepared.answers[key] = _compare(seen, first, second)
    return prepared.answers[key]


def _compare(seen: _Seen, first: tuple[date | None, date | None], second: tuple[date | None, date | None]) -> PeriodComparison:
    days = np.array([datetime.fromtimestamp(start, seen.zone).date().toordinal() for start in seen.starts], dtype=np.int64)
    parts: list[np.ndarray] = []
    for since, until in (first, second):
        low = since.toordinal() if since else 0
        high = until.toordinal() if until else date.max.toordinal()
        parts.append(np.flatnonzero((days >= low) & (days <= high)))
    one, two = parts
    if min(len(one), len(two)) < MIN_OBJECTS:
        raise TooFewObjects(
            f"Per il confronto servono almeno {MIN_OBJECTS} oggetti in ogni periodo: qui sono {len(one)} e {len(two)}."
        )
    if len(np.intersect1d(one, two)):
        raise UnknownChoice("I due periodi si sovrappongono: ogni oggetto deve stare in uno solo.")
    gap, strength, real = _apart(seen, one, two)
    found, more = _differences(seen, one, two, gap, strength, real, only_real=False)
    rates = [len(part) / (int(days[part[-1]]) - int(days[part[0]]) + 1) for part in parts]
    return PeriodComparison(
        seen.name, seen.stretch(int(one[0]), int(one[-1]) + 1), seen.stretch(int(two[0]), int(two[-1]) + 1), rates[0], rates[1],
        seen.recent, seen.watched, found, more,
    )


def _apart(seen: _Seen, one: np.ndarray, two: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Le differenze piu' grandi di quelle che si trovano rimescolando i blocchi fra i due periodi."""
    size = max(1, min(_block_size(seen.starts[part]) for part in (one, two)))
    size = min(size, len(one) // 5, len(two) // 5)
    halves = [seen.level[part[: len(part) // size * size]].reshape(len(part) // size, size, -1).mean(1) for part in (one, two)]
    left, right = (len(half) for half in halves)
    everything = np.vstack(halves)
    spread = np.sqrt((halves[0].var(0) * left + halves[1].var(0) * right) / (left + right - 2))
    scale = 1 / np.maximum(spread, 1e-6) * np.sqrt(left * right / (left + right))
    draw = np.random.default_rng(0)
    total = everything.sum(0)
    highest = []
    for _ in range(_SHUFFLES * 5):
        part = everything[draw.permutation(left + right)[:left]].sum(0)
        highest.append(float((np.abs(part / left - (total - part) / right) * scale).max(initial=0)))
    threshold = float(np.sort(highest)[int(np.ceil(0.95 * len(highest))) - 1])
    gap = seen.level[two].mean(0) - seen.level[one].mean(0)
    strength = np.abs(gap) * scale
    return gap, strength, strength > threshold

