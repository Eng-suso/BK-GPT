"""GT-01: aziende di credito da SimBank, con l'esito controfattuale di ogni politica.

SimBank (De Moor et al. 2025, ``simbank`` nel manifest, CC-BY-4.0) simula un processo di
richiesta di prestito con un punto di decisione e confondenti: chi decide vede la qualita'
stimata, non quella vera. Qui un'azienda SimBank e' un punto di decisione con la politica della
banca (As-Is) e tre politiche alternative (gli interventi). Ogni politica si esegue sugli stessi
casi con gli stessi semi (``seed_to_add`` = numero del caso, in ordine), quindi l'effetto si
misura caso per caso.

SimBank non ha code ne' risorse: i casi sono indipendenti e partono tutti allo stesso istante. Per
il log osservato i casi si distribuiscono su arrivi di Poisson (flusso proprio del seme), senza
cambiare nulla dentro il caso. Le dimensioni di risorse, attese, drift e qualita' dei dati non
si applicano: SimBank copre la validita' controfattuale con confondenti, non le code.
"""

from __future__ import annotations

import importlib
import math
import statistics
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
from types import ModuleType
from typing import Literal

from scripts import fetch_datasets
from tests.simulation.benchmark.ground_truth.sample import closed_unless_open
from tests.simulation.benchmark.ground_truth.simpy_generator import stream

type Decision = Literal["choose_procedure", "set_ir_3_levels", "time_contact_HQ"]
type Rule = Literal["bank", "always", "never", "amount_only", "lowest_rate", "highest_rate", "cheaper_rate", "large_only"]

START = datetime(2026, 1, 5, 8, 0)
# Colonne del log osservato: "quality" e' la qualita' vera del cliente, il confondente nascosto.
OBSERVED_COLUMNS = ("activity", "elapsed_time", "cum_cost", "est_quality", "unc_quality", "amount",
                    "interest_rate", "discount_factor", "outcome", "noc", "nor", "min_interest_rate")
KPIS = ("outcome_mean", "positive_share", "duration_days")


@dataclass(frozen=True)
class Policy:
    id: str  # "as_is" o l'id dell'intervento
    rule: Rule
    description: str  # come lo direbbe il consulente


@dataclass(frozen=True)
class BankCompany:
    id: str
    decision: Decision
    priority_amount: float  # soglia della banca per la procedura prioritaria
    priority_quality: int
    cases: int
    seed: int
    mean_interarrival: float  # secondi, solo per distribuire i casi nel log osservato
    policies: tuple[Policy, ...]  # la prima e' la politica della banca (As-Is)


def simbank_dir() -> Path:
    return fetch_datasets.cache_dir() / "simbank" / "SimBank"


def available() -> bool:
    return (simbank_dir() / "simulation.py").is_file()


@contextmanager
def _simbank() -> Iterator[ModuleType]:
    """``simulation`` di SimBank, che importa i suoi moduli per nome: il percorso si toglie all'uscita."""
    folder = str(simbank_dir())
    sys.path.insert(0, folder)
    try:
        yield importlib.import_module("simulation")
    finally:
        sys.path.remove(folder)


