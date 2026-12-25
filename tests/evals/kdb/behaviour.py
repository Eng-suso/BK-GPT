"""Che cosa un BPMN permette di fare: le sequenze di lavoro che accetta.

Il disegno puo' cambiare e il processo restare lo stesso: due gateway in fila o
uno solo, i rami in un altro ordine. Qui si confrontano le sequenze, non i nodi.

1. Dal riferimento si estraggono sequenze valide (cammini casuali con seme
   fisso) e, mutandole, sequenze non valide. L'etichetta di una mutazione non
   si presume: la decide il riferimento stesso, rieseguito. Se lo spazio degli
   stati supera il limite la sequenza e' ambigua e si scarta.
2. Il candidato accetta o rifiuta ognuna. Quante valide accetta e' il TPR,
   quante non valide rifiuta e' il TNR.

Le attivita' si riconoscono dalla corrispondenza decisa altrove (`matching`),
qui sono simboli. `NEW` e' il lavoro che il riferimento non conosce: nella
lettura severa rompe la sequenza, in quella proiettata non si vede.

Semantica: XOR ed event-based scelgono un ramo; AND li prende tutti e li
aspetta tutti; OR ne prende almeno uno e aspetta quelli che possono ancora
arrivare. Piu' uscite da un nodo che non e' un gateway partono insieme. Un
evento di bordo e' un'uscita alternativa, o in piu' se non interrompe. Fra
pool un evento che riceve aspetta il messaggio; gli altri nodi non si fermano.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from functools import cached_property
from itertools import combinations, product

from tests.evals.bef4llm import Model, Node

STATE_LIMIT = 40_000
# Con meno attivita' in comune l'ordine proiettato e' giusto per forza.
MIN_SHARED = 3
# Una scelta inclusiva con piu' rami avrebbe piu' di 2^6 esiti: fuori scala.
OR_LIMIT = 6
SAMPLES = 30
NEW = "\0nuova"
Marking = tuple[tuple[str, int], ...]


class Undecided(RuntimeError):
    """Troppi stati, o un costrutto fuori misura: nessun verdetto."""


@dataclass(frozen=True)
class Move:
    """Un nodo che scatta: cosa consuma, cosa produce, che lavoro si vede."""

    node: str
    symbol: str | None
    after: Marking


class Net:
    """Un `Model` eseguibile. Un token sta su un arco, su un inizio o su un messaggio."""

    def __init__(self, model: Model, symbols: dict[str, str]) -> None:
        self.model = model
        self.symbols = symbols
        self.into: dict[str, list[str]] = {node: [] for node in model.nodes}
        self.out: dict[str, list[str]] = {node: [] for node in model.nodes}
        self.target: dict[str, str] = {}
        for number, (source, target) in enumerate(model.sequence_flows):
            flow = f"f{number}"
            self.out[source].append(flow)
            self.into[target].append(flow)
            self.target[flow] = target
        self.boundary: dict[str, list[Node]] = {}
        for node in model.nodes.values():
            if node.attached_to:
                self.boundary.setdefault(node.attached_to, []).append(node)
        self.sends: dict[str, list[str]] = {}
        self.waits: dict[str, str] = {}
        for source, target in model.message_flows:
            receiver = model.nodes.get(target)
            if source in model.nodes and receiver and receiver.tag in _RECEIVERS:
                self.sends.setdefault(source, []).append(f"m:{target}")
                self.waits[target] = f"m:{target}"

    @cached_property
    def _upstream(self) -> dict[str, set[str]]:
        """Per ogni arco entrante in un join OR, gli archi da cui un token ci puo' ancora arrivare."""
        found = {}
        for node in self.model.nodes.values():
            if node.gateway_kind != "OR":
                continue
            for flow in self.into[node.id]:
                seen: set[str] = set()
                stack = [flow]
                while stack:
                    current = stack.pop()
                    source = next(n for n, flows in self.out.items() if current in flows)
                    host = self.model.nodes[source].attached_to or source
                    if host == node.id:
                        continue
                    for previous in self.into[host]:
                        if previous not in seen:
                            seen.add(previous)
                            stack.append(previous)
                found[flow] = seen
        return found

    def starts(self) -> list[Marking]:
        """Gli avvii: un inizio per pool. Un pool che comincia da un messaggio aspetta."""
        choices = []
        for process in self.model.processes:
            nodes = [n for n in self.model.nodes.values() if n.process == process]
            begin = [n for n in nodes if n.tag == "startEvent" and n.id not in self.waits]
            waiting = any(n.tag == "startEvent" and n.id in self.waits for n in nodes)
            if not begin and not waiting:
                begin = [n for n in nodes if not self.into[n.id] and not n.attached_to]
            if begin:
                choices.append([f"s:{node.id}" for node in begin])
        return [tuple(sorted((token, 1) for token in chosen)) for chosen in product(*choices)] if choices else []

    def moves(self, marking: Marking) -> list[Move]:
        tokens = dict(marking)
        found: list[Move] = []
        joins: set[str] = set()
        for token in tokens:
            if token.startswith("s:"):
                found.extend(self._fire(tokens, token[2:], [token]))
            elif token.startswith("m:"):
                node = self.model.nodes[token[2:]]
                if node.tag == "startEvent":
                    found.extend(self._fire(tokens, node.id, [token]))
            else:
                node = self.model.nodes[self.target[token]]
                if node.gateway_kind in {"AND", "OR"}:
                    if node.id not in joins:
                        joins.add(node.id)
                        ready = self._join(tokens, node)
                        if ready:
                            found.extend(self._fire(tokens, node.id, ready))
                elif node.id in self.waits:
                    if tokens.get(self.waits[node.id]):
                        found.extend(self._fire(tokens, node.id, [token, self.waits[node.id]]))
                else:
                    found.extend(self._fire(tokens, node.id, [token]))
        return found

    def _join(self, tokens: dict[str, int], node: Node) -> list[str]:
        flows = self.into[node.id]
        ready = [flow for flow in flows if tokens.get(flow)]
        if node.gateway_kind == "AND":
            return ready if len(ready) == len(flows) else []
        arriving = set(tokens) - set(ready)
        late = any(self._upstream[flow] & arriving for flow in flows if flow not in ready)
        return [] if late else ready

    def _outcomes(self, node: Node) -> list[tuple[str, ...]]:
        out = tuple(self.out[node.id])
        if node.gateway_kind == "XOR":
            return [(flow,) for flow in out] or [()]
        if node.gateway_kind == "OR":
            if len(out) > OR_LIMIT:
                raise Undecided(f"scelta inclusiva a {len(out)} rami")
            return [some for size in range(1, len(out) + 1) for some in combinations(out, size)] or [()]
        outcomes = [out]
        for event in self.boundary.get(node.id, ()):
            beyond = tuple(self.out[event.id])
            outcomes.append(beyond if event.interrupting else out + beyond)
        return outcomes

    def _fire(self, tokens: dict[str, int], node_id: str, consumed: list[str]) -> list[Move]:
        node = self.model.nodes[node_id]
        base = dict(tokens)
        for token in consumed:
            base[token] -= 1
            if not base[token]:
                del base[token]
        if node.terminate:
            mine = {flow for flow, target in self.target.items() if self.model.nodes[target].process == node.process}
            base = {token: count for token, count in base.items() if token not in mine}
        for message in self.sends.get(node_id, ()):
            base[message] = 1
        found = []
        for produced in self._outcomes(node):
            after = dict(base)
            for flow in produced:
                after[flow] = after.get(flow, 0) + 1
            if max(after.values(), default=0) > 2:
                continue  # rete illimitata: lo stesso passo si moltiplica a ogni giro
            found.append(Move(node_id, self.symbols.get(node_id), tuple(sorted(after.items()))))
        return found

    @staticmethod
    def finished(marking: Marking) -> bool:
        """Tutto il lavoro e' finito; un messaggio mai letto non lo tiene aperto."""
        return all(token.startswith("m:") for token, _ in marking)

    def accepts(self, trace: tuple[str, ...], hidden: frozenset[str] = frozenset()) -> bool:
        """La sequenza e' un'esecuzione completa? I simboli `hidden` passano senza contare."""
        budget = STATE_LIMIT
        frontier = set(self.starts())
        for position in range(len(trace) + 1):
            stack, seen = list(frontier), set(frontier)
            onward: set[Marking] = set()
            while stack:
                marking = stack.pop()
                if position == len(trace) and self.finished(marking):
                    return True
                for move in self.moves(marking):
                    budget -= 1
                    if budget < 0:
                        raise Undecided("troppi stati")
                    if move.symbol is None or move.symbol in hidden:
                        if move.after not in seen:
                            seen.add(move.after)
                            stack.append(move.after)
                    elif position < len(trace) and move.symbol == trace[position]:
                        onward.add(move.after)
            if not onward:
                return False
            frontier = onward
        return False

    def walk(self, rng: random.Random, longest: int) -> tuple[str, ...] | None:
        """Un'esecuzione a caso fino in fondo; `None` se si blocca o gira a vuoto."""
        starts = self.starts()
        if not starts:
            return None
        marking, trace = rng.choice(starts), []
        for _ in range(longest * 12):
            if self.finished(marking):
                return tuple(trace)
            moves = self.moves(marking)
            if not moves or len(trace) > longest:
                return None
            move = rng.choice(moves)
            marking = move.after
            if move.symbol is not None:
                trace.append(move.symbol)
        return None


