"""ELK (Eclipse Layout Kernel) inside Python.

ELK's layered algorithm places nodes in columns, orders them to keep crossings
down and routes flows orthogonally: the work a diagramming tool does when it
draws a process the way a person would. It runs here from its JavaScript
build (elkjs 0.9.3, EPL-2.0, `vendor/elkjs`) in an embedded V8 engine
(`mini-racer`), so the backend stays one Python process and needs no Node.

`layout(graph)` takes and returns ELK's JSON graph format.
"""

from __future__ import annotations

import json
import threading
from functools import lru_cache
from pathlib import Path

ELK_BUNDLE = Path(__file__).with_name("vendor") / "elkjs" / "elk.bundled.js"
ELK_VERSION = "0.9.3"
_LAYOUT_TIMEOUT_SECONDS = 30

# One V8 isolate serves one thread at a time.
_lock = threading.Lock()


@lru_cache(maxsize=1)
def _context():
    from py_mini_racer import MiniRacer

    context = MiniRacer()
    # The bundle runs as a CommonJS module under a Node-like `global`; with no
    # browser `self` it uses its synchronous in-process worker.
    context.eval("var global = this; var module = {exports: {}}; var exports = module.exports;")
    # ELK only defers its fake worker's reply to the next turn. mini-racer's own
    # timer fails on an immediate timeout, so the turn is a microtask.
    context.eval(
        "setTimeout = function (callback) { Promise.resolve().then(callback); return 0; };"
        "clearTimeout = function () {};"
    )
    context.eval(ELK_BUNDLE.read_text(encoding="utf-8"))
    context.eval("var elk = new module.exports();")
    return context


def layout(graph: dict) -> dict:
    """Run ELK on `graph` and return it with positions and routes."""
    with _lock:
        promise = _context().eval(f"elk.layout({json.dumps(graph)}).then(function (g) {{ return JSON.stringify(g); }})")
        return json.loads(promise.get(timeout=_LAYOUT_TIMEOUT_SECONDS))
