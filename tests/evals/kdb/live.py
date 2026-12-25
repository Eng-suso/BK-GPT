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
import re
import subprocess
import sys
import tempfile
import uuid
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from urllib.parse import urlsplit

from pydantic import BaseModel

from backend.process_understanding import ProcessUnderstanding
from backend.settings import settings
from scripts.kdb_pace import Pace, paced
from tests.evals.kdb import corpus
from tests.evals.kdb.reading import read_model

TITLE = "Processo descritto"
# Il modello non ha mai risposto: tetto di consumo dell'installazione, credito finito, chiave rifiutata.
# Non e' un esito del prodotto: non si congela, e la corsa successiva riprova.
NOT_ANSWERED = re.compile(r"SpendCapReached|RateLimitError|insufficient_quota|Error code: (?:401|402|403|429)")
TIMEOUT = 5400
# Come il consulente che ripreme «Genera BPMN». I tentativi si registrano: il
# primo fallimento e' un fatto del prodotto anche quando il secondo riesce.
ATTEMPTS = 3
#: Secondi fra due richieste, su tutta la corsa, e dove si tiene il turno.
GAP = float(os.getenv("DELIR_TEST_LLM_GAP_SECONDS", "0"))
TURNS = Path(tempfile.gettempdir()) / "kdb-turno"


def file_name(instance_id: str) -> str:
    return instance_id.replace(":", "_") + ".json"


@contextmanager
def _test_model() -> Iterator[tuple[str, Pace]]:
    """Il modello dei test al passo concesso; rende chi paga, per ritrovarne le righe nel registro."""
    import pytest

    from backend.llm import OperationKind, operation
    from tests import live_llm

    if not (live_llm.ENABLED and live_llm.TEST_LLM_CONFIGURED):
        raise SystemExit(live_llm.provider_missing_reason())
    host = urlsplit(live_llm.TEST_LLM_BASE_URL).hostname or ""
    payer = f"kdb-{uuid.uuid4().hex}"
    with pytest.MonkeyPatch.context() as patch:
        live_llm.use_test_llm(patch)
        with paced(host, TURNS, GAP) as pace, operation(OperationKind.EVAL, user_id=payer):
            yield payer, pace


