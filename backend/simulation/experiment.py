"""S2: il confronto fra baseline e alternativa come esperimento, `ComparisonVerdict`.

Le stesse regole del pannello (SIM-04, `frontend/.../simulation/replications.ts`),
qui nel backend perche' il verdetto lo usano gli agenti (Experiment Runner, poi
TO-BE, Critic, Delivery):

- **seed accoppiati**: la ripetizione i della baseline e quella dell'alternativa
  hanno lo stesso seed (numeri casuali comuni), e si confrontano a coppie. La
  differenza fra le due viene dall'alternativa, non dal caso. Senza coppie
  complete, Welch sui due gruppi.
- **intervallo al 95%** della differenza con la t di Student; con piu'
  alternative confrontate insieme si allarga con Bonferroni.
- **esito** `migliora` / `peggiora` solo se l'intervallo esclude lo zero,
  altrimenti `non_distinguibile`. Niente verdetto senza intervallo: con meno di
  due ripetizioni per parte si rifiuta.
- **precisione**: l'intervallo del KPI principale deve stare entro una
  larghezza obiettivo; altrimenti il verdetto dice quante ripetizioni servono,
  fino al tetto del budget, e oltre lo dice.

Qui niente database: le simulazioni arrivano gia' lette (`experiment_runner.py`).
"""

from __future__ import annotations

from math import ceil, sqrt
from statistics import fmean, variance
from typing import Literal

from pydantic import BaseModel, Field

from backend.simulation.student_t import t_cdf, t_quantile

ExperimentKpi = Literal["cycle", "waiting", "costPerCase", "throughput"]
Outcome = Literal["migliora", "peggiora", "non_distinguibile"]
Method = Literal["coppie", "welch"]

KPIS: tuple[ExperimentKpi, ...] = ("cycle", "waiting", "costPerCase", "throughput")
KPI_BETTER: dict[ExperimentKpi, Literal["lower", "higher"]] = {
    "cycle": "lower",
    "waiting": "lower",
    "costPerCase": "lower",
    "throughput": "higher",
}
KPI_LABELS: dict[ExperimentKpi, str] = {
    "cycle": "tempo medio di un caso",
    "waiting": "attesa media per caso",
    "costPerCase": "costo per caso",
    "throughput": "casi completati all'ora",
}
OUTCOME_LABELS: dict[Outcome, str] = {
    "migliora": "migliora",
    "peggiora": "peggiora",
    "non_distinguibile": "non distinguibile dal caso",
}
METHOD_LABELS: dict[Method, str] = {
    "coppie": "differenze a coppie sugli stessi seed, t di Student al 95%",
    "welch": "due gruppi con seed diversi (Welch), t di Student al 95%",
}

# L'intervallo del KPI principale entro il 5% del valore della baseline; il
# tetto delle ripetizioni e' quello di un gruppo (20, il margine del seed comune).
TARGET_RELATIVE_HALF = 0.05
MAX_REPLICATIONS = 20


class KpiDelta(BaseModel):
    kpi: ExperimentKpi
    label: str
    better: Literal["lower", "higher"]
    baseline: float
    alternative: float
    delta: float = Field(description="Alternativa meno baseline, nell'unita' del KPI.")
    half: float = Field(description="Mezza ampiezza dell'intervallo al 95% (Bonferroni se piu' confronti).")
    probability_better: float
    outcome: Outcome

    @property
    def low(self) -> float:
        return self.delta - self.half

    @property
    def high(self) -> float:
        return self.delta + self.half

    @property
    def relative_half(self) -> float | None:
        return self.half / abs(self.baseline) if self.baseline else None


