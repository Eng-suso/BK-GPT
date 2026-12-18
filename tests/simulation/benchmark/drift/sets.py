"""I tre set di DRIFT-01 con la verita' dei cambi (gira anche nel venv del framework, Python 3.10).

Un log e' la lista dei casi nell'ordine del file, come li conta ``cdrift-evaluation``: un cambio al caso ``i``
vuol dire che dal caso ``i`` (da 0) vale il processo nuovo.

- ``cdrift``: i log della tabella di Adams et al. (``EvaluationLogs``, gli stessi di ``cdrift-set``) con la
  verita' di ``algorithm_results.csv``;
- ``cdlg``: ``cdlg-drift-val``, verita' nell'intestazione (``change_trace_index``; un drift graduale da'
  inizio e fine, due cambi come nel set);
- ``existential``: ``existential-drifts``, verita' in ``drift_info.csv`` (``change_start`` e, nei graduali,
  ``change_end``).
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from tests.simulation.benchmark.drift import framework, reproduce

_INDEX = re.compile(r"\[(\d+)\]\s*$")


@dataclass(frozen=True)
class Log:
    set: str
    name: str  # unico nel set
    path: Path
    actual: tuple[int, ...]
    group: str  # sorgente o famiglia: per i risultati per gruppo
    noisy: bool


def _cdrift() -> Iterator[Log]:
    root = framework.framework_dir() / "EvaluationLogs"
    seen: dict[tuple[str, str], dict] = {}
    for row in reproduce.result_rows():
        seen.setdefault((row["Log Source"], row["Log"]), row)
    for (source, log), row in sorted(seen.items()):
        yield Log("cdrift", log, root / source / f"{log}.xes.gz", row["actual"], source, row["noisy"])


def _head(path: Path) -> str:
    """L'intestazione del log XES, fino al primo caso."""
    with path.open("rb") as handle:
        return handle.read(1 << 16).decode("utf-8", "replace").split("<trace", 1)[0]


def _cdlg_truth(head: str) -> tuple[int, ...]:
    found = re.findall(r'key="change_trace_index" value="\[([^\]]*)\]"', head)
    return tuple(sorted({int(x) for group in found for x in group.split(",") if x.strip()}))


def _cdlg() -> Iterator[Log]:
    for path in sorted((framework.dataset("cdlg-drift-val") / "logs" / "val").glob("*.xes")):
        head = _head(path)
        kinds = sorted(set(re.findall(r'key="drift_type" value="([a-z]+)"', head)))
        noisy = re.search(r'key="noisy_trace_prob" value="([0-9.]+)"', head)
        yield Log("cdlg", path.name, path, _cdlg_truth(head), "+".join(kinds) or "none",
                  bool(noisy and float(noisy.group(1)) > 0))


def _existential() -> Iterator[Log]:
    root = framework.dataset("existential-drifts") / "existence_only"
    for family in sorted(p for p in root.iterdir() if p.is_dir()):
        truth: dict[str, set[int]] = {}
        with (family / "drift_info.csv").open(newline="", encoding="utf-8") as handle:
            for row in csv.reader(handle, delimiter=";"):
                if len(row) >= 5 and row[3] in ("change_start", "change_end") and (m := _INDEX.search(row[4])):
                    truth.setdefault(row[0], set()).add(int(m.group(1)))
        for path in sorted(family.glob("*.xes")):
            actual = tuple(sorted(truth.get(path.name, ())))  # assente da drift_info: nessun drift
            yield Log("existential", f"{family.name}/{path.name}", path, actual, family.name, False)


_READERS = {"cdrift": _cdrift, "cdlg": _cdlg, "existential": _existential}
SETS = tuple(_READERS)


def logs(name: str) -> list[Log]:
    return list(_READERS[name]())
