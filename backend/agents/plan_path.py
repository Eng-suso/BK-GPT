"""Il percorso unico: il modello lo scrive, il runtime lo verifica.

Ogni voce racconta il suo pezzo con parole e tagli suoi. Ricucire i pezzi con
delle regole vale solo per i racconti gia' visti; capire che "aspetto l'email" e
"il responsabile approva" sono lo stesso momento e' giudizio, e lo da' il
modello, che legge tutte le voci insieme. Il runtime non si fida: controlla che
ogni passaggio raccontato ci sia, che ogni freccia venga da una voce o da una
frase che la sostiene, che ogni esito abbia una strada sola e che nessuna strada
si interrompa. Cio' che non torna si richiede, punto per punto.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from copy import copy
from dataclasses import dataclass, field, replace
from itertools import combinations
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field

from backend.agents.plan_coherence import RESUMES
from backend.process_understanding import ProcessEvent, ProcessFlowEdge, ProcessUnknown, UnifiedElement

if TYPE_CHECKING:
    from backend.agents.verdicts import VerdictMemory

logger = logging.getLogger(__name__)

PlanData = dict[str, Any]
NODE_FIELDS = {"step": "steps", "event": "events", "decision": "decisions"}
# Dopo la prima risposta, quante volte si chiede di correggere i punti che non tornano.
MAX_CORRECTIONS = 2
# Quanto testo delle fonti legge il modello. Oltre, restano le citazioni degli elementi.
MAX_SOURCE_CHARS = 60_000
# Una frase che sostiene una freccia: meno parole di cosi' si trovano dappertutto.
MIN_QUOTE_WORDS = 3


# --- il contratto -----------------------------------------------------------


class SameElement(BaseModel):
    """Elementi raccontati da voci diverse che sono lo stesso elemento."""

    kind: Literal["actor", "step", "event", "decision"]
    ids: list[str] = Field(description="Gli id degli elementi uguali, almeno due, tutti dello stesso tipo.")
    reason: str = Field(description="Perche' sono la stessa cosa, in una frase.")


class OutcomeNames(BaseModel):
    """Un esito di una decisione raccontata da piu' voci."""

    label: str = Field(description="Il nome dell'esito nel percorso unico.")
    told_as: list[str] = Field(description="I nomi che le voci gli danno, copiati dagli esiti degli elementi.")


class DecisionOutcomes(BaseModel):
    decision_id: str
    outcomes: list[OutcomeNames]


class LeftOut(BaseModel):
    """Un evento che nel percorso unico non serve piu'."""

    event_id: str
    reason: str


class NewEvent(BaseModel):
    """Un inizio o una fine che una voce dice e che nessun elemento porta."""

    id: str = Field(description="Un id nuovo.")
    type: Literal["start", "end"]
    label: str = Field(description="Cosa succede, in parole dell'azienda: \"Richiesta respinta e chiusa\".")
    quote: str = Field(description="La frase, copiata alla lettera da un'intervista, che lo dice.")


class PathArrow(BaseModel):
    from_id: str
    to_id: str
    outcome: str | None = Field(default=None, description="Solo se parte da una decisione: il nome dell'esito.")
    quote: str | None = Field(
        default=None,
        description="Solo se nessuna voce ha questa freccia: la frase, copiata alla lettera da un'intervista, che la sostiene.",
    )


class NotFollowed(BaseModel):
    """Una freccia di una voce che il percorso unico non segue."""

    from_id: str
    to_id: str
    why: Literal["new_case", "misread"] = Field(
        description="new_case: chi viene respinto ricomincia con una richiesta nuova. misread: la lettura ha sbagliato la freccia."
    )
    quote: str = Field(description="La frase, copiata alla lettera da un'intervista, che lo dice.")


class UnifiedPath(BaseModel):
    """Il processo intero, raccontato una volta sola."""

    same: list[SameElement] = Field(default_factory=list)
    outcomes: list[DecisionOutcomes] = Field(default_factory=list)
    left_out: list[LeftOut] = Field(default_factory=list)
    new_events: list[NewEvent] = Field(default_factory=list)
    arrows: list[PathArrow]
    not_followed: list[NotFollowed] = Field(default_factory=list)
    start_id: str = Field(description="L'evento da cui parte il processo.")


