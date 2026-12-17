"""B3.3: verdetti delle schede B3.3-1 e B3.3-2 (LOG.md) dai risultati di ``run.py``.

    uv run python tests/simulation/benchmark/b3_3/report.py

Scrive ``results.md`` e ``verdicts.json``. Due verdetti per fase: la meta di ``PLAN.md`` (``meta``:
VAL-01 su ogni log, NGD mai peggio di SIMOD, guardie e costo del §7) e, per informazione, la regola
standard del §7 (``g3b/report.py::verdict``: NGD vince sulla maggioranza). Due risultati identici sono
pari (``b3_2/report.py::compare``: in G3b una metrica deterministica con la stessa media perde).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

if __package__ in (None, ""):  # lanciato come script
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from tests.simulation.benchmark import protocol
from tests.simulation.benchmark.b3_3.run import CONFIGS, PHASES, RESULTS
from tests.simulation.benchmark.b3_2.report import compare, verdict
from tests.simulation.benchmark.g3b import run as g3b_run
from tests.simulation.benchmark.g3b.report import LABELS, Card, _cell, _cost_cell, cost, first_result, identifiable, measured
from tests.simulation.benchmark.log_distance import METRICS

HERE = Path(__file__).resolve().parent
CANDIDATE, BASE, PRIMARY = "b33_flow", "simod_extr", "ngram"
CARDS = {"b33_flow": Card("Control flow sound (B3.3-1)", "b33_flow", (BASE,), PRIMARY, "scenario"),
         "b33_seq": Card("Ordini osservati come scelta (B3.3-2)", "b33_seq", (BASE,), PRIMARY, "scenario"),
         "b33_m2": Card("Memoria 2 e cambio di regime (B3.3-3)", "b33_m2", (BASE,), PRIMARY, "scenario")}
# Dalla scheda B3.3-3 (decisione di Sohayb, 2026-12-17): la guardia CED conta solo dove gli arrivi della base reggono.
CED_WHERE_ARRIVALS_HOLD = {"b33_m2"}
ARRIVALS_HOLD_HOURS = 48.0  # CAR massima della base: fra i 24 log la base sta a <= 27,5 h o >= 104 h


def arrivals_hold(base: dict | None) -> bool:
    """Gli arrivi della base reggono: CAR di ``simod_extr`` misurata e al massimo ``ARRIVALS_HOLD_HOURS``."""
    return bool(base) and measured(base) and base["metrics"]["case_arrival"]["mean"] <= ARRIVALS_HOLD_HOURS


def meta(results: dict, phase: str, logs: list[str], candidate: str = CANDIDATE) -> dict:
    """La meta di B3.3 in una fase: GO, NO-GO o INCOMPLETO, con i motivi.

    Un log dove ne' il candidato ne' la base sono misurati si esclude e si scrive (scheda B3.3-1).
    """
    rows = {log: (results.get((log, phase, candidate)), results.get((log, phase, BASE))) for log in logs}
    missing = [log for log, (c, b) in rows.items() if c is None or b is None]
    excluded = [log for log, (c, b) in rows.items() if c and b and not measured(c) and not measured(b)]
    kept = [log for log in logs if log not in missing and log not in excluded]
    reference = {log: first_result(results, log, phase) for log in kept}
    reasons: list[str] = []
    outcome = {log: compare(*rows[log], PRIMARY) for log in kept if identifiable(reference[log], PRIMARY)}
    if losses := [log for log, v in outcome.items() if v == "perde"]:
        reasons.append(f"{LABELS[PRIMARY]} perde su {', '.join(losses)}")
    guards = {}
    for metric in METRICS:
        if metric == PRIMARY:
            continue
        counted = [log for log in kept if identifiable(reference[log], metric)
                   and (metric != "circadian_event" or candidate not in CED_WHERE_ARRIVALS_HOLD or arrivals_hold(rows[log][1]))]
        lost = [log for log in counted if compare(*rows[log], metric) == "perde"]
        if lost:
            guards[LABELS[metric]] = lost
        if len(lost) > 1:
            reasons.append(f"guardia {LABELS[metric]} perde su {len(lost)} log ({', '.join(lost)})")
    costly, over_budget = [], []
    for log in kept:
        c, b = rows[log]
        # §6: 2 h e 12 GB per discovery; quella del candidato e' flusso + SIMOD, conta il totale.
        if measured(c) and (c["cost"]["discovery_seconds"] > g3b_run.DISCOVERY_SECONDS
                            or c["cost"]["discovery_peak_mb"] > g3b_run.PEAK_MB):
            over_budget.append(log)
        if measured(c) and measured(b):
            mine, theirs = cost(c), cost(b)
            if mine[0] > 2 * theirs[0] or mine[1] > 2 * theirs[1]:
                costly.append(log)
    if over_budget:
        reasons.append(f"tempo o memoria del candidato oltre il budget del §6 su {', '.join(over_budget)}")
    if costly:
        reasons.append(f"tempo o memoria oltre il doppio su {', '.join(costly)}")
    if unmeasured := [log for log in kept if not measured(rows[log][0])]:
        reasons.append(f"candidato non misurato su {', '.join(unmeasured)}")
    if failing := [log for log in kept if measured(rows[log][0]) and rows[log][0]["cost"].get("val01") != "supera"]:
        reasons.append(f"VAL-01 non superato su {', '.join(failing)}")
    verdict = "INCOMPLETO" if missing else ("NO-GO" if reasons else "GO")
    if missing:
        reasons.insert(0, f"mancano risultati su {', '.join(missing)}")
    score = {k: sum(v == k for v in outcome.values()) for k in ("vince", "pari", "perde")}
    return {"verdict": verdict, "reasons": reasons, "ngd": outcome, "score": score, "guard_losses": guards,
            "excluded": excluded, "costlier_than_double": costly, "over_budget": over_budget}


def load_results() -> dict[tuple[str, str, str], dict]:
    return {(p.parts[-3], p.parts[-2], p.stem): json.loads(p.read_text(encoding="utf-8")) for p in sorted(RESULTS.glob("*/*/*.json"))}


def report(results: dict) -> tuple[str, dict]:
    logs = [log.key for log in protocol.development_logs()]
    lines = ["# B3.3: control flow sound", "",
             "Generato da `tests/simulation/benchmark/b3_3/report.py`. Distanze di B2 (ore, NGD in [0, 1]), media ±",
             "semiampiezza IC 95% su 10 repliche; (NV) = NOT VALIDATED. Più basso è meglio.", "",
             "## Verdetti", "", "| Scheda | Regola | Fase | Verdetto | NGD V / P / P | Motivi |",
             "| --- | --- | --- | --- | --- | --- |"]
    verdicts = {}
    for candidate, card in CARDS.items():
        for phase in PHASES:
            if not any(k[1] == phase and k[2] == candidate for k in results):
                continue
            # Le chiavi della scheda 1 restano quelle di prima.
            prefix = "" if candidate == CANDIDATE else f"{candidate} / "
            m = meta(results, phase, logs, candidate)
            verdicts[f"{prefix}meta / {phase}"] = m
            s = m["score"]
            lines.append(f"| {card.component} | meta di PLAN.md | {phase} | **{m['verdict']}** | "
                         f"{s['vince']} / {s['pari']} / {s['perde']} | "
                         f"{'; '.join(m['reasons'] + [f'escluso: {log}' for log in m['excluded']]) or '—'} |")
            present = [log for log in logs if (log, phase, candidate) in results]
            v = verdict(card, phase, results, present)
            verdicts[f"{prefix}§7 / {phase}"] = v
            b = v["bases"].get(BASE)
            score = f"{b['wins']} / {b['ties']} / {len(b['losses'])}" if b else "—"
            lines.append(f"| {card.component} | §7 standard (informazione) | {phase} | {v['verdict']} | {score} | "
                         f"{'; '.join(v['reasons']) or '—'} |")
    for phase in PHASES:
        if not any(k[1] == phase for k in results):
            continue
        lines += ["", f"## Metriche, fase {phase}", ""]
        for log in logs:
            rows = [results[(log, phase, c)] for c in CONFIGS if (log, phase, c) in results]
            if not rows:
                continue
            lines += [f"### {log}", "", "| Configurazione | " + " | ".join(LABELS.values()) + " | Costo | VAL-01 |",
                      "|" + " --- |" * (len(LABELS) + 3)]
            for r in rows:
                val01 = (r.get("cost", {}).get("val01") or "—").split(":")[0]
                lines.append(f"| {r['config']} | " + " | ".join(_cell(r, m) for m in METRICS) + f" | {_cost_cell(r)} | {val01} |")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n", verdicts


def main() -> int:
    text, verdicts = report(load_results())
    (HERE / "results.md").write_text(text, encoding="utf-8")
    (HERE / "verdicts.json").write_text(json.dumps(verdicts, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(text.split("## Metriche")[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