def run_one(instance_id: str, target: Path) -> None:
    """Un'istanza dal testo al canvas salvato. Un guasto si congela come guasto."""
    from tests import live_llm
    from tests.evals.l1_golden.product_run import run_product

    dataset = instance_id.split(":")[0]
    instance = next(item for item in corpus.load(dataset) if item.id == instance_id)
    sources = [{"id": s.name, "name": s.name, "content": s.content} for s in instance.sources]
    case = SimpleNamespace(case_id=instance.id, process_name=TITLE, source_texts=lambda: sources)
    started = perf_counter()
    with _test_model() as (payer, pace):
        failures: list[str] = []
        done = result = None
        for _ in range(ATTEMPTS):
            try:
                done = run_product(case)
            except Exception as failure:  # noqa: BLE001 - un prodotto che cade e' un esito, e vale zero
                failures.append(f"eccezione {type(failure).__name__}: {failure}"[:400])
                continue
            result = done.result
            if result.ok:
                break
            failures.append(f"{result.reason_code}: {result.reason}"[:400])
    if any(NOT_ANSWERED.search(failure) for failure in failures):
        raise SystemExit(f"non congelato, il modello non ha risposto: {failures[-1]}")
    ok = result is not None and result.ok
    row = {
        "instance": instance_id,
        "model": live_llm.TEST_LLM_MODEL,
        "timeout_seconds": [settings.model_timeout_seconds, settings.model_timeout_max_seconds],
        "seconds": round(perf_counter() - started, 2),
        "waited_seconds": round(pace.waited, 2),
        "status": result.status if result else "crashed",
        "error": "" if ok else failures[-1],
        "failures": failures,
        "metrics": dict(result.metrics or {}) if result else {},
        "usage": _usage(payer),
        "repairs": result.conformance_repairs if result else 0,
        # Il piano resta anche se il disegno e' fallito: dice dove si e' rotta la catena.
        "plan": done.snapshot.process_understanding if done and done.snapshot else None,
        "xml": done.canvas_xml if ok and done else None,
    }
    target.write_text(json.dumps(row, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(row["status"])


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


class Translation(BaseModel):
    """Le etichette in inglese, nello stesso ordine e nello stesso numero."""

    english: list[str]


TRANSLATE = """You translate the labels of an Italian business process diagram into English.
Translate each entry of the numbered list literally and concisely, keeping activity labels in the
imperative ("Approva ordine" -> "Approve order"). Do not merge, drop, explain or reorder entries.
Copy an entry that is already English. Return exactly one translation per entry, in the same order."""
CHUNK = 60


def labels_of(plan: dict, xmls: Iterable[str]) -> list[str]:
    """Ogni testo che il valutatore confrontera' con un riferimento inglese."""
    found: set[str | None] = set()
    for model in map(read_model, xmls):
        found |= {text for node in model.nodes.values() for text in (node.name, node.lane)} | {*model.pool_names.values()}
    for kind in ("steps", "events", "actors", "data_objects", "decisions"):
        for item in plan.get(kind) or []:
            found |= {item.get(name) for name in ("label", "name", "question") if isinstance(item.get(name), str)}
    for step in plan.get("steps") or []:
        found |= {*(step.get("inputs") or []), *(step.get("outputs") or [])}
    for decision in plan.get("decisions") or []:
        for outcome in decision.get("outcome_details") or []:
            found |= {outcome.get("condition"), outcome.get("label")}
    for item in plan.get("unknowns") or []:
        found |= {item.get("question"), item.get("grounded_in")}
    return sorted(text for text in found if text and text.strip())


def _drawable(plan: ProcessUnderstanding) -> Iterator[str]:
    """I disegni che riescono: quelli che cadono non hanno etichette da tradurre, e la caduta la conta la baseline."""
    from tests.evals.kdb.engines import draw

    for engine in ("B1", "B2"):
        try:
            yield draw(plan, TITLE, engine)
        except ValueError:
            continue


def translate(source: Path, target: Path) -> None:
    """Il glossario di un esito congelato. Chi traduce vede solo le etichette: ne' il testo ne' il riferimento."""
    from langchain_core.messages import HumanMessage, SystemMessage

    from backend.llm import LlmTask
    from backend.llm import run as llm_run

    row = json.loads(source.read_text(encoding="utf-8"))
    plan = ProcessUnderstanding.model_validate(row["plan"])
    labels = labels_of(row["plan"], [*filter(None, [row["xml"]]), *_drawable(plan)])
    glossary: dict[str, str] = {}
    with _test_model():
        for start in range(0, len(labels), CHUNK):
            part = labels[start : start + CHUNK]
            asked = "\n".join(f"{number}. {label}" for number, label in enumerate(part, 1))
            for _ in range(ATTEMPTS):
                answer = llm_run(
                    task=LlmTask.EVAL_JUDGE,
                    messages=[SystemMessage(content=TRANSLATE), HumanMessage(content=asked)],
                    output=Translation,
                    input_characters=len(asked),
                )
                if len(answer.english) == len(part):
                    break
            else:
                raise ValueError(f"{source.name}: la traduzione non ha {len(part)} voci")
            glossary |= dict(zip(part, answer.english, strict=True))
    target.write_text(json.dumps(glossary, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("ok")


def translate_all(folder: Path, workers: int) -> None:
    """Un glossario per ogni piano; il golden e' gia' in italiano come il suo riferimento."""
    target = folder.parent / "glossary"
    target.mkdir(parents=True, exist_ok=True)
    done = [path for path in sorted(folder.glob("*.json")) if json.loads(path.read_text(encoding="utf-8"))["plan"]]
    waiting = [p for p in done if not p.name.startswith("golden_") and not (target / p.name).exists()]
    _launch([(path.stem, ["translate", str(path), str(target / path.name)]) for path in waiting], workers)


def run_all(datasets: list[str], folder: Path, workers: int) -> None:
    """Tutte le istanze di A e B che non hanno ancora un esito."""
    folder.mkdir(parents=True, exist_ok=True)
    waiting = [i.id for name in datasets for i in corpus.load(name) if not (folder / file_name(i.id)).exists()]

    _launch([(name, [name, str(folder / file_name(name))]) for name in waiting], workers)


def _launch(jobs: list[tuple[str, list[str]]], workers: int) -> None:
    def launch(job: tuple[str, list[str]]) -> str:
        name, arguments = job
        command = [sys.executable, "-m", "tests.evals.kdb.live", *arguments]
        try:
            done = subprocess.run(command, cwd=corpus.ROOT, capture_output=True, text=True, timeout=TIMEOUT, check=False)
        except subprocess.TimeoutExpired:
            return f"{name}: oltre {TIMEOUT} s"
        return f"{name}: " + (done.stdout if done.returncode == 0 else done.stderr).strip().splitlines()[-1][:300]

    with ThreadPoolExecutor(workers) as pool:
        for line in pool.map(launch, jobs):
            print(line, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "translate":
        translate(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        run_one(sys.argv[1], Path(sys.argv[2]))
