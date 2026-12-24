"""Carico e prestazioni degli event log: N aziende insieme, ognuna col suo file, e ogni risposta controllata.

    uv run python -m scripts.load_test.eventlog --users 8 --seconds 40 --out docs/load-test/<nome>

Ogni azienda ha un file suo, generato con violazioni, passi saltati e importi noti: sotto carico
non basta che la risposta arrivi, deve essere quella giusta e del file giusto. All'inizio ognuna
manda **insieme** le richieste che per sbaglio si ripetono: lo stesso file due volte, lo stesso processo
tre volte e, con ``--simulate``, la stessa simulazione a lotti (M7) tre volte; ne deve restare uno.
Poi ripete tutte le letture, da M1 a M6 e M10, in ordine casuale fino alla fine del tempo.

``--cases`` grande e ``--users 1`` fanno da misura delle prestazioni. Esce con 1 se c'e' un errore, una
risposta sbagliata, un doppione, o una lettura oltre ``--budget`` secondi al 95esimo percentile.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

MAPPING = {"case_id": ["pratica"], "activity": ["passo"], "end": "quando", "resource": "chi"}
STEPS = ("Apri", "Verifica", "Emetti nota", "Salda nota", "Chiudi")


@dataclass(frozen=True)
class Truth:
    """Quello che il file contiene perche' ce l'ha messo chi lo genera."""

    payload: bytes
    cases: int
    #: Casi chiusi senza verifica: violano «Verifica prima di Chiudi».
    unchecked: int
    #: Casi in cui il saldo e' piu' alto della nota.
    overpaid: int
    #: Le note emesse, una o due per caso, ognuna saldata una volta.
    documents: int
    #: Casi della sede nord senza passi saltati: gli unici che il disegno della sede deve ammettere tutti.
    regular_north: int


def make_log(cases: int, dice: random.Random) -> Truth:
    rows = ["pratica,passo,quando,chi,sede,nota,valore"]
    unchecked = overpaid = documents = regular_north = 0
    start = datetime(2026, 1, 1, 8)
    for case in range(cases):
        at, office = start + timedelta(minutes=7 * case), dice.choice(("nord", "sud", "isole"))
        skipped, over = dice.random() < 0.1, dice.random() < 0.05
        unchecked += skipped
        overpaid += over
        regular_north += office == "nord" and not skipped
        amounts = [dice.randint(100, 900) for _ in range(dice.randint(1, 2))]
        documents += len(amounts)
        for step in STEPS:
            if skipped and step == "Verifica":
                continue
            for number, amount in enumerate(amounts) if "nota" in step else ((0, None),):
                at += timedelta(minutes=dice.randint(5, 600))
                document, value = ("", "") if amount is None else (f"N{case}/{number}", str(amount + (over and step == "Salda nota" and number == 0)))
                rows.append(f"P{case},{step},{at.isoformat()},u{dice.randint(1, 9)},{office},{document},{value}")
    return Truth("\n".join(rows).encode(), cases, unchecked, overpaid, documents, regular_north)


class Recorder:
    def __init__(self) -> None:
        self.seconds: dict[str, list[float]] = defaultdict(list)
        self.wrong: list[str] = []

    def summary(self) -> dict[str, dict[str, float]]:
        def at(values: list[float], share: float) -> float:
            return round(sorted(values)[min(len(values) - 1, int(share * len(values)))], 3)

        return {name: {"count": len(v), "p50": at(v, 0.5), "p95": at(v, 0.95), "max": round(max(v), 3)} for name, v in sorted(self.seconds.items())}


class Company:
    def __init__(self, number: int, http: httpx.AsyncClient, recorder: Recorder, args: argparse.Namespace) -> None:
        self.name = f"carico-{uuid.uuid4().hex[:10]}"
        self.http, self.recorder, self.args = http, recorder, args
        self.dice = random.Random(args.seed + number)
        self.truth = make_log(args.cases, self.dice)

    async def ask(self, name: str, method: str, path: str, *, ok: tuple[int, ...] = (200, 201, 202), **sent: Any) -> Any:
        started = time.perf_counter()
        try:
            answer = await self.http.request(method, f"/v1/workspace{path}", headers={"X-DeliR-Tenant-ID": self.name}, **sent)
        except httpx.HTTPError as exc:
            self.wrong(name, type(exc).__name__)
            raise
        self.recorder.seconds[name].append(time.perf_counter() - started)
        if answer.status_code not in ok:
            self.wrong(name, f"{answer.status_code}: {answer.text[:200]}")
            answer.raise_for_status()
        body = answer.json()
        return body.get("data", body) if isinstance(body, dict) and "ok" in body else body

    def wrong(self, name: str, what: object) -> None:
        self.recorder.wrong.append(f"{self.name} {name}: {what}")

    def expect(self, name: str, found: object, wanted: object) -> None:
        if found != wanted:
            self.wrong(name, f"{found!r} invece di {wanted!r}")

    async def ready(self, log: str) -> dict[str, Any]:
        """Aspetta l'analisi in sottofondo di un file grande."""
        while True:
            state = await self.ask("log", "GET", f"/event-logs/{log}")
            if state["job"] is None:
                return state
            if state["job"]["status"] == "failed":
                raise RuntimeError(state["job"]["error"])
            await asyncio.sleep(0.5)

    async def setup(self) -> None:
        client = await self.ask("nuovo cliente", "POST", "/clients", json={"name": "Carico"})
        self.project = (await self.ask("nuovo progetto", "POST", "/projects", json={"client_id": client["id"], "name": "Carico"}))["id"]
        process = (await self.ask("nuovo processo", "POST", f"/projects/{self.project}/processes", json={"name": "Pratiche"}))["id"]
        self.process = process

        def upload() -> Any:
            return self.ask("caricamento", "POST", f"/processes/{process}/event-logs", files={"file": ("pratiche.csv", self.truth.payload, "text/csv")})

        twice = await asyncio.gather(upload(), upload())
        self.expect("stesso file insieme", len({log["id"] for log in twice}), 1)
        self.log = twice[0]["id"]
        await self.ask("mapping", "POST", f"/event-logs/{self.log}/mapping", json={"mapping": MAPPING})
        self.expect("mapping", (await self.ready(self.log))["status"], "mapped")

        def draw() -> Any:
            return self.ask("creazione del processo", "POST", f"/event-logs/{self.log}/processes", json={"name": "Dai dati", "column": "sede", "value": "nord"})

        same = await asyncio.gather(draw(), draw(), draw())
        self.expect("stesso processo insieme", len({made["process"]["id"] for made in same}), 1)
        self.expect("processi nel progetto", len(await self.ask("processi", "GET", f"/projects/{self.project}/processes")), 2)
        self.drawn = same[0]
        await self.ready(self.drawn["event_log"]["id"])
        rule = {"id": "r1", "text": "", "rule": {"kind": "before", "step": "Verifica", "other": "Chiudi"}}
        await self.ask("regole", "PUT", f"/processes/{process}/compliance-rules", json={"revision": 0, "closed_by": None, "rules": [rule]})
        item = {"id": "a", "name": "Note rifatte", "occurrences": {"value": 1000}, "work_minutes": {"value": 30}, "hourly_cost": {"value": 30}}
        await self.ask("impatto economico", "PUT", f"/processes/{process}/financial-impact", json={"revision": 0, "items": [item]})

    async def models(self) -> None:
        body = await self.ask("M1 gruppi", "GET", f"/event-logs/{self.log}/groups", params={"column": "sede"})
        self.expect("M1 gruppi", sum(group["cases"] for group in body["groups"]), self.truth.cases)

    async def conformance(self) -> None:
        body = await self.ask("M2 aderenza", "GET", f"/event-logs/{self.drawn['event_log']['id']}/conformance")
        # I passi rari restano fuori dal disegno: i casi regolari ci devono stare tutti.
        self.expect("M2 aderenza", body["fitting_cases"] >= self.truth.regular_north, True)

    async def rules(self) -> None:
        body = await self.ask("M2 regole", "GET", f"/event-logs/{self.log}/compliance")
        self.expect("M2 regole", body["rules"][0]["counts"]["violated"], self.truth.unchecked)

    async def times(self) -> None:
        body = await self.ask("M3 tempi", "GET", f"/event-logs/{self.log}/timings", params={"first": "Apri", "then": "Chiudi", "group_by": "sede"})
        self.expect("M3 tempi", body["cases"], self.truth.cases)

    async def documents(self) -> None:
        choices = {"step": ["Emetti nota", "Salda nota"], "reference": "nota", "amount": "valore"}
        [pair] = (await self.ask("M4-M5 documenti", "GET", f"/event-logs/{self.log}/documents", params=choices))["pairs"]
        self.expect("M4 abbinati", sum(o["firsts"] for o in pair["outcomes"] if o["outcome"] == "reference"), self.truth.documents)
        self.expect("M5 oltre l'importo", pair["balance"]["over"], self.truth.overpaid)

    async def diagnostics(self) -> None:
        body = await self.ask("M6 diagnosi", "GET", f"/event-logs/{self.log}/diagnostics")
        self.expect("M6 diagnosi", body["cases"], self.truth.cases)

    async def impact(self) -> None:
        body = await self.ask("M10 inefficienze", "GET", f"/processes/{self.process}/financial-impact/event-log")
        repeated = sum(row["observed"] for row, item in zip(body["evidence"], body["items"], strict=True) if item["kind"] == "repeated")
        # Ogni nota oltre la prima ripete «Emetti nota» e «Salda nota».
        self.expect("M10 ripetizioni", repeated, 2 * (self.truth.documents - self.truth.cases))
        saved = await self.ask("M10 calcolo", "GET", f"/processes/{self.process}/financial-impact")
        self.expect("M10 calcolo", saved["totals"]["cost"]["value"], 1000 * 0.5 * 30)

    async def simulate(self) -> None:
        model = (await self.ask("processi", "GET", f"/processes/{self.drawn['process']['id']}"))["bpmn_model_id"]
        draft = await self.ask("M7 bozza", "POST", f"/bpmn-models/{model}/simulation-template", json={})
        tasks = [{"element_id": task["element_id"], "mean_seconds": 600, "resource_id": "ufficio"} for task in draft["tasks"]]
        tasks[-1]["batch"] = {"days": ["THURSDAY"], "time": "17:00"}
        request = {"total_cases": 100, "resources": [{"id": "ufficio", "name": "Ufficio", "cost_per_hour": 30, "amount": 5}], "tasks": tasks}
        started = time.perf_counter()
        same = await asyncio.gather(*(self.ask("M7 avvio", "POST", f"/bpmn-models/{model}/simulation-runs", json=request) for _ in range(3)))
        self.expect("stessa simulazione insieme", len({run["id"] for run in same}), 1)
        run = same[0]
        while run["status"] not in {"completed", "failed"}:
            await asyncio.sleep(0.5)
            run = await self.ask("M7 stato", "GET", f"/simulation-runs/{run['id']}")
        self.recorder.seconds["M7 simulazione intera"].append(time.perf_counter() - started)
        self.expect("M7 simulazione", (run["status"], run.get("error")), ("completed", None))

    async def work(self, seconds: float) -> None:
        try:
            await self.setup()
            if self.args.simulate:
                await self.simulate()
            reads = [self.models, self.conformance, self.rules, self.times, self.documents, self.diagnostics, self.impact]
            until = time.monotonic() + seconds
            while True:
                for read in self.dice.sample(reads, len(reads)):
                    await read()
                if time.monotonic() >= until:
                    return
        except Exception as exc:  # noqa: BLE001 - un'azienda che si ferma si conta, le altre vanno avanti
            self.wrong("percorso interrotto", repr(exc)[:300])


