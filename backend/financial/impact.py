"""Quanto costa un'inefficienza in un anno, e quanto vale ridurla.

Quattro grandezze che non si confondono:

- **capacita' assorbita**: ore di lavoro per la tariffa oraria. Chi la libera non risparmia
  denaro: puo' fare altro;
- **costo diretto**: euro spesi a ogni episodio (una spedizione, una penale). Evitarlo e' cassa;
- **risparmio di cassa**: i costi diretti evitati e, solo se il consulente lo dichiara, la quota di
  capacita' liberata che diventa minor spesa;
- **attesa**: tempo che passa senza che nessuno lavori. Si mostra in ore e non diventa mai euro.

Ogni valore puo' avere un minimo e un massimo: il risultato si calcola con tutti i valori ai loro
estremi, quindi l'intervallo e' largo e non promette una probabilita'. Un valore che manca non vale
zero: il risultato che ne dipende e' assente, e si dice quale valore serve.

Funzioni pure: nessun accesso al database, nessun nome di dominio.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_ITEMS = 100
#: Tetto di ogni valore: oltre, e' un errore di battitura, e il prodotto resta un numero finito.
MAX_VALUE = 1e12

#: Misurato su un event log, letto in una fonte del cliente, preso dallo scenario confermato, oppure ipotesi.
ValueOrigin = Literal["measured", "declared", "scenario", "assumption"]
ItemKind = Literal["repeated", "extra_step", "manual", "error", "waiting", "other"]
ItemSource = Literal["event_log", "sources", "consultant"]
Input = Literal["occurrences", "work_minutes", "hourly_cost", "direct_cost", "reduction"]


class Amount(BaseModel):
    """Un valore, con il suo intervallo se e' incerto e con la sua origine."""

    model_config = ConfigDict(extra="forbid")

    value: float = Field(ge=0, le=MAX_VALUE, allow_inf_nan=False)
    low: float | None = Field(default=None, ge=0, le=MAX_VALUE, allow_inf_nan=False)
    high: float | None = Field(default=None, ge=0, le=MAX_VALUE, allow_inf_nan=False)
    origin: ValueOrigin = "assumption"
    #: Il log o il file da cui viene.
    source: str = Field(default="", max_length=300)
    #: Le parole della fonte.
    quote: str = Field(default="", max_length=600)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if (self.low is not None and self.low > self.value) or (self.high is not None and self.high < self.value):
            raise ValueError("Il valore deve stare fra il minimo e il massimo.")
        return self


class Share(Amount):
    """Una quota in percento."""

    value: float = Field(ge=0, le=100, allow_inf_nan=False)
    high: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)


class Inefficiency(BaseModel):
    """Un'inefficienza del processo e i valori che servono a stimarne il costo. Tutto e' per anno o per episodio."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    #: L'attivita' a cui si riferisce: due voci sulla stessa attivita' non si sommano.
    activity: str = Field(default="", max_length=500)
    kind: ItemKind = "other"
    source: ItemSource = "consultant"
    included: bool = True
    #: Episodi in un anno.
    occurrences: Amount | None = None
    #: Minuti di lavoro per episodio.
    work_minutes: Amount | None = None
    #: Euro all'ora di chi ci lavora.
    hourly_cost: Amount | None = None
    #: Euro spesi per episodio oltre al lavoro.
    direct_cost: Amount | None = None
    #: Ore che il caso aspetta per episodio: informazione, non costo.
    wait_hours: Amount | None = None
    #: Di quanto l'intervento riduce gli episodi.
    reduction: Share | None = None
    #: Quanta capacita' liberata diventa minor spesa. Zero finche' il consulente non lo dichiara.
    cash_share: Share = Field(default_factory=lambda: Share(value=0))
    #: Euro una volta sola, ed euro ogni anno, per l'intervento.
    one_off_cost: Amount | None = None
    yearly_cost: Amount | None = None


@dataclass(frozen=True, slots=True)
class Band:
    """Un risultato: con tutti i valori al minimo, a quello indicato, al massimo."""

    low: float
    value: float
    high: float

    def __add__(self, other: Band) -> Band:
        return Band(self.low + other.low, self.value + other.value, self.high + other.high)

    def __sub__(self, other: Band) -> Band:
        """La differenza piu' prudente: il meno di uno con il piu' dell'altro."""
        return Band(self.low - other.high, self.value - other.value, self.high - other.low)

    def __mul__(self, other: Band) -> Band:
        # Vale per numeri non negativi, che qui lo sono sempre.
        return Band(self.low * other.low, self.value * other.value, self.high * other.high)

    def times(self, factor: float) -> Band:
        return Band(self.low * factor, self.value * factor, self.high * factor)