@dataclass(frozen=True)
class PathRequest:
    """Tutte le voci, come le legge il modello."""

    process_name: str
    elements: list[dict[str, Any]]
    arrows: list[dict[str, Any]]
    texts: dict[str, str] = field(default_factory=dict)
    # Presenti solo quando si chiede una correzione.
    previous: UnifiedPath | None = None
    problems: list[str] = field(default_factory=list)


PathWriter = Callable[[PathRequest], UnifiedPath]


PATH_PROMPT = """
Sei il consulente di processo di DeliR. Piu' persone hanno raccontato lo stesso
processo, ognuna il pezzo che vede. Ogni racconto e' gia' stato letto da solo:
hai i suoi elementi (attori, passaggi, eventi, decisioni), le sue frecce e il
testo dell'intervista. Scrivi il percorso unico: il processo intero, dall'inizio
alla fine, in cui ogni momento compare una volta sola.

Come si uniscono i racconti
- same: gli elementi che sono lo STESSO momento raccontato da voci diverse. Chi
  aspetta un esito e chi lo decide raccontano la stessa decisione. Chi manda una
  richiesta incompleta indietro e chi la riceve raccontano due passaggi in fila.
  Attori: la persona, il suo ruolo e il suo ufficio sono lo stesso attore quando
  un'intervista li presenta insieme. Mai due passaggi della stessa voce, mai
  passaggi di ruoli diversi, mai due momenti diversi: l'approvazione prima di
  inviare la richiesta non e' quella che Acquisti chiede dopo averla ricevuta.
- Chi vede solo la sua parte salta quello che non vede: "approvata, poi arriva la
  merce" salta l'ordine, che un'altra voce racconta. Nel percorso unico i passaggi
  saltati stanno in mezzo.
- La fine del racconto di una voce non e' la fine del processo se un'altra
  racconta il seguito; l'inizio di una voce non e' un inizio se un'altra racconta
  cosa c'e' prima. Questi eventi vanno in left_out, oppure restano in mezzo al
  percorso se dicono un'attesa vera ("arriva la fattura"). Solo gli eventi si
  possono lasciare fuori: passaggi e decisioni restano tutti.
- outcomes: per ogni decisione raccontata da piu' voci, i suoi esiti, ognuno con
  tutti i nomi che le voci gli danno in told_as.

Le frecce
- arrows e' l'elenco completo delle frecce del percorso unico, comprese quelle
  che le voci hanno gia'. Usa gli id degli elementi.
- Ogni decisione ha una freccia per esito, con il suo nome in outcome. Ogni altro
  elemento ha un solo seguito, salvo lavoro che procede davvero in parallelo.
- Ogni passaggio ha un prima e un dopo. Una strada termina in un evento di fine:
  se una voce dice che li' finisce e nessun elemento lo porta, aggiungilo in
  new_events con la frase che lo dice. Lo stesso per un inizio che manca.
- Un passaggio di cui nessuna voce racconta il seguito resta senza seguito: non
  inventarlo.
- Una freccia che nessuna voce ha ha bisogno di quote: la frase di un'intervista
  che dice che il lavoro passa da li', copiata alla lettera. Se nessuna frase lo
  dice, non inventarla: lascia quel pezzo separato, dal suo inizio alla sua fine.
  Sara' una domanda per il consulente.
- L'ordine che ogni voce racconta va rispettato: se per una voce B viene dopo A,
  nel percorso unico da A si arriva a B. Le eccezioni vanno in not_followed con la
  frase che le giustifica. Chi viene respinto e presenta una richiesta nuova
  comincia un caso nuovo (new_case): quel passaggio chiude la strada del rifiuto e
  va a una fine, non torna all'inizio. Una lettura che contraddice il testo
  dell'intervista e' un errore di lettura (misread).
- start_id: l'evento da cui nasce il fabbisogno, non il punto in cui una voce
  entra in scena.

Se ricevi risposta_precedente e problemi, la tua risposta e' stata verificata:
correggi quei punti, lascia il resto com'e', e restituisci il percorso intero.
""".strip()


