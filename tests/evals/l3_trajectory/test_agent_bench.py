"""E1: il banco di prova degli agenti sul modello vero.

A pagamento, quindi con il doppio permesso dei test live (`tests/live_llm.py`):
`DELIR_LIVE_LLM=1`, e il modello dei test oppure
`DELIR_TEST_LLM_ALLOW_OPENAI=1` per misurare il modello di produzione.

    DELIR_LIVE_LLM=1 DELIR_TEST_LLM_ALLOW_OPENAI=1 \\
        pytest tests/evals/l3_trajectory/test_agent_bench.py -s

`DELIR_BENCH_ONLY=id1,id2` fa girare solo quei compiti; `DELIR_BENCH_TENANT=<tenant>`
riusa l'azienda di prova di un giro precedente (il tenant lo stampa il giro).
`DELIR_BENCH_REASONING=low|medium|high` sceglie il livello di ragionamento del
turno, come il selettore della chat (default: quello della chat).
`DELIR_BENCH_REPEATS=N` (default 1) fa girare ogni compito N volte: il rapporto
aggiunge successo per giro, intervallo al 95% e compiti instabili
(`repeats.py`). Per dire raggiunta una meta servono almeno 3 giri.

E2: ogni compito passa anche dal giudice (`judged.py`): compito portato a
termine, qualita' e aderenza del piano. `DELIR_BENCH_JUDGE=0` lo salta.
`DELIR_BENCH_LABELS=<file.json>` ({id del compito: true/false}, la rilettura di
un umano) aggiunge al riassunto l'accordo del giudice con l'umano. Il giudice
gira sul modello di `eval_judge`: diverso da quello dell'agente con
`LLM_TASK_MODELS_JSON`, altrimenti il rapporto lo segnala. Il rapporto finisce in
`tests/evals/l3_trajectory/reports/` (fuori dal repository): numeri per
compito, e il riassunto con successo dei compiti, percorso, risposta e costo.

Non e' un gate: misura. Il test fallisce solo se il banco non riesce a girare
(nessun compito, nessun turno completato), non se un compito va male o finisce
in errore - quello e' il dato, e il rapporto lo conta in `errors`.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from tests.evals.l3_trajectory.bench import (
    tenant,
    load_bench_tasks,
    load_world,
    run_task,
    score_task,
    seed_world,
    summarize,
)
from tests.evals.l3_trajectory.repeats import summarize_repeats
from tests.evals.l3_trajectory.judged import (
    completion_agreement,
    judge_failed,
    judge_run,
    summarize_judgements,
)
from tests.live_llm import skip_unless_live

pytestmark = pytest.mark.live_llm
skip_unless_live()

HERE = Path(__file__).resolve().parent
REPORTS = HERE / "reports"


def test_the_agents_on_the_bench():
    from backend.llm import LlmTask
    from backend.llm.prices import price_for
    from backend.llm.tasks import profile_for
    from backend.settings import settings

    only = {item for item in os.environ.get("DELIR_BENCH_ONLY", "").split(",") if item}
    tasks = [task for task in load_bench_tasks(HERE / "trajectories.json") if not only or task.expected.id in only]
    assert tasks, "nessun compito da far girare"

    reuse = os.environ.get("DELIR_BENCH_TENANT", "").strip()
    world = load_world(reuse) if reuse else seed_world()
    print(f"\nazienda di prova: {world.tenant_id}")
    judging = os.environ.get("DELIR_BENCH_JUDGE", "1") != "0"
    reasoning = os.environ.get("DELIR_BENCH_REASONING", "").strip() or None
    print(f"ragionamento: {reasoning or 'default della chat'}")
    repeats = max(1, int(os.environ.get("DELIR_BENCH_REPEATS", "1") or 1))
    rounds: list[list] = []
    judgements = []
    for round_index in range(repeats):
        round_scores = []
        for task in tasks:
            run = run_task(task, world, reasoning_effort=reasoning)
            score = score_task(task, run)
            round_scores.append(score)
            # Il giudice legge solo il primo giro: i giri dopo misurano la
            # varianza del percorso e della risposta, e giudicarli tutti
            # moltiplicherebbe il costo senza cambiare l'accordo con l'umano.
            if judging and round_index == 0:
                # Un giudizio che fallisce non butta i turni gia' pagati: il compito
                # resta senza voto, e il riassunto conta i giudizi mancati.
                try:
                    with tenant(world.tenant_id):
                        judgements.append(judge_run(task, run))
                except Exception as exc:  # noqa: BLE001 - qualunque guasto del giudice e' un dato
                    judgements.append(judge_failed(task.expected.id, exc))
            print(
                f"\n[{'ok' if score.passed else 'NO'}] giro {round_index + 1}/{repeats} {task.expected.id}: "
                f"{json.dumps(score.as_dict(), ensure_ascii=False)[:600]}"
            )
        rounds.append(round_scores)
    scores = [score for round_scores in rounds for score in round_scores]

    model = settings.openai_model
    price = price_for(model)
    summary = summarize(
        scores,
        price={
            "input": float(price.input),
            "output": float(price.output),
            "cached_input": float(price.cached_input if price.cached_input is not None else price.input),
        }
        if price
        else None,
    )
    # `summarize` conta i turni di tutti i giri; i compiti restano quelli del banco.
    summary |= {"tasks": len(tasks), "runs": len(scores)} | summarize_repeats(rounds)
    if judging:
        judge_model = profile_for(LlmTask.EVAL_JUDGE).model
        summary |= summarize_judgements(judgements, [score.run.plan for score in rounds[0]])
        summary["judge_model"] = judge_model
        # L'agente della chat gira sul modello del suo compito, non per forza su openai_model.
        summary["judge_same_model_as_agent"] = judge_model == profile_for(LlmTask.CHAT_TURN).model
        labels_path = os.environ.get("DELIR_BENCH_LABELS", "").strip()
        if labels_path:
            labels = json.loads(Path(labels_path).read_text(encoding="utf-8"))
            summary["judge_agreement"] = completion_agreement(judgements, labels)
    REPORTS.mkdir(exist_ok=True)
    report = {
        "model": model,
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "summary": summary,
        "tasks": [
            score.as_dict()
            | {"round": index // len(tasks) + 1}
            | (judgements[index].as_dict() if judging and index < len(judgements) else {})
            for index, score in enumerate(scores)
        ],
    }
    (REPORTS / f"bench-{time.strftime('%Y%m%d-%H%M%S')}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\n" + json.dumps(summary, ensure_ascii=False, indent=2))
    assert summary["errors"] < len(scores), "l'agente non ha completato nessun turno"
