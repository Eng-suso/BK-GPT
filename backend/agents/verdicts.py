"""Un giudizio gia' dato sulla stessa domanda non si richiede: vale quello di prima.

Un modello interrogato due volte sulle stesse fonti puo' rispondere in due modi
diversi, e il disegno cambierebbe senza che il processo sia cambiato. Il verdetto
si mette da parte con l'impronta di cio' che lo determina - domanda, prompt,
modello, ragionamento, cliente - e la seconda volta si rilegge: stessa domanda,
stesso disegno, nessuna spesa.

Una domanda diversa e' un'impronta diversa, quindi niente resta fermo quando le
fonti cambiano.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable
from threading import Lock
from typing import TYPE_CHECKING, Any, TypeVar

from pydantic import BaseModel

if TYPE_CHECKING:
    from backend.llm import LlmTask

logger = logging.getLogger(__name__)

Verdict = TypeVar("Verdict", bound=BaseModel)


class VerdictMemory:
    """I verdetti messi da parte. `avoided` dice quante chiamate non sono state fatte."""

    def __init__(self) -> None:
        self.avoided = 0
        self._counting = Lock()

    def recall(
        self,
        *,
        task: LlmTask,
        about: str,
        question: Any,
        prompt_version: str,
        schema: type[Verdict],
        ask: Callable[[], Verdict],
    ) -> Verdict:
        """Il verdetto su `question`: quello gia' dato, o uno nuovo che si mette da parte.

        Args:
            task: Il compito, per il profilo e per il registro dei consumi.
            about: Su cosa si giudica, in italiano: e' il nome leggibile della riga.
            question: Cio' che il modello legge, serializzabile in JSON.
            prompt_version: La versione del prompt, schema compreso.
            schema: Il tipo del verdetto.
            ask: La chiamata al modello.

        Un magazzino che non risponde non e' un guasto del giudizio: si chiede e si paga.
        """
        from backend import workspace_database
        from backend.llm import profile_for, record_avoided_call
        from backend.security import get_current_tenant_id

        profile = profile_for(task)
        material = json.dumps(
            {
                "tenant": get_current_tenant_id(),
                "task": task.value,
                "question": question,
                "prompt_version": prompt_version,
                "model": profile.model,
                "reasoning_effort": profile.reasoning_effort,
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        key = hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]
        try:
            stored = workspace_database.source_audits_by_key([key]).get(key)
            known = schema.model_validate(stored) if stored is not None else None
        except Exception:  # noqa: BLE001 - un risparmio mancato non e' un guasto
            logger.warning("verdetto %s non leggibile", task.value, exc_info=True)
            known = None
        if known is not None:
            with self._counting:
                self.avoided += 1
            record_avoided_call(task, prompt_version=prompt_version)
            return known

        verdict = ask()
        try:
            workspace_database.save_source_audit(
                artifact_key=key,
                verdict=verdict.model_dump(mode="json"),
                source_name=about,
                prompt_version=prompt_version,
                model=profile.model,
            )
        except Exception:  # noqa: BLE001 - il verdetto e' comunque in mano
            logger.warning("verdetto %s non messo da parte", task.value, exc_info=True)
        return verdict
