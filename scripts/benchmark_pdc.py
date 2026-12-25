"""Process Discovery Contest: DeliR misurato con i protocolli ufficiali, passando dal prodotto.

Per ogni log di addestramento si fa cio' che farebbe un consulente, con le API che usa il
frontend, su un DeliR acceso con il suo database:

1. si carica il log e si indicano le colonne;
2. «Disegno dai dati» crea il processo con il suo BPMN;
3. su quel processo si caricano i casi di prova del concorso;
4. DeliR dice quante correzioni servono a ogni caso per seguire il disegno, e quanto e'
   raro rispetto ai casi da cui il disegno viene.

Qui si contano solo i voti, con la regola di ogni edizione: fino al 2021 un caso e' positivo
se il disegno lo ammette (zero correzioni) e non e' insolito; dal 2022 se si allontana meno del caso *base*
nella stessa posizione, e a parita' non lo e'. P e N sono le quote di positivi e negativi
riconosciuti, F = 2PN/(P+N), il punteggio e' la media di F sui log dell'edizione. I punteggi
di edizioni diverse non si confrontano fra loro: ognuna ha la sua baseline.

Le edizioni 2023 e 2024 sono **holdout** (decisione di Sohayb, 2026-12-24): non stanno nel
catalogo dei dataset e qui si rifiutano (`docs/vpt/PROTOCOL.md`, §14).

Unico adattamento: i log del concorso non hanno date e DeliR ne chiede una per ordinare i
passi. Si aggiunge ``time:timestamp``, un minuto fra un evento e il successivo, nell'ordine
del file. I casi gia' classificati di alcuni log di addestramento (``pdc:isPos``) non si
usano. La verita' (``Ground Truth Logs``) si apre solo per contare i voti.

    uv run python scripts/fetch_datasets.py fetch pdc2025
    uv run python scripts/benchmark_pdc.py run pdc2025 --api http://127.0.0.1:8000 --out misura.json
    uv run python scripts/benchmark_pdc.py report misura.json
    uv run python scripts/benchmark_pdc.py compare prima.json dopo.json     # esce con 1 se peggiora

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
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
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

TRAINING, TEST, BASE, TRUTH = "Training Logs", "Test Logs", "Base Logs", "Ground Truth Logs"
MAPPING = {"case_id": ["case:concept:name"], "activity": ["concept:name"], "timestamp": "time:timestamp"}
START = datetime(2025, 1, 1, tzinfo=UTC)
PAGE = 2000
#: Le caratteristiche del processo nel nome del log, nell'ordine del concorso.
FEATURES = (
    "dipendenze a distanza", "cicli", "scelte inclusive", "passaggi invisibili", "passi facoltativi",
    "passi ripetuti", "rumore", "casi classificati",
)


@dataclass(frozen=True, slots=True)
class Edition:
    #: Quante cifre in fondo al nome distinguono i log di addestramento con la stessa prova.
    training_digits: int
    #: Vero: ogni caso di prova si confronta con il suo caso base. Falso: e' ammesso o no.
    paired: bool
    #: Quante caratteristiche ci sono nel nome.
    features: int = 0
    #: Risultati ufficiali: positivi, negativi, punteggio (``None`` se non pubblicati).
    published: dict[str, tuple[float | None, float | None, float]] = field(default_factory=dict)


EDITIONS = {
    "pdc2016": Edition(0, paired=False),
    "pdc2017": Edition(0, paired=False),
    "pdc2019": Edition(0, paired=False),
    "pdc2020": Edition(0, paired=False, features=7),
    "pdc2021": Edition(1, paired=False, features=7, published={"Directly Follows": (None, None, 89.0)}),
    "pdc2022": Edition(1, paired=True, features=7, published={
        "UiPath PIM J (vincitore)": (87.2, 92.2, 89.5), "Trace": (86.0, 95.3, 90.0), "NoiseFiltering": (83.2, 90.1, 85.0),
        "DisCoveRJS": (40.8, 96.9, 53.0), "Directly Follows": (35.7, 94.3, 48.0), "Flower": (0.0, 100.0, 0.0),
    }),
    "pdc2025": Edition(2, paired=True, features=8, published={
        "Pyrrhus (vincitore)": (91.70, 91.92, 91.80), "UiPath config03": (86.47, 92.46, 89.04),
        "UiPath config01": (86.03, 91.22, 88.36), "UiPath config02": (84.35, 89.70, 86.72),
        "DisCoveRJS 2.b": (84.09, 84.20, 84.13), "Trace": (78.2, 91.1, 84.0),
        "Directly Follows": (36.7, 89.0, 49.5), "Flower": (0.0, 100.0, 0.0),
    }),
}
#: Si aprono una volta sola, a selezione congelata: mai durante lo sviluppo.
HOLDOUT = frozenset({"pdc2023", "pdc2024"})
#: Peggioramenti ammessi fra due versioni, in punti: sull'edizione e su una singola caratteristica.
MAX_DROP, MAX_FEATURE_DROP = 0.3, 1.0

Trace = tuple[str, ...]
#: Quanto un caso si allontana dal processo: le correzioni e, a parita', quanto e' raro.
Distance = tuple[float, float]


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
    #: Le correzioni di qualche caso sono contate per eccesso: il voto resta quello che DeliR da', ma va saputo.
    estimated: bool = False

    @property
    def f(self) -> float:
        total = self.positive + self.negative
        return 2 * self.positive * self.negative / total if total else 0.0


def distance(case: Trace, corrections: float, rarity: float) -> Distance:
    """Le correzioni per passo: un errore in un caso lungo pesa meno che in uno breve."""
    return corrections / (len(case) + 1), rarity


def score(log: str, test: Sequence[Any], base: Sequence[Any], truth: list[bool], **measured: Any) -> Score:
    """I voti di un log con la regola del concorso: positivo solo se il caso di prova si allontana meno del caso base."""
    votes = [mine < other for mine, other in zip(test, base, strict=True)]
    positives = [vote for vote, real in zip(votes, truth, strict=True) if real]
    negatives = [not vote for vote, real in zip(votes, truth, strict=True) if not real]
    ties = fmean(mine == other for mine, other in zip(test, base, strict=True))
    return Score(log, fmean(positives), fmean(negatives), ties, **measured)


# --------------------------------------------------------------------------- #
# I file del concorso
# --------------------------------------------------------------------------- #


def dataset_dir(edition: str) -> Path:
    from scripts.fetch_datasets import dataset_path, load_manifest

    if edition in HOLDOUT:
        raise SystemExit(f"{edition} e' un holdout: non si apre durante lo sviluppo (docs/vpt/PROTOCOL.md, §14)")
    return dataset_path(load_manifest()[edition])


def children(element: Any, name: str) -> list[Any]:
    return [child for child in element if child.tag.rsplit("}", 1)[-1] == name]


def _name(element: Any) -> str:
    return next(child.get("value") for child in element if child.get("key") == "concept:name")


def trace_of(trace: Any) -> Trace:
    """Le attivita' di un caso, nell'ordine del file."""
    return tuple(_name(event) for event in children(trace, "event"))


def is_positive(trace: Any) -> bool | None:
    """Come il concorso ha classificato il caso; ``None`` se non lo dice."""
    return next((child.get("value") == "true" for child in trace if child.get("key") == "pdc:isPos"), None)


def _root(folder: Path, archive: str, log: str) -> Any:
    # Gli archivi hanno file con lo stesso nome: si leggono da dentro, senza estrarli.
    with zipfile.ZipFile(folder / f"{archive}.zip") as bundle:
        member = next(name for name in bundle.namelist() if name.rsplit("/", 1)[-1] == f"{log}.xes")
        with bundle.open(member) as file:
            return ElementTree.parse(file).getroot()


def training_logs(folder: Path) -> list[str]:
    with zipfile.ZipFile(folder / f"{TRAINING}.zip") as bundle:
        return sorted(Path(name).stem for name in bundle.namelist() if name.endswith(".xes"))


def test_log(log: str) -> str:
    """La coppia di prova e la verita' sono comuni ai tre log di addestramento dello stesso processo."""
    digits = EDITIONS[edition_of(log)].training_digits
    return log[:-digits] if digits else log


