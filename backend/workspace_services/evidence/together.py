"""Le letture di un file lungo, poche alla volta: una alla volta durerebbero piu' del lease della coda."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor

from backend.llm import inherit_operation

_PARALLEL = 4


def read_together[Part, Answer](read: Callable[[Part], Answer], parts: Sequence[Part]) -> list[Answer]:
    """Le risposte, nell'ordine delle parti. La spesa resta all'operazione aperta da chi chiama."""
    with ThreadPoolExecutor(max_workers=_PARALLEL, thread_name_prefix="evidence") as pool:
        return list(pool.map(inherit_operation(read), parts))