ZERO = Band(0.0, 0.0, 0.0)


@dataclass(frozen=True, slots=True)
class Payback:
    """Mesi per rientrare dell'investimento. ``high`` assente: nel caso peggiore non si rientra."""

    low: float
    value: float
    high: float | None


@dataclass(frozen=True, slots=True)
class ItemImpact:
    id: str
    hours: Band | None
    capacity_cost: Band | None
    direct_cost: Band | None
    #: Capacita' assorbita piu' costi diretti, in un anno.
    cost: Band | None
    wait_hours: Band | None
    freed_hours: Band | None
    freed_capacity: Band | None
    #: Valore annuo potenziale: capacita' liberata piu' costi diretti evitati, al lordo dell'intervento.
    potential: Band | None
    cash_saving: Band | None
    #: Mesi di rientro sul solo risparmio di cassa; assente se non si rientra o manca il costo dell'intervento.
    payback: Payback | None
    missing: tuple[Input, ...]
    #: I valori che sono ipotesi, non misure ne' dichiarazioni.
    assumed: tuple[Input, ...]
    #: L'altra voce sulla stessa attivita' che conta al posto di questa nel totale.
    counted_in: str | None


@dataclass(frozen=True, slots=True)
class Totals:
    items: int
    hours: Band
    #: Persone a tempo pieno equivalenti alle ore assorbite.
    people: Band
    capacity_cost: Band
    direct_cost: Band
    cost: Band
    freed_hours: Band
    freed_capacity: Band
    potential: Band
    cash_saving: Band
    one_off_cost: Band
    yearly_cost: Band
    #: Voci senza un costo calcolabile e voci senza una riduzione ipotizzata: il totale non le contiene.
    without_cost: int
    without_reduction: int
    #: Voci con una riduzione ma senza il costo dell'intervento: il beneficio resta lordo.
    without_intervention: int


@dataclass(frozen=True, slots=True)
class Impact:
    items: tuple[ItemImpact, ...]
    totals: Totals


def _band(amount: Amount) -> Band:
    return Band(
        amount.value if amount.low is None else amount.low,
        amount.value,
        amount.value if amount.high is None else amount.high,
    )


def _optional(amount: Amount | None) -> Band:
    return ZERO if amount is None else _band(amount)


def assess(items: Sequence[Inefficiency], *, hours_per_person: float) -> Impact:
    """Il valore di ogni inefficienza e i totali delle voci incluse, senza contare due volte la stessa attivita'."""
    found = {item.id: _item(item) for item in items}
    kept = _once_per_activity(items, found)
    results = tuple(
        found[item.id] if item.id in kept or not item.included else _counted_in(found[item.id], items, kept, item)
        for item in items
    )
    counted = [(item, found[item.id]) for item in items if item.id in kept]
    return Impact(results, _totals(counted, hours_per_person))