def _params(company: BankCompany) -> dict[str, object]:
    """I parametri di SimBank come nella guida del pacchetto, con le soglie dell'azienda."""
    info: dict[str, object] = {"name": [company.decision], "retain_method": "precise", "RCT": False}
    match company.decision:
        case "choose_procedure":
            info |= {"data_impact": ["direct"], "actions": [["start_standard", "start_priority"]], "action_width": [2],
                     "action_depth": [1], "activities": [["start_standard", "start_priority"]], "column": ["activity"],
                     "start_control_activity": [["initiate_application"]], "end_control_activity": [["initiate_application"]]}
        case "set_ir_3_levels":
            info |= {"data_impact": ["indirect"], "actions": [[0.07, 0.08, 0.09]], "action_width": [3],
                     "action_depth": [1], "activities": [["calculate_offer"]], "column": ["interest_rate"],
                     "start_control_activity": [[]], "end_control_activity": [[]]}
        case "time_contact_HQ":
            info |= {"data_impact": ["direct"], "actions": [["do_nothing", "contact_headquarters"]], "action_width": [2],
                     "action_depth": [4], "activities": [["do_nothing", "contact_headquarters"]], "column": ["activity"],
                     "start_control_activity": [["start_standard"]],
                     "end_control_activity": [["start_standard", "email_customer", "call_customer"]]}
    actions: list[list[object]] = info["actions"]  # type: ignore[assignment]
    widths: list[int] = info["action_width"]  # type: ignore[assignment]
    depths: list[int] = info["action_depth"]  # type: ignore[assignment]
    info |= {"action_combinations": list(product(*actions)), "action_width_combinations": math.prod(widths),
             "action_depth_combinations": math.prod(depths), "len": [w if w > 2 else 1 for w in widths]}
    return {
        "log_cols": ["case_nr", "activity", "timestamp", *OBSERVED_COLUMNS[1:9], "quality", *OBSERVED_COLUMNS[9:]],
        "simulation_start": START,
        "intervention_info": info,
        "policies_info": {"general": "real", "choose_procedure": {"amount": company.priority_amount, "est_quality": company.priority_quality},
                          "time_contact_HQ": "real", "min_quality": 2, "max_noc": 3, "max_nor": 1, "min_amount_contact_cust": 50000},
    }


def _chooser(company: BankCompany, rule: Rule, params: dict[str, object]) -> Callable[[dict[str, float], int], int]:
    """La politica come funzione dell'ultimo evento: l'indice dell'azione. ``bank`` e' quella della guida di SimBank."""
    info = params["intervention_info"]
    policies = params["policies_info"]
    assert isinstance(info, dict) and isinstance(policies, dict)
    offer = importlib.import_module("activity_execution").ActivityExecutioner()  # dentro _simbank(): il suo percorso c'e'

    def choose(prev: dict[str, float], _index: int) -> int:
        match company.decision, rule:
            case "choose_procedure", "bank":
                return int(prev["amount"] > company.priority_amount and prev["est_quality"] >= company.priority_quality)
            case "choose_procedure", "amount_only":
                return int(prev["amount"] > company.priority_amount)
            case "set_ir_3_levels", "bank" | "cheaper_rate":
                rate, _, _ = offer.calculate_offer(prev_event=prev, intervention_info=info)
                index = [0.07, 0.08, 0.09].index(rate)
                return max(index - 1, 0) if rule == "cheaper_rate" else index
            case "set_ir_3_levels", "lowest_rate":
                return 0
            case "set_ir_3_levels", "highest_rate":
                return 2
            case "time_contact_HQ", "bank" | "large_only":
                cancel = (prev["unc_quality"] == 0 and prev["est_quality"] < policies["min_quality"] and prev["noc"] >= policies["max_noc"]) or (
                    prev["noc"] >= policies["max_noc"] and prev["unc_quality"] > 0)
                threshold = 50000 if rule == "large_only" else 10000
                contact = prev["noc"] < 2 and prev["unc_quality"] == 0 and prev["amount"] > threshold and prev["est_quality"] >= policies["min_quality"]
                return 0 if cancel else int(contact)
            case _, "always":
                return 1
            case _, "never":
                return 0
        raise ValueError(f"{company.decision}: regola {rule} non prevista")

    return choose


def run_policy(company: BankCompany, policy: Policy) -> list[list[dict[str, object]]]:
    """Gli eventi di ogni caso sotto ``policy``; stessi casi e semi per ogni politica."""
    params = _params(company)
    with _simbank() as simbank:
        generator = simbank.PresProcessGenerator(params, seed=company.seed)
        choose = _chooser(company, policy.rule, params)
        cases = []
        for case in range(company.cases):
            prefixes = generator.start_simulation_inference(seed_to_add=case)
            while generator.int_points_available:
                prefixes = generator.continue_simulation_inference(choose(prefixes[0][-2], generator.current_int_index))
            cases.append(generator.end_simulation_inference())
    return cases


def case_kpis(events: list[dict[str, object]]) -> tuple[float, float, float]:
    last = events[-1]
    outcome = float(last["outcome"])  # type: ignore[arg-type]
    return outcome, float(outcome > 0), float(last["elapsed_time"])  # type: ignore[arg-type]


