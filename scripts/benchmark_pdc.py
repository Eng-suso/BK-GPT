"""Process Discovery Contest: DeliR misurato con il protocollo ufficiale, passando dal prodotto.

Per ogni log di addestramento si fa cio' che farebbe un consulente, con le API che usa il
frontend, su un DeliR acceso con il suo database:

1. si carica il log e si indicano le colonne;
2. «Disegno dai dati» crea il processo con il suo BPMN;
3. su quel processo si caricano i casi di prova (log *test* e log *base* del concorso);
4. l'aderenza di ogni caso al disegno e' quella che DeliR calcola.

Qui non si calcola nessuna aderenza: si contano solo i voti, con la regola del concorso. Un
caso di prova e' positivo se aderisce al disegno **piu'** del caso *base* nella stessa
posizione; a parita' non lo e'. P e N sono le quote di positivi e negativi riconosciuti,
F = 2PN/(P+N), e il punteggio finale e' la media di F sui 288 log
(https://icpmconference.org/2025/process-discovery-contest/).

Unico adattamento: i log del concorso non hanno date e DeliR ne chiede una per ordinare i
passi. Si aggiunge ``time:timestamp``, un minuto fra un evento e il successivo, nell'ordine
del file. L'attributo ``pdc:isPos`` di alcuni log di addestramento resta nel file ma DeliR
non lo usa. La verita' (``Ground Truth Logs``) si apre solo per contare i voti.

    uv run python scripts/fetch_datasets.py fetch pdc2025
    uv run python scripts/benchmark_pdc.py run --api http://127.0.0.1:8000 --out misura.json
    uv run python scripts/benchmark_pdc.py report misura.json

Il metro si controlla sui miner banali di cui il concorso pubblica il risultato:

    uv run --with rapidfuzz python scripts/benchmark_pdc.py check
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
import zipfile
from collections import defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from statistics import fmean, median
from typing import Any
from xml.sax.saxutils import quoteattr

import httpx
from defusedxml import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DATASET = "pdc2025"
TRAINING, TEST, BASE, TRUTH = "Training Logs", "Test Logs", "Base Logs", "Ground Truth Logs"
MAPPING = {"case_id": ["case:concept:name"], "activity": ["concept:name"], "timestamp": "time:timestamp"}
START = datetime(2025, 1, 1, tzinfo=UTC)
PAGE = 2000
#: Le caratteristiche del processo nel nome del log, nell'ordine del concorso.
FEATURES = (
    "dipendenze a distanza", "cicli", "scelte inclusive", "passaggi invisibili", "passi facoltativi",
    "passi ripetuti", "rumore", "casi classificati",
)
#: Risultati ufficiali: positivi, negativi, punteggio.
PUBLISHED = {
    "Pyrrhus (vincitore)": (91.70, 91.92, 91.80),
    "UiPath config03": (86.47, 92.46, 89.04),
    "UiPath config01": (86.03, 91.22, 88.36),
    "UiPath config02": (84.35, 89.70, 86.72),
    "DisCoveRJS 2.b": (84.09, 84.20, 84.13),
    "Trace": (78.2, 91.1, 84.0),
    "Directly Follows": (36.7, 89.0, 49.5),
    "Flower": (0.0, 100.0, 0.0),
}

Trace = tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Score:
    log: str
    positive: float
    negative: float
    #: Coppie in cui i due casi aderiscono allo stesso modo: contano come negative.
    ties: float
    seconds: float = 0.0
    steps_drawn: int = 0
    steps_left_out: int = 0

    @property
    def f(self) -> float:
        total = self.positive + self.negative
        return 2 * self.positive * self.negative / total if total else 0.0


def score(log: str, test: list[float], base: list[float], truth: list[bool], **measured: Any) -> Score:
    """I voti di un log con la regola del concorso: positivo solo se il caso di prova aderisce di piu'."""
    votes = [mine > other for mine, other in zip(test, base, strict=True)]
    positives = [vote for vote, real in zip(votes, truth, strict=True) if real]
    negatives = [not vote for vote, real in zip(votes, truth, strict=True) if not real]
    ties = fmean(mine == other for mine, other in zip(test, base, strict=True))
    return Score(log, fmean(positives), fmean(negatives), ties, **measured)


# --------------------------------------------------------------------------- #
# I file del concorso
# --------------------------------------------------------------------------- #


