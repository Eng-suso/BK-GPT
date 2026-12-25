"""Prova, non prodotto: il discovery miner degli event log usato sulle interviste.

Le interviste gia' ricongiunte (il piano) diventano «casi raccontati»: sequenze di passi
dall'inizio alla fine. Il miner le legge come un log, e il disegno che ne esce si confronta
con la mappa di riferimento e con il disegno che il prodotto fa oggi.

    python experiments/miner_interviste/prova.py            # tutti i piani
    python experiments/miner_interviste/prova.py --out DIR  # salva anche i BPMN

Le strade:
- oggi:      il compilatore del prodotto sul piano;
- uniti:     gli stessi legami dati al miner, disegnati senza miner (il controllo);
- miner:     casi raccontati -> miner -> piano completo -> stesso compilatore;
- miner+:    come miner, ma i pezzi raccontati da persone diverse sono uniti guardando la
             mappa di riferimento. Non e' realizzabile: dice quanto vale saperli unire.
"""

from __future__ import annotations

import argparse
import heapq
import json
import logging
import statistics
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path
from unittest.mock import patch

from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml
from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.drawing import plan_of
from backend.process_understanding import ProcessDecision, ProcessEvent, ProcessFlowEdge, ProcessUnderstanding
from tests.evals.graph_metrics import LABEL_MATCH_THRESHOLD, compare, label_score, load_golden_cases, parse_bpmn

ROOT = Path(__file__).resolve().parents[2]
METRICS = ("activity_recall", "activity_precision", "lane_accuracy", "gateway_recall",
           "edge_recall", "edge_precision", "handoff_recall", "exception_recall")


class Told:
    """Cio' che le interviste dicono sull'ordine: chi viene dopo chi, secondo il piano."""

    def __init__(self, plan: ProcessUnderstanding):
        self.plan = plan
        self.steps = {step.id: step for step in plan.steps}
        self.known = set(self.steps) | {e.id for e in plan.events} | {d.id for d in plan.decisions}
        self.next: dict[str, list[str]] = defaultdict(list)
        self.main = [node for node in (plan.main_success_path or plan.sequence) if node in self.known]
        for edge in plan.flow_edges:
            if edge.kind != "data":
                self.link(edge.source_id, edge.target_id)
        for decision in plan.decisions:
            for outcome in decision.outcome_details:
                self.link(decision.id, outcome.target_ref)
                self.link(decision.id, self.entrance(outcome.target_path_id or outcome.target_ref))
                self.link(outcome.target_ref, outcome.rejoins_at)
        for path in plan.alternative_paths:
            told = [node for node in path.sequence if node in self.known]
            for source, target in pairwise(told):
                self.link(source, target)
            if told:
                self.link(told[-1], path.rejoins_at)

    def entrance(self, path_id: str | None) -> str | None:
        """Il primo passo di un percorso alternativo, dopo la decisione che lo apre."""
        decisions = {decision.id for decision in self.plan.decisions}
        told = next((path.sequence for path in self.plan.alternative_paths if path.id == path_id), [])
        return next((node for node in told if node in self.known and node not in decisions), None)

    def link(self, source: str | None, target: str | None) -> None:
        if source in self.known and target in self.known and source != target and target not in self.next[source]:
            self.next[source].append(target)

    def arrivals(self) -> Counter[str]:
        return Counter(target for targets in self.next.values() for target in targets)

    def join_by_main_path(self) -> None:
        """Dove un racconto finisce e il percorso principale continua, si continua."""
        for source, target in pairwise(self.main):
            if not self.next[source] or not self.arrivals()[target]:
                self.link(source, target)

    def pieces(self) -> list[set[str]]:
        """I racconti che nessun legame unisce."""
        near = defaultdict(set)
        for source, targets in self.next.items():
            for target in targets:
                near[source].add(target)
                near[target].add(source)
        left, found = set(near), []
        while left:
            piece, stack = set(), [min(left)]
            while stack:
                node = stack.pop()
                if node not in piece:
                    piece.add(node)
                    stack.extend(near[node])
            found.append(piece)
            left -= piece
        return found

    def cases(self) -> Counter[tuple[str, ...]]:
        """Per ogni passaggio raccontato, il caso piu' normale che lo attraversa, dall'inizio alla fine."""
        usual = set(pairwise(self.main))
        arrivals = self.arrivals()
        nodes = {node for node, targets in self.next.items() if targets} | set(arrivals)
        starts = {node for node in nodes if not arrivals[node]} or set(self.main[:1])
        ends = {node for node in nodes if not self.next[node]}
        back = defaultdict(list)
        for source, targets in self.next.items():
            for target in targets:
                back[target].append(source)

        def cost(source: str, target: str) -> int:
            return 1 if (source, target) in usual else 10

        def route(start: str, goals: set[str], ways: dict[str, list[str]], forward: bool) -> list[str] | None:
            queue, seen = [(0, [start])], set()
            while queue:
                spent, path = heapq.heappop(queue)
                node = path[-1]
                if node in goals:
                    return path
                if node in seen:
                    continue
                seen.add(node)
                for other in ways[node]:
                    step = cost(node, other) if forward else cost(other, node)
                    heapq.heappush(queue, (spent + step, [*path, other]))
            return None

        told: Counter[tuple[str, ...]] = Counter()
        for source, targets in list(self.next.items()):
            for target in targets:
                # Un giro da cui il racconto non dice come si entra o si esce resta un caso a meta'.
                before = route(source, starts, back, False) or [source]
                after = route(target, ends, self.next, True) or [target]
                case = tuple(node for node in [*reversed(before), *after] if node in self.steps)
                if case:
                    told[case] = 1  # un racconto non dice quante volte succede
        return told


