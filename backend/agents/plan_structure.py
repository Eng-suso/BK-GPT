"""Quanti ruoli e quante fasi servono per leggere un processo: lo decide DeliR, non il consulente.

Ogni intervista porta i suoi nomi e i suoi passaggi, e un disegno che li mette
tutti in fila cresce con le interviste: dieci voci davano 50 corsie e 154
attivita'. Un consulente fa altro: riunisce chi ha la stessa responsabilita',
divide il lavoro in poche fasi, e di ogni fase mostra il dettaglio quando serve.

Il giudizio e' del modello, tipizzato; il runtime garantisce che non perda niente
e che non cambi idea da solo:

- ogni attore sta in un ruolo e uno solo, e ogni ruolo ha qualcuno che esiste;
- un sistema non e' mai un ruolo, e chi e' interno non finisce fra gli esterni;
- cio' che e' gia' stato deciso resta: un'intervista nuova aggiunge i suoi
  attori e i suoi passaggi ai ruoli e alle fasi che ci sono;
- un piano piccolo non ne ha bisogno, e non si chiede niente a nessuno.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

from backend.bpmn import build_bpmn_semantic_model
from backend.bpmn.phases import MAX_ELEMENTS_IN_ONE_VIEW, MAX_LANES_IN_ONE_VIEW
from backend.process_understanding import (
    ProcessPhase,
    ProcessRole,
    ProcessStructure,
    ProcessUnderstanding,
)

if TYPE_CHECKING:
    from backend.agents.verdicts import VerdictMemory

logger = logging.getLogger(__name__)

# Quanto di ogni citazione arriva al modello: serve a riconoscere chi e', non a
# rileggere l'intervista.
_QUOTE_CHARS = 160
_ACTIVITIES_PER_ACTOR = 6
_OUTSIDE_KINDS = {"external_party", "organization"}


# --- il contratto ---------------------------------------------------------


class RoleGroup(BaseModel):
    """Un ruolo del processo, con tutti gli attori che lo ricoprono."""

    id: str | None = Field(default=None, description="L'id del ruolo gia' deciso che questo gruppo continua, altrimenti null.")
    label: str = Field(description="Il nome del ruolo o dell'ufficio come lo direbbe l'azienda, senza nomi di persona.")
    actor_ids: list[str] = Field(description="Gli id degli attori che stanno in questo ruolo.")
    external: bool = Field(default=False, description="true se il ruolo e' fuori dall'azienda: fornitori, clienti, enti.")


class RolesVerdict(BaseModel):
    roles: list[RoleGroup] = Field(default_factory=list)


class PhaseGroup(BaseModel):
    """Una fase del processo, con i passaggi che la compongono."""

    id: str | None = Field(default=None, description="L'id della fase gia' decisa che questo gruppo continua, altrimenti null.")
    label: str = Field(description="Il nome della fase, da due a cinque parole, per cio' che produce.")
    step_ids: list[str] = Field(description="Gli id dei passaggi della fase, nell'ordine in cui avvengono.")


class PhasesVerdict(BaseModel):
    phases: list[PhaseGroup] = Field(default_factory=list)


@dataclass(frozen=True)
class RolesQuestion:
    process_name: str
    actors: list[dict[str, Any]]
    decided: list[dict[str, Any]]


@dataclass(frozen=True)
class PhasesQuestion:
    process_name: str
    steps: list[dict[str, Any]]
    decisions: list[dict[str, Any]]
    decided: list[dict[str, Any]]


@dataclass(frozen=True)
class PlanStructurer:
    """Chi giudica: i ruoli e le fasi. Nei test si sostituisce con due funzioni."""

    roles: Callable[[RolesQuestion], RolesVerdict]
    phases: Callable[[PhasesQuestion], PhasesVerdict]


ROLES_PROMPT = f"""
Sei il consulente di processo di DeliR. Le interviste nominano le stesse
responsabilita' in modi diversi: la persona, il suo titolo, l'ufficio, "noi del
magazzino". Riunisci gli attori nei ruoli del processo: ogni ruolo diventa una
corsia del disegno.

- Un ruolo e' una responsabilita' che un'azienda riconosce: Ufficio acquisti,
  Magazzino, Amministrazione, Richiedente, Direzione. Metti insieme la persona,
  il suo titolo e il suo ufficio; metti insieme i sotto-ruoli dello stesso
  ufficio quando nel processo fanno lo stesso mestiere.