def edition_of(log: str) -> str:
    """``pdc2025_00000000`` e ``pdc_2020_0000000``: l'anno sta in due posti diversi."""
    return "pdc" + log.removeprefix("pdc").lstrip("_")[:4]


def features_of(log: str) -> str:
    return log.rsplit("_", 1)[1] if EDITIONS[edition_of(log)].features else ""


def test_cases(folder: Path, log: str) -> tuple[list[Trace], list[Trace]]:
    """I casi di prova e, se l'edizione li ha, i casi base nella stessa posizione."""
    paired = EDITIONS[edition_of(log)].paired
    return read_traces(folder, TEST, test_log(log)), read_traces(folder, BASE, test_log(log)) if paired else []


def read_traces(folder: Path, archive: str, log: str) -> list[Trace]:
    return [trace_of(trace) for trace in children(_root(folder, archive, log), "trace")]


def read_truth(folder: Path, log: str) -> list[bool]:
    return [is_positive(trace) is True for trace in children(_root(folder, TRUTH, log), "trace")]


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

    def load(self, process: str, name: str, payload: bytes, mapping: dict[str, Any] = MAPPING) -> str:
        """Carica un log, ne indica le colonne e aspetta che sia analizzato."""
        log = self.call("POST", f"/processes/{process}/event-logs", files={"file": (name, payload, "text/xml")})["id"]
        self.call("POST", f"/event-logs/{log}/mapping", json={"mapping": mapping})
        self.wait(log)
        return log

    def wait(self, log: str) -> None:
        for _ in range(6000):
            found = self.call("GET", f"/event-logs/{log}")
            if found["status"] == "mapped":
                return
            job = found.get("job") or {}
            if job.get("status") == "failed":
                raise RuntimeError(f"analisi non riuscita: {job}")
            time.sleep(0.1)
        raise RuntimeError(f"il log {log} non e' stato analizzato in tempo")

    def distances(self, log: str, *, paired: bool) -> tuple[dict[str, Distance], bool]:
        """Quanto si allontana ogni caso, letto una pagina alla volta, e se le correzioni sono esatte.

        Senza casi base la domanda e' se il processo ammette il caso: zero se segue il disegno e non e' insolito.
        """
        found: dict[str, Distance] = {}
        total, exact = 1, True
        while len(found) < total:
            page = self.call("GET", f"/event-logs/{log}/conformance/cases", params={"offset": len(found), "limit": PAGE})
            if not page["cases"]:
                raise RuntimeError(f"letti {len(found)} casi su {total}")
            total, exact = page["total"], exact and page["exact"]
            found.update(
                (case["case_id"], (case["corrections"], case["rarity"] if paired else float(case["unusual"])))
                for case in page["cases"]
            )
        return found, exact


