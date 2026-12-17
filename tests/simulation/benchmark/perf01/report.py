"""PERF-01: costo accanto alla fedelta', da G3b (25 log) e dalla scalabilita' su BPIC 2019.

    uv run python tests/simulation/benchmark/perf01/report.py

Scrive ``results.md`` da ``g3b/results/<log>/test/*.json`` e ``perf01/results/<casi>/*.json``.
Non decide nulla: PERF-01 misura. Le regole di confronto sono quelle di G3b (IC 95% separati,
fuori budget o fallito = sconfitta su tutte le metriche).
"""

from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

if __package__ in (None, ""):  # lanciato come script
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from tests.simulation.benchmark.g3b import report as g3b_report
from tests.simulation.benchmark.g3b.run import CONFIGS
from tests.simulation.benchmark.log_distance import METRICS
from tests.simulation.benchmark.perf01.run import RESULTS, SIZES

HERE = Path(__file__).resolve().parent
BASE = "naive"
STATUS = {
    "out_of_budget": "fuori budget",
    "not_applicable": "non applicabile",
    "failed": "fallito",
}


def load_scale(results: Path = RESULTS) -> dict[tuple[str, str], dict]:
    return {
        (p.parent.name, p.stem): json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(results.glob("*/*.json"))
    }


def discovery_seconds(result: dict) -> float | None:
    c = result.get("cost") or {}
    value = c.get("discovery_seconds", c.get("seconds"))
    return (
        None if value is None else (value if value > 0 else 0.0)
    )  # "B = A" puo' arrotondare a -0


def replica_seconds(result: dict) -> float | None:
    sims = (result.get("cost") or {}).get("simulation_seconds")
    return statistics.median(sims) if sims else None


def peak_mb(result: dict) -> float | None:
    c = result.get("cost") or {}
    peaks = [
        c[k] for k in ("peak_mb", "discovery_peak_mb", "simulation_peak_mb") if k in c
    ]
    return (
        max(peaks) if peaks else None
    )  # "B = A" gira nel driver: nessun sottoprocesso da misurare


def against_base(candidate: dict | None, base: dict | None) -> tuple[int, int, int]:
    """Vince / pari / perde contro "B = A" sulle metriche identificabili del periodo."""
    tally = {"vince": 0, "pari": 0, "perde": 0}
    for metric in METRICS:
        if g3b_report.identifiable(base, metric):
            outcome = g3b_report.compare(candidate, base, metric)
            if outcome in tally:
                tally[outcome] += 1
    return tally["vince"], tally["pari"], tally["perde"]


def _num(value: float | None, unit: str = "") -> str:
    if value is None:
        return "—"
    return f"{value:.3g}{unit}" if value < 100 else f"{value:.0f}{unit}"


def _unidentified(result: dict, metric: str) -> str:
    return "" if g3b_report.identifiable(result, metric) else " n.i."


def _ordered(configs) -> list[str]:
    order = {c: n for n, c in enumerate(CONFIGS)}
    return sorted(configs, key=lambda c: order.get(c, len(order)))