class ComparisonVerdict(BaseModel):
    """Il verdetto di un'alternativa contro la baseline: lo scrive il codice, mai il modello."""

    baseline_scenario: str | None = None
    alternative_scenario: str | None = None
    scenario_id: int | None = None
    method: Method
    comparisons: int = Field(description="Alternative confrontate insieme con la baseline (Bonferroni).")
    replications: int
    seeds: list[int]
    baseline_run_ids: list[int]
    alternative_run_ids: list[int]
    primary_kpi: ExperimentKpi
    kpis: list[KpiDelta]
    target_relative_half: float = TARGET_RELATIVE_HALF
    replications_suggested: int | None = Field(
        default=None, description="Ripetizioni per parte per stare nella larghezza obiettivo; None se ci sta gia'."
    )
    notes: list[str] = Field(default_factory=list)

    @property
    def primary(self) -> KpiDelta:
        return next(item for item in self.kpis if item.kpi == self.primary_kpi)

    @property
    def outcome(self) -> Outcome:
        return self.primary.outcome

    @property
    def outcome_label(self) -> str:
        return OUTCOME_LABELS[self.outcome]

    @property
    def precise_enough(self) -> bool:
        relative = self.primary.relative_half
        return relative is not None and relative <= self.target_relative_half


def kpi_value(summary: dict | None, kpi: ExperimentKpi) -> float | None:
    """Il KPI dal riassunto di una simulazione completata."""
    summary = summary or {}
    if kpi == "throughput":
        value = summary.get("throughputPerHour")
    else:
        section = {"cycle": "cycle", "waiting": "waiting", "costPerCase": "cost"}[kpi]
        value = (summary.get(section) or {}).get("perCase" if kpi == "costPerCase" else "avg")
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def delta_interval(
    kpi: ExperimentKpi,
    baseline: list[float],
    alternative: list[float],
    *,
    paired: bool,
    comparisons: int = 1,
) -> KpiDelta | None:
    """La differenza alternativa - baseline con il suo intervallo, o None con meno di due valori per parte."""
    if len(baseline) < 2 or len(alternative) < 2 or (paired and len(baseline) != len(alternative)):
        return None
    m = max(1, comparisons)
    mean_a, mean_b = fmean(baseline), fmean(alternative)
    delta = mean_b - mean_a
    if paired:
        se = sqrt(variance([b - a for a, b in zip(baseline, alternative, strict=True)]) / len(baseline))
        df = float(len(baseline) - 1)
    else:
        va, vb = variance(baseline) / len(baseline), variance(alternative) / len(alternative)
        se = sqrt(va + vb)
        denominator = va**2 / (len(baseline) - 1) + vb**2 / (len(alternative) - 1)
        # Varianze nulle: i gradi di Welch non esistono, si usano quelli dei due gruppi insieme.
        df = (va + vb) ** 2 / denominator if se > 0 and denominator > 0 else float(len(baseline) + len(alternative) - 2)
    half = t_quantile(1 - 0.025 / m, df) * se
    gain = -delta if KPI_BETTER[kpi] == "lower" else delta
    if delta != 0 and abs(delta) > half:
        outcome: Outcome = "migliora" if gain > 0 else "peggiora"
    else:
        outcome = "non_distinguibile"
    probability = t_cdf(gain / se, df) if se > 0 else (1.0 if gain > 0 else 0.0 if gain < 0 else 0.5)
    return KpiDelta(
        kpi=kpi,
        label=KPI_LABELS[kpi],
        better=KPI_BETTER[kpi],
        baseline=mean_a,
        alternative=mean_b,
        delta=delta,
        half=half,
        probability_better=probability,
        outcome=outcome,
    )


def replications_needed(replications: int, relative_half: float | None, target: float = TARGET_RELATIVE_HALF) -> int | None:
    """Le ripetizioni per parte con cui l'intervallo stara' nell'obiettivo (la mezza ampiezza va con 1/sqrt(n)).

    None se ci sta gia'. Al massimo il tetto del budget: oltre non si va, e il
    verdetto lo dice.
    """
    if relative_half is None or relative_half <= target:
        return None
    return min(MAX_REPLICATIONS, max(replications + 1, ceil(replications * (relative_half / target) ** 2)))


def _seed(run: dict) -> int | None:
    seed = (run.get("request") or {}).get("seed")
    return seed if isinstance(seed, int) and not isinstance(seed, bool) else None


def _completed(runs: list[dict]) -> list[dict]:
    return [run for run in runs if run.get("status") == "completed" and run.get("summary")]