_RECEIVERS = frozenset({"startEvent", "intermediateCatchEvent", "receiveTask"})


@dataclass(frozen=True)
class Probes:
    """Le sequenze di prova che il riferimento ha etichettato."""

    valid: tuple[tuple[str, ...], ...]
    invalid: tuple[tuple[str, ...], ...]
    dropped: int


def _mutate(trace: tuple[str, ...], alphabet: list[str], rng: random.Random) -> tuple[str, ...]:
    work = list(trace)
    kind = rng.choice(("swap", "drop", "repeat", "move", "replace", "cut"))
    spot = rng.randrange(len(work))
    if kind == "swap" and len(work) > 1:
        other = rng.randrange(len(work) - 1)
        work[other], work[other + 1] = work[other + 1], work[other]
    elif kind == "drop":
        del work[spot]
    elif kind == "repeat":
        work.insert(rng.randrange(len(work) + 1), work[spot])
    elif kind == "move":
        step = work.pop(spot)
        work.insert(rng.randrange(len(work) + 1), step)
    elif kind == "replace":
        work[spot] = rng.choice(alphabet)
    elif kind == "cut":
        work = work[:spot]
    return tuple(work)


def probes(reference: Net, seed: str, hidden: frozenset[str] = frozenset()) -> Probes:
    """Fino a `SAMPLES` sequenze valide e altrettante non valide, sempre le stesse per seme."""
    rng = random.Random(seed)
    alphabet = sorted(set(reference.symbols.values()) - hidden)
    if not alphabet:
        return Probes((), (), 0)
    longest = 3 * len(reference.symbols)
    valid: dict[tuple[str, ...], None] = {}
    for _ in range(20 * SAMPLES):
        trace = reference.walk(rng, longest)
        if trace is not None:
            valid.setdefault(tuple(symbol for symbol in trace if symbol not in hidden))
        if len(valid) >= SAMPLES:
            break
    seeds = [trace for trace in valid if trace]
    invalid: dict[tuple[str, ...], None] = {}
    dropped = 0
    for _ in range(20 * SAMPLES if seeds else 0):
        if len(invalid) >= SAMPLES:
            break
        trace = _mutate(rng.choice(seeds), alphabet, rng)
        if trace in valid or trace in invalid:
            continue
        try:
            if not reference.accepts(trace, hidden):
                invalid.setdefault(trace)
        except Undecided:
            dropped += 1
    return Probes(tuple(valid), tuple(invalid), dropped)