def dataset_dir() -> Path:
    from scripts.fetch_datasets import dataset_path, load_manifest

    return dataset_path(load_manifest()[DATASET])


def _children(element: Any, name: str) -> list[Any]:
    return [child for child in element if child.tag.rsplit("}", 1)[-1] == name]


def _name(element: Any) -> str:
    return next(child.get("value") for child in element if child.get("key") == "concept:name")


def _root(folder: Path, archive: str, log: str) -> Any:
    # Gli archivi hanno file con lo stesso nome: si leggono da dentro, senza estrarli.
    with zipfile.ZipFile(folder / f"{archive}.zip") as bundle, bundle.open(f"{log}.xes") as file:
        return ElementTree.parse(file).getroot()


def training_logs(folder: Path) -> list[str]:
    with zipfile.ZipFile(folder / f"{TRAINING}.zip") as bundle:
        return sorted(Path(name).stem for name in bundle.namelist() if name.endswith(".xes"))


def test_log(log: str) -> str:
    """La coppia di prova e la verita' sono comuni ai tre log di addestramento dello stesso processo."""
    return log[:-2]


def read_traces(folder: Path, archive: str, log: str) -> list[Trace]:
    root = _root(folder, archive, log)
    return [tuple(_name(event) for event in _children(trace, "event")) for trace in _children(root, "trace")]


def read_truth(folder: Path, log: str) -> list[bool]:
    root = _root(folder, TRUTH, log)
    return [
        next(child.get("value") == "true" for child in trace if child.get("key") == "pdc:isPos")
        for trace in _children(root, "trace")
    ]