- Al massimo {MAX_LANES_IN_ONE_VIEW} ruoli interni, meno se bastano. Il numero dipende dal processo, non
  da quante persone sono state intervistate.
- Tieni separati ruoli che si controllano fra loro: chi chiede e chi approva, chi
  registra una fattura e chi autorizza il pagamento. Unirli nasconderebbe un
  passaggio di mano che il processo ha.
- external=true solo per chi e' fuori dall'azienda. Riunisci gli esterni dello
  stesso tipo: tutti i fornitori sono "Fornitori". Non contano nel limite.
- Ogni attore va in un ruolo solo. Non inventare attori.
- ruoli_gia_decisi sono gia' nel disegno: tienili con il loro id e il loro nome, e
  aggiungi i nuovi attori al ruolo giusto. Crea un ruolo nuovo solo se nessuno di
  quelli va bene.
""".strip()

PHASES_PROMPT = """
Sei il consulente di processo di DeliR. Il processo e' troppo grande per un
disegno solo: dividilo in fasi. Nella vista d'insieme ogni fase e' un riquadro,
e aprendolo si vede il suo dettaglio.

- Da 3 a 9 fasi, meno se bastano. Una fase raccoglie i passaggi che insieme
  producono un risultato: "Richiesta e approvazione", "Ordine al fornitore",
  "Ricevimento merce", "Controllo fattura", "Pagamento".
- Il nome dice il risultato in parole dell'azienda, da due a cinque, senza numeri
  e senza nomi di persona.
- Ogni passaggio va in una fase sola, e le fasi seguono l'ordine del lavoro.
  Varianti, eccezioni e urgenze stanno nella fase in cui succedono.
- Il lavoro che procede in parallelo sta nella stessa fase.
- Dividi dove il lavoro passa davvero da un risultato al successivo, non ogni
  tanti passaggi. Una fase con un passaggio solo non serve; una con piu' di
  trenta va divisa.
- fasi_gia_decise sono gia' nel disegno: tienile con il loro id e il loro nome, e
  aggiungi i nuovi passaggi alla fase giusta. Crea una fase nuova solo per lavoro
  che nessuna di quelle comprende.
""".strip()


def llm_plan_structurer(memory: VerdictMemory) -> PlanStructurer | None:
    """Il consulente basato sul modello, o ``None`` quando il modello non e' configurato."""
    from backend.settings import settings

    if not settings.openai_api_key:
        return None

    from langchain_core.messages import HumanMessage, SystemMessage

    from backend.llm import LlmTask
    from backend.llm import run as llm_run
    from backend.llm.prompts import prompt_version, schema_part

    def judge(prompt: str, about: str, question: dict[str, Any], schema: type[Any]) -> Any:
        version = prompt_version(LlmTask.PLAN_STRUCTURE.value, prompt, schema_part(schema))

        def ask() -> Any:
            text = json.dumps(question, ensure_ascii=False)
            raw = llm_run(
                task=LlmTask.PLAN_STRUCTURE,
                messages=[SystemMessage(content=prompt), HumanMessage(content=text)],
                output=schema,
                input_characters=len(text),
                prompt_version=version,
            )
            return raw if isinstance(raw, schema) else schema.model_validate(raw)

        return memory.recall(
            task=LlmTask.PLAN_STRUCTURE, about=about, question=question,
            prompt_version=version, schema=schema, ask=ask,
        )

    return PlanStructurer(
        roles=lambda q: judge(
            ROLES_PROMPT, "ruoli del processo",
            {"processo": q.process_name, "attori": q.actors, "ruoli_gia_decisi": q.decided}, RolesVerdict,
        ),
        phases=lambda q: judge(
            PHASES_PROMPT, "fasi del processo",
            {"processo": q.process_name, "passaggi": q.steps, "decisioni": q.decisions, "fasi_gia_decise": q.decided},
            PhasesVerdict,
        ),
    )


# --- ruoli ----------------------------------------------------------------