def first_steps(plan: ProcessUnderstanding, ways: dict[str, list[str]], node: str) -> set[str]:
    steps, found, seen, stack = {s.id for s in plan.steps}, set(), set(), [node]
    while stack:
        at = stack.pop()
        if at in steps:
            found.add(at)
        elif at not in seen:
            seen.add(at)
            stack.extend(ways[at])
    return found


def mined_plan(told: Told, cases: Counter[tuple[str, ...]]) -> ProcessUnderstanding:
    """Il percorso del miner, con ruoli, documenti e citazioni del piano di partenza."""
    source = told.plan
    drawn = plan_of(discover_adaptive(cases), title=source.title)
    # Il miner del ramo del contest puo' disegnare lo stesso passo in due punti.
    original: dict[str, str] = {}
    steps = []
    for step in drawn.steps:
        again = sum(kept.label == told.steps[step.label].label for kept in steps)
        original[step.id] = f"{step.label}_{again + 1}" if again else step.label
        steps.append(told.steps[step.label].model_copy(update={"id": original[step.id]}))

    def rename(ref: str) -> str:
        return original.get(ref, ref)

    edges = [edge.model_copy(update={"source_id": rename(edge.source_id), "target_id": rename(edge.target_id),
                                     "label": ""}) for edge in drawn.flow_edges]
    ways = defaultdict(list)
    for edge in edges:
        ways[edge.source_id].append(edge.target_id)
    named = source.model_copy(update={"steps": steps, "flow_edges": edges, "events": drawn.events})
    decisions, taken = [], set()
    for gateway in drawn.decisions:
        if gateway.role == "split" and gateway.gateway_type == "exclusive":
            mine = set().union(*(first_steps(named, ways, target) for target in ways[gateway.id]))
            best = max((d for d in source.decisions if d.id not in taken),
                       key=lambda d: len(mine & first_steps(source, told.next, d.id)), default=None)
            if best is not None and len(mine & first_steps(source, told.next, best.id)) >= 2:
                taken.add(best.id)
                gateway = gateway.model_copy(update={"label": best.label, "question": best.question,
                                                     "actor_ids": best.actor_ids, "source_evidence": best.source_evidence})
                for edge in edges:
                    if edge.source_id == gateway.id:
                        reached = first_steps(named, ways, edge.target_id)
                        edge.label = next((o.label for o in best.outcome_details if o.target_ref
                                           and first_steps(source, told.next, o.target_ref) & reached), "")
        decisions.append(gateway)
    kept = {step.id for step in steps}
    return named.model_copy(update={
        "decisions": decisions, "alternative_paths": [], "loops": [], "boundaries": None, "structure": None,
        "main_success_path": [], "sequence": [],

        "exceptions": [e for e in source.exceptions if e.attached_to_step_id in kept],
    })