def to_xes(cases: Iterable[tuple[str, Trace]]) -> bytes:
    """I casi come XES con una data per evento, che il concorso non da' e DeliR chiede."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n<log xes.version="1.0">\n']
    for position, (case, trace) in enumerate(cases):
        out.append(f'<trace><string key="concept:name" value={quoteattr(case)}/>\n')
        for index, activity in enumerate(trace):
            moment = START + timedelta(days=position % 300, minutes=index)
            out.append(
                f'<event><string key="concept:name" value={quoteattr(activity)}/>'
                f'<date key="time:timestamp" value="{moment.isoformat()}"/></event>\n'
            )
        out.append("</trace>\n")
    out.append("</log>\n")
    return "".join(out).encode()


# --------------------------------------------------------------------------- #
# DeliR, dalle sue API
# --------------------------------------------------------------------------- #


class Delir:
    """Un account nuovo su un DeliR acceso: ogni log del concorso ha il suo."""

    def __init__(self, api: str) -> None:
        self._http = httpx.Client(
            base_url=f"{api}/v1/workspace", timeout=3600, headers={"X-DeliR-Tenant-ID": f"pdc-{uuid.uuid4().hex[:12]}"}
        )

    def __enter__(self) -> Delir:
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    def call(self, method: str, url: str, **options: Any) -> Any:
        response = self._http.request(method, url, **options)
        if response.is_error:
            raise RuntimeError(f"{method} {url}: {response.status_code} {response.text[:400]}")
        return response.json()

    def new_process(self) -> str:
        client = self.call("POST", "/clients", json={"name": "Process Discovery Contest"})["id"]
        project = self.call("POST", "/projects", json={"client_id": client, "name": "PDC"})["id"]
        return self.call("POST", f"/projects/{project}/processes", json={"name": "Addestramento"})["id"]

    def load(self, process: str, name: str, payload: bytes) -> str:
        """Carica un log, ne indica le colonne e aspetta che sia analizzato."""
        log = self.call("POST", f"/processes/{process}/event-logs", files={"file": (name, payload, "text/xml")})["id"]
        self.call("POST", f"/event-logs/{log}/mapping", json={"mapping": MAPPING})
        self.wait(log)
        return log

    def wait(self, log: str) -> None:
        for _ in range(1200):
            found = self.call("GET", f"/event-logs/{log}")
            if found["status"] == "mapped":
                return
            job = found.get("job") or {}
            if job.get("status") == "failed":
                raise RuntimeError(f"analisi non riuscita: {job}")
            time.sleep(0.5)
        raise RuntimeError(f"il log {log} non e' stato analizzato in tempo")

    def fitness(self, log: str) -> dict[str, float]:
        """Caso -> aderenza, letta da DeliR una pagina alla volta."""
        found: dict[str, float] = {}
        total = 1
        while len(found) < total:
            page = self.call("GET", f"/event-logs/{log}/conformance/cases", params={"offset": len(found), "limit": PAGE})
            if page["excluded_cases"]:
                raise RuntimeError(f"{page['excluded_cases']} casi senza voto")
            if not page["cases"]:
                raise RuntimeError(f"letti {len(found)} casi su {total}")
            total = page["total"]
            found.update((case["case_id"], case["fitness"]) for case in page["cases"])
        return found


def measure(api: str, folder: Path, log: str, detail: str) -> Score:
    """Un log di addestramento, dal file al punteggio, tutto dentro DeliR."""
    training = read_traces(folder, TRAINING, log)
    test, base = (read_traces(folder, archive, test_log(log)) for archive in (TEST, BASE))
    began = time.monotonic()
    with Delir(api) as delir:
        source = delir.load(delir.new_process(), f"{log}.xes", to_xes((f"caso {n}", t) for n, t in enumerate(training)))
        group = delir.call("GET", f"/event-logs/{source}/groups", params={"detail": detail})["groups"][0]
        made = delir.call("POST", f"/event-logs/{source}/processes", json={"name": log, "detail": detail})
        delir.wait(made["event_log"]["id"])
        named = [*((f"test {n}", t) for n, t in enumerate(test)), *((f"base {n}", t) for n, t in enumerate(base))]
        fitness = delir.fitness(delir.load(made["process"]["id"], "prova.xes", to_xes(named)))
    seconds = time.monotonic() - began
    return score(
        log,
        [fitness[f"test {n}"] for n in range(len(test))],
        [fitness[f"base {n}"] for n in range(len(base))],
        read_truth(folder, test_log(log)),
        seconds=round(seconds, 2),
        steps_drawn=len(group["steps"]),
        steps_left_out=len(group["left_out"]),
    )


def run(api: str, detail: str, out: Path, workers: int, only: list[str], every: int) -> int:
    """Misura i log e salva a ogni risultato: una misura interrotta riprende da dove era."""
    folder = dataset_dir()
    logs = training_logs(folder)[::every]
    logs = [log for log in logs if not only or log.removeprefix(f"{DATASET}_") in only]
    done: dict[str, dict] = {}
    if out.exists():
        saved = json.loads(out.read_text(encoding="utf-8"))
        if saved["detail"] != detail:
            raise SystemExit(f"{out} contiene una misura con dettaglio {saved['detail']}: usa un altro file")
        done = {item["log"]: item for item in saved["scores"]}
    waiting = [log for log in logs if log not in done]
    failed: dict[str, str] = {}
    with ThreadPoolExecutor(workers) as pool:
        jobs = {pool.submit(measure, api, folder, log, detail): log for log in waiting}
        for job in as_completed(jobs):
            log = jobs[job]
            try:
                found = job.result()
            except (RuntimeError, httpx.HTTPError) as exc:
                failed[log] = f"{type(exc).__name__}: {exc}"
                print(f"ERR {log}: {failed[log]}", file=sys.stderr, flush=True)
                continue
            done[log] = asdict(found)
            print(f"{log} P {found.positive:.3f} N {found.negative:.3f} F {found.f:.3f} {found.seconds:.0f}s", flush=True)
            _save(out, detail, done)
    print(f"{len(done)} log misurati, {len(failed)} non riusciti")
    return 1 if failed else 0


def _save(out: Path, detail: str, done: dict[str, dict]) -> None:
    body = {"dataset": DATASET, "detail": detail, "scores": [done[log] for log in sorted(done)]}
    out.write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- #
# Lettura dei risultati
# --------------------------------------------------------------------------- #


def report(path: Path) -> None:
    saved = json.loads(path.read_text(encoding="utf-8"))
    scores = [Score(**item) for item in saved["scores"]]
    whole = len(scores) == 288
    print(f"# {saved['dataset']}, dettaglio {saved['detail']}: {len(scores)} log su 288{'' if whole else ' (PARZIALE)'}\n")
    print("| Algoritmo | Positivi | Negativi | Punteggio |\n| --- | --- | --- | --- |")
    rows = {**PUBLISHED, "**DeliR**": tuple(100 * fmean(getattr(s, part) for s in scores) for part in ("positive", "negative", "f"))}
    for name, (positive, negative, final) in sorted(rows.items(), key=lambda row: -row[1][2]):
        print(f"| {name} | {positive:.1f}% | {negative:.1f}% | {final:.1f}% |")
    seconds = [s.seconds for s in scores]
    print(f"\nTempo per log: mediana {median(seconds):.1f} s, massimo {max(seconds):.1f} s. Parita': {100 * fmean(s.ties for s in scores):.1f}%.")
    print("\n| Caratteristica | Valore | Log | Positivi | Negativi | Punteggio |\n| --- | --- | --- | --- | --- | --- |")
    for position, feature in enumerate(FEATURES):
        by_value: dict[str, list[Score]] = defaultdict(list)
        for item in scores:
            by_value[item.log.rsplit("_", 1)[1][position]].append(item)
        for value, group in sorted(by_value.items()):
            parts = " | ".join(f"{100 * fmean(getattr(s, part) for s in group):.1f}%" for part in ("positive", "negative", "f"))
            print(f"| {feature} | {value} | {len(group)} | {parts} |")


# --------------------------------------------------------------------------- #
# Il controllo del metro
# --------------------------------------------------------------------------- #


def _trace_miner(folder: Path, log: str) -> Score:
    """Il miner «Trace»: il modello sono le sequenze viste; l'aderenza e' l'allineamento migliore con una di loro."""
    from rapidfuzz import process
    from rapidfuzz.distance import Indel

    seen = list(dict.fromkeys(read_traces(folder, TRAINING, log)))

    def fit(traces: list[Trace]) -> list[float]:
        # Il costo dell'allineamento, un punto per ogni passo in piu' o in meno: e' la regola che
        # rida' i numeri pubblicati. Normalizzarlo sulla lunghezza del caso li cambia (F 91-92%).
        return [-float(cost) for cost in process.cdist(traces, seen, scorer=Indel.distance).min(axis=1)]

    test, base = (fit(read_traces(folder, archive, test_log(log))) for archive in (TEST, BASE))
    return score(log, test, base, read_truth(folder, test_log(log)))