def _item(item: Inefficiency) -> ItemImpact:
    missing: list[Input] = []
    if item.occurrences is None:
        missing.append("occurrences")
    # Il lavoro ha bisogno di minuti e tariffa insieme; senza nessuno dei due basta un costo diretto.
    works = item.work_minutes is not None or item.hourly_cost is not None or item.direct_cost is None
    if works and item.work_minutes is None:
        missing.append("work_minutes")
    if works and item.hourly_cost is None:
        missing.append("hourly_cost")

    times = _band(item.occurrences) if item.occurrences else None
    hours = times * _band(item.work_minutes).times(1 / 60) if times and item.work_minutes else None
    capacity = hours * _band(item.hourly_cost) if hours and item.hourly_cost else (ZERO if not works else None)
    direct = times * _optional(item.direct_cost) if times else None
    cost = capacity + direct if capacity is not None and direct is not None else None

    reduction = _band(item.reduction).times(0.01) if item.reduction else None
    freed_hours = freed = potential = cash = payback = None
    if reduction is None:
        missing.append("reduction")
    else:
        freed_hours = hours * reduction if hours else None
        if capacity is not None and direct is not None:
            freed, avoided = capacity * reduction, direct * reduction
            potential = freed + avoided
            cash = avoided + freed * _band(item.cash_share).times(0.01)
            if item.one_off_cost is not None:
                payback = _payback(_band(item.one_off_cost), cash - _optional(item.yearly_cost))
    inputs: dict[Input, Amount | None] = {
        "occurrences": item.occurrences, "work_minutes": item.work_minutes, "hourly_cost": item.hourly_cost,
        "direct_cost": item.direct_cost, "reduction": item.reduction,
    }
    return ItemImpact(
        id=item.id,
        hours=hours,
        capacity_cost=capacity,
        direct_cost=direct,
        cost=cost,
        wait_hours=times * _band(item.wait_hours) if times and item.wait_hours else None,
        freed_hours=freed_hours,
        freed_capacity=freed,
        potential=potential,
        cash_saving=cash,
        payback=payback,
        missing=tuple(missing),
        assumed=tuple(name for name, amount in inputs.items() if amount is not None and amount.origin == "assumption"),
        counted_in=None,
    )


def _payback(once: Band, yearly: Band) -> Payback | None:
    if yearly.value <= 0:
        return None
    return Payback(
        low=once.low / yearly.high * 12,
        value=once.value / yearly.value * 12,
        high=once.high / yearly.low * 12 if yearly.low > 0 else None,
    )


def _once_per_activity(items: Sequence[Inefficiency], found: dict[str, ItemImpact]) -> set[str]:
    """Le voci che entrano nel totale: per ogni attivita' la piu' costosa, le altre sono la stessa spesa vista due volte."""
    best: dict[str, Inefficiency] = {}
    for item in items:
        if not item.included:
            continue
        key = _activity(item) or f"\0{item.id}"
        known = best.get(key)
        if known is None or _cost(found[item.id]) > _cost(found[known.id]):
            best[key] = item
    return {item.id for item in best.values()}


def _activity(item: Inefficiency) -> str:
    return " ".join(item.activity.casefold().split())


def _cost(impact: ItemImpact) -> float:
    return impact.cost.value if impact.cost else -1.0


def _counted_in(impact: ItemImpact, items: Sequence[Inefficiency], kept: set[str], item: Inefficiency) -> ItemImpact:
    return replace(impact, counted_in=next(other.id for other in items if other.id in kept and _activity(other) == _activity(item)))


def _totals(counted: list[tuple[Inefficiency, ItemImpact]], hours_per_person: float) -> Totals:
    def add(name: str) -> Band:
        return sum((band for _, impact in counted if (band := getattr(impact, name)) is not None), ZERO)

    hours = add("hours")
    # L'intervento si somma solo dove c'e' un beneficio da confrontare.
    acting = [(item, impact) for item, impact in counted if impact.potential is not None]
    return Totals(
        items=len(counted),
        hours=hours,
        people=hours.times(1 / hours_per_person),
        capacity_cost=add("capacity_cost"),
        direct_cost=add("direct_cost"),
        cost=add("cost"),
        freed_hours=add("freed_hours"),
        freed_capacity=add("freed_capacity"),
        potential=add("potential"),
        cash_saving=add("cash_saving"),
        one_off_cost=sum((_optional(item.one_off_cost) for item, _ in acting), ZERO),
        yearly_cost=sum((_optional(item.yearly_cost) for item, _ in acting), ZERO),
        without_cost=sum(impact.cost is None for _, impact in counted),
        without_reduction=sum(item.reduction is None for item, _ in counted),
        without_intervention=sum(item.one_off_cost is None and item.yearly_cost is None for item, _ in acting),
    )
