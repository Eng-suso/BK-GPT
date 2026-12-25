"""Prova la cartella come farà il concorso: i due .bat su log del PDC 2025, e il voto con la verità ufficiale.

    uv run python scripts/fetch_datasets.py fetch pdc2025
    uv run python packaging/pdc2027/check.py dist/pdc2027
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from statistics import fmean

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts import benchmark_pdc as pdc  # noqa: E402

#: Senza errori, con errori, e con errori e casi segnati.
LOGS = ("pdc2025_00000000", "pdc2025_01110110", "pdc2025_01110111", "pdc2025_12101111")
#: Su Linux questi log danno 0,951 (2026-12-25): sotto, il pacchetto non fa cio' che fa il prodotto.
EXPECTED = 0.94
#: Il concorso ne concede 600.
MOST_SECONDS = 60


def _extract(folder: Path, archive: str, log: str, to: Path) -> Path:
    with zipfile.ZipFile(folder / f"{archive}.zip") as bundle:
        member = next(name for name in bundle.namelist() if name.rsplit("/", 1)[-1] == f"{log}.xes")
        to.parent.mkdir(parents=True, exist_ok=True)
        to.with_name(f"{to.name}.xes").write_bytes(bundle.read(member))
    return to


def check(package: Path) -> int:
    folder = pdc.dataset_dir("pdc2025")
    scores, seconds = [], []
    # Uno spazio nel percorso, come nelle cartelle vere di Windows.
    with tempfile.TemporaryDirectory(prefix="pdc 2027 ") as name:
        work = Path(name)
        for log in LOGS:
            pair = pdc.test_log(log)
            training = _extract(folder, pdc.TRAINING, log, work / "training" / log)
            test, base = (_extract(folder, kind, pair, work / kind / pair) for kind in (pdc.TEST, pdc.BASE))
            model, classified = work / "models" / log, work / "classified" / log
            began = time.monotonic()
            subprocess.run([package / "Discover.bat", training, model], check=True)
            subprocess.run([package / "Classify.bat", test, base, model, classified], check=True)
            seconds.append(time.monotonic() - began)
            traces = pdc.children(pdc.ElementTree.parse(f"{classified}.xes").getroot(), "trace")
            votes = [pdc.is_positive(trace) for trace in traces]
            assert None not in votes, "un caso non è stato classificato"
            scores.append(pdc.score(log, [not vote for vote in votes], [True] * len(votes), pdc.read_truth(folder, pair)))
            print(f"{log} P {scores[-1].positive:.3f} N {scores[-1].negative:.3f} F {scores[-1].f:.3f} {seconds[-1]:.1f}s", flush=True)
    found, slowest = fmean(item.f for item in scores), max(seconds)
    print(f"F {found:.4f}, il più lento {slowest:.1f}s")
    return 0 if found >= EXPECTED and slowest <= MOST_SECONDS else 1


if __name__ == "__main__":
    raise SystemExit(check(Path(sys.argv[1]).resolve()))
