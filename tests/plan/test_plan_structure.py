"""Ruoli e fasi li sceglie DeliR: pochi, stabili, senza perdere nessuno, e senza crescere con le interviste."""

from collections import Counter

import pytest

from backend.agents.plan_consolidation import PlanUnificationVerdict, SameElementGroup, consolidate_plan, unify_within_phases
from backend.agents.plan_structure import (
    PhaseGroup,
    PhasesVerdict,
    PlanStructurer,
    RoleGroup,
    RolesVerdict,
    decide_phases,
    decide_roles,
    role_of_actor,
)
from backend.bpmn import build_bpmn_semantic_model
from backend.bpmn.phases import MAX_LANES_IN_ONE_VIEW
from backend.process_understanding import (
    ProcessActor,
    ProcessPhase,
    ProcessStep,
    ProcessStructure,
    ProcessUnderstanding,
)
from tests.plan.big_process import interviews

ROLES = ["Richiedente", "Ufficio acquisti", "Magazzino", "Amministrazione", "Direzione"]


class FakeConsultant:
    """Riunisce per mestiere (il numero del ruolo) e divide il percorso in fasi da 25 passaggi."""

    def __init__(self) -> None:
        self.role_questions = []
        self.phase_questions = []

    def roles(self, question):
        self.role_questions.append(question)
        known = {item["nome"]: item["id"] for item in question.decided}
        groups: dict[int, list[str]] = {}
        for actor in question.actors:
            groups.setdefault(int(actor["id"].split("_r")[1]), []).append(actor["id"])
        return RolesVerdict(roles=[
            RoleGroup(id=known.get(ROLES[index]), label=ROLES[index], actor_ids=ids) for index, ids in sorted(groups.items())
        ])

    def phases(self, question):
        self.phase_questions.append(question)
        ids = [step["id"] for step in question.steps]
        size = max(25, len(ids) // 6 + 1)
        return PhasesVerdict(phases=[
            PhaseGroup(label=f"Risultato {start // size + 1}", step_ids=ids[start:start + size])
            for start in range(0, len(ids), size)
        ])

    @property
    def structurer(self) -> PlanStructurer:
        return PlanStructurer(roles=self.roles, phases=self.phases)


def decide(plan: ProcessUnderstanding, consultant: FakeConsultant, decided: ProcessStructure | None = None) -> ProcessStructure:
    args = {"process_name": "P2P", "structurer": consultant.structurer, "decided": decided}
    plan.structure = ProcessStructure(roles=decide_roles(plan, **args))
    plan.structure.phases = decide_phases(plan, **args)
    return plan.structure


def drawn(plan: ProcessUnderstanding):
    return build_bpmn_semantic_model(process_id="p", process_name="P2P", process=plan)


@pytest.mark.parametrize("voices", [5, 10, 20])
def test_lanes_and_phases_do_not_grow_with_the_interviews(voices):
    plan = interviews(voices)
    decide(plan, FakeConsultant())
    model = drawn(plan)

    assert {lane.name for lane in model.lanes} == set(ROLES)
    assert max(Counter(lane.parentId for lane in model.lanes).values()) <= MAX_LANES_IN_ONE_VIEW
    overview = [node for node in model.flowNodes if node.parentId is None]
    assert 3 <= sum(node.type == "subProcess" for node in overview) <= 9
    # Meno corsie, stesso lavoro: nessun passaggio e' sparito.
    refs = {ref for node in model.flowNodes for ref in node.sourceRefs}
    assert {f"steps:{step.id}" for step in plan.steps} <= refs


def test_deciding_again_on_the_same_plan_asks_nothing_and_changes_nothing():
    consultant = FakeConsultant()
    plan = interviews(6)
    first = decide(plan, consultant).model_copy(deep=True)
    asked = len(consultant.role_questions), len(consultant.phase_questions)
    again = decide(interviews(6), consultant, decided=first)

    assert again == first
    assert (len(consultant.role_questions), len(consultant.phase_questions)) == asked == (1, 1)


def test_a_new_interview_joins_what_was_decided():
    consultant = FakeConsultant()
    before = decide(interviews(5), consultant).model_copy(deep=True)
    after = decide(interviews(6), consultant, decided=before)

    # Solo gli attori nuovi sono una domanda, e i ruoli restano quelli.
    assert {actor["id"] for actor in consultant.role_questions[-1].actors} == {f"v5_r{i}" for i in range(5)}
    assert [(role.id, role.label) for role in after.roles] == [(role.id, role.label) for role in before.roles]
    phase_of = {step: phase.id for phase in after.phases for step in phase.step_ids}
    assert all(phase_of[step] == phase.id for phase in before.phases for step in phase.step_ids)
    assert before == decide(interviews(5), FakeConsultant()), "la decisione di prima non e' stata toccata"


def test_a_small_process_is_not_a_question():
    consultant = FakeConsultant()
    structure = decide(interviews(1), consultant)
    assert structure == ProcessStructure()
    assert not consultant.role_questions and not consultant.phase_questions


def test_a_judgement_that_forgets_or_invents_loses_nobody():
    plan = interviews(5)
    plan.actors.append(ProcessActor(id="sap", label="SAP", kind="system"))
    plan.actors.append(ProcessActor(id="fornitore", label="Fornitore", kind="external_party"))
    people = [actor.id for actor in plan.actors if actor.kind != "system"]
    careless = PlanStructurer(
        roles=lambda _question: RolesVerdict(roles=[
            RoleGroup(label="Acquisti", actor_ids=["v0_r0", "v1_r0", "inventato", "sap"]),
            RoleGroup(label="Ancora acquisti", actor_ids=["v0_r0"]),
            # Un interno fra gli esterni: resta in azienda.
            RoleGroup(label="Fornitori", actor_ids=["fornitore", "v0_r1"], external=True),
        ]),
        phases=lambda question: PhasesVerdict(phases=[
            PhaseGroup(label="Inizio", step_ids=["inventato", *[s["id"] for s in question.steps[:20]]]),
            PhaseGroup(label="Vuota", step_ids=["inventato"]),
            PhaseGroup(label="Resto", step_ids=[s["id"] for s in question.steps[10:60]]),
        ]),
    )
    roles = decide_roles(plan, process_name="P2P", structurer=careless)
    placed = Counter(actor for role in roles for actor in role.actor_ids)
    assert placed == Counter(people)
    assert [role.actor_ids for role in roles if role.external] == [["fornitore"]]

    plan.structure = ProcessStructure(roles=roles)
    phases = decide_phases(plan, process_name="P2P", structurer=careless)
    assert Counter(step for phase in phases for step in phase.step_ids) == Counter(step.id for step in plan.steps)
    assert [phase.label for phase in phases] == ["Inizio", "Resto"]


def test_when_the_judge_does_not_answer_the_drawing_still_reads():
    def down(_question):
        raise TimeoutError("nessuna risposta")

    plan = interviews(6)
    structure = decide(plan, type("Down", (), {"structurer": PlanStructurer(roles=down, phases=down)})())
    assert structure == ProcessStructure()
    lanes = Counter(lane.parentId for lane in drawn(plan).lanes)
    assert max(lanes.values()) <= MAX_LANES_IN_ONE_VIEW


def test_two_names_of_the_same_role_can_do_the_same_step():
    plan = ProcessUnderstanding(
        title="P2P",
        actors=[
            ProcessActor(id="laura", label="Laura Conti", kind="person"),
            ProcessActor(id="ufficio", label="Ufficio acquisti", kind="team"),
        ],
        steps=[
            ProcessStep(id="ordine", label="Emettere l'ordine", actor_ids=["laura"]),
            ProcessStep(id="ordine_2", label="Emettere ordine al fornitore", actor_ids=["ufficio"]),
        ],
        main_success_path=["ordine", "ordine_2"],
    )
    same = PlanUnificationVerdict(groups=[SameElementGroup(kind="step", element_ids=["ordine", "ordine_2"], reason="stesso ordine")])
    origins = {"step:ordine": ["Laura"], "step:ordine_2": ["Marco"]}

    def steps(role_of):
        return [s.id for s in consolidate_plan(
            plan, process_name="P2P", origins=origins, unifier=lambda _q: same, role_of=role_of
        ).process.steps]

    assert steps({}) == ["ordine", "ordine_2"]
    roles = decide_roles(plan, process_name="P2P", structurer=None, decided=ProcessStructure.model_validate(
        {"roles": [{"id": "acquisti", "label": "Ufficio acquisti", "actor_ids": ["laura", "ufficio"]}]}
    ))
    assert steps(role_of_actor(roles)) == ["ordine"]


def test_who_performs_a_step_says_what_kind_of_task_it_is():
    plan = ProcessUnderstanding(
        title="P2P",
        actors=[ProcessActor(id="acquisti", label="Acquisti", kind="team"), ProcessActor(id="sap", label="SAP", kind="system")],
        steps=[
            ProcessStep(id="a", label="Controllare la richiesta", actor_ids=["acquisti"]),
            ProcessStep(id="b", label="Registrare l'ordine", actor_ids=["acquisti", "sap"]),
            ProcessStep(id="c", label="Inviare la conferma", actor_ids=["sap"]),
            ProcessStep(id="d", label="Archiviare"),
            ProcessStep(id="e", label="Firmare a mano", type="manual_task", actor_ids=["acquisti"]),
        ],
        main_success_path=["a", "b", "c", "d", "e"],
    )
    types = {node.sourceRefs[0]: node.type for node in drawn(plan).flowNodes if node.sourceRefs}
    assert types == {
        "steps:a": "userTask", "steps:b": "userTask", "steps:c": "serviceTask", "steps:d": "task", "steps:e": "manualTask",
    }


def _same_request(plan_ids: list[str]) -> ProcessUnderstanding:
    return ProcessUnderstanding(
        title="Acquisti", unknowns=[], actors=[ProcessActor(id="r", label="Richiedente", kind="role")],
        steps=[ProcessStep(id=item, label="Inserire la richiesta di acquisto", actor_ids=["r"]) for item in plan_ids],
    )


def test_one_wrong_id_does_not_cost_the_rest_of_the_group():
    ids = ["compila", "inserisci", "registra"]
    group = SameElementGroup(kind="step", element_ids=[*ids, "scritto_male"], reason="stesso passaggio")
    result = consolidate_plan(
        _same_request(ids), process_name="Acquisti", origins={f"step:{item}": [f"voce {item}"] for item in ids},
        unifier=lambda _request: PlanUnificationVerdict(groups=[group]),
    )
    assert [step.id for step in result.process.steps] == ["compila"]
    assert [item.element_ids for item in result.discarded] == [("scritto_male",)]


def test_doubles_the_first_reading_missed_are_found_phase_by_phase():
    ids = ["compila", "inserisci", "ordina", "emetti"]
    origins = {f"step:{item}": [f"voce {item}"] for item in ids}
    first = consolidate_plan(_same_request(ids), process_name="Acquisti", origins=origins)
    phases = [ProcessPhase(id="f1", label="Richiesta", step_ids=ids[:2]), ProcessPhase(id="f2", label="Ordine", step_ids=ids[2:])]
    first.process.structure = ProcessStructure(phases=phases)
    asked = []

    def unifier(request):
        found = [item["id"] for item in request.elements]
        asked.append(found)
        if "ordina" in found:
            raise RuntimeError("il modello non risponde")
        return PlanUnificationVerdict(groups=[SameElementGroup(kind="step", element_ids=found, reason="stesso")])

    result, left = unify_within_phases(
        first, phases, process_name="Acquisti", origins=origins, source_paths={}, unifier=unifier, role_of={},
    )
    assert sorted(asked) == [ids[:2], ids[2:]]
    # La fase che non risponde tiene i suoi passaggi, l'altra perde il doppione.
    assert [phase.step_ids for phase in left] == [["compila"], ["ordina", "emetti"]]
    assert {step.id for step in result.process.steps} == {"compila", "ordina", "emetti"}
