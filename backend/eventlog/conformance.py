"""Conformance delle esecuzioni: il log reale contro il comportamento del BPMN.

Perche' esiste. ``bpmn_match`` dice quali attivita' del log hanno un elemento nel
modello; ``agents/conformance_audit`` dice se il modello e' coerente con le fonti.
Nessuno dei due risponde alla domanda del consulente davanti al process owner:
*i casi reali seguono il processo disegnato? quanti no, e dove escono di strada?*

Il metodo e' il token-based replay (Rozinat e van der Aalst, 2008). Il BPMN
diventa una rete di Petri:

- ogni sequence flow e' un posto;
- ogni attivita' e' una transizione con etichetta (l'``element_id``); piu' flussi
  in ingresso sono un merge esclusivo implicito, piu' flussi in uscita uno split
  parallelo implicito, come vuole la semantica BPMN;
- gateway ed eventi sono transizioni silenti: esclusivo ed event-based una per
  ramo, parallelo una sola, inclusivo una per sottoinsieme non vuoto di rami;
- un boundary event e' una transizione silente che prende il posto
  dell'attivita' a cui e' attaccato (interrompente) o la affianca (no).

Ogni variante del log si riproduce sulla rete. Quando l'attivita' successiva non
e' abilitata si cerca la sequenza piu' corta di transizioni silenti che la
abilita (BFS sulle marcature, con un tetto). Se non esiste, l'attivita' scatta
lo stesso e i token che mancavano si contano come *mancanti*: l'attivita' e'
stata eseguita senza che il modello lo consentisse. A fine traccia i token che
restano fuori dalla fine sono *rimanenti*: il modello aspettava ancora qualcosa
che non e' successo (un'approvazione saltata, un ramo parallelo non chiuso).

    fitness = 1/2 (1 - mancanti/consumati) + 1/2 (1 - rimanenti/prodotti)

La fitness dice quanto i casi stanno nel disegno. La **precision** guarda dall'altra
parte: quanto di cio' che il disegno permette succede davvero. Un disegno che ammette
qualunque cosa ha fitness 1 e non spiega niente. Si misura sui prefissi delle tracce
(ETC precision, Munoz-Gama e Carmona, 2010): a ogni passo, quante delle attivita'
permesse si sono viste, dopo lo stesso inizio, in almeno un caso.

I due numeri si confrontano con PM4Py a parita' di rete (`scripts/pm4py_reference.py`,
`tests/eventlog/test_conformance.py`): stessa precision, fitness entro 0,001 salvo
quando i due replay scelgono strade silenti diverse.

Limiti dichiarati, da non nascondere a chi legge il risultato:

- e' controllo del flusso, non dei dati: «ordini sopra 30.000 EUR passano dal
  CFO» si verifica solo se il modello ha un ramo per il CFO e il log mostra il
  caso uscire dall'altro ramo senza la condizione; la condizione sul valore non
  e' valutata;
- il join inclusivo e' approssimato (si preferisce il sottoinsieme piu' grande
  disponibile): un modello con inclusivi annidati puo' avere fitness leggermente
  pessimista;
- un sottoprocesso conta come attivita' atomica;
- un caso ancora aperto ha token rimanenti per costruzione: chi analizza un log
  estratto a meta' periodo filtra prima i casi completi.

Il risultato non e' un allineamento ottimo (A*): e' la stima classica, veloce e
spiegabile. L'allineamento resta il passo successivo se servira' la sequenza
minima di correzioni per ogni caso.
"""

from __future__ import annotations

from collections import Counter, deque
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field
from itertools import combinations
from statistics import median
from xml.etree.ElementTree import Element

from defusedxml import ElementTree

from backend.eventlog.bpmn_match import same_steps
from backend.eventlog.kpi import case_durations
from backend.eventlog.model import EventLog
from backend.simulation.unfold import unfold_phases

ACTIVITY_TAGS = frozenset(
    {
        "task",
        "userTask",
        "serviceTask",
        "scriptTask",
        "businessRuleTask",
        "manualTask",
        "sendTask",
        "receiveTask",
        "callActivity",
        "subProcess",
        "transaction",
        "adHocSubProcess",
    }
)
XOR_GATEWAYS = frozenset({"exclusiveGateway", "eventBasedGateway", "complexGateway"})
SILENT_EVENTS = frozenset(
    {"intermediateCatchEvent", "intermediateThrowEvent", "implicitThrowEvent"}
)

SOURCE = "source"
#: L'inizio del nome delle transizioni che scelgono un ramo esclusivo.
_CHOICE = "xor:"
SINK = "sink"

#: Oltre questo numero di rami un gateway inclusivo non si espande in sottoinsiemi
#: (2^n transizioni): si tratta come esclusivo e lo si segnala nel risultato.
MAX_INCLUSIVE_BRANCHES = 6
#: Tetto della ricerca di transizioni silenti, per traccia e per passo.
MAX_SEARCH_STATES = 4_000
MAX_SEARCH_DEPTH = 24
#: Oltre questi stati la strada piu' corta verso la fine non si cerca piu' provando ogni ordine.
_SHORTEST_STATES = 500
#: Quante scelte fra riquadri con lo stesso nome si provano, oltre alla prima, per una variante.
_MAX_PICKS = 60
#: Le varianti piu' frequenti che si riproducono; le altre si contano come escluse.
DEFAULT_MAX_VARIANTS = 20_000
#: Sotto questo numero di casi, da una parte o dall'altra, una durata tipica non si confronta.
MIN_COMPARED_CASES = 10


@dataclass(frozen=True, slots=True)
class ConformanceWarning:
    """Un avviso con un codice stabile: il testo lo scrive chi lo mostra, nella sua lingua.

    Codici: ``multiple_processes`` (``count``), ``boundary_without_host``,
    ``inclusive_as_exclusive``, ``silent_node`` (``element``, ``kind``),
    ``mapped_to_non_activity`` (``activities``), ``variants_truncated``
    (``kept``, ``dropped``).
    """

    code: str
    params: dict[str, str | int] = field(default_factory=dict)


