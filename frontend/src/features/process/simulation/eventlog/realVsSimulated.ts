/**
 * Reale contro simulato (B2): i KPI del log reale accanto a quelli di un run,
 * per l'intero processo e per attivita'. Entrambi i lati vengono dallo stesso
 * calcolo del backend (`summarize_log_events`), quindi qui si confronta e basta:
 * nessun KPI viene ricalcolato.
 *
 * Lo scarto e' sempre (simulato - reale) / reale: il reale e' il riferimento.
 * Cio' che il log non sa (inizio delle attivita', costo) non diventa uno zero:
 * la riga resta, marcata come non confrontabile.
 */
import type { EventLogSummary } from "./eventLogTypes";
import type { SimulationSummary } from "../simulationTypes";
import { formatCount } from "../simulationResults";

export type Fidelity = "close" | "calibrate" | "far";
export type GapFormat = "duration" | "rate" | "currency";
export type NotComparable = "noStart" | "noCost" | "noFirstEnable" | "missing";

export type KpiGap = {
  key: "cycleAvg" | "cycleP50" | "cycleP90" | "waitingAvg" | "processingAvg" | "throughput" | "costPerCase";
  format: GapFormat;
  real: number | null;
  simulated: number | null;
  /** (simulato - reale) / reale; null quando il confronto non ha senso. */
  gap: number | null;
  fidelity: Fidelity | null;
  notComparable?: NotComparable;
};

export type ActivityGap = {
  el: string;
  name: string;
  /** Le attivita' del log confluite in questo elemento (piu' di una se aggregate). */
  logNames: string[];
  realCount: number;
  simulatedCount: number;
  realWait: number | null;
  simulatedWait: number | null;
  /** null quando il log non registra l'inizio: la durata contiene l'attesa. */
  realProcessing: number | null;
  simulatedProcessing: number;
  processingGap: number | null;
  waitGap: number | null;
  initialWaitUnobserved?: boolean;
  fidelity: Fidelity | null;
};

export type RealVsSimulated = {
  process: KpiGap[];
  activities: ActivityGap[];
  /** Attivita' del log senza elemento del modello: fuori dal confronto. */
  unmatchedReal: string[];
  /** Attivita' del log abbinate a un elemento che il run non ha mai eseguito. */
  notSimulated: string[];
  /** Elementi simulati che il log non ha mai visto. */
  unobservedSimulated: string[];
  /** Giudizio complessivo: il peggiore fra cycle time medio e P90. */
  fidelity: Fidelity | null;
};

export type ComparableKpis = Record<"cycle" | "p50" | "p90" | "between" | "processing" | "throughput", { real: number; mean: number }>;

/** Replace raw enable-to-end run KPIs with the same observable definitions on both sides. */
export function withComparableKpis(comparison: RealVsSimulated, kpis: ComparableKpis, initialActivities: string[] = []): RealVsSimulated {
  const keys: Partial<Record<KpiGap["key"], keyof ComparableKpis>> = {
    cycleAvg: "cycle", cycleP50: "p50", cycleP90: "p90", waitingAvg: "between",
    processingAvg: "processing", throughput: "throughput",
  };
  const process = comparison.process.map((row) => {
    const key = keys[row.key];
    return key ? gapRow(row.key, row.format, kpis[key].real, kpis[key].mean) : row;
  });
  return {
    ...comparison,
    process,
    activities: comparison.activities.map((row) => initialActivities.includes(row.el)
      ? { ...row, realWait: null, waitGap: null, initialWaitUnobserved: true }
      : row),
    fidelity: worstFidelity(process.filter((row) => row.key === "cycleAvg" || row.key === "cycleP90").map((row) => row.fidelity)),
  };
}

/** Soglie dello scarto relativo: entro il 10% vicino, entro il 25% da calibrare. */
export const FIDELITY_CLOSE = 0.1;
export const FIDELITY_CALIBRATE = 0.25;