def measure(api: str, folder: Path, log: str, detail: str) -> Score:
    """Un log di addestramento, dal file al punteggio, tutto dentro DeliR."""
    training = read_traces(folder, TRAINING, log)
    test, base = test_cases(folder, log)
    began = time.monotonic()
    with Delir(api) as delir:
        source = delir.load(delir.new_process(), f"{log}.xes", to_xes((f"caso {n}", t) for n, t in enumerate(training)))
        group = delir.call("GET", f"/event-logs/{source}/groups", params={"detail": detail})["groups"][0]
        made = delir.call("POST", f"/event-logs/{source}/processes", json={"name": log, "detail": detail})
        delir.wait(made["event_log"]["id"])
        named = [*((f"test {n}", t) for n, t in enumerate(test)), *((f"base {n}", t) for n, t in enumerate(base))]
        needed, exact = delir.distances(delir.load(made["process"]["id"], "prova.xes", to_xes(named)), paired=bool(base))
    seconds = time.monotonic() - began

    def distances(kind: str, cases: list[tuple[str, ...]]) -> list[Distance]:
        return [distance(case, *needed[f"{kind} {n}"]) for n, case in enumerate(cases)]

    return score(
        log,
        distances("test", test),
        distances("base", base) or [(0, 0.5)] * len(test),  # ammesso o no: (0, 0) o di piu'
        read_truth(folder, test_log(log)),
        seconds=round(seconds, 2),
        steps_drawn=len(group["steps"]),
        steps_left_out=len(group["left_out"]),
        estimated=not exact,
    )