@dataclass
class BehaviourScore:
    """Quante sequenze valide passano e quante non valide sono fermate."""

    accepted_valid: int = 0
    valid: int = 0
    rejected_invalid: int = 0
    invalid: int = 0
    undecided: int = 0
    dropped: int = 0
    wrong: list[tuple[str, ...]] = field(default_factory=list)

    @property
    def tpr(self) -> float:
        return self.accepted_valid / self.valid if self.valid else 0.0

    @property
    def tnr(self) -> float:
        return self.rejected_invalid / self.invalid if self.invalid else 0.0

    @property
    def f1(self) -> float:
        """L'F1 consueto: accettare e' la risposta positiva."""
        accepted = self.accepted_valid + self.invalid - self.rejected_invalid
        return 2 * self.accepted_valid / (accepted + self.valid) if accepted + self.valid else 0.0

    @property
    def balanced(self) -> float:
        """Media armonica di TPR e TNR. Non e' l'F1."""
        total = self.tpr + self.tnr
        return 2 * self.tpr * self.tnr / total if total else 0.0

    def as_dict(self) -> dict:
        return {
            "tpr": round(self.tpr, 4),
            "tnr": round(self.tnr, 4),
            "f1": round(self.f1, 4),
            "balanced": round(self.balanced, 4),
            "valid": self.valid,
            "invalid": self.invalid,
            "undecided": self.undecided,
            "dropped": self.dropped,
        }