def joined_plan(told: Told) -> ProcessUnderstanding:
    """Il controllo: gli stessi legami dati al miner, disegnati senza miner."""
    source = told.plan
    arrivals = told.arrivals()
    kinds = {event.id: event.type for event in source.events}
    nodes = {node for node, targets in told.next.items() if targets} | set(arrivals)
    decisions = {d.id: d for d in source.decisions if d.id in nodes and len(told.next[d.id]) > 1}
    passing = {node for node in nodes if node not in told.steps and node not in decisions
               and (kinds.get(node) in {None, "start", "end"})}
    ways: dict[str, set[str]] = defaultdict(set)

    def onward(node: str, seen: frozenset[str] = frozenset()) -> set[str]:
        found: set[str] = set()
        for target in told.next[node]:
            if target not in passing:
                found.add(target)
            elif target not in seen:
                found |= onward(target, seen | {target}) or {"fine"}
        return found

    kept = sorted(nodes - passing)
    for node in kept:
        ways[node] = onward(node) or {"fine"}
    entered = Counter(target for targets in ways.values() for target in targets)
    ways["inizio"] = {node for node in kept if not entered[node]} or {kept[0]}
    entered.update(ways["inizio"])
    extra, edges = [], []
    into = {node: node for node in [*kept, "fine"]}
    for node in into:
        if entered[node] > 1:
            into[node] = f"unisce_{node}"
            extra.append(ProcessDecision(id=into[node], label="", role="join"))
            edges.append((into[node], node))
    for node, targets in ways.items():
        leaving = node
        if len(targets) > 1 and node not in decisions:
            leaving = f"divide_{node}"
            extra.append(ProcessDecision(id=leaving, label=""))
            edges.append((node, leaving))
        edges.extend((leaving, into[target]) for target in sorted(targets))
    return source.model_copy(update={
        "steps": [step for step in source.steps if step.id in kept],
        "events": [e for e in source.events if e.id in kept]
        + [ProcessEvent(id="inizio", label="Inizio", type="start"), ProcessEvent(id="fine", label="Fine", type="end")],
        "decisions": [*decisions.values(), *extra],
        "flow_edges": [ProcessFlowEdge(id=f"f{n}", source_id=a, target_id=b, label="") for n, (a, b) in enumerate(edges)],
        "alternative_paths": [], "loops": [], "boundaries": None, "structure": None, "main_success_path": [], "sequence": [],
    })


def join_by_reference(told: Told, case) -> None:
    """Unisce i racconti dove la mappa di riferimento dice che uno segue l'altro."""
    best: dict[str, str] = {}
    for item in case.activities:
        scored = [(label_score(step.label, list(item.aliases)), step.id) for step in told.plan.steps]
        score, step_id = max(scored, default=(0, ""))
        if score >= LABEL_MATCH_THRESHOLD:
            best[item.id] = step_id
    for before, after in sorted(case.edges):
        if before in best and after in best:
            where = {node: index for index, piece in enumerate(told.pieces()) for node in piece}
            if where.get(best[before]) != where.get(best[after]):
                told.link(best[before], best[after])


