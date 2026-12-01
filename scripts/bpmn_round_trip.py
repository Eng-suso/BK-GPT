"""Il compilatore rifa' i modelli BPMN reali? Lettura -> piano -> compilazione -> confronto.

    uv run python -m scripts.bpmn_round_trip [cartella-o-file.bpmn ...] [--only N] [--verbose]

Senza argomenti legge i modelli BPMN del repository. Ogni modello viene letto
come piano (`backend/bpmn/plan_import.py`), ricompilato dal compilatore di
DeliR e confrontato con l'originale (`tests/evals/bpmn_equivalence.py`). Il
rapporto dice quali modelli tornano uguali e, per gli altri, dove differiscono.
Nessun modello, nessuna chiamata di rete.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections import Counter
from pathlib import Path


def _models(paths: list[str]) -> list[Path]:
    if not paths:
        listed = subprocess.run(["git", "ls-files", "*.bpmn"], capture_output=True, text=True, check=True).stdout.split()
        return [Path(item) for item in listed]
    found: list[Path] = []
    for item in paths:
        path = Path(item)
        found.extend(sorted(path.rglob("*.bpmn")) if path.is_dir() else [path])
    return found


def round_trip(path: Path):
    from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml
    from backend.bpmn.plan_import import plan_from_bpmn
    from tests.evals.bpmn_equivalence import compare_models

    original = path.read_text(encoding="utf-8")
    plan = plan_from_bpmn(original)
    model = build_bpmn_semantic_model(process_id=f"Process_{path.stem}", process_name=plan.title, process=plan)
    produced = semantic_model_to_bpmn_xml(model)
    return compare_models(original, produced), produced


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--max-differences", type=int, default=8)
    args = parser.parse_args()

    equal, broken, failures = 0, 0, Counter()
    models = _models(args.paths)
    for path in models:
        try:
            comparison, _ = round_trip(path)
        except Exception as exc:  # noqa: BLE001 - un modello che rompe il compilatore e' un risultato
            broken += 1
            failures[f"errore: {type(exc).__name__}"] += 1
            print(f"ERRORE  {path}: {type(exc).__name__}: {str(exc)[:200]}")
            continue
        if comparison.equal:
            equal += 1
            if args.verbose:
                print(f"UGUALE  {path}")
            continue
        for difference in comparison.differences:
            failures[difference.split(":")[0].split("«")[0].strip()] += 1
        print(f"DIVERSO {path}")
        for difference in comparison.differences[: args.max_differences]:
            print(f"        - {difference}")
        if len(comparison.differences) > args.max_differences:
            print(f"        ... altre {len(comparison.differences) - args.max_differences} differenze")
    print(f"\n{equal}/{len(models)} uguali, {broken} che rompono il compilatore")
    print("differenze piu' frequenti:")
    for kind, count in failures.most_common(15):
        print(f"  {count:4}  {kind}")
    return 0 if equal == len(models) else 1


if __name__ == "__main__":
    sys.exit(main())