def llm_path_writer(memory: VerdictMemory) -> PathWriter | None:
    """Chi scrive il percorso unico, o ``None`` quando il modello non e' configurato."""
    from backend.settings import settings

    if not settings.openai_api_key:
        return None

    from langchain_core.messages import HumanMessage, SystemMessage

    from backend.llm import LlmTask
    from backend.llm import run as llm_run
    from backend.llm.prompts import prompt_version, schema_part

    version = prompt_version(LlmTask.PLAN_UNIFICATION.value, PATH_PROMPT, schema_part(UnifiedPath))

    def write(request: PathRequest) -> UnifiedPath:
        question: dict[str, Any] = {
            "processo": request.process_name,
            "elementi": request.elements,
            "frecce_delle_voci": request.arrows,
            "interviste": request.texts,
        }
        if request.previous is not None:
            question["risposta_precedente"] = request.previous.model_dump(mode="json")
            question["problemi"] = request.problems

        def ask() -> UnifiedPath:
            text = json.dumps(question, ensure_ascii=False)
            raw = llm_run(
                task=LlmTask.PLAN_UNIFICATION,
                messages=[SystemMessage(content=PATH_PROMPT), HumanMessage(content=text)],
                output=UnifiedPath,
                input_characters=len(text),
                prompt_version=version,
            )
            return raw if isinstance(raw, UnifiedPath) else UnifiedPath.model_validate(raw)

        return memory.recall(
            task=LlmTask.PLAN_UNIFICATION, about="percorso unico del processo", question=question,
            prompt_version=version, schema=UnifiedPath, ask=ask,
        )

    return write


# --- la verifica ------------------------------------------------------------


def _folded(value: Any) -> str:
    return " ".join(str(value or "").split()).casefold()


def _words(text: str) -> str:
    """Il testo senza maiuscole, accenti e punteggiatura: "quantità" e "quantita'" sono la stessa parola."""
    plain = "".join(char for char in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(char))
    return " ".join(re.findall(r"\w+", plain))


class _Voices:
    """Le voci come le ha lette l'estrazione: elementi, frecce, chi le racconta."""

    def __init__(self, data: Mapping[str, Any], origins: Mapping[str, list[str]], texts: Iterable[str]) -> None:
        self.kind = {
            entry["id"]: kind for kind, field_ in NODE_FIELDS.items() for entry in data.get(field_) or []
        }
        self.entry = {entry["id"]: entry for field_ in NODE_FIELDS.values() for entry in data.get(field_) or []}
        self.told_by = {node: set(origins.get(f"{kind}:{node}") or []) for node, kind in self.kind.items()}
        self.actors = {entry["id"]: entry for entry in data.get("actors") or []}
        self.outcomes = {
            entry["id"]: [str(item["label"]) for item in entry.get("outcome_details") or []]
            for entry in data.get("decisions") or []
        }
        # (da, a, esito): una freccia di una decisione porta l'esito che ci va.
        self.arrows: dict[tuple[str, str], str | None] = {}
        for edge in data.get("flow_edges") or []:
            if edge.get("kind") != "data" and edge["source_id"] in self.kind and edge["target_id"] in self.kind:
                self.arrows.setdefault((edge["source_id"], edge["target_id"]), None)
        for decision in data.get("decisions") or []:
            for item in decision.get("outcome_details") or []:
                if item.get("target_ref") in self.kind:
                    self.arrows[(decision["id"], item["target_ref"])] = str(item["label"])
        quotes = [str(text) for entry in self.entry.values() for text in entry.get("source_evidence") or []]
        self.added: set[str] = set()
        self._texts = [_words(text) for text in [*texts, *quotes]]

    def with_events(self, events: Iterable[NewEvent]) -> _Voices:
        """Le stesse voci, con gli inizi e le fini che il percorso unico aggiunge."""
        more = copy(self)
        added = [event for event in events if event.id not in self.kind]
        more.added = {event.id for event in added}
        more.kind = {**self.kind, **dict.fromkeys(more.added, "event")}
        more.entry = {**self.entry, **{event.id: {"label": event.label, "type": event.type} for event in added}}
        return more

    def name(self, node: str) -> str:
        return f"«{self.entry[node].get('label')}» ({node})" if node in self.entry else node

    def says(self, quote: str | None) -> bool:
        words = _words(quote or "")
        return len(words.split()) >= MIN_QUOTE_WORDS and any(words in text for text in self._texts)