def _flower_miner(folder: Path, log: str) -> Score:
    """Il miner «Flower»: ammette tutto, quindi ogni coppia e' in parita'."""
    truth = read_truth(folder, test_log(log))
    return score(log, [1.0] * len(truth), [1.0] * len(truth), truth)


def check() -> int:
    """I miner banali del concorso rifatti qui: se il punteggio non e' quello pubblicato, il metro e' sbagliato."""
    folder = dataset_dir()
    logs = training_logs(folder)
    miners: dict[str, Callable[[Path, str], Score]] = {"Trace": _trace_miner, "Flower": _flower_miner}
    wrong = 0
    with ProcessPoolExecutor() as pool:
        for name, miner in miners.items():
            scores = list(pool.map(partial(miner, folder), logs, chunksize=8))
            mine = tuple(100 * fmean(getattr(s, part) for s in scores) for part in ("positive", "negative", "f"))
            gap = max(abs(a - b) for a, b in zip(mine, PUBLISHED[name], strict=True))
            wrong += gap > 1
            print(f"{name}: qui {mine[0]:.1f} / {mine[1]:.1f} / {mine[2]:.1f}, pubblicato "
                  f"{' / '.join(map(str, PUBLISHED[name]))}, scarto massimo {gap:.1f} punti")
    return 1 if wrong else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    running = commands.add_parser("run")
    running.add_argument("--api", default="http://127.0.0.1:8000")
    running.add_argument("--detail", choices=("essential", "balanced", "detailed"), default="balanced")
    running.add_argument("--out", type=Path, required=True)
    running.add_argument("--workers", type=int, default=3)
    running.add_argument("--only", nargs="*", default=[], help="codici dei log, es. 00000000")
    running.add_argument("--every", type=int, default=1, help="un log ogni N, per una prova veloce")
    commands.add_parser("report").add_argument("source", type=Path)
    commands.add_parser("check")
    args = parser.parse_args()
    if args.command == "run":
        return run(args.api, args.detail, args.out, args.workers, args.only, args.every)
    if args.command == "report":
        report(args.source)
        return 0
    return check()


if __name__ == "__main__":
    sys.exit(main())