def run(edition: str, api: str, detail: str, out: Path, workers: int, only: list[str], every: int, server: int | None) -> int:
    """Misura i log e salva a ogni risultato: una misura interrotta riprende da dove era."""
    folder = dataset_dir(edition)
    every_log = training_logs(folder)
    logs = [log for log in every_log[::every] if not only or log.rsplit("_", 1)[1] in only]
    about = {"dataset": edition, "detail": detail, "logs": len(every_log)}
    done: dict[str, dict] = {}
    if out.exists():
        saved = json.loads(out.read_text(encoding="utf-8"))
        if any(saved[key] != value for key, value in about.items()):
            raise SystemExit(f"{out} contiene un'altra misura ({saved['dataset']}, {saved['detail']}): usa un altro file")
        done = {item["log"]: item for item in saved["scores"]}
    failed: dict[str, str] = {}

    def save() -> None:
        body = {**about, "server_peak_mb": peak_memory(server), "failed": failed,
                "scores": [done[name] for name in sorted(done)]}
        out.write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    with ThreadPoolExecutor(workers) as pool:
        jobs = {pool.submit(measure, api, folder, log, detail): log for log in logs if log not in done}
        for job in as_completed(jobs):
            log = jobs[job]
            try:
                found = job.result()
            except httpx.TransportError as exc:
                # Il server non risponde: non e' un esito di DeliR, e una misura cosi' non vale.
                pool.shutdown(cancel_futures=True)
                raise SystemExit(f"{log}: DeliR non risponde ({type(exc).__name__}: {exc}). Riprendi con lo stesso comando.") from exc
            except (RuntimeError, httpx.HTTPError) as exc:
                failed[log] = f"{type(exc).__name__}: {exc}"
                print(f"ERR {log}: {failed[log]}", file=sys.stderr, flush=True)
                save()
                continue
            done[log] = asdict(found)
            print(f"{log} P {found.positive:.3f} N {found.negative:.3f} F {found.f:.3f} {found.seconds:.0f}s", flush=True)
            save()
    print(f"{len(done)} log misurati, {len(failed)} non riusciti")
    return 1 if failed else 0


