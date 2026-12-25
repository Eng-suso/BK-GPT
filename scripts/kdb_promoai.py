"""ProMoAI (Kourani et al.) sulle stesse descrizioni e con lo stesso modello di DeliR.

E' il metodo pubblicato piu' vicino al compito di DeliR che si possa rifare: dal
testo a un modello POWL, corretto per costruzione, e da li' al BPMN. E' AGPL:
gira in un ambiente a parte e qui se ne conservano solo i BPMN prodotti.

Esegue il codice Python che il modello scrive. Va lanciato con un ambiente
pulito, senza credenziali e fuori dal repository:

    env -i PATH="$PATH" HOME=/tmp/promoai HTTPS_PROXY="$HTTPS_PROXY" REQUESTS_CA_BUNDLE="$REQUESTS_CA_BUNDLE" \
        uv run --no-project --python 3.12 --with promoai \
        python scripts/kdb_promoai.py lavori.json esiti/ --url https://... --model ...

Accanto deve stare `kdb_pace.py`. Un lavoro e' `{"id", "text"}`.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

from kdb_pace import paced


def generate(job: dict, target: Path, url: str, model: str, gap: float, turns: Path) -> str:
    import requests
    from promoai.general_utils.llm_connection import BaseLLMError
    from promoai.main import generate_model_from_text

    path = target / f"{job['id'].replace(':', '_')}.json"
    if path.exists():
        return f"{job['id']}: gia' fatto"
    started, xml, error = perf_counter(), None, ""
    waited = 0.0
    try:
        # AZURE e' l'unico fornitore di ProMoAI che accetta un indirizzo qualunque.
        with paced(urlsplit(url).hostname or "", turns, gap, requests.Session) as pace:
            try:
                found = generate_model_from_text(job["text"], "dummy", model, "Azure", llm_args={"END_POINT": url})
            finally:
                waited = pace.waited
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "modello.bpmn"
            found.export_bpmn(str(file))
            xml = file.read_text(encoding="utf-8")
    except Exception as failure:  # noqa: BLE001 - un guasto del metodo e' un risultato
        if isinstance(failure, BaseLLMError):
            return f"{job['id']}: il fornitore non risponde, da rifare: {type(failure).__name__}"
        error = f"{type(failure).__name__}: {failure}"[:400]
    row = {
        "instance": job["id"],
        "model": model,
        "seconds": round(perf_counter() - started, 2),
        "waited_seconds": round(waited, 2),
        "error": error,
        "xml": xml,
    }
    path.write_text(json.dumps(row, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return f"{job['id']}: {error or 'ok'}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("jobs", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--gap", type=float, default=0.0, help="secondi fra due richieste, su tutti i processi")
    parser.add_argument("--turns", type=Path, default=Path(tempfile.gettempdir()) / "kdb-turno")
    args = parser.parse_args()
    args.target.mkdir(parents=True, exist_ok=True)
    jobs = json.loads(args.jobs.read_text(encoding="utf-8"))
    with ProcessPoolExecutor(args.workers) as pool:
        work = partial(generate, target=args.target, url=args.url, model=args.model, gap=args.gap, turns=args.turns)
        for line in pool.map(work, jobs):
            print(line, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