def draw(plan: ProcessUnderstanding, name: str, *, mined: bool = False) -> str:
    if mined:
        # Nato dalle fonti e non da un modello gia' disegnato: corsie e pool come nel prodotto di oggi.
        with patch.object(ProcessUnderstanding, "has_structure", True):
            return semantic_model_to_bpmn_xml(build_bpmn_semantic_model(process_id="P", process_name=name, process=plan))
    return semantic_model_to_bpmn_xml(build_bpmn_semantic_model(process_id="P", process_name=name, process=plan))


def measure(xml: str, plan: ProcessUnderstanding, case) -> dict:
    root = ET.fromstring(xml)
    names = {(item.get("name") or "").strip().casefold() for item in root.iter()}
    into, out = Counter(), Counter()
    for flow in root.iter("{http://www.omg.org/spec/BPMN/20100524/MODEL}sequenceFlow"):
        into[flow.get("targetRef")] += 1
        out[flow.get("sourceRef")] += 1
    gateways = [item.get("id") for item in root.iter() if item.tag.endswith("Gateway")]
    result = compare(parse_bpmn(xml), case).as_dict()
    return {
        "persi": sum(step.label.strip().casefold() not in names for step in plan.steps),
        "gateway": len(gateways),
        "xor_1_1": sum(into[g] <= 1 and out[g] <= 1 for g in gateways),
        "honest": result["honest"],
        **{key: result[key] for key in METRICS},
    }


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("--out", type=Path)
    out = options.parse_args().out
    logging.disable(logging.WARNING)
    cases = {case.case_id.split("_")[0]: case for case in load_golden_cases(ROOT / "tests/golden")}
    files = sorted((ROOT / "tests/fixtures/extracted_plans").glob("*.plan.json"))
    files += sorted((ROOT / "tests/golden").glob("*/ideal_plan.json"))
    table = defaultdict(list)
    for path in files:
        ideal = path.name == "ideal_plan.json"
        name = f"ideale_{path.parent.name}" if ideal else path.name.removesuffix(".plan.json")
        case = cases[(path.parent.name if ideal else path.name).split("_")[0]]
        plan = ProcessUnderstanding.model_validate(json.loads(path.read_text(encoding="utf-8")))
        print(f"\n## {name}: {len(plan.steps)} passi")
        for way in ("oggi", "uniti", "miner", "miner+"):
            drawn, note = plan, ""
            if way != "oggi":
                told = Told(plan)
                pieces = len(told.pieces())
                if way == "miner+":
                    join_by_reference(told, case)
                told.join_by_main_path()
                stories = told.cases()
                drawn = joined_plan(told) if way == "uniti" else mined_plan(told, stories)
                note = f"racconti staccati {pieces}, casi {len(stories)}"
            try:
                xml = draw(drawn, name, mined=way != "oggi")
                row = measure(xml, plan, case)
            except Exception as error:  # noqa: BLE001 - la prova dice cosa non si disegna
                print(f"  {way:7} NON DISEGNATO {type(error).__name__}: {str(error)[:140]} {note}")
                continue
            if out:
                out.mkdir(parents=True, exist_ok=True)
                (out / f"{name}.{way}.bpmn").write_text(xml, encoding="utf-8")
            table["ideale" if ideal else "estratti", way].append(row)
            print(f"  {way:7} persi {row['persi']:2} xor1-1 {row['xor_1_1']} gateway {row['gateway']:2} onesto {row['honest']} "
                  + " ".join(f"{key[:-7] if key.endswith('_recall') else key}={row[key]:.2f}" for key in METRICS) + f"  {note}")
    for (kind, way), rows in table.items():
        print(f"\n{kind} / {way} ({len(rows)}): persi {sum(r['persi'] for r in rows)}, xor1-1 {sum(r['xor_1_1'] for r in rows)}, "
              f"gateway {sum(r['gateway'] for r in rows)}, onesti {sum(r['honest'] for r in rows)}")
        print("   " + " ".join(f"{key}={statistics.mean(r[key] for r in rows):.2f}" for key in METRICS))


if __name__ == "__main__":
    main()