def peak_memory(server: int | None) -> int | None:
    """Il picco di memoria, in MB, del processo piu' grande fra quelli del server (``--server-pid``)."""
    if server is None:
        return None
    peaks: list[int] = []
    waiting = [server]
    while waiting:
        process = Path("/proc") / str(waiting.pop())
        try:
            status = (process / "status").read_text(encoding="ascii")
            children = " ".join(path.read_text(encoding="ascii") for path in process.glob("task/*/children"))
        except OSError:
            continue
        peaks += [int(line.split()[1]) // 1024 for line in status.splitlines() if line.startswith("VmHWM")]
        waiting += [int(child) for child in children.split()]
    return max(peaks, default=None)


# --------------------------------------------------------------------------- #
# Lettura dei risultati
# --------------------------------------------------------------------------- #

PARTS = ("positive", "negative", "f")


def average(scores: Iterable[Score]) -> tuple[float, float, float]:
    """Positivi, negativi e punteggio in percentuale: la media di F, non la F delle medie."""
    kept = list(scores)
    positive, negative, final = (100 * fmean(getattr(item, part) for item in kept) for part in PARTS)
    return positive, negative, final


def by_feature(scores: Iterable[Score]) -> dict[tuple[str, str], list[Score]]:
    """I log con la stessa caratteristica allo stesso valore."""
    groups: dict[tuple[str, str], list[Score]] = defaultdict(list)
    for item in scores:
        for name, value in zip(FEATURES, features_of(item.log), strict=False):
            groups[name, value].append(item)
    return dict(sorted(groups.items(), key=lambda group: (FEATURES.index(group[0][0]), group[0][1])))


def load(path: Path) -> tuple[dict[str, Any], list[Score]]:
    """La misura e i suoi punteggi. Un log che DeliR non ha portato in fondo vale zero, come nel concorso."""
    saved = json.loads(path.read_text(encoding="utf-8"))
    lost = [Score(log, 0.0, 0.0, 1.0) for log in saved.get("failed", {})]
    return saved, [Score(**item) for item in saved["scores"]] + lost


def _percent(value: float | None) -> str:
    return "n.d." if value is None else f"{value:.1f}%"


def report(path: Path) -> None:
    saved, scores = load(path)
    partial = "" if len(scores) == saved["logs"] else " (PARZIALE)"
    print(f"# {saved['dataset']}, dettaglio {saved['detail']}: {len(scores)} log su {saved['logs']}{partial}\n")
    print("| Algoritmo | Positivi | Negativi | Punteggio |\n| --- | --- | --- | --- |")
    rows = {**EDITIONS[saved["dataset"]].published, "**DeliR**": average(scores)}
    for name, row in sorted(rows.items(), key=lambda item: -item[1][2]):
        print(f"| {name} | {' | '.join(map(_percent, row))} |")
    seconds = [item.seconds for item in scores if item.seconds] or [0.0]
    print(f"\nTempo per log: mediana {median(seconds):.1f} s, massimo {max(seconds):.1f} s. "
          f"Memoria massima: {saved['server_peak_mb'] or 'n.d.'} MB. Parita': {100 * fmean(s.ties for s in scores):.1f}%.")
    if saved.get("failed"):
        print(f"Non portati in fondo, contati zero: {', '.join(sorted(saved['failed']))}.")
    groups = by_feature(scores)
    if groups:
        print("\n| Caratteristica | Valore | Log | Positivi | Negativi | Punteggio |\n| --- | --- | --- | --- | --- | --- |")
    for (feature, value), group in groups.items():
        print(f"| {feature} | {value} | {len(group)} | {' | '.join(map(_percent, average(group)))} |")


def compare(before: Path, after: Path) -> int:
    """Le differenze fra due versioni sugli stessi log; esce con 1 se una e' un peggioramento oltre la soglia."""
    (first, old), (second, new) = load(before), load(after)
    if (first["dataset"], first["detail"]) != (second["dataset"], second["detail"]):
        raise SystemExit("le due misure non sono sulla stessa edizione e con lo stesso dettaglio")
    common = {item.log for item in old} & {item.log for item in new}
    if not common:
        raise SystemExit("le due misure non hanno log in comune")
    old, new = ([item for item in scores if item.log in common] for scores in (old, new))
    worse = 0
    print(f"# {first['dataset']}: {len(common)} log in comune\n\n| Gruppo | Prima | Dopo | Differenza |\n| --- | --- | --- | --- |")
    groups = [("tutti", old, new, MAX_DROP)]
    now = by_feature(new)
    groups += [(f"{name} {value}", group, now[name, value], MAX_FEATURE_DROP) for (name, value), group in by_feature(old).items()]
    for name, was, is_now, allowed in groups:
        change = average(is_now)[2] - average(was)[2]
        worse += change < -allowed
        print(f"| {name} | {average(was)[2]:.1f}% | {average(is_now)[2]:.1f}% | {change:+.1f}{' PEGGIORA' if change < -allowed else ''} |")
    for label, scores, saved in (("prima", old, first), ("dopo", new, second)):
        print(f"\n{label}: mediana {median(item.seconds for item in scores):.1f} s, massimo {max(item.seconds for item in scores):.1f} s, "
              f"memoria {saved['server_peak_mb'] or 'n.d.'} MB")
    return 1 if worse else 0


# --------------------------------------------------------------------------- #
# Il controllo del metro
# --------------------------------------------------------------------------- #


def _trace_miner(folder: Path, log: str) -> Score:
    """Il miner «Trace»: il modello sono le sequenze viste; l'aderenza e' l'allineamento migliore con una di loro."""
    from rapidfuzz import process
    from rapidfuzz.distance import Indel

    seen = list(dict.fromkeys(read_traces(folder, TRAINING, log)))

    def needed(traces: list[Trace]) -> list[int]:
        # Il costo dell'allineamento, un punto per ogni passo in piu' o in meno: e' la regola che
        # rida' i numeri pubblicati. Normalizzarlo sulla lunghezza del caso li cambia (F 91-92%).
        return [int(cost) for cost in process.cdist(traces, seen, scorer=Indel.distance).min(axis=1)]

    test, base = test_cases(folder, log)
    return score(log, needed(test), needed(base) if base else [1] * len(test), read_truth(folder, test_log(log)))


def _flower_miner(folder: Path, log: str) -> Score:
    """Il miner «Flower»: ammette tutto, quindi ogni coppia e' in parita'."""
    truth = read_truth(folder, test_log(log))
    return score(log, [0] * len(truth), [0 if EDITIONS[edition_of(log)].paired else 1] * len(truth), truth)


def check(editions: Iterable[str], out: Path | None) -> int:
    """I miner banali del concorso rifatti qui: se il punteggio non e' quello pubblicato, il metro e' sbagliato."""
    miners: dict[str, Callable[[Path, str], Score]] = {"Trace": _trace_miner, "Flower": _flower_miner}
    wrong = 0
    found: dict[str, dict[str, list[float]]] = {}
    with ProcessPoolExecutor() as pool:
        for edition in editions:
            folder = dataset_dir(edition)
            for name, miner in miners.items():
                mine = average(pool.map(partial(miner, folder), training_logs(folder), chunksize=4))
                found.setdefault(edition, {})[name] = [round(value, 2) for value in mine]
                published = EDITIONS[edition].published.get(name)
                line = f"{edition} {name}: qui {' / '.join(map(_percent, mine))}"
                if published:
                    gap = max(abs(a - b) for a, b in zip(mine, published, strict=True) if b is not None)
                    wrong += gap > 1
                    line += f", pubblicato {' / '.join(map(_percent, published))}, scarto massimo {gap:.1f} punti"
                print(line, flush=True)
    if out:
        out.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
    return 1 if wrong else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    running = commands.add_parser("run")
    running.add_argument("edition", choices=sorted({*EDITIONS, *HOLDOUT}))
    running.add_argument("--api", default="http://127.0.0.1:8000")
    running.add_argument("--detail", choices=("essential", "balanced", "detailed"), default="detailed")
    running.add_argument("--out", type=Path, required=True)
    running.add_argument("--workers", type=int, default=3)
    running.add_argument("--only", nargs="*", default=[], help="codici dei log, es. 00000000")
    running.add_argument("--every", type=int, default=1, help="un log ogni N, per una prova veloce")
    running.add_argument("--server-pid", type=int, help="il processo di DeliR, per misurarne la memoria")
    commands.add_parser("report").add_argument("source", type=Path)
    comparing = commands.add_parser("compare")
    comparing.add_argument("before", type=Path)
    comparing.add_argument("after", type=Path)
    checking = commands.add_parser("check")
    checking.add_argument("editions", nargs="*", default=["pdc2022", "pdc2025"])
    checking.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        return run(args.edition, args.api, args.detail, args.out, args.workers, args.only, args.every, args.server_pid)
    if args.command == "report":
        report(args.source)
        return 0
    if args.command == "compare":
        return compare(args.before, args.after)
    return check(args.editions, args.out)


if __name__ == "__main__":
    sys.exit(main())
