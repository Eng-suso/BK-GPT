"""ANA-01: da ``results/*.json`` a ``results.md``.

    python tests/simulation/benchmark/analytic/report.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LABELS = {
    "wait": "attesa in coda per visita (s)",
    "sojourn": "tempo in stazione per visita (s)",
    "utilization": "utilizzo",
    "case_wait": "attesa in coda del caso (s)",
    "case_sojourn": "tempo in sistema del caso (s)",
}
ENGINES = {"prosimos": "Prosimos 2.1 (dall'IR del prodotto)", "queuesim": "QueueSim (comparatore indipendente)"}


def _thousands(text: str) -> str:
    """Separatore delle migliaia all'italiana: 1,234.5 -> 1.234,5."""
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def _num(value: float, metric: str) -> str:
    return _thousands(f"{value:.4f}" if metric == "utilization" else f"{value:,.1f}")


def _table(network: dict) -> list[str]:
    lines = ["| stazione | misura | formula | simulato ± SE | scarto (SE) | entro 3 SE |", "|---|---|---:|---:|---:|:---:|"]
    for row in network["measures"]:
        metric = row["metric"]
        lines.append(
            f"| {row['station'] or 'caso'} | {LABELS[metric]} | {_num(row['formula'], metric)} | "
            f"{_num(row['mean'], metric)} ± {_num(row['standard_error'], metric)} | {_thousands(f"{round(row['z'], 2) + 0.0:+.2f}")} | "
            f"{'sì' if row['within'] else '**no**'} |"
        )
    return lines


def render(payloads: list[dict]) -> str:
    out = [
        "# ANA-01 verità analitica del motore",
        "",
        "Generato da `report.py` su `results/*.json` (`run.py`). Meta: ogni misura entro 3 errori standard",
        "Monte Carlo dalla formula (Erlang C per stazione, equazioni di traffico di Jackson per la rete).",
        "",
        "| motore | rete | repliche × casi | misure entro 3 SE | scarto massimo (SE) | tempo |",
        "|---|---|---|---:|---:|---:|",
    ]
    for payload in payloads:
        for net in payload["networks"]:
            inside = sum(r["within"] for r in net["measures"])
            worst = max(abs(r["z"]) for r in net["measures"])
            out.append(
                f"| {payload['engine']} | {net['title']} | {net['replicas']} × {_thousands(f'{net["cases"]:,}')} | "
                f"{inside}/{len(net['measures'])} | {_thousands(f'{worst:.2f}')} | {net['seconds']:.0f} s |"
            )
    for payload in payloads:
        protocol = payload["protocol"]
        out += [
            "",
            f"## {ENGINES.get(payload['engine'], payload['engine'])}",
            "",
            f"Semi 1..{protocol['replicas']}, {_thousands(f'{protocol["cases"]:,}')} casi per replica, "
            + (
                f"scartati il primo {protocol['warmup']:.0%} e l'ultimo {protocol['cooldown']:.0%} per arrivo."
                if protocol["warmup"] or protocol["cooldown"]
                else "senza warm-up: le medie contano tutti i casi, dal sistema vuoto in poi."
            ),
        ]
        for net in payload["networks"]:
            out += ["", f"### {net['title']}", "", *_table(net)]
    return "\n".join(out) + "\n"


def main() -> int:
    payloads = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((HERE / "results").glob("*.json"))]
    if not payloads:
        print("nessun risultato: lancia prima run.py", file=sys.stderr)
        return 1
    (HERE / "results.md").write_text(render(payloads), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