def _reach(successors: Mapping[str, set[str]], starts: Iterable[str]) -> set[str]:
    seen = set(starts)
    frontier = list(seen)
    while frontier:
        for target in successors.get(frontier.pop(), ()):
            if target not in seen:
                seen.add(target)
                frontier.append(target)
    return seen


def path_problems(
    path: UnifiedPath, voices: _Voices, *, role_of: Mapping[str, str] | None = None
) -> list[str]:
    """Che cosa non torna nel percorso unico, in frasi che il modello puo' correggere.

    Nessun problema vuol dire: ogni passaggio raccontato c'e' una volta, ogni
    freccia e' sostenuta, ogni esito ha una strada, nessuna strada si interrompe e
    l'ordine di ogni voce e' rispettato.
    """
    problems: list[str] = []
    taken = set(voices.kind)
    voices = voices.with_events(path.new_events)
    kind, name = voices.kind, voices.name
    for event in path.new_events:
        if event.id in taken:
            problems.append(f"new_events: l'id {event.id} esiste gia', scegline un altro.")
        taken.add(event.id)
        if not voices.says(event.quote):
            problems.append(f"new_events: la frase per «{event.label}» non e' in nessuna intervista.")

    # Chi e' uguale a chi.
    alias: dict[str, str] = {}
    actor_alias = dict(role_of or {})
    grouped: set[str] = set()
    for group in sorted(path.same, key=lambda item: item.kind != "actor"):
        known: Mapping[str, Any] = voices.actors if group.kind == "actor" else kind
        ids = list(dict.fromkeys(group.ids))
        strange = [item for item in ids if item not in known or (group.kind != "actor" and kind[item] != group.kind)]
        if strange:
            problems.append(f"same: {', '.join(strange)} non sono elementi di tipo {group.kind}.")
            continue
        if group.kind == "actor":
            actor_alias.update({item: actor_alias.get(ids[0], ids[0]) for item in ids})
            continue
        if again := grouped & set(ids):
            problems.append(f"same: {', '.join(sorted(again))} compare in piu' gruppi.")
            continue
        grouped |= set(ids)
        if group.kind == "step":
            for left, right in combinations(ids, 2):
                if voices.told_by[left] & voices.told_by[right]:
                    problems.append(f"same: {name(left)} e {name(right)} sono due passaggi della stessa voce.")
                who = [
                    {actor_alias.get(actor, actor) for actor in voices.entry[item].get("actor_ids") or []}
                    for item in (left, right)
                ]
                if who[0] and who[1] and not who[0] & who[1]:
                    problems.append(f"same: {name(left)} e {name(right)} li fanno ruoli diversi.")
        alias.update({item: ids[0] for item in ids})

    def one(node: str) -> str:
        return alias.get(node, node)

    out = {item.event_id for item in path.left_out}
    for node in sorted(out):
        if kind.get(node) != "event":
            problems.append(f"left_out: {name(node)} non e' un evento, deve restare nel percorso.")
    out = {one(node) for node in out if kind.get(node) == "event"}
    nodes = {one(node) for node in kind} - out

    # Le frecce: capi che esistono, e una ragione per ognuna.
    told = {(one(a), one(b)) for a, b in voices.arrows}
    told_successors: dict[str, set[str]] = {}
    for a, b in told:
        told_successors.setdefault(a, set()).add(b)

    def told_across(start: str) -> set[str]:
        return _onward(told_successors, start, out)

    successors: dict[str, set[str]] = {}
    by_outcome: dict[str, dict[str, list[str]]] = {}
    for arrow in path.arrows:
        a, b = one(arrow.from_id), one(arrow.to_id)
        if missing := [item for item in (a, b) if item not in nodes]:
            problems.append(f"arrows: {arrow.from_id} → {arrow.to_id} nomina {', '.join(missing)}, che non e' nel percorso.")
            continue
        if a == b:
            problems.append(f"arrows: {name(a)} porta a se' stesso.")
            continue
        successors.setdefault(a, set()).add(b)
        if kind[a] == "decision":
            by_outcome.setdefault(a, {}).setdefault(_folded(arrow.outcome), []).append(b)
        if b not in told_across(a) and not {a, b} & voices.added and not voices.says(arrow.quote):
            problems.append(
                f"arrows: nessuna voce racconta {name(a)} → {name(b)}"
                + (", e la frase indicata non e' in nessuna intervista." if arrow.quote else ", e manca la frase che lo dice.")
            )

    # Le decisioni: ogni esito raccontato, una strada per esito.
    names: dict[str, dict[str, str]] = {}
    declared = {one(item.decision_id): item.outcomes for item in path.outcomes}
    for decision in sorted(node for node in nodes if kind[node] == "decision"):
        members = [node for node in kind if one(node) == decision]
        names[decision] = {
            _folded(label): _folded(item.label)
            for item in declared.get(decision, [])
            for label in [item.label, *item.told_as]
        }
        for member in members:
            for label in voices.outcomes.get(member, []):
                if decision in declared and _folded(label) not in names[decision]:
                    problems.append(f"outcomes: manca l'esito «{label}» di {name(member)}.")
                names[decision].setdefault(_folded(label), _folded(label))
        roads: dict[str, list[str]] = {}
        for label, reached_by in by_outcome.get(decision, {}).items():
            roads.setdefault(names[decision].get(label, label), []).extend(reached_by)
        by_outcome[decision] = roads
        expected = set(names[decision].values())
        for label in sorted(expected - set(roads)):
            problems.append(f"arrows: l'esito «{label}» di {name(decision)} non porta da nessuna parte.")
        for label in sorted(set(roads) - expected):
            problems.append(f"arrows: {name(decision)} non ha un esito «{label}».")
        for label, targets in sorted(roads.items()):
            if len(set(targets)) > 1:
                problems.append(f"arrows: l'esito «{label}» di {name(decision)} ha piu' strade: {', '.join(map(name, targets))}.")

    # Nessuna strada interrotta, niente che spunti dal nulla.
    predecessors: dict[str, set[str]] = {}
    for a, targets_of in successors.items():
        for b in targets_of:
            predecessors.setdefault(b, set()).add(a)
    ends = {node for node in nodes if voices.entry[node].get("type") == "end"}
    # Dove nessuna voce dice cosa c'e' prima, o dopo, il percorso puo' tacere: lo chiede il piano.
    told_to = {b for _a, b in told}
    silent_before = {node for node in nodes if kind[node] == "step" and node not in told_to}
    silent_after = {node for node in nodes if kind[node] == "step" and not told_across(node)}
    starts = {
        node
        for node in nodes
        if node not in predecessors and (voices.entry[node].get("type") == "start" or node in silent_before)
    }
    if one(path.start_id) not in starts:
        problems.append(f"start_id: {name(path.start_id)} deve essere un inizio, senza niente prima.")
    for node in sorted(nodes):
        if node in ends:
            if successors.get(node):
                problems.append(f"arrows: {name(node)} e' una fine, e dopo prosegue: mettila in left_out o togli la freccia.")
            if node not in predecessors:
                problems.append(f"arrows: nessuna strada porta a {name(node)}: mettila in left_out o collegala.")
            continue
        if not successors.get(node) and node not in silent_after:
            problems.append(f"arrows: dopo {name(node)} la strada si interrompe.")
        if node not in predecessors and node not in starts:
            problems.append(f"arrows: niente porta a {name(node)}.")
    from_starts = _reach(successors, starts)
    for node in sorted(set(predecessors) - from_starts):
        problems.append(f"arrows: a {name(node)} non si arriva da nessun inizio.")
    for node in sorted(nodes - ends):
        if successors.get(node) and not _reach(successors, {node}) & (ends | {end for end in nodes if not successors.get(end)}):
            problems.append(f"arrows: da {name(node)} non si arriva mai a una fine.")

    # L'ordine di ogni voce.
    excused: set[tuple[str, str]] = set()
    for item in path.not_followed:
        if voices.says(item.quote):
            excused.add((one(item.from_id), one(item.to_id)))
        else:
            problems.append(f"not_followed: la frase per {item.from_id} → {item.to_id} non e' in nessuna intervista.")
    for (raw_a, raw_b), told_outcome in sorted(voices.arrows.items(), key=lambda item: item[0]):
        a, b = one(raw_a), one(raw_b)
        if a == b or a in out or (a, b) in excused:
            continue
        # Un evento lasciato fuori vale per cio' che la voce racconta dopo.
        onward = told_across(b) if b in out else {b}
        first = (
            set(by_outcome[a].get(names[a].get(_folded(told_outcome), _folded(told_outcome)), []))
            if kind[a] == "decision" and told_outcome is not None
            else successors.get(a, set())
        )
        reached = _reach(successors, first)
        for target in sorted(onward - reached - {a}):
            if (a, target) not in excused:
                problems.append(
                    f"ordine: per una voce dopo {name(a)}" + (f", con esito «{told_outcome}»," if told_outcome else "")
                    + f" si arriva a {name(target)}; nel percorso unico no."
                )
    return list(dict.fromkeys(problems))


