"""I tre set di DRIFT-01 con la verita' dei cambi, letti senza pm4py (gira nel Python del repository).

Un log e' la lista dei casi nell'ordine del file, come li conta ``cdrift-evaluation``: un cambio al caso ``i``
vuol dire che dal caso ``i`` (da 0) vale il processo nuovo. Ogni caso e' la lista di (attivita', istante).

- ``cdrift``: i log della tabella di Adams et al. (``EvaluationLogs``, gli stessi di ``cdrift-set``) con la
  verita' di ``algorithm_results.csv``;
- ``cdlg``: ``cdlg-drift-val``, verita' nell'intestazione (``change_trace_index``; un drift graduale da'
  inizio e fine, due cambi come nel set);
- ``existential``: ``existential-drifts``, verita' in ``drift_info.csv`` (``change_start`` e, nei graduali,
  ``change_end``).
"""

from __future__ import annotations

import ast
import csv
import gzip
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from tests.simulation.benchmark.drift import framework

SETS = ("cdrift", "cdlg", "existential")
_INDEX = re.compile(r"\[(\d+)\]\s*$")


@dataclass(frozen=True)
class Log:
    set: str
    name: str  # unico nel set
    path: Path
    actual: tuple[int, ...]
    group: str  # sorgente o famiglia: per i risultati per gruppo
    noisy: bool


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _instant(raw: str) -> datetime:
    instant = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return instant.replace(tzinfo=timezone.utc) if instant.tzinfo is None else instant


def traces(path: Path) -> list[list[tuple[str, datetime]]]:
    """I casi del log XES (anche ``.gz``) nell'ordine del file; gli eventi senza nome o istante si scartano."""
    opener = gzip.open if path.suffix == ".gz" else open
    out: list[list[tuple[str, datetime]]] = []
    depth_trace = False
    with opener(path, "rb") as handle:
        for event, elem in ET.iterparse(handle, events=("start", "end")):
            tag = _local(elem.tag)
            if event == "start":
                if tag == "trace":
                    depth_trace, current = True, []
                continue
            if tag == "event" and depth_trace:
                name = stamp = None
                for child in elem:
                    key = child.get("key")
                    if key == "concept:name":
                        name = child.get("value")
                    elif key == "time:timestamp":
                        stamp = child.get("value")
                if name is not None and stamp is not None:
                    current.append((name, _instant(stamp)))
                elem.clear()
            elif tag == "trace":
                out.append(current)
                depth_trace = False
                elem.clear()
    return out


def _cdrift() -> Iterator[Log]:
    from tests.simulation.benchmark.drift.reproduce import in_scope, noiseless  # noqa: PLC0415

    root = framework.framework_dir()
    seen: dict[tuple[str, str], tuple[int, ...]] = {}
    with (root / "algorithm_results.csv").open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            key = (row["Log Source"], row["Log"])
            if key not in seen and in_scope(*key):
                seen[key] = tuple(ast.literal_eval(row["Actual Changepoints for Log"]))
    for (source, log), actual in sorted(seen.items()):
        yield Log("cdrift", log, root / "EvaluationLogs" / source / f"{log}.xes.gz", actual, source,
                  not noiseless(source, log))


def _cdlg_truth(path: Path) -> tuple[int, ...]:
    head = path.open("rb").read(1 << 16).decode("utf-8", "replace").split("<trace", 1)[0]
    found = re.findall(r'key="change_trace_index" value="\[([^\]]*)\]"', head)
    return tuple(sorted({int(x) for group in found for x in group.split(",") if x.strip()}))


def _cdlg() -> Iterator[Log]:
    for path in sorted((framework.cache() / "cdlg-drift-val" / "logs" / "val").glob("*.xes")):
        head = path.open("rb").read(1 << 16).decode("utf-8", "replace").split("<trace", 1)[0]
        kinds = sorted(set(re.findall(r'key="drift_type" value="([a-z]+)"', head)))
        noisy = re.search(r'key="noisy_trace_prob" value="([0-9.]+)"', head)
        yield Log("cdlg", path.name, path, _cdlg_truth(path), "+".join(kinds) or "none",
                  bool(noisy and float(noisy.group(1)) > 0))


def _existential() -> Iterator[Log]:
    root = framework.cache() / "existential-drifts" / "existence_only"
    for family in sorted(p for p in root.iterdir() if p.is_dir()):
        truth: dict[str, set[int]] = {}
        with (family / "drift_info.csv").open(newline="", encoding="utf-8") as handle:
            for row in csv.reader(handle, delimiter=";"):
                if len(row) >= 5 and row[3] in ("change_start", "change_end") and (m := _INDEX.search(row[4])):
                    truth.setdefault(row[0], set()).add(int(m.group(1)))
        for path in sorted(family.glob("*.xes")):
            actual = tuple(sorted(truth.get(path.name, ())))  # assente da drift_info: nessun drift
            yield Log("existential", f"{family.name}/{path.name}", path, actual, family.name, False)


def logs(name: str) -> list[Log]:
    return list({"cdrift": _cdrift, "cdlg": _cdlg, "existential": _existential}[name]())
