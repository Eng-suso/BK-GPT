"""Conteggi e medie: una dimensione che il dataset non annota non diventa mai uno zero o un uno."""

from __future__ import annotations

import math
import random
import statistics
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Counts:
    """Quanti elementi giusti, quanti prodotti, quanti attesi."""

    right: int = 0
    produced: int = 0
    expected: int = 0

    def __add__(self, other: Counts) -> Counts:
        return Counts(self.right + other.right, self.produced + other.produced, self.expected + other.expected)

    @property
    def precision(self) -> float:
        return self.right / self.produced if self.produced else float(not self.expected)

    @property
    def recall(self) -> float:
        return self.right / self.expected if self.expected else float(not self.produced)

    @property
    def f1(self) -> float:
        total = self.produced + self.expected
        return 2 * self.right / total if total else 1.0

    @property
    def empty(self) -> bool:
        """Niente da trovare e niente trovato: non e' un successo, e' un caso che non dice nulla."""
        return not self.produced and not self.expected

    def as_dict(self) -> dict:
        return {
            "p": round(self.precision, 4),
            "r": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "right": self.right,
            "produced": self.produced,
            "expected": self.expected,
        }


def of_sets(produced: Collection, expected: Collection) -> Counts:
    return Counts(len(set(produced) & set(expected)), len(set(produced)), len(set(expected)))


def summary(cases: Iterable[Mapping[str, Counts]]) -> dict[str, dict]:
    """Per dimensione: micro (tutti gli elementi insieme) e macro (media dei processi)."""
    found: dict[str, list[Counts]] = defaultdict(list)
    for case in cases:
        for dimension, counts in case.items():
            if not counts.empty:
                found[dimension].append(counts)
    return {
        dimension: {
            "micro": sum(items, Counts()).as_dict(),
            "macro_f1": round(statistics.mean(item.f1 for item in items), 4),
            "processes": len(items),
        }
        for dimension, items in sorted(found.items())
    }


def percentile(values: list[float], share: float) -> float:
    """Il valore sotto cui sta almeno la quota `share` delle misure (nearest-rank)."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def paired_difference(
    first: Mapping[str, float], second: Mapping[str, float], family: Mapping[str, str], rounds: int = 5000
) -> dict | None:
    """`second - first` sulle stesse istanze, con l'intervallo bootstrap al 95%.

    Si ricampionano le famiglie e non le istanze: due racconti dello stesso
    processo non sono due prove indipendenti. Seme fisso: stessa risposta sempre.
    """
    groups: dict[str, list[float]] = defaultdict(list)
    for instance in sorted(first.keys() & second.keys()):
        groups[family[instance]].append(second[instance] - first[instance])
    if len(groups) < 2:
        return None
    means = [statistics.mean(values) for values in groups.values()]
    dice = random.Random(0)
    drawn = [statistics.mean(dice.choices(means, k=len(means))) for _ in range(rounds)]
    low, high = percentile(drawn, 0.025), percentile(drawn, 0.975)
    return {
        "difference": round(statistics.mean(means), 4),
        "low": round(low, 4),
        "high": round(high, 4),
        "families": len(groups),
        "proven": low > 0 or high < 0,
    }