class ConformanceModelError(ValueError):
    """Il BPMN non si puo' trasformare in una rete da riprodurre."""


Marking = Counter[str]
_Key = frozenset[tuple[str, int]]


@dataclass(frozen=True, slots=True)
class Transition:
    id: str
    #: L'elemento BPMN dell'attivita'; ``None`` per una transizione silente. Piu' riquadri con lo stesso nome
    #: hanno qui l'elemento abbinato al log: per il log sono la stessa attivita'.
    element_id: str | None
    consume: tuple[str, ...]
    produce: tuple[str, ...]


@dataclass(slots=True)
class PetriNet:
    transitions: list[Transition]
    initial: Counter[str]
    #: Il nome leggibile di ogni nodo BPMN, per il report.
    names: dict[str, str]
    #: Per ogni posto, l'elemento BPMN che aspetta il token.
    waiting_element: dict[str, str]
    warnings: list[ConformanceWarning] = field(default_factory=list)
    by_element: dict[str, list[Transition]] = field(default_factory=dict)
    silent_by_place: dict[str, list[Transition]] = field(default_factory=dict)
    silent_into: dict[str, list[Transition]] = field(default_factory=dict)
    _before: dict[tuple[str, ...], tuple[dict[str, int], frozenset[str]]] = field(default_factory=dict, repr=False)
    #: Le strade silenti gia' cercate: i casi di un log passano quasi sempre dagli stessi punti.
    paths: dict[tuple[_Key, str, frozenset[str]], list[Transition] | None] = field(
        default_factory=dict, repr=False
    )
    #: Per una marcatura gia' vista alla fine di un caso, la strada piu' corta fino alla fine del
    #: disegno e quella che ci porta tutti i token.
    ends: dict[_Key, list[Transition] | None] = field(default_factory=dict, repr=False)
    drains: dict[_Key, list[Transition] | None] = field(default_factory=dict, repr=False)
    #: Per ogni posto, le attivita' raggiungibili passando solo da transizioni
    #: silenti: dice quale ramo di uno split serve al resto della traccia.
    reachable_activities: dict[str, frozenset[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for transition in self.transitions:
            if transition.element_id is not None:
                self.by_element.setdefault(transition.element_id, []).append(transition)
                continue
            for place in set(transition.consume):
                self.silent_by_place.setdefault(place, []).append(transition)
            for place in set(transition.produce):
                self.silent_into.setdefault(place, []).append(transition)
        # A parita' di profondita' la BFS prova prima chi consuma di piu': un join
        # inclusivo con due rami arrivati scatta su entrambi, non su uno solo.
        for candidates in self.silent_by_place.values():
            candidates.sort(key=lambda item: -len(item.consume))
        consumers: dict[str, list[Transition]] = {}
        for transition in self.transitions:
            for place in set(transition.consume):
                consumers.setdefault(place, []).append(transition)
        for place in {p for t in self.transitions for p in (*t.consume, *t.produce)}:
            found: set[str] = set()
            seen = {place}
            stack = [place]
            while stack:
                for transition in consumers.get(stack.pop(), ()):
                    if transition.element_id is not None:
                        found.add(transition.element_id)
                        continue
                    for produced in transition.produce:
                        if produced not in seen:
                            seen.add(produced)
                            stack.append(produced)
            self.reachable_activities[place] = frozenset(found)

    def ranked(self, transitions: list[Transition], future: frozenset[str]) -> list[Transition]:
        """Prima i join piu' larghi, poi gli split che aprono solo rami utili.

        Un ramo e' utile se porta a un'attivita' che il resto della traccia
        esegue. Senza questa preferenza uno split inclusivo aprirebbe sempre
        tutti i rami, e quelli mai percorsi resterebbero come token rimanenti.
        """

        def key(transition: Transition) -> tuple[int, int, int]:
            useful = sum(1 for p in transition.produce if self.reachable_activities.get(p, frozenset()) & future)
            return (-len(transition.consume), -useful, len(transition.produce) - useful)

        return sorted(transitions, key=key) if len(transitions) > 1 else transitions

    @property
    def activities(self) -> list[str]:
        return sorted(self.by_element)

    def silent_before(self, places: tuple[str, ...]) -> tuple[dict[str, int], frozenset[str]]:
        """La strada silente verso ``places``: a quanti passi sta ogni posto, e quali transizioni la fanno."""
        if places not in self._before:
            steps = dict.fromkeys(places, 0)
            found: set[str] = set()
            pending = deque(places)
            while pending:
                place = pending.popleft()
                for transition in self.silent_into.get(place, ()):
                    found.add(transition.id)
                    for earlier in transition.consume:
                        if earlier not in steps:
                            steps[earlier] = steps[place] + 1
                            pending.append(earlier)
            self._before[places] = steps, frozenset(found)
        return self._before[places]

    def leads_to_end(self, place: str) -> bool:
        """Se un token in ``place`` arriva alla fine senza altre attivita'."""
        return _silent_path(self, Counter({place: 1}), lambda m: m[SINK] > 0) is not None


@dataclass(frozen=True, slots=True)
class ElementDeviation:
    element_id: str
    name: str
    #: Casi in cui l'attivita' e' stata eseguita senza essere abilitata.
    executed_out_of_order: int
    #: Casi finiti con il modello ancora in attesa di questo elemento.
    left_waiting: int
    #: Casi distinti con almeno una delle due deviazioni su questo elemento.
    cases_affected: int


@dataclass(frozen=True, slots=True)
class VariantConformance:
    activities: tuple[str, ...]
    cases: int
    fitness: float
    produced: int
    consumed: int
    missing: int
    remaining: int
    #: Elementi eseguiti senza essere abilitati, nell'ordine della traccia.
    out_of_order: tuple[str, ...]
    #: Elementi che il modello aspettava ancora a fine caso.
    waiting: tuple[str, ...]
    #: Attivita' del log senza elemento nel modello: saltate nel replay.
    unmodeled: tuple[str, ...]

    @property
    def fits_drawn_steps(self) -> bool:
        """I passi che il disegno ha sono nell'ordine giusto; di quelli che non ha non dice niente."""
        return self.missing == 0 and self.remaining == 0

    @property
    def fits(self) -> bool:
        return self.fits_drawn_steps and not self.unmodeled


@dataclass(frozen=True, slots=True)
class StepImpact:
    """Quanto durano i casi con un'attivita' fuori dal modello, rispetto agli altri.

    Solo casi arrivati alla fine del modello: uno ancora aperto o annullato ha una
    durata piu' corta per costruzione. E' un'associazione, non una causa.
    """

    activity: str
    cases_with: int
    cases_without: int
    #: Durate mediane in secondi.
    typical_with: float
    typical_without: float


@dataclass(frozen=True, slots=True)
class UnusedPath:
    """Un passaggio che il disegno permette e che nessun caso ha mai preso."""

    #: L'elemento appena eseguito; ``None`` all'inizio del caso.
    after_id: str | None
    after: str | None
    element_id: str
    name: str
    #: I casi arrivati in quel punto, che avrebbero potuto prenderlo.
    cases: int


@dataclass(frozen=True, slots=True)
class Precision:
    """Quanto di cio' che il disegno permette succede davvero (ETC precision).

    A ogni passo di ogni caso si guardano le attivita' che il disegno permetteva e
    quelle che, dopo lo stesso inizio, si sono viste davvero.
    """

    allowed: int
    unused: int
    unused_paths: tuple[UnusedPath, ...]

    @property
    def value(self) -> float:
        return 1 - self.unused / self.allowed


@dataclass(frozen=True, slots=True)
class ConformanceResult:
    fitness: float
    #: ``None`` se nessun caso comincia come vuole il disegno: non c'e' niente da misurare.
    precision: Precision | None
    cases: int
    fitting_cases: int
    #: Casi fuori dal disegno solo perche' contengono attivita' che lui non riporta: per un disegno semplificato
    #: e' l'effetto della semplificazione, non un errore di chi lavora.
    only_unmodeled_cases: int
    #: Eventi dei casi replicati, e quanti sono di attivita' senza elemento: ``fitness`` li salta.
    events: int
    unmodeled_events: int
    variants: tuple[VariantConformance, ...]
    deviations: tuple[ElementDeviation, ...]
    #: Attivita' del log senza elemento nel modello, con il numero di casi.
    unmodeled_activities: dict[str, int]
    #: Le stesse attivita', dove i casi conclusi bastano per confrontare le durate.
    step_impacts: tuple[StepImpact, ...]
    #: Attivita' del modello che nessun caso replicato ha eseguito.
    unobserved_elements: tuple[str, ...]
    excluded_variants: int
    excluded_cases: int
    warnings: tuple[ConformanceWarning, ...]

    @property
    def fitting_share(self) -> float:
        return self.fitting_cases / self.cases if self.cases else 0.0


# ---------------------------------------------------------------------------
# BPMN -> rete di Petri
# ---------------------------------------------------------------------------


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


@dataclass(slots=True)
class _ProcessGraph:
    nodes: dict[str, Element]
    incoming: dict[str, list[str]]
    outgoing: dict[str, list[str]]
    flow_target: dict[str, str]


def _processes(root: Element) -> list[_ProcessGraph]:
    graphs: list[_ProcessGraph] = []
    for process in list(root.iter()):
        if _local(process.tag) != "process":
            continue
        # Un caso passa per i passi, non per le fasi che li raccolgono sulla vista d'insieme.
        unfold_phases(process)
        nodes: dict[str, Element] = {}
        flows: list[tuple[str, str, str]] = []
        for child in process:
            tag = _local(child.tag)
            node_id = child.attrib.get("id")
            if not node_id:
                continue
            if tag == "sequenceFlow":
                source = child.attrib.get("sourceRef") or ""
                target = child.attrib.get("targetRef") or ""
                if source and target:
                    flows.append((node_id, source, target))
            elif tag in ACTIVITY_TAGS or tag.endswith("Gateway") or tag.endswith("Event"):
                nodes[node_id] = child
        graph = _ProcessGraph(nodes, {}, {}, {})
        for flow_id, source, target in flows:
            if source in nodes and target in nodes:
                graph.outgoing.setdefault(source, []).append(flow_id)
                graph.incoming.setdefault(target, []).append(flow_id)
                graph.flow_target[flow_id] = target
        if nodes:
            graphs.append(graph)
    return graphs


def drawn_flow(bpmn_xml: str) -> tuple[frozenset[tuple[str, str]], Counter[tuple[str, str]]]:
    """Il percorso di un disegno: i suoi elementi, e quale segue quale. Non i nomi, le posizioni, ne' che tipo di attivita' e'."""
    graphs = _processes(ElementTree.fromstring(bpmn_xml.encode("utf-8")))
    return (
        frozenset((node, "" if (tag := _local(element.tag)) in ACTIVITY_TAGS else tag) for graph in graphs for node, element in graph.nodes.items()),
        Counter((source, graph.flow_target[flow]) for graph in graphs for source, flows in graph.outgoing.items() for flow in flows),
    )


def _subsets(items: list[str]) -> list[tuple[str, ...]]:
    return [
        subset
        for size in range(len(items), 0, -1)
        for subset in combinations(items, size)
    ]


def repeated_steps(bpmn_xml: str, matched: Collection[str]) -> dict[str, str]:
    """``same_steps`` sulle attivita' del disegno."""
    return same_steps(step_names(bpmn_xml), matched)


def step_names(bpmn_xml: str) -> dict[str, str]:
    """Il nome di ogni attivita' del disegno; vuoto se non ne ha."""
    activities = (element for element in ElementTree.fromstring(bpmn_xml.encode("utf-8")).iter() if _local(element.tag) in ACTIVITY_TAGS)
    return {element.attrib["id"]: element.attrib.get("name") or "" for element in activities}


def build_petri_net(bpmn_xml: str, *, relevant_elements: Iterable[str] = ()) -> PetriNet:
    """La rete di Petri del BPMN.

    Con piu' processi (una collaborazione) si riproduce solo quello che contiene
    piu' elementi di ``relevant_elements`` - le attivita' abbinate al log - o,
    senza abbinamenti, quello con piu' attivita'. Un caso del log vive in un
    processo solo.

    Raises:
        ConformanceModelError: XML non leggibile o nessun processo con nodi.
    """
    try:
        root = ElementTree.fromstring(bpmn_xml.encode("utf-8"))
    except ElementTree.ParseError as exc:
        raise ConformanceModelError(f"BPMN non leggibile: {exc}") from exc
    graphs = _processes(root)
    if not graphs:
        raise ConformanceModelError("Il BPMN non contiene un processo con nodi.")

    relevant = set(relevant_elements)

    def score(graph: _ProcessGraph) -> tuple[int, int]:
        activities = [n for n, el in graph.nodes.items() if _local(el.tag) in ACTIVITY_TAGS]
        return (len(relevant.intersection(activities)), len(activities))

    graph = max(graphs, key=score)
    warnings: list[ConformanceWarning] = []
    if len(graphs) > 1:
        warnings.append(ConformanceWarning("multiple_processes", {"count": len(graphs)}))

    transitions: list[Transition] = []
    names: dict[str, str] = {}
    waiting: dict[str, str] = {}

    def flow_place(flow_id: str) -> str:
        place = f"flow:{flow_id}"
        waiting[place] = graph.flow_target[flow_id]
        return place

    def silent(tid: str, consume: Iterable[str], produce: Iterable[str]) -> None:
        transitions.append(Transition(tid, None, tuple(consume), tuple(produce)))

    def merged_input(node_id: str, kind: str) -> str:
        """Il posto da cui il nodo consuma: i flussi in ingresso si fondono (XOR)."""
        incoming = graph.incoming.get(node_id, [])
        if not incoming:
            return SOURCE
        if len(incoming) == 1:
            return flow_place(incoming[0])
        place = f"{kind}:{node_id}"
        waiting[place] = node_id
        for flow_id in incoming:
            silent(f"merge:{node_id}:{flow_id}", [flow_place(flow_id)], [place])
        return place

    def outputs(node_id: str) -> list[str]:
        out = [flow_place(f) for f in graph.outgoing.get(node_id, [])]
        return out or [SINK]

    input_place: dict[str, str] = {}
    same = same_steps({n: el.attrib.get("name") or "" for n, el in graph.nodes.items() if _local(el.tag) in ACTIVITY_TAGS}, relevant)
    for node_id, element in graph.nodes.items():
        tag = _local(element.tag)
        names[node_id] = (element.attrib.get("name") or "").strip() or node_id
        if tag in ACTIVITY_TAGS:
            place = merged_input(node_id, "in")
            input_place[node_id] = place
            transitions.append(Transition(f"act:{node_id}", same.get(node_id, node_id), (place,), tuple(outputs(node_id))))

    for node_id, element in graph.nodes.items():
        tag = _local(element.tag)
        if tag in ACTIVITY_TAGS:
            continue
        incoming = graph.incoming.get(node_id, [])
        out = outputs(node_id)
        if tag == "boundaryEvent":
            attached = element.attrib.get("attachedToRef") or ""
            if attached not in input_place:
                warnings.append(ConformanceWarning("boundary_without_host", {"element": names[node_id]}))
                continue
            host = input_place[attached]
            interrupting = (element.attrib.get("cancelActivity") or "true").lower() != "false"
            produce = out if interrupting else [host, *out]
            silent(f"boundary:{node_id}", [host], produce)
        elif tag == "parallelGateway":
            consume = [flow_place(f) for f in incoming] or [SOURCE]
            silent(f"and:{node_id}", consume, out)
        elif tag == "inclusiveGateway":
            ins = [flow_place(f) for f in incoming] or [SOURCE]
            if len(ins) > MAX_INCLUSIVE_BRANCHES or len(out) > MAX_INCLUSIVE_BRANCHES:
                warnings.append(
                    ConformanceWarning(
                        "inclusive_as_exclusive", {"element": names[node_id], "branches": MAX_INCLUSIVE_BRANCHES}
                    )
                )
                hub = merged_input(node_id, "or")
                for index, place in enumerate(out):
                    silent(f"or:{node_id}:{index}", [hub], [place])
                continue
            hub = f"or:{node_id}"
            waiting[hub] = node_id
            for index, subset in enumerate(_subsets(ins)):
                silent(f"or-join:{node_id}:{index}", subset, [hub])
            for index, subset in enumerate(_subsets(out)):
                silent(f"or-split:{node_id}:{index}", [hub], subset)
        else:
            # Gateway esclusivi/event-based/complessi, eventi di inizio, fine e
            # intermedi: consumano un token da un ingresso qualunque.
            hub = merged_input(node_id, "xor")
            if tag in XOR_GATEWAYS and len(out) > 1:
                for index, place in enumerate(out):
                    silent(f"{_CHOICE}{node_id}:{index}", [hub], [place])
            else:
                if tag not in XOR_GATEWAYS and tag not in SILENT_EVENTS and tag not in {
                    "startEvent",
                    "endEvent",
                }:
                    warnings.append(ConformanceWarning("silent_node", {"element": names[node_id], "kind": tag}))
                silent(f"pass:{node_id}", [hub], out)

    if not any(t.element_id for t in transitions):
        raise ConformanceModelError("Il processo non contiene attivita' da confrontare con il log.")
    return PetriNet(transitions, Counter({SOURCE: 1}), names, waiting, warnings)


# ---------------------------------------------------------------------------
# Replay
# ---------------------------------------------------------------------------



def _enabled(transition: Transition, marking: Marking) -> bool:
    if len(transition.consume) == 1:
        return marking[transition.consume[0]] > 0
    need = Counter(transition.consume)
    return all(marking[place] >= count for place, count in need.items())


def _fire(transition: Transition, marking: Marking) -> None:
    for place in transition.consume:
        marking[place] -= 1
        if not marking[place]:
            del marking[place]
    for place in transition.produce:
        marking[place] += 1


def _key(marking: Marking) -> _Key:
    # Chi toglie l'ultimo token toglie anche il posto (``_fire``): non ci sono zeri da saltare.
    return frozenset(marking.items())


def _silent_path(
    net: PetriNet,
    marking: Marking,
    goal: Callable[[Marking], bool],
    future: frozenset[str] = frozenset(),
    only: frozenset[str] | None = None,
    settling: bool = False,
    states: int = MAX_SEARCH_STATES,
) -> list[Transition] | None:
    """La sequenza piu' corta di transizioni silenti che porta a ``goal``.

    ``settling``: tutti i token devono andare il piu' avanti possibile. Allora uno che ha
    una strada sola la prende subito, senza provare in quale ordine rispetto agli altri:
    con dieci rami in parallelo gli ordini sarebbero milioni, e l'esito lo stesso.
    """
    if goal(marking):
        return []
    start = Counter(marking)
    seen = {_key(start)}
    queue: deque[tuple[Marking, list[Transition]]] = deque([(start, [])])
    while queue and len(seen) < states:
        current, path = queue.popleft()
        forced = _only_way(net, current, only) if settling else None
        if forced is None and len(path) >= MAX_SEARCH_DEPTH:
            continue
        candidates = {forced.id: forced} if forced else {
            transition.id: transition
            for place in current
            for transition in net.silent_by_place.get(place, ())
            if (only is None or transition.id in only) and _enabled(transition, current)
        }
        for transition in net.ranked(list(candidates.values()), future):
                following = Counter(current)
                _fire(transition, following)
                key = _key(following)
                if key in seen:
                    continue
                seen.add(key)
                step = [*path, transition]
                if goal(following):
                    return step
                queue.append((following, step))
    return None


def _only_way(net: PetriNet, marking: Marking, only: frozenset[str] | None) -> Transition | None:
    """Una transizione pronta che non toglie scelte a nessuno: i suoi posti non hanno altre uscite."""
    for place in marking:
        ways = [t for t in net.silent_by_place.get(place, ()) if only is None or t.id in only]
        if len(ways) == 1 and len(ways[0].produce) == 1 and _enabled(ways[0], marking) and all(
            sum(1 for t in net.silent_by_place.get(other, ()) if only is None or t.id in only) == 1
            for other in ways[0].consume
        ):
            return ways[0]
    return None


@dataclass(slots=True)
class _Tally:
    produced: int = 0
    consumed: int = 0
    missing: int = 0
    #: I rami presi alle decisioni esclusive, in ordine.
    choices: list[Transition] = field(default_factory=list)

    def fire(self, transition: Transition, marking: Marking) -> None:
        if transition.id.startswith(_CHOICE):
            self.choices.append(transition)
        self.consumed += len(transition.consume)
        self.produced += len(transition.produce)
        _fire(transition, marking)


def _path_to(
    net: PetriNet, marking: Marking, wanted: Transition, future: frozenset[str] = frozenset()
) -> list[Transition] | None:
    """Le transizioni silenti che portano a poter fare ``wanted``."""
    key = (_key(marking), wanted.id, future)
    if key not in net.paths:
        # La strada piu' corta non passa mai da transizioni che non portano al passo: si saltano.
        _, before = net.silent_before(wanted.consume)
        net.paths[key] = _silent_path(net, marking, lambda reached: _enabled(wanted, reached), future, only=before)
    return net.paths[key]


def _ways(
    net: PetriNet, marking: Marking, element: str, future: frozenset[str] = frozenset()
) -> list[tuple[Transition, list[Transition]]]:
    """Come si puo' fare ``element`` da qui: una strada per ognuno dei suoi riquadri che ci arriva."""
    paths = [
        (transition, [] if _enabled(transition, marking) else _path_to(net, marking, transition, future))
        for transition in net.by_element[element]
    ]
    return [(transition, path) for transition, path in paths if path is not None]


def _take(way: tuple[Transition, list[Transition]], marking: Marking, tally: _Tally) -> None:
    transition, path = way
    for silent in path:
        tally.fire(silent, marking)
    tally.fire(transition, marking)


def _force(net: PetriNet, marking: Marking, tally: _Tally, element: str) -> None:
    """Esegue un passo che il modello non consentiva: i token mancanti si aggiungono."""
    chosen = net.by_element[element][0]
    _join_done_branches(net, marking, tally, chosen.consume)
    for place, count in Counter(chosen.consume).items():
        lacking = count - marking[place]
        if lacking > 0:
            tally.missing += lacking
            marking[place] += lacking
    tally.fire(chosen, marking)


def replay_trace(net: PetriNet, elements: list[str]) -> tuple[_Tally, list[str], Marking]:
    """Riproduce una sequenza di ``element_id``. Restituisce conteggi, elementi
    eseguiti fuori ordine e la marcatura finale (prima del consumo della fine).

    Se un'attivita' sta in piu' riquadri e se ne puo' fare piu' di uno, si provano le scelte e vale la migliore.
    """
    best = _replayed(net, elements, ())
    pending = _other_picks((), best.options)
    for _ in range(_MAX_PICKS):
        if not best.wrong or not pending:
            break
        picks = pending.pop()
        found = _replayed(net, elements, picks)
        pending += _other_picks(picks, found.options)
        if found.wrong < best.wrong:
            best = found
    return best.tally, best.out_of_order, best.marking


@dataclass(slots=True)
class _Replayed:
    tally: _Tally
    out_of_order: list[str]
    marking: Marking
    #: Quanti riquadri si potevano fare, ogni volta che erano piu' di uno.
    options: list[int]

    @property
    def wrong(self) -> int:
        left = sum(count for place, count in self.marking.items() if place != SINK)
        return self.tally.missing + left + (not self.marking[SINK])


def _replayed(net: PetriNet, elements: list[str], picks: tuple[int, ...]) -> _Replayed:
    """Una riproduzione. ``picks``: quale riquadro prendere alle prime scelte; poi sempre il primo."""
    marking: Marking = Counter(net.initial)
    run = _Replayed(_Tally(produced=sum(net.initial.values())), [], marking, [])
    for index, element in enumerate(elements):
        ways = _ways(net, marking, element, frozenset(elements[index:]))
        pick = 0
        if len(ways) > 1:
            pick = picks[len(run.options)] if len(run.options) < len(picks) else 0
            run.options.append(len(ways))
        if ways:
            _take(ways[pick], marking, run.tally)
        else:
            _force(net, marking, run.tally, element)
            run.out_of_order.append(element)
    _finish(net, marking, run.tally)
    return run


def _other_picks(picks: tuple[int, ...], options: list[int]) -> list[tuple[int, ...]]:
    return [
        (*picks, *(0,) * (at - len(picks)), other)
        for at in range(len(picks), len(options)) for other in range(1, options[at])
    ]


def _shortest_end(net: PetriNet, marking: Marking, before: frozenset[str]) -> list[Transition] | None:
    """La strada piu' corta per far arrivare un token alla fine, lasciando fermi gli altri."""
    def ended(current: Marking) -> bool:
        return current[SINK] > 0

    key = _key(marking)
    if key not in net.ends:
        path = _silent_path(net, marking, ended, only=before, settling=True)
        if path is not None:
            # Con molti rami gli ordini possibili sono troppi: allora vale la strada trovata, senza le deviazioni.
            path = _silent_path(net, marking, ended, only=before, states=_SHORTEST_STATES) or _needed(path)
        net.ends[key] = path
    return net.ends[key]


def _needed(path: list[Transition]) -> list[Transition]:
    """Di una strada che arriva alla fine, solo le transizioni che servono ad arrivarci."""
    wanted: Counter[str] = Counter({SINK: 1})
    kept: list[Transition] = []
    for transition in reversed(path):
        used = [place for place in transition.produce if wanted[place] > 0]
        if used:
            wanted.subtract(used)
            wanted.update(transition.consume)
            kept.append(transition)
    return kept[::-1]


def _finish(net: PetriNet, marking: Marking, tally: _Tally) -> None:
    """Porta alla fine i token che ci arrivano senza altre attivita'.

    Un disegno puo' finire in piu' punti insieme, e allora arrivano alla fine piu'
    token, tutti regolari. Se pero' il replay ha dovuto aggiungere token (un passo
    rifatto), altrettanti ne avanzano: quelli il disegno non li ha mai previsti, e
    si fermano dove sono.
    """
    def drained(m: Marking) -> bool:
        return m[SINK] > 0 and all(p == SINK for p, c in m.items() if c)

    _, before = net.silent_before((SINK,))
    key = _key(marking)
    if key not in net.drains:
        net.drains[key] = _silent_path(net, marking, drained, only=before, settling=True)
    path = net.drains[key]
    if path is not None and tally.missing:
        after = Counter(marking)
        for transition in path:
            _fire(transition, after)
        if after[SINK] - 1 <= tally.missing:
            path = None
    if path is None:
        path = _shortest_end(net, marking, before)
    for transition in path or ():
        tally.fire(transition, marking)
    if not marking[SINK]:
        _join_done_branches(net, marking, tally, (SINK,))


def _join_done_branches(net: PetriNet, marking: Marking, tally: _Tally, towards: Iterable[str]) -> None:
    """Porta i token piu' vicino possibile a ``towards``, ricongiungendo i rami paralleli gia' conclusi.

    Se la strada si ferma perche' un ramo manca, resta in attesa solo quel ramo, non
    anche quelli finiti.
    """
    steps, before = net.silent_before(tuple(towards))
    farthest = len(steps) + 1

    def left(m: Marking) -> tuple[int, int]:
        return m.total(), sum(steps.get(place, farthest) * count for place, count in m.items())

    best = left(marking)

    def look(m: Marking) -> bool:
        nonlocal best
        best = min(best, left(m))
        return False

    _silent_path(net, marking, look, only=before, settling=True)
    for transition in _silent_path(net, marking, lambda m: left(m) <= best, only=before, settling=True) or ():
        tally.fire(transition, marking)


def _allowed_next(net: PetriNet, marking: Marking) -> frozenset[str]:
    """Le attivita' che il modello permette da qui, passando solo da transizioni silenti."""
    near = {element for place in marking for element in net.reachable_activities.get(place, ())}
    return frozenset(element for element in near if _ways(net, marking, element))


@dataclass(slots=True)
class _Prefix:
    """Un inizio comune a piu' casi: quanti vanno avanti, e con quale attivita'."""

    continuing: int = 0
    then: dict[str, _Prefix] = field(default_factory=dict)


def measure_precision(net: PetriNet, traces: Iterable[tuple[tuple[str, ...], int]]) -> Precision | None:
    """ETC precision (Munoz-Gama e Carmona, 2010) sui prefissi delle tracce, con lo stesso replay della fitness.

    Un prefisso conta per i casi che lo proseguono, e solo se il modello lo consente:
    fuori dal modello non si puo' dire che cosa fosse permesso.
    """
    root = _Prefix()
    for elements, cases in traces:
        node = root
        for element in elements:
            node.continuing += cases
            node = node.then.setdefault(element, _Prefix())

    allowed = unused = 0
    seen: set[tuple[str | None, str]] = set()
    missed: Counter[tuple[str | None, str]] = Counter()
    options: dict[_Key, frozenset[str]] = {}
    # Dopo un'attivita' che sta in piu' riquadri il disegno puo' trovarsi in piu' punti: si tengono tutti.
    pending: list[tuple[_Prefix, str | None, list[Marking]]] = [(root, None, [Counter(net.initial)])]
    while pending:
        node, last, markings = pending.pop()
        if not node.then:
            continue
        for marking in markings:
            if (key := _key(marking)) not in options:
                options[key] = _allowed_next(net, marking)
        possible = frozenset[str]().union(*(options[_key(marking)] for marking in markings))
        never = possible - node.then.keys()
        allowed += node.continuing * len(possible)
        unused += node.continuing * len(never)
        for element in never:
            missed[last, element] += node.continuing
        for element, following in node.then.items():
            seen.add((last, element))
            future = frozenset({element, *_beyond(following)})
            reached: dict[_Key, Marking] = {}
            for marking in markings:
                for way in _ways(net, marking, element, future):
                    after = Counter(marking)
                    _take(way, after, _Tally())
                    reached.setdefault(_key(after), after)
            if reached:
                pending.append((following, element, list(reached.values())))
    if not allowed:
        return None
    return Precision(allowed, unused, tuple(
        UnusedPath(last, net.names.get(last, last) if last else None, element, net.names.get(element, element), cases)
        for (last, element), cases in sorted(missed.items(), key=lambda item: (-item[1], str(item[0])))
        if (last, element) not in seen
    ))


def _beyond(prefix: _Prefix) -> set[str]:
    """Tutte le attivita' che si vedono dopo un prefisso."""
    found: set[str] = set()
    pending = [prefix]
    while pending:
        for element, following in pending.pop().then.items():
            found.add(element)
            pending.append(following)
    return found


def _fitness(produced: int, consumed: int, missing: int, remaining: int) -> float:
    if not produced or not consumed:
        return 0.0
    value = 0.5 * (1 - missing / consumed) + 0.5 * (1 - remaining / produced)
    return max(0.0, min(1.0, value))


def _step_impacts(
    log: EventLog, activities: Iterable[str], finished: set[tuple[str, ...]]
) -> tuple[StepImpact, ...]:
    durations = case_durations(log)
    concluded = sorted(
        (
            (durations[case_id], {step for way in ways for step in way})
            for case_id, ways in log.paths().items()
            if all(way in finished for way in ways)
        ),
        key=lambda case: case[0],
    )
    ordered = [duration for duration, _ in concluded]
    # Per ogni attivita' le posizioni dei suoi casi: una sola lettura, anche con migliaia di nomi.
    positions: dict[str, list[int]] = {}
    for position, (_, steps) in enumerate(concluded):
        for step in steps:
            positions.setdefault(step, []).append(position)
    impacts: list[StepImpact] = []
    for activity in activities:
        having = positions.get(activity, [])
        lacking = len(ordered) - len(having)
        if min(len(having), lacking) >= MIN_COMPARED_CASES:
            typical_with = median(ordered[position] for position in having)
            impacts.append(
                StepImpact(activity, len(having), lacking, typical_with, _median_without(ordered, having))
            )
    return tuple(impacts)


def _median_without(ordered: list[float], excluded: list[int]) -> float:
    """La mediana di ``ordered`` senza le posizioni ``excluded``; tutte e due le liste sono crescenti."""
    kept = len(ordered) - len(excluded)

    def nth(index: int) -> float:
        for position in excluded:
            if position > index:
                break
            index += 1
        return ordered[index]

    return (nth((kept - 1) // 2) + nth(kept // 2)) / 2


def replay_variant(
    net: PetriNet, mapping: Mapping[str, str | None], activities: tuple[str, ...], cases: int
) -> tuple[VariantConformance, tuple[str, ...], bool]:
    """Una variante sulla rete: i suoi conteggi, gli elementi riprodotti e se e' arrivata alla fine."""
    elements: list[str] = []
    unmodeled: list[str] = []
    for activity in activities:
        element = mapping.get(activity)
        if element and element in net.by_element:
            elements.append(element)
        elif activity not in unmodeled:
            unmodeled.append(activity)
    tally, out_of_order, final = replay_trace(net, elements)
    # Alla fine arriva un token per ogni punto in cui il disegno finisce; quelli in
    # piu' vengono da un passo rifatto e non sono previsti: restano.
    surplus = min(tally.missing, max(final[SINK] - 1, 0))
    consumed = tally.consumed + max(final[SINK] - surplus, 1)
    missing = tally.missing + (0 if final[SINK] else 1)
    remaining_places = [p for p, c in final.items() if c and p != SINK for _ in range(c)]
    remaining = len(remaining_places) + surplus
    # Un token che puo' ancora arrivare alla fine da solo non aspetta nessuna attivita'.
    waiting = tuple(dict.fromkeys(
        net.waiting_element.get(p, p) for p in remaining_places if not (final[SINK] and net.leads_to_end(p))
    ))
    variant = VariantConformance(
        activities=activities,
        cases=cases,
        fitness=_fitness(tally.produced, consumed, missing, remaining),
        produced=tally.produced,
        consumed=consumed,
        missing=missing,
        remaining=remaining,
        out_of_order=tuple(out_of_order),
        waiting=waiting,
        unmodeled=tuple(unmodeled),
    )
    return variant, tuple(elements), final[SINK] > 0


def check_conformance(
    log: EventLog,
    bpmn_xml: str,
    mapping: Mapping[str, str | None],
    *,
    max_variants: int = DEFAULT_MAX_VARIANTS,
) -> ConformanceResult:
    """Confronta i casi del log con il comportamento consentito dal BPMN.

    Args:
        log: L'event log canonico.
        bpmn_xml: Il modello.
        mapping: Attivita' del log -> ``element_id`` del BPMN, quella confermata
            dal consulente (``bpmn_match``). Un'attivita' assente o a ``None`` e'
            fuori modello: si conta e si salta nel replay.
        max_variants: Le varianti piu' frequenti da riprodurre.

    Raises:
        ConformanceModelError: Se il BPMN non si puo' riprodurre.
    """
    net = build_petri_net(bpmn_xml, relevant_elements=(v for v in mapping.values() if v))
    known = set(net.by_element)

    # I casi per insieme di strade: una sola, se il log non dice di quale documento e' ogni evento.
    ways_of = {case: tuple(sorted(set(ways))) for case, ways in log.paths().items()}
    grouped = Counter(ways_of.values())
    variants: Counter[tuple[str, ...]] = Counter()
    for ways, cases in grouped.items():
        variants.update(dict.fromkeys(ways, cases))
    ordered = variants.most_common()
    kept, dropped = ordered[:max_variants], ordered[max_variants:]

    results: list[VariantConformance] = []
    unmodeled_cases: Counter[str] = Counter()
    out_of_order_cases: Counter[str] = Counter()
    waiting_cases: Counter[str] = Counter()
    affected_cases: Counter[str] = Counter()
    observed: set[str] = set()
    replayed: Counter[tuple[str, ...]] = Counter()
    finished: set[tuple[str, ...]] = set()
    totals = [0, 0, 0, 0]
    fitting = only_unmodeled = 0
    warnings = list(net.warnings)
    off_process = sorted(activity for activity, element in mapping.items() if element and element not in known)
    if off_process:
        warnings.append(ConformanceWarning("mapped_to_non_activity", {"activities": ", ".join(off_process)}))

    by_path: dict[tuple[str, ...], VariantConformance] = {}
    for activities, cases in kept:
        variant, elements, ended = replay_variant(net, mapping, activities, cases)
        by_path[activities] = variant
        observed.update(elements)
        replayed[elements] += cases
        if ended:
            finished.add(activities)
        results.append(variant)
        for index, value in enumerate((variant.produced, variant.consumed, variant.missing, variant.remaining)):
            totals[index] += value * cases

    excluded = 0
    for ways, cases in grouped.items():
        if not all(way in by_path for way in ways):
            excluded += cases
            continue
        replays = [by_path[way] for way in ways]
        # ``dict.fromkeys`` e non un insieme: a pari conteggio l'ordine resta sempre lo stesso.
        out_of_order = dict.fromkeys((element for variant in replays for element in variant.out_of_order), cases)
        waiting = dict.fromkeys((element for variant in replays for element in variant.waiting), cases)
        unmodeled_cases.update(dict.fromkeys((name for variant in replays for name in variant.unmodeled), cases))
        out_of_order_cases.update(out_of_order)
        waiting_cases.update(waiting)
        affected_cases.update(out_of_order | waiting)
        if all(variant.fits for variant in replays):
            fitting += cases
        elif all(variant.fits_drawn_steps for variant in replays):
            only_unmodeled += cases

    # Dagli eventi e non dalle strade: con i percorsi distinti un evento comune sta in piu' di una.
    left_out = {case for case, ways in ways_of.items() if not all(way in by_path for way in ways)} if excluded else ()
    happened = Counter(event.activity for event in log.events if event.case_id not in left_out)

    deviations = tuple(
        sorted(
            (
                ElementDeviation(
                    element_id=element,
                    name=net.names.get(element, element),
                    executed_out_of_order=out_of_order_cases[element],
                    left_waiting=waiting_cases[element],
                    cases_affected=affected_cases[element],
                )
                for element in affected_cases
            ),
            key=lambda d: (-d.cases_affected, d.name),
        )
    )
    replayed_cases = grouped.total() - excluded
    if dropped:
        warnings.append(ConformanceWarning("variants_truncated", {"kept": len(kept), "dropped": len(dropped)}))
    return ConformanceResult(
        fitness=_fitness(*totals),
        precision=measure_precision(net, replayed.items()),
        cases=replayed_cases,
        fitting_cases=fitting,
        only_unmodeled_cases=only_unmodeled,
        events=happened.total(),
        unmodeled_events=sum(happened[activity] for activity in unmodeled_cases),
        variants=tuple(results),
        deviations=deviations,
        unmodeled_activities=dict(unmodeled_cases.most_common()),
        step_impacts=_step_impacts(log, [name for name, _ in unmodeled_cases.most_common()], finished),
        unobserved_elements=tuple(sorted(known - observed)),
        excluded_variants=len(dropped),
        excluded_cases=excluded,
        warnings=tuple(warnings),
    )


@dataclass(frozen=True, slots=True)
class BranchChoices:
    #: Decisione -> ramo (sequence flow) -> quante volte e' stato preso. Un ramo mai preso vale zero.
    taken: dict[str, dict[str, int]]
    cases: int
    fitting_cases: int

    @property
    def fitting_share(self) -> float:
        return self.fitting_cases / self.cases if self.cases else 0.0


def branch_choices(
    log: EventLog, bpmn_xml: str, mapping: Mapping[str, str | None], *, max_variants: int = DEFAULT_MAX_VARIANTS
) -> BranchChoices:
    """Quante volte i casi che seguono il disegno prendono ogni ramo di una decisione esclusiva.

    Con piu' documenti per caso si contano le loro strade: una decisione presa su ogni fattura conta per ogni
    fattura, e una presa sull'ordine pesa quanto le sue fatture.

    Raises:
        ConformanceModelError: Se il BPMN non si puo' riprodurre.
    """
    net = build_petri_net(bpmn_xml, relevant_elements=(v for v in mapping.values() if v))
    known = set(net.by_element)
    traces: Counter[tuple[str, ...]] = Counter()
    for ways in log.paths().values():
        for way in ways:
            matched = (mapping.get(activity) for activity in way)
            traces[tuple(e for e in matched if e and e in known)] += 1

    taken: dict[str, dict[str, int]] = {}
    for transition in net.transitions:
        if transition.id.startswith(_CHOICE):
            gateway, flow = _choice(transition)
            taken.setdefault(gateway, {})[flow] = 0
    fitting = 0
    for elements, cases in traces.most_common(max_variants):
        tally, _, final = replay_trace(net, list(elements))
        if not elements or tally.missing or not final[SINK] or any(c for p, c in final.items() if p != SINK):
            continue
        fitting += cases
        for transition in tally.choices:
            gateway, flow = _choice(transition)
            taken[gateway][flow] += cases
    return BranchChoices({g: flows for g, flows in taken.items() if any(flows.values())}, sum(traces.values()), fitting)


def _choice(transition: Transition) -> tuple[str, str]:
    """La decisione e il ramo di una transizione esclusiva."""
    gateway = transition.id.removeprefix(_CHOICE).rsplit(":", 1)[0]
    return gateway, transition.produce[0].removeprefix("flow:")