async def main(args: argparse.Namespace, transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    recorder = Recorder()
    started = time.perf_counter()
    async with httpx.AsyncClient(base_url=args.base_url, timeout=120, limits=httpx.Limits(max_connections=200), trust_env=False, transport=transport) as http:
        companies = [Company(number, http, recorder, args) for number in range(args.users)]
        await asyncio.gather(*(company.work(args.seconds) for company in companies))
    wall = time.perf_counter() - started
    summary = recorder.summary()
    slow = [name for name, times in summary.items() if args.budget and name[:2] in {"M1", "M2", "M3", "M4", "M6"} and times["p95"] > args.budget]
    return {
        "users": args.users, "cases": args.cases, "events": companies[0].truth.payload.count(b"\n"), "seed": args.seed, "wall_seconds": round(wall, 1),
        "requests": sum(times["count"] for times in summary.values()), "wrong": recorder.wrong, "over_budget": slow, "seconds": summary,
    }


def options(arguments: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--users", type=int, default=8)
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--cases", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--budget", type=float, default=0, help="secondi al 95esimo percentile delle letture; 0 = non si giudica")
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--out", type=Path)
    return parser.parse_args(arguments)


if __name__ == "__main__":
    chosen = options()
    report = asyncio.run(main(chosen))
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if chosen.out:
        chosen.out.mkdir(parents=True, exist_ok=True)
        (chosen.out / "eventlog.json").write_text(text + "\n", encoding="utf-8")
    print(text)
    sys.exit(bool(report["wrong"] or report["over_budget"]))