def compare_groups(
    baseline_runs: list[dict],
    alternative_runs: list[dict],
    *,
    comparisons: int = 1,
    primary_kpi: ExperimentKpi = "cycle",
    baseline_scenario: str | None = None,
    alternative_scenario: str | None = None,
    scenario_id: int | None = None,
) -> ComparisonVerdict:
    """Il verdetto dell'alternativa contro la baseline, dalle ripetizioni completate di ognuna.

    Raises:
        ValueError: meno di due ripetizioni completate per parte (niente verdetto
            senza intervallo), o il KPI principale non misurabile.
    """
    baseline, alternative = _completed(baseline_runs), _completed(alternative_runs)
    if len(baseline) < 2 or len(alternative) < 2:
        raise ValueError(
            "Servono almeno due ripetizioni completate della baseline e dell'alternativa: "
            "senza ripetizioni non c'e' un intervallo, e senza intervallo non c'e' verdetto."
        )
    by_seed = {_seed(run): run for run in alternative if _seed(run) is not None}
    pairs = [(run, by_seed[seed]) for run in baseline if (seed := _seed(run)) is not None and seed in by_seed]
    # Si confronta a coppie sui seed che le due parti hanno in comune: una
    # ripetizione fallita toglie la sua coppia, non le coppie.
    paired = len(pairs) >= 2
    notes = []
    lost = [run for run in [*baseline_runs, *alternative_runs] if run.get("status") == "failed"]
    if lost:
        names = ", ".join(f"#{run['id']}" for run in lost)
        notes.append(f"{len(lost)} ripetizioni non sono riuscite (simulazioni {names}): il confronto usa le altre.")
    if paired and len(pairs) < max(len(baseline), len(alternative)):
        notes.append(f"Confronto sulle {len(pairs)} ripetizioni con lo stesso seed nelle due parti.")
    if not paired:
        notes.append("Le ripetizioni non hanno gli stessi seed: confronto fra due gruppi, intervallo piu' largo.")

    kpis = []
    for kpi in KPIS:
        if paired:
            rows = [(kpi_value(a.get("summary"), kpi), kpi_value(b.get("summary"), kpi)) for a, b in pairs]
            a_values = [x for x, y in rows if x is not None and y is not None]
            b_values = [y for x, y in rows if x is not None and y is not None]
        else:
            a_values = [v for run in baseline if (v := kpi_value(run.get("summary"), kpi)) is not None]
            b_values = [v for run in alternative if (v := kpi_value(run.get("summary"), kpi)) is not None]
        item = delta_interval(kpi, a_values, b_values, paired=paired, comparisons=comparisons)
        if item is not None:
            kpis.append(item)
    if not any(item.kpi == primary_kpi for item in kpis):
        raise ValueError(f"Il {KPI_LABELS[primary_kpi]} non si misura su queste simulazioni: niente verdetto.")

    replications = len(pairs) if paired else min(len(baseline), len(alternative))
    primary = next(item for item in kpis if item.kpi == primary_kpi)
    suggested = replications_needed(replications, primary.relative_half)
    if suggested is not None and replications >= MAX_REPLICATIONS:
        suggested = None
        notes.append(
            f"Il budget di {MAX_REPLICATIONS} ripetizioni e' raggiunto: l'intervallo resta piu' largo dell'obiettivo."
        )
    return ComparisonVerdict(
        baseline_scenario=baseline_scenario,
        alternative_scenario=alternative_scenario,
        scenario_id=scenario_id,
        method="coppie" if paired else "welch",
        comparisons=max(1, comparisons),
        replications=replications,
        seeds=sorted(seed for a, _ in pairs if (seed := _seed(a)) is not None) if paired else [],
        baseline_run_ids=sorted(a["id"] for a, _ in pairs) if paired else sorted(run["id"] for run in baseline),
        alternative_run_ids=sorted(b["id"] for _, b in pairs) if paired else sorted(run["id"] for run in alternative),
        primary_kpi=primary_kpi,
        kpis=kpis,
        replications_suggested=suggested,
        notes=notes,
    )