def _onward(successors: Mapping[str, set[str]], node: str, through: set[str]) -> set[str]:
    """I primi elementi rimasti dopo `node`, scavalcando quelli in `through`."""
    found: set[str] = set()
    frontier, seen = [node], {node}
    while frontier:
        for target in successors.get(frontier.pop(), ()):
            if target not in seen:
                seen.add(target)
                if target in through:
                    frontier.append(target)
                else:
                    found.add(target)
    return found


# --- scrivere, verificare, correggere ----------------------------------------


@dataclass(frozen=True)
class WrittenPath:
    path: UnifiedPath
    problems: list[str]
    calls: int


def write_verified_path(
    writer: PathWriter,
    *,
    data: Mapping[str, Any],
    process_name: str,
    elements: list[dict[str, Any]],
    origins: Mapping[str, list[str]],
    texts: Mapping[str, str],
    role_of: Mapping[str, str] | None = None,
) -> WrittenPath:
    """Il percorso unico con meno problemi, dopo le correzioni.

    Side effects:
        Fino a ``1 + MAX_CORRECTIONS`` chiamate al modello.
    """
    voices = _Voices(data, origins, texts.values())
    request = PathRequest(
        process_name=process_name,
        elements=elements,
        arrows=[
            {"da": a, "a": b, **({"esito": label} if label else {})} for (a, b), label in voices.arrows.items()
        ],
        texts=dict(texts) if sum(map(len, texts.values())) <= MAX_SOURCE_CHARS else {},
    )
    best: WrittenPath | None = None
    calls = 0
    for _attempt in range(1 + MAX_CORRECTIONS):
        path = writer(request)
        calls += 1
        problems = path_problems(path, voices, role_of=role_of)
        if best is None or len(problems) < len(best.problems):
            best = WrittenPath(path, problems, calls)
        if not problems:
            break
        logger.info("percorso unico da correggere: %s", "; ".join(problems))
        request = replace(request, previous=path, problems=problems)
    assert best is not None  # il ciclo gira almeno una volta
    return replace(best, calls=calls)


