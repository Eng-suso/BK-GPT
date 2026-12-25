"""La corsa dal vivo: ogni descrizione passa dal prodotto intero e cio' che ne esce si congela.

Il motore vede solo le fonti e un titolo neutro: il titolo vero direbbe gia'
qualcosa del processo. Un processo Python per istanza, perche' il tenant e
l'operazione sono legati al contesto. Una corsa interrotta riprende da dove era.

Paga il modello dei test (`DELIR_TEST_LLM_*`, vedi `tests/live_llm.py`), mai
quello di produzione.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from urllib.parse import urlsplit

from scripts.kdb_pace import paced
from tests.evals.kdb import corpus

TITLE = "Processo descritto"
TIMEOUT = 1800
# Come il consulente che ripreme «Genera BPMN». I tentativi si registrano: il
# primo fallimento e' un fatto del prodotto anche quando il secondo riesce.
ATTEMPTS = 3
#: Secondi fra due richieste, su tutta la corsa, e dove si tiene il turno.
GAP = float(os.getenv("DELIR_TEST_LLM_GAP_SECONDS", "0"))
TURNS = Path(tempfile.gettempdir()) / "kdb-turno"


def file_name(instance_id: str) -> str:
    return instance_id.replace(":", "_") + ".json"


def run_one(instance_id: str, target: Path) -> None:
    """Un'istanza dal testo al canvas salvato. Un guasto si congela come guasto."""
    import pytest

    from backend.llm import OperationKind, operation
    from tests import live_llm
    from tests.evals.l1_golden.product_run import run_product

    if not (live_llm.ENABLED and live_llm.TEST_LLM_CONFIGURED):
        raise SystemExit(live_llm.provider_missing_reason())
    dataset = instance_id.split(":")[0]
    instance = next(item for item in corpus.load(dataset) if item.id == instance_id)
    sources = [{"id": s.name, "name": s.name, "content": s.content} for s in instance.sources]
    case = SimpleNamespace(case_id=instance.id, process_name=TITLE, source_texts=lambda: sources)
    payer = f"kdb-{uuid.uuid4().hex}"  # chi paga e' questa corsa: ritrova le sue righe nel registro
    started = perf_counter()
    with pytest.MonkeyPatch.context() as patch:
        live_llm.use_test_llm(patch)
        host = urlsplit(live_llm.TEST_LLM_BASE_URL).hostname or ""
        with paced(host, TURNS, GAP) as pace, operation(OperationKind.EVAL, user_id=payer):
            failures = []
            for _ in range(ATTEMPTS):
                done = run_product(case)
                result = done.result
                if result.ok:
                    break
                failures.append(f"{result.reason_code}: {result.reason}"[:400])
    row = {
        "instance": instance_id,
        "model": live_llm.TEST_LLM_MODEL,
        "seconds": round(perf_counter() - started, 2),
        "waited_seconds": round(pace.waited, 2),
        "status": result.status,
        "error": "" if result.ok else failures[-1],
        "failures": failures,
        "metrics": dict(result.metrics or {}),
        "usage": _usage(payer),
        "repairs": result.conformance_repairs,
        "plan": done.snapshot.process_understanding if done.snapshot and result.ok else None,
        "xml": done.canvas_xml if result.ok else None,
    }
    target.write_text(json.dumps(row, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def _usage(payer: str) -> dict:
    """Chiamate e token della corsa, dal registro dei consumi del prodotto."""
    from backend.llm import ledger

    found = next((voice.totale for voice in ledger.per("user_id", giorni=1) if voice.chiave == payer), None)
    if found is None:
        return {}
    return {
        "calls": found.chiamate,
        "failed_calls": found.fallite,
        "input_tokens": found.input,
        "output_tokens": found.output,
        "cached_tokens": found.cached,
    }


def run_all(datasets: list[str], folder: Path, workers: int) -> None:
    """Tutte le istanze di A e B che non hanno ancora un esito."""
    folder.mkdir(parents=True, exist_ok=True)
    waiting = [i.id for name in datasets for i in corpus.load(name) if not (folder / file_name(i.id)).exists()]

    def launch(instance_id: str) -> str:
        command = [sys.executable, "-m", "tests.evals.kdb.live", instance_id, str(folder / file_name(instance_id))]
        try:
            done = subprocess.run(command, cwd=corpus.ROOT, capture_output=True, text=True, timeout=TIMEOUT, check=False)
        except subprocess.TimeoutExpired:
            return f"{instance_id}: oltre {TIMEOUT} s"
        return f"{instance_id}: " + ("ok" if done.returncode == 0 else done.stderr.strip().splitlines()[-1][:300])

    with ThreadPoolExecutor(workers) as pool:
        for line in pool.map(launch, waiting):
            print(line, flush=True)


if __name__ == "__main__":
    run_one(sys.argv[1], Path(sys.argv[2]))
