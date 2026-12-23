# Spike: comporre processi indipendenti

Prova citata in `docs/architecture/adr-002-process-hierarchy.md`. Dati sintetici.

`build.py` unisce tre processi e li compila con la catena di DeliR; `run.py` li esegue
con il runner Prosimos (ambiente Python 3.12 di `ops/prosimos/runner`).

```bash
.venv/bin/python ops/prosimos/spike/process_composition/build.py /tmp/composizione
<venv-3.12>/bin/python ops/prosimos/spike/process_composition/run.py /tmp/composizione local_5,e2e_5,local_7,e2e_7 10
```

L'intervallo stampato vale per 10 semi: con un altro numero va cambiato il valore t (2,262).