def decide_roles(
    plan: ProcessUnderstanding,
    *,
    process_name: str,
    structurer: PlanStructurer | None,
    decided: ProcessStructure | None = None,
) -> list[ProcessRole]:
    """I ruoli in cui si leggono gli attori del piano, o nessuno se gli attori sono gia' pochi.

    Args:
        plan: Il piano fuso, prima che i doppioni siano uniti: due passaggi si
            riconoscono uguali anche dal ruolo di chi li fa.
        process_name: Il nome del processo.
        structurer: Chi giudica. ``None`` lascia i ruoli gia' decisi come sono.
        decided: La struttura del piano di prima: i suoi ruoli restano.

    Returns:
        I ruoli. Tengono anche gli id di attori che l'unificazione assorbira':
        alla lettura successiva si riconoscono, e non si chiede di nuovo.

    Side effects:
        Una chiamata al modello, solo quando c'e' un attore nuovo da collocare.
    """
    known = [role.model_copy(deep=True) for role in (decided.roles if decided else [])]
    placed = {actor_id for role in known for actor_id in role.actor_ids}
    people = [actor for actor in plan.actors if actor.kind != "system"]
    new = [actor for actor in people if actor.id not in placed]
    if not known and len(people) <= MAX_LANES_IN_ONE_VIEW:
        return []
    if not new or structurer is None:
        return known

    work: dict[str, list[str]] = {}
    for step in plan.steps:
        for actor_id in step.actor_ids:
            work.setdefault(actor_id, []).append(step.label)
    question = RolesQuestion(
        process_name=process_name,
        actors=[
            {
                "id": actor.id,
                "nome": actor.label,
                "natura": actor.kind,
                "attivita": work.get(actor.id, [])[:_ACTIVITIES_PER_ACTOR],
                "citazioni": [text[:_QUOTE_CHARS] for text in actor.source_evidence[:1]],
            }
            for actor in new
        ],
        decided=[{"id": role.id, "nome": role.label, "esterno": role.external} for role in known],
    )
    try:
        verdict = structurer.roles(question)
    except Exception as exc:  # noqa: BLE001 - senza ruoli il piano resta quello raccontato
        _raise_if_not_open(exc)
        logger.warning("ruoli del processo non decisi", exc_info=True)
        return known
    return _verified_roles(verdict, known, {actor.id: actor.kind for actor in new}, {a.id: a.label for a in new})


def _verified_roles(
    verdict: RolesVerdict, known: list[ProcessRole], kinds: dict[str, str], labels: dict[str, str]
) -> list[ProcessRole]:
    roles = list(known)
    by_id = {role.id: role for role in roles}
    waiting = dict.fromkeys(kinds)
    for group in verdict.roles:
        members = [actor_id for actor_id in dict.fromkeys(group.actor_ids) if actor_id in waiting]
        existing = by_id.get(group.id or "")
        outside = existing.external if existing else group.external
        if outside:
            # Chi e' interno resta in azienda anche quando il giudizio lo mette
            # fra gli esterni: fuori, i suoi passaggi sparirebbero dalle corsie.
            members = [actor_id for actor_id in members if kinds[actor_id] in _OUTSIDE_KINDS]
        if not members or not (existing or group.label.strip()):
            continue
        for actor_id in members:
            del waiting[actor_id]
        if existing:
            existing.actor_ids.extend(members)
            continue
        role = ProcessRole(
            id=_new_id("ruolo", by_id), label=group.label.strip(), actor_ids=members, external=outside
        )
        by_id[role.id] = role
        roles.append(role)
    # Chi il giudizio ha dimenticato tiene il suo nome: un attore perso sarebbe
    # un passaggio senza responsabile.
    for actor_id in waiting:
        role = ProcessRole(
            id=_new_id("ruolo", by_id), label=labels[actor_id], actor_ids=[actor_id],
            external=kinds[actor_id] == "external_party",
        )
        by_id[role.id] = role
        roles.append(role)
    return roles


def role_of_actor(roles: list[ProcessRole]) -> dict[str, str]:
    return {actor_id: role.id for role in roles for actor_id in role.actor_ids}


# --- fasi -----------------------------------------------------------------


def needs_phases(plan: ProcessUnderstanding) -> bool:
    """Se il disegno di questo piano non sta in un foglio solo: lo dice il compilatore."""
    model = build_bpmn_semantic_model(process_id="Process", process_name=plan.title, process=plan)
    return len(model.flowNodes) > MAX_ELEMENTS_IN_ONE_VIEW or any(node.parentId for node in model.flowNodes)