def judge(candidate: Net, tests: Probes, hidden: frozenset[str] = frozenset()) -> BehaviourScore:
    """Il candidato davanti alle sequenze di prova. Senza verdetto la sequenza non conta."""
    score = BehaviourScore(dropped=tests.dropped)
    for expected, traces in ((True, tests.valid), (False, tests.invalid)):
        for trace in traces:
            try:
                answer = candidate.accepts(trace, hidden)
            except Undecided:
                score.undecided += 1
                continue
            if expected:
                score.valid += 1
                score.accepted_valid += answer
            else:
                score.invalid += 1
                score.rejected_invalid += not answer
            if answer != expected:
                score.wrong.append(trace)
    return score


def compare_behaviour(candidate: Model, reference: Model, matches: dict[str, str], seed: str) -> dict[str, dict]:
    """Severo e proiettato, dalla corrispondenza `attivita' del candidato -> del riferimento`.

    Severo: il candidato deve fare tutto il lavoro del riferimento e niente
    altro. Proiettato: si guarda solo il lavoro che i due modelli hanno in
    comune, cosi' un'attivita' mancante non nasconde se l'ordine del resto e'
    giusto. Le sequenze proiettate si rietichettano sul riferimento proiettato.
    Sotto `MIN_SHARED` attivita' in comune vale zero. Va sempre letto accanto
    al richiamo delle attivita', perche' da solo premia chi disegna poco.
    """
    theirs = {node.id: _symbol(node) for node in reference.activities}
    mine = {node.id: theirs[matches[node.id]] if node.id in matches else NEW for node in candidate.activities}
    strict = judge(Net(candidate, mine), probes(Net(reference, theirs), seed))
    shared = set(mine.values()) - {NEW}
    missing = frozenset(set(theirs.values()) - shared)
    projected = judge(
        Net(candidate, mine), probes(Net(reference, theirs), seed, missing), frozenset({NEW})
    ) if len(shared) >= min(MIN_SHARED, len(set(theirs.values()))) else BehaviourScore()
    return {"strict": strict.as_dict(), "projected": projected.as_dict()}


def _symbol(node: Node) -> str:
    """Due attivita' con lo stesso nome sono lo stesso lavoro fatto in due punti."""
    return " ".join(node.name.casefold().split()) or node.id