def g3b_section(results: dict) -> list[str]:
    """Il costo di ogni configurazione di G3b sui log di sviluppo (fase test), con la fedelta' accanto."""
    test = {k: r for k, r in results.items() if k[1] == "test"}
    logs = sorted({k[0] for k in test})
    lines = [
        f"## Costo e fedeltà di G3b (fase test, {len(logs)} log di sviluppo)",
        "",
        "Discovery e simulazione in secondi, picco in MB (mediana e massimo sui log misurati); fedeltà = vince /",
        'pari / perde contro "B = A" sommando log × metriche identificabili (sei distanze di B2).',
        "",
        '| Configurazione | Misurati | Fuori budget | Altro | Discovery med / max | Replica med / max | Picco med / max | Contro "B = A" |',
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for config in _ordered({k[2] for k in test}):
        rows = [
            test[(log, "test", config)] for log in logs if (log, "test", config) in test
        ]
        statuses = [r["status"] for r in rows]
        done = [
            r for r in rows if r["status"] == "measured"
        ]  # un fuori budget e' il tempo al kill
        disc = [d for r in done if (d := discovery_seconds(r)) is not None]
        reps = [s for r in done for s in r["cost"].get("simulation_seconds", [])]
        peaks = [p for r in done if (p := peak_mb(r)) is not None]
        wins = ties = losses = 0
        if config != BASE:
            for log in logs:
                w, t, lo = against_base(
                    test.get((log, "test", config)), test.get((log, "test", BASE))
                )
                wins, ties, losses = wins + w, ties + t, losses + lo
        lines.append(
            f"| {CONFIGS.get(config, config)} | {statuses.count('measured')} | {statuses.count('out_of_budget')} | "
            f"{len(statuses) - statuses.count('measured') - statuses.count('out_of_budget')} | "
            f"{_num(statistics.median(disc) if disc else None)} / {_num(max(disc) if disc else None)} | "
            f"{_num(statistics.median(reps) if reps else None)} / {_num(max(reps) if reps else None)} | "
            f"{_num(statistics.median(peaks) if peaks else None)} / {_num(max(peaks) if peaks else None)} | "
            + ("base" if config == BASE else f"{wins} / {ties} / {losses}")
            + " |"
        )
    return lines


def growth(points: list[tuple[int, float]]) -> float | None:
    """Esponente k di tempo ~ casi^k fra la dimensione piu' piccola e la piu' grande misurate."""
    points = [(n, s) for n, s in points if s and s > 0]
    if len(points) < 2:
        return None
    (n0, s0), (n1, s1) = min(points), max(points)
    return None if n1 == n0 else math.log(s1 / s0) / math.log(n1 / n0)


def scale_section(scale: dict) -> list[str]:
    sizes = [s for s in SIZES if any(k[0] == s for k in scale)]
    if not sizes:
        return ["## Scalabilità su BPIC 2019", "", "Nessuna misura ancora."]
    any_of = {s: next(r for k, r in scale.items() if k[0] == s) for s in sizes}
    lines = [
        "## Scalabilità su BPIC 2019",
        "",
        "I primi N casi per inizio, divisi a metà per inizio: la discovery vede la prima metà, la simulazione",
        "produce 10 repliche con tanti casi quanti la seconda. Budget del §6: discovery 2 h e 12 GB, replica 10 minuti.",
        "",
        "| Casi | Casi della discovery | Eventi della discovery | Casi previsti | Eventi previsti |",
        "| --- | --- | --- | --- | --- |",
    ]
    for s in sizes:
        r = any_of[s]
        lines.append(
            f"| {s} | {r['cases']['source']} | {r['events']['source']} | {r['cases']['target']} | {r['events']['target']} |"
        )
    head = "| Configurazione | " + " | ".join(sizes) + " |"
    rule = "|" + " --- |" * (len(sizes) + 1)
    lines += [
        "",
        "### Costo",
        "",
        "Discovery in secondi · replica (mediana) in secondi · picco in MB.",
        "",
        head,
        rule,
    ]
    configs = _ordered({k[1] for k in scale})
    for config in configs:
        cells = []
        for s in sizes:
            r = scale.get((s, config))
            if r is None:
                cells.append("—")
            elif r["status"] == "measured":
                cells.append(
                    f"{_num(discovery_seconds(r))} · {_num(replica_seconds(r))} · {_num(peak_mb(r))}"
                )
            else:
                spent = g3b_report.cost(r)  # anche una replica oltre i 10 minuti
                cells.append(
                    STATUS.get(r["status"], r["status"])
                    + (
                        ""
                        if spent is None
                        else f" ({_num(spent[0])} s, {_num(peak_mb(r))} MB)"
                    )
                )
        lines.append(f"| {CONFIGS.get(config, config)} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "### Fedeltà",
        "",
        'W1 (ore) · NGD, media su 10 repliche; "n.i." = non identificabile su quel campione (§4), da non leggere',
        'come fedeltà. Fra parentesi vince / pari / perde contro "B = A" sulle sole metriche identificabili.',
        "",
        head,
        rule,
    ]
    for config in configs:
        cells = []
        for s in sizes:
            r = scale.get((s, config))
            if r is None or r["status"] != "measured":
                cells.append("—" if r is None else STATUS.get(r["status"], r["status"]))
                continue
            m = r["metrics"]
            text = (
                _num(m["cycle_time_w1"]["mean"])
                + _unidentified(r, "cycle_time_w1")
                + f" · {m['ngram']['mean']:.2f}"
                + _unidentified(r, "ngram")
            )
            if config != BASE:
                text += " ({} / {} / {})".format(*against_base(r, scale.get((s, BASE))))
            cells.append(text)
        lines.append(f"| {CONFIGS.get(config, config)} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "### Crescita",
        "",
        "Esponente k di tempo ∝ casi^k fra la dimensione più piccola e la più grande misurate",
        "(1 = lineare). Tempo = discovery + somma delle repliche.",
        "",
        "| Configurazione | k | Dimensioni misurate |",
        "| --- | --- | --- |",
    ]
    for config in configs:
        points = []
        for s in sizes:
            r = scale.get((s, config))
            if r and r["status"] == "measured":
                total = (discovery_seconds(r) or 0.0) + sum(
                    r["cost"].get("simulation_seconds", [])
                )
                points.append((r["cases"]["source"], total))
        k = growth(points)
        lines.append(
            f"| {CONFIGS.get(config, config)} | {'—' if k is None else f'{k:.2f}'} | {len(points)} |"
        )
    return lines


def report(g3b_results: dict, scale: dict) -> str:
    lines = [
        "# PERF-01: costo accanto alla fedeltà",
        "",
        "Generato da `tests/simulation/benchmark/perf01/report.py`. Macchina: 4 vCPU, 15 GB.",
        "",
    ]
    lines += scale_section(scale) + [""] + g3b_section(g3b_results)
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    text = report(g3b_report.load_results(), load_scale())
    (HERE / "results.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