def decide_phases(
    plan: ProcessUnderstanding,
    *,
    process_name: str,
    structurer: PlanStructurer | None,
    decided: ProcessStructure | None = None,
) -> list[ProcessPhase]:
    """Le fasi del processo, o nessuna se sta in un foglio.

    Args:
        plan: Il piano consolidato, con i suoi ruoli.
        process_name: Il nome del processo.
        structurer: Chi giudica. ``None`` lascia le fasi gia' decise come sono:
            senza, il compilatore divide da solo seguendo il flusso.
        decided: La struttura del piano di prima: le sue fasi restano.

    Returns:
        Le fasi, con i passaggi che esistono nel piano.

    Side effects:
        Una chiamata al modello, solo quando c'e' un passaggio nuovo da collocare.
    """
    steps = {step.id: step for step in plan.steps}
    known = [
        ProcessPhase(id=phase.id, label=phase.label, step_ids=[item for item in phase.step_ids if item in steps])
        for phase in (decided.phases if decided else [])
    ]
    known = [phase for phase in known if phase.step_ids]
    placed = {step_id for phase in known for step_id in phase.step_ids}
    if set(steps) <= placed or structurer is None or not needs_phases(plan):
        return known

    actors = {actor.id: actor.label for actor in plan.actors}
    roles = {actor_id: role.label for role in (plan.structure.roles if plan.structure else []) for actor_id in role.actor_ids}
    phase_of = {step_id: phase.id for phase in known for step_id in phase.step_ids}
    order = list(dict.fromkeys([*plan.main_success_path, *plan.sequence, *steps]))
    question = PhasesQuestion(
        process_name=process_name,
        steps=[
            {
                "id": step_id,
                "passaggio": steps[step_id].label,
                "chi": list(dict.fromkeys(roles.get(a) or actors.get(a, a) for a in steps[step_id].actor_ids)),
                "fase": phase_of.get(step_id),
            }
            for step_id in order if step_id in steps
        ],
        decisions=[
            {"decisione": decision.label, "esiti": [
                {"esito": outcome.label, "porta_a": outcome.target_ref} for outcome in decision.outcome_details
            ]}
            for decision in plan.decisions
        ],
        decided=[{"id": phase.id, "nome": phase.label} for phase in known],
    )
    try:
        verdict = structurer.phases(question)
    except Exception as exc:  # noqa: BLE001 - il compilatore divide comunque il disegno
        _raise_if_not_open(exc)
        logger.warning("fasi del processo non decise", exc_info=True)
        return known
    return _verified_phases(verdict, known, [step_id for step_id in order if step_id in steps])


def _verified_phases(verdict: PhasesVerdict, known: list[ProcessPhase], order: list[str]) -> list[ProcessPhase]:
    phases = list(known)
    by_id = {phase.id: phase for phase in phases}
    waiting = set(order) - {step_id for phase in known for step_id in phase.step_ids}
    for group in verdict.phases:
        members = [step_id for step_id in dict.fromkeys(group.step_ids) if step_id in waiting]
        existing = by_id.get(group.id or "")
        if not members or not (existing or group.label.strip()):
            continue
        waiting -= set(members)
        if existing:
            existing.step_ids.extend(members)
            continue
        phase = ProcessPhase(id=_new_id("fase", by_id), label=group.label.strip(), step_ids=members)
        by_id[phase.id] = phase
        phases.append(phase)
    # Un passaggio dimenticato sta con quello che lo precede: lasciarlo fuori
    # riaprirebbe la domanda a ogni lettura.
    current = phases[0] if phases else None
    phase_of = {step_id: phase for phase in phases for step_id in phase.step_ids}
    for step_id in order:
        current = phase_of.get(step_id, current)
        if current is not None and step_id in waiting:
            current.step_ids.append(step_id)
    return phases


# --- comuni ---------------------------------------------------------------


def _new_id(kind: str, taken: dict[str, Any]) -> str:
    index = len(taken) + 1
    while f"{kind}_{index}" in taken:
        index += 1
    return f"{kind}_{index}"


def _raise_if_not_open(exc: Exception) -> None:
    """Un punto d'ingresso che non ha aperto il lavoro e' un difetto nostro, non un giudizio mancato."""
    from backend.llm import OperationNotOpen

    if isinstance(exc, OperationNotOpen):
        raise exc