export function fidelityOf(gap: number | null): Fidelity | null {
  if (gap === null || !Number.isFinite(gap)) return null;
  // Arrotondato al decimillesimo: 2,2 su 2 e' +10%, non +10,0000001%.
  const size = Math.round(Math.abs(gap) * 10_000) / 10_000;
  if (size <= FIDELITY_CLOSE) return "close";
  return size <= FIDELITY_CALIBRATE ? "calibrate" : "far";
}

const RANK: Record<Fidelity, number> = { close: 0, calibrate: 1, far: 2 };

export function worstFidelity(values: (Fidelity | null)[]): Fidelity | null {
  return values.reduce<Fidelity | null>((worst, value) => {
    if (value === null) return worst;
    return worst === null || RANK[value] > RANK[worst] ? value : worst;
  }, null);
}

export function relativeGap(real: number | null, simulated: number | null): number | null {
  if (real === null || simulated === null || !Number.isFinite(real) || !Number.isFinite(simulated)) return null;
  if (real === 0) return simulated === 0 ? 0 : null;
  return (simulated - real) / real;
}

type Row = Record<string, unknown>;

function num(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function at(source: unknown, ...path: string[]): number | null {
  let current: unknown = source;
  for (const key of path) {
    if (!current || typeof current !== "object") return null;
    current = (current as Row)[key];
  }
  return num(current);
}

function rows(summary: unknown): Row[] {
  const value = summary && typeof summary === "object" ? (summary as Row).byActivity : null;
  return Array.isArray(value) ? value.filter((row): row is Row => Boolean(row) && typeof row === "object") : [];
}

/** Le esecuzioni con l'inizio registrato: solo su quelle si misurano attesa e lavorazione. */
function timedCount(row: Row, count: number): number {
  return num(row.timedCount) ?? count;
}

/** I tempi per attivita' valgono: non con i soli completamenti, ne' nelle analisi `mixed` di prima di `timedCases`. */
function hasActivityTimes(real: EventLogSummary): boolean {
  return real.timing === "start_and_end" || (real.timing === "mixed" && real.timedCases !== undefined);
}

/**
 * Attesa e lavorazione del log, se sono misurate davvero. Non lo sono con i soli
 * completamenti, ne' nelle analisi `mixed` salvate senza `timedCases`: li' la
 * lavorazione contiene ancora l'attesa degli eventi senza inizio.
 */
export function measuredTimes(real: EventLogSummary): { waiting: { avg: number }; processing: { avg: number } } | null {
  return hasActivityTimes(real) && real.waiting && real.processing ? { waiting: real.waiting, processing: real.processing } : null;
}

function gapRow(key: KpiGap["key"], format: GapFormat, real: number | null, simulated: number | null, notComparable?: NotComparable): KpiGap {
  if (notComparable) return { key, format, real, simulated, gap: null, fidelity: null, notComparable };
  if (real === null || simulated === null) return { key, format, real, simulated, gap: null, fidelity: null, notComparable: "missing" };
  const gap = relativeGap(real, simulated);
  return { key, format, real, simulated, gap, fidelity: fidelityOf(gap) };
}

/** Come `normalize` in `bpmn_match.py`: maiuscole, accenti, spazi e punteggiatura non contano. */
function sameName(a: unknown, b: unknown): boolean {
  const plain = (value: unknown) =>
    String(value ?? "").normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  return plain(a) === plain(b);
}

/**
 * Due attivita' omonime del disegno hanno KPI separati; un log reale che scrive
 * lo stesso nome per tutte e due ne riconosce una sola. Contro quel log si
 * confrontano insieme (stessa regola di `_twins_the_log_merges` in `fidelity.py`).
 */
function mergeTwins(simulated: SimulationSummary, real: Row[]): Row[] {
  let merged = rows(simulated);
  for (const { name, els } of simulated.sameNameActivities ?? []) {
    const inGroup = (row: Row) => typeof row.el === "string" && els.includes(row.el);
    const observed = real.filter(inGroup);
    const twins = merged.filter(inGroup);
    const oneElement = new Set(observed.map((row) => row.el)).size === 1;
    if (!twins.length || !oneElement || !observed.some((row) => sameName(row.name, name))) continue;
    const countOf = (row: Row) => num(row.count) ?? 0;
    const count = twins.reduce((sum, row) => sum + countOf(row), 0);
    const mean = (key: string) => (count > 0 ? twins.reduce((sum, row) => sum + (at(row, key, "avg") ?? 0) * countOf(row), 0) / count : 0);
    const together: Row = { el: observed[0].el, name, count, wait: { avg: mean("wait") }, processing: { avg: mean("processing") } };
    merged = [...merged.filter((row) => !inGroup(row)), together];
  }
  return merged;
}

export function compareRealToSimulated(real: EventLogSummary, simulated: SimulationSummary): RealVsSimulated {
  // Con il solo completamento l'attesa non si separa dalla lavorazione: il log
  // mette tutto in lavorazione, quindi nessuno dei due si confronta.
  const noFirstEnable: NotComparable | undefined = real.firstEnableObserved !== true ? "noFirstEnable" : undefined;
  const noEnable: NotComparable | undefined = real.enablementObserved !== true ? "noFirstEnable" : undefined;
  const noTimes: NotComparable | undefined = measuredTimes(real) ? undefined : "noStart";
  const untimed = !hasActivityTimes(real);
  const process: KpiGap[] = [
    gapRow("cycleAvg", "duration", at(real, "cycle", "avg"), at(simulated, "cycle", "avg"), noFirstEnable),
    gapRow("cycleP50", "duration", at(real, "cycle", "p50"), at(simulated, "cycle", "p50"), noFirstEnable),
    gapRow("cycleP90", "duration", at(real, "cycle", "p90"), at(simulated, "cycle", "p90"), noFirstEnable),
    gapRow("waitingAvg", "duration", at(real, "waiting", "avg"), at(simulated, "waiting", "avg"), noTimes ?? noEnable),
    gapRow("processingAvg", "duration", at(real, "processing", "avg"), at(simulated, "processing", "avg"), noTimes),
    gapRow("throughput", "rate", num(real.throughputPerHour), num(simulated.throughputPerHour)),
    gapRow("costPerCase", "currency", real.cost ? num(real.cost.perCase) : null, at(simulated, "cost", "perCase"), real.cost ? undefined : "noCost"),
  ];

  const simulatedByEl = new Map<string, Row>();
  for (const row of mergeTwins(simulated, rows(real))) if (typeof row.el === "string") simulatedByEl.set(row.el, row);

  // Piu' attivita' del log possono finire sullo stesso elemento del modello:
  // si confrontano una volta sola, con medie pesate sulle esecuzioni.
  type Group = { names: string[]; count: number; timed: number; wait: number; processing: number };
  const groups = new Map<string, Group>();
  const unmatchedReal: string[] = [];
  const notSimulated: string[] = [];
  for (const row of rows(real)) {
    const name = typeof row.name === "string" ? row.name : "";
    const el = typeof row.el === "string" ? row.el : null;
    if (!el) {
      unmatchedReal.push(name);
      continue;
    }
    if (!simulatedByEl.has(el)) {
      notSimulated.push(name || el);
      continue;
    }
    const count = num(row.count) ?? 0;
    const group = groups.get(el) ?? { names: [], count: 0, timed: 0, wait: 0, processing: 0 };
    group.names.push(name || el);
    group.count += count;
    const timed = timedCount(row, count);
    group.timed += timed;
    group.wait += (at(row, "wait", "avg") ?? 0) * timed;
    group.processing += (at(row, "processing", "avg") ?? 0) * timed;
    groups.set(el, group);
  }

  const activities: ActivityGap[] = [...groups.entries()].map(([el, group]) => {
    const twin = simulatedByEl.get(el) as Row;
    const mean = (total: number) => (group.timed > 0 ? total / group.timed : null);
    // Con il solo completamento la "lavorazione" del log contiene anche l'attesa.
    const realWait = untimed ? null : mean(group.wait);
    const realProcessing = untimed ? null : mean(group.processing);
    const simulatedWait = realWait === null ? null : at(twin, "wait", "avg");
    const simulatedProcessing = at(twin, "processing", "avg") ?? 0;
    const processingGap = relativeGap(realProcessing, simulatedProcessing);
    const modelName = typeof twin.name === "string" ? twin.name : el;
    return {
      el,
      name: group.names.length === 1 ? group.names[0] : modelName,
      logNames: group.names,
      realCount: group.count,
      simulatedCount: num(twin.count) ?? 0,
      realWait,
      simulatedWait,
      realProcessing,
      simulatedProcessing,
      processingGap,
      waitGap: noEnable ? null : relativeGap(realWait, simulatedWait),
      fidelity: fidelityOf(processingGap),
    };
  });
  // Prima gli scarti piu' grandi: e' li' che il consulente deve guardare.
  activities.sort((a, b) => Math.abs(b.processingGap ?? 0) - Math.abs(a.processingGap ?? 0));

  const unobservedSimulated = [...simulatedByEl.entries()]
    .filter(([el]) => !groups.has(el))
    .map(([el, row]) => (typeof row.name === "string" ? row.name : el));

  return {
    process,
    activities,
    unmatchedReal,
    notSimulated,
    unobservedSimulated,
    fidelity: worstFidelity(process.filter((row) => row.key === "cycleAvg" || row.key === "cycleP90").map((row) => row.fidelity)),
  };
}

/**
 * SIM-17: la lavorazione media di ogni elemento del modello nel log reale,
 * pesata sulle esecuzioni quando piu' attivita' del log finiscono sullo stesso
 * elemento. Con il solo completamento la lavorazione contiene l'attesa: nessun valore.
 */
export function realProcessingByElement(real: EventLogSummary): Map<string, { seconds: number; count: number }> {
  const out = new Map<string, { seconds: number; count: number }>();
  if (!hasActivityTimes(real)) return out;
  const totals = new Map<string, { weighted: number; count: number }>();
  for (const row of rows(real)) {
    const el = typeof row.el === "string" ? row.el : null;
    const count = num(row.count) ?? 0;
    const timed = timedCount(row, count);
    const processing = at(row, "processing", "avg");
    if (!el || timed <= 0 || processing === null) continue;
    const total = totals.get(el) ?? { weighted: 0, count: 0 };
    total.weighted += processing * timed;
    total.count += timed;
    totals.set(el, total);
  }
  for (const [el, total] of totals) out.set(el, { seconds: total.weighted / total.count, count: total.count });
  return out;
}

/** Lo scarto con il segno, nella lingua del consulente: "+12%", "-5%", "0%". */
export function signedPercent(gap: number | null, lang: "it" | "en"): string {
  if (gap === null || !Number.isFinite(gap)) return "—";
  return new Intl.NumberFormat(lang === "it" ? "it-IT" : "en-US", { style: "percent", maximumFractionDigits: 0, signDisplay: "exceptZero" }).format(gap);
}

/** Un conteggio con il plurale giusto e le migliaia separate: "1 caso", "1.000 casi". */
export function countLabel(t: (key: string, options: Record<string, unknown>) => string, key: string, count: number, lang: "it" | "en"): string {
  return t(key, { count, value: formatCount(count, lang) });
}

/** Il log mappato piu' recente: e' il riferimento reale dell'inspector. */
export function latestMappedLog<T extends { status: string; mapped_at: string | null }>(logs: T[] | undefined): T | null {
  return (logs ?? [])
    .filter((log) => log.status === "mapped" && log.mapped_at)
    .sort((a, b) => (b.mapped_at ?? "").localeCompare(a.mapped_at ?? ""))[0] ?? null;
}
