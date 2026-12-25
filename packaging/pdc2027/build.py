"""Costruisce la cartella da consegnare al PDC 2027: Python, librerie, motore e i due programmi. Si lancia su Windows.

    uv run --no-project packaging/pdc2027/build.py dist/pdc2027
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCRIPTS = ("benchmark_pdc.py", "pdc_submission.py")


def _uv(*args: str | Path) -> str:
    return subprocess.run(["uv", *map(str, args)], check=True, stdout=subprocess.PIPE, text=True, cwd=ROOT).stdout.strip()


def build(out: Path) -> None:
    if out.exists():
        raise SystemExit(f"{out} esiste già: scegli una cartella nuova")
    out.mkdir(parents=True)
    # Il Python di uv si puo' spostare: la cartella funziona dove la si apre.
    version = (ROOT / ".python-version").read_text(encoding="ascii").strip()
    _uv("python", "install", "--managed-python", version)
    python = Path(_uv("python", "find", "--managed-python", "--no-project", version))
    shutil.copytree(python.parent, out / "python", ignore=shutil.ignore_patterns("EXTERNALLY-MANAGED", "__pycache__"))
    versions = _uv("export", "--frozen", "--quiet", "--no-dev", "--no-hashes", "--no-emit-project", "--no-annotate", "--no-header")
    locked = out / "versions.txt"
    # Un pacchetto preso da un indirizzo non puo' fare da vincolo, e qui non serve.
    locked.write_text("\n".join(line for line in versions.splitlines() if " @ " not in line), encoding="utf-8")
    _uv("pip", "install", "--python", out / "python" / "python.exe", "--break-system-packages",
        "--constraints", locked, "--requirements", HERE / "requirements.txt")
    engine = out / "delir"
    shutil.copytree(ROOT / "backend", engine / "backend", ignore=shutil.ignore_patterns("__pycache__"))
    (engine / "scripts").mkdir()
    for name in SCRIPTS:
        shutil.copy2(ROOT / "scripts" / name, engine / "scripts" / name)
    for name in ("Discover.bat", "Classify.bat", "README.txt"):
        shutil.copy2(HERE / name, out / name)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