# --- dal percorso verificato al piano ----------------------------------------


def plan_from_path(data: PlanData, path: UnifiedPath) -> tuple[PlanData, dict[str, str], list[UnifiedElement]]:
    """Il piano che racconta il percorso unico, i nomi che ha cambiato, e cosa ha unito.

    Chi chiama ha gia' verificato `path`: qui si applica e basta.
    """
    from backend.agents.plan_consolidation import _apply_groups, rewrite_references

    # Fra una persona e il suo ruolo resta il ruolo: la corsia e' una responsabilita'.
    people = {actor["id"] for actor in data.get("actors") or [] if actor.get("kind") == "person"}
    groups: list[tuple[str, list[str], str]] = [
        (group.kind, sorted(dict.fromkeys(group.ids), key=lambda item: group.kind == "actor" and item in people), group.reason)
        for group in path.same
    ]
    applied, alias, actor_alias, unified = _apply_groups(data, groups)

    def one(node: str) -> str:
        return alias.get(node, node)

    out = {one(item.event_id) for item in path.left_out}
    # Chi nominava un evento lasciato fuori ora nomina cio' che la voce racconta dopo, o prima.
    onward: dict[str, set[str]] = {}
    backward: dict[str, set[str]] = {}
    for edge in data.get("flow_edges") or []:
        a, b = one(edge["source_id"]), one(edge["target_id"])
        onward.setdefault(a, set()).add(b)
        backward.setdefault(b, set()).add(a)
    gone = {
        event: next(iter(sorted(_onward(onward, event, out)) or sorted(_onward(backward, event, out))), "")
        for event in out
    }
    alias = {**{old: gone.get(new, new) for old, new in alias.items()}, **gone}
    plan = rewrite_references(applied, alias, actor_alias)
    plan["unified_elements"] = [
        *(data.get("unified_elements") or []),
        *(item.model_dump(mode="json") for item in unified),
    ]

    arrows = [(one(arrow.from_id), one(arrow.to_id), arrow) for arrow in path.arrows]
    arrived = {b for _a, b, _arrow in arrows}
    plan["events"] = [
        {**event, "type": "intermediate"} if event["type"] == "start" and event["id"] in arrived else event
        for event in plan["events"]
        if event["id"] not in out
    ] + [
        ProcessEvent(id=event.id, label=event.label, type=event.type, source_evidence=[event.quote]).model_dump(mode="json")
        for event in path.new_events
    ]

    names = {one(item.decision_id): item.outcomes for item in path.outcomes}
    for decision in plan["decisions"]:
        roads = {_folded(arrow.outcome): b for a, b, arrow in arrows if a == decision["id"]}
        told = {
            _folded(label): outcome.label for outcome in names.get(decision["id"], []) for label in [outcome.label, *outcome.told_as]
        }
        details: dict[str, dict[str, Any]] = {}
        for detail in decision["outcome_details"]:
            label = told.get(_folded(detail["label"]), detail["label"])
            target = roads.get(_folded(label)) or roads.get(_folded(detail["label"]))
            details.setdefault(_folded(label), {**detail, "label": label, "target_ref": target})
        decision["outcome_details"] = list(details.values())
        decision["outcomes"] = [detail["label"] for detail in decision["outcome_details"]]

    known = {(edge["source_id"], edge["target_id"]): edge for edge in plan["flow_edges"] if edge["kind"] != "data"}
    labels = {
        (decision["id"], detail["target_ref"]): detail["label"]
        for decision in plan["decisions"]
        for detail in decision["outcome_details"]
    }
    plan["flow_edges"] = [edge for edge in plan["flow_edges"] if edge["kind"] == "data"] + [
        {
            **ProcessFlowEdge(id=f"path_{a}_{b}", source_id=a, target_id=b, label="").model_dump(mode="json"),
            **({"id": f"{RESUMES}{a}_{b}"} if (a, b) not in known and onward.get(a, set()) & out else {}),
            **known.get((a, b), {}),
            "kind": "sequence",
            **({"label": labels[(a, b)]} if (a, b) in labels else {}),
            **({"source_evidence": [arrow.quote]} if arrow.quote and (a, b) not in known else {}),
        }
        for a, b, arrow in {(a, b): (a, b, arrow) for a, b, arrow in arrows}.values()
    ]
    spoken = {entry["id"]: entry["label"] for field_ in NODE_FIELDS.values() for entry in plan[field_]}
    plan["business_rules"] = list(
        dict.fromkeys(
            [
                *(plan.get("business_rules") or []),
                *(
                    f"Dopo «{spoken[one(item.from_id)]}» si può ricominciare da «{spoken[one(item.to_id)]}»: è un caso nuovo."
                    for item in path.not_followed
                    if item.why == "new_case" and one(item.from_id) in spoken and one(item.to_id) in spoken
                ),
            ]
        )
    )
    # Una strada che nessuna voce conclude si disegna fin li', e si chiede.
    leaving = {a for a, _b, _arrow in arrows}
    plan["unknowns"] = [
        *(plan.get("unknowns") or []),
        *(
            ProcessUnknown(
                question=f"Cosa succede dopo «{step['label']}»?",
                affects="Ordine dei passaggi",
                grounded_in="Una fonte racconta questo passaggio, ma nessuna dice come prosegue il lavoro da qui.",
            ).model_dump(mode="json")
            for step in plan["steps"]
            if step["id"] not in leaving
        ),
    ]
    return plan, alias, unified