@dataclass(frozen=True)
class PolicyEffect:
    mean: float  # politica meno banca, media sui casi
    standard_error: float
    as_is: float
    to_be: float


def effects(company: BankCompany) -> tuple[dict[str, float], dict[str, dict[str, PolicyEffect]], list[list[dict[str, object]]]]:
    """KPI della banca, effetto vero di ogni politica (appaiato per caso) e i casi della banca."""
    bank, *alternatives = company.policies
    base_cases = run_policy(company, bank)
    base = [case_kpis(c) for c in base_cases]
    as_is = {k: statistics.fmean(row[i] for row in base) for i, k in enumerate(KPIS)}
    result: dict[str, dict[str, PolicyEffect]] = {}
    for policy in alternatives:
        other = [case_kpis(c) for c in run_policy(company, policy)]
        result[policy.id] = {}
        for i, kpi in enumerate(KPIS):
            differences = [b[i] - a[i] for a, b in zip(base, other, strict=True)]
            result[policy.id][kpi] = PolicyEffect(
                statistics.fmean(differences),
                statistics.stdev(differences) / math.sqrt(len(differences)),
                as_is[kpi],
                statistics.fmean(b[i] for b in other),
            )
    return as_is, result, base_cases


def observed_rows(company: BankCompany, cases: list[list[dict[str, object]]]) -> list[tuple[object, ...]]:
    """Il log della banca come lo vede DeliR: casi distribuiti su arrivi di Poisson, senza la qualita' vera."""
    rng = stream(company.seed, "simbank-arrivals", company.id)
    offset = 0.0
    rows: list[tuple[object, ...]] = []
    for number, events in enumerate(cases):
        offset += rng.expovariate(1 / company.mean_interarrival)
        shift = timedelta(seconds=offset)
        for event in events:
            stamp = event["timestamp"]
            assert isinstance(stamp, datetime)
            when = (stamp + shift).isoformat(timespec="seconds")
            rows.append((f"{company.id}-{number:05d}", when, *(event[c] for c in OBSERVED_COLUMNS)))
    return rows


POLICIES: dict[Decision, tuple[Policy, ...]] = {
    "choose_procedure": (
        Policy("as_is", "bank", "La banca da' la procedura prioritaria ai prestiti grandi con buona qualita' stimata"),
        Policy("i1", "always", "Procedura prioritaria per tutte le richieste"),
        Policy("i2", "never", "Nessuna procedura prioritaria"),
        Policy("i3", "amount_only", "Procedura prioritaria per i prestiti grandi, senza guardare la qualita' stimata"),
    ),
    "set_ir_3_levels": (
        Policy("as_is", "bank", "La banca fissa il tasso secondo importo e tempo trascorso"),
        Policy("i1", "lowest_rate", "Offrire sempre il tasso piu' basso (7%)"),
        Policy("i2", "highest_rate", "Offrire sempre il tasso piu' alto (9%)"),
        Policy("i3", "cheaper_rate", "Offrire un punto in meno del tasso della banca"),
    ),
    "time_contact_HQ": (
        Policy("as_is", "bank", "La banca contatta la sede centrale per i casi incerti sopra 10.000 euro"),
        Policy("i1", "always", "Contattare la sede centrale appena possibile"),
        Policy("i2", "never", "Non contattare mai la sede centrale"),
        Policy("i3", "large_only", "Contattare la sede centrale solo sopra 50.000 euro"),
    ),
}


def companies(split: str, seed: int, cases: int) -> tuple[BankCompany, ...]:
    """Un'azienda per punto di decisione, con soglie e semi propri dello split."""
    closed_unless_open(split)
    rng = stream(seed, "simbank", split)
    made = []
    for index, decision in enumerate(POLICIES):
        made.append(BankCompany(
            id=f"gt01bank-{split}-{index:03d}",
            decision=decision,
            priority_amount=float(rng.choice((30000, 50000, 70000))),
            priority_quality=rng.choice((4, 5, 6)),
            cases=cases,
            seed=rng.randrange(1, 10_000),
            mean_interarrival=rng.uniform(0.5, 2.0) * 3600,
            policies=POLICIES[decision],
        ))
    return tuple(made)
