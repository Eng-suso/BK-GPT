"""Quanto il layout di DeliR somiglia a quello disegnato da una persona, modello per modello.

    uv run python -m scripts.bpmn_layout_report [cartella-o-file.bpmn ...]

Per ogni modello: lettura come piano, compilazione, e confronto del DI
prodotto con quello originale (`tests/evals/layout_similarity.py`). In fondo
le mediane. Nessuna chiamata di rete.
"""

from __future__ import annotations

import argparse
import statistics
import sys

from scripts.bpmn_round_trip import _models, round_trip


def main() -> int:
    from tests.evals.layout_similarity import compare_layouts, drawn_by_hand

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args()
    rows = []
    for path in _models(args.paths):
        try:
            _, produced = round_trip(path)
        except Exception as exc:  # noqa: BLE001 - un modello che non si disegna e' un risultato
            print(f"{path.stem:28} ERRORE {type(exc).__name__}")
            continue
        original = path.read_text(encoding="utf-8")
        if "BPMNEdge" not in original:
            # Nessun disegno originale: non c'e' niente con cui confrontare.
            print(f"{path.stem:28} senza disegno originale")
            continue
        if not drawn_by_hand(original):
            # Linee oblique: e' il disegno automatico di uno strumento di
            # scoperta, non un riferimento disegnato da una persona.
            print(f"{path.stem:28} disegno automatico, non confrontabile")
            continue
        layout = compare_layouts(original, produced)
        rows.append(layout)
        print(
            f"{path.stem[:28]:28} corsie {'=' if layout.lane_order else 'x'}  ordine-x {layout.x_order:5.2f}  "
            f"ordine-y {layout.y_order:5.2f}  incroci {layout.crossings:5.2f}  curve {layout.bends:5.2f}  "
            f"lunghezza {layout.length:5.2f}  area {layout.area_per_node:5.2f}  deviazione {layout.detour:5.2f}"
        )
    if rows:
        print(f"\n{len(rows)} modelli")
        print(f"  corsie nello stesso ordine: {sum(r.lane_order for r in rows)}/{len(rows)}")
        for field in ("x_order", "y_order", "crossings", "bends", "length", "area_per_node", "detour"):
            values = [getattr(r, field) for r in rows]
            print(f"  {field:14} mediana {statistics.median(values):6.2f}   peggiore {max(values) if field not in ('x_order', 'y_order') else min(values):6.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
