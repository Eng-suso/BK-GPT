import React from "react";
import { useTranslation } from "react-i18next";
import { Check, ClipboardCopy, Gauge, RotateCcw } from "lucide-react";

import { EmptyState } from "@/components/feedback";
import { StatusIndicator, type StatusTone } from "@/components/status";
import { Button } from "@/ui/button";
import { Input } from "@/ui/input";

import {
  applyAlternative,
  applyMeasured,
  applyMeasuredRows,
  confirmParameter,
  confirmParameters,
  confirmableKeys,
  editParameter,
  measurableRows,
  parameterRows,
  validParameter,
  type MeasuredLog,
  type ParameterRow,
  type ParameterStatus,
} from "./parameterReview";
import { logName, type MeasuredParameters } from "./eventlog/eventLogTypes";
import type { ScenarioDraft } from "./simulationScenario";
import type { ScenarioTemplate, SimulationParameters } from "./simulationTypes";

const TONE: Record<ParameterStatus, StatusTone> = { review: "warning", missing: "pending", confirmed: "ok" };

/** La prima sezione dello scenario: i valori da verificare, quelli che mancano e quelli confermati. */
export function ParameterReview({ template, draft, parameters, loading, measured, onChange }: {
  template: ScenarioTemplate | null;
  draft: ScenarioDraft;
  parameters: SimulationParameters | null;
  loading: boolean;
  measured: MeasuredParameters | null;
  onChange: (next: ScenarioDraft) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const log = measured?.event_log ?? null;
  const [copied, setCopied] = React.useState(false);
  const rows = parameterRows({ draft, template, proposals: parameters?.proposals ?? [], measured: measured?.parameters ?? [] });
  const of = (status: ParameterStatus) => rows.filter((row) => row.status === status);
  const [review, missing, confirmed] = [of("review"), of("missing"), of("confirmed")];
  const ready = confirmableKeys(rows);
  const measurable = log ? measurableRows(rows) : [];
  const questions = [...missing, ...review.filter((row) => row.reasons.includes("conflict"))];

  const copy = async () => {
    const text = questions.map((row) => `- ${t(`simulation.review.request.${row.kind}`, { name: row.name, branch: row.branch })}`).join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  const list = (items: ParameterRow[], label: string) => (
    <ul aria-label={label} className="grid gap-2">
      {items.map((row) => <Row key={row.key} row={row} draft={draft} log={log} onChange={onChange} />)}
    </ul>
  );

  return (
    <div className="grid gap-4" data-parameter-review>
      <div className="grid gap-2">
        <p className="text-sm text-muted-foreground">{t("simulation.review.intro")}</p>
        {log && <p className="text-sm text-foreground">{t("simulation.review.log", { log: logName(log) })}</p>}
        {loading && <p role="status" className="text-sm text-muted-foreground">{t("simulation.review.loading")}</p>}
        {parameters?.method === "lexical" && parameters.sources > 0 && <p className="text-sm text-[var(--state-warning-text)]">{t("simulation.review.lexical")}</p>}
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" size="sm" disabled={ready.length === 0} onClick={() => onChange(confirmParameters(draft, ready))}>
            <Check aria-hidden className="size-4" />{t("simulation.review.confirmAll", { count: ready.length })}
          </Button>
          {log && measurable.length > 0 && (
            <Button type="button" size="sm" variant="outline" onClick={() => onChange(applyMeasuredRows(draft, measurable, log))}>
              <Gauge aria-hidden className="size-4" />{t("simulation.review.useAllMeasured", { count: measurable.length })}
            </Button>
          )}
          <Button type="button" size="sm" variant="outline" disabled={questions.length === 0} onClick={() => void copy()}>
            <ClipboardCopy aria-hidden className="size-4" />{t("simulation.review.copyRequests", { count: questions.length })}
          </Button>
          <span role="status" className="text-xs text-muted-foreground">{copied ? t("simulation.review.copied") : ""}</span>
        </div>
      </div>
      {rows.length === 0 && !loading && <EmptyState variant="inline" title={t("simulation.review.empty")} />}
      {review.length > 0 && <Group title={t("simulation.review.group.review")} count={review.length}>{list(review, t("simulation.review.group.review"))}</Group>}
      {missing.length > 0 && <Group title={t("simulation.review.group.missing")} count={missing.length} hint={t("simulation.review.missingHint")}>{list(missing, t("simulation.review.group.missing"))}</Group>}
      {confirmed.length > 0 && (
        <details open={review.length + missing.length === 0} className="rounded-md border border-border px-3 py-2">
          <summary className="cursor-pointer text-sm font-medium text-foreground">{t("simulation.review.group.confirmed")} · {confirmed.length}</summary>
          <div className="mt-3">{list(confirmed, t("simulation.review.group.confirmed"))}</div>
        </details>
      )}
    </div>
  );
}

function Group({ title, count, hint, children }: { title: string; count: number; hint?: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-2">
      <h4 className="text-sm font-medium text-foreground">{title} · {count}</h4>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
      {children}
    </section>
  );
}

function Row({ row, draft, log, onChange }: { row: ParameterRow; draft: ScenarioDraft; log: MeasuredLog | null; onChange: (next: ScenarioDraft) => void }) {
  const { t, i18n } = useTranslation("process");
  const amount = (value: number) => `${new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 2 }).format(value)} ${t(`simulation.review.unit.${row.kind}`)}`;
  const label = t(`simulation.review.kind.${row.kind}`);
  const subject = [row.name, row.branch].filter(Boolean).join(" · ");
  const full = subject ? `${label} · ${subject}` : label;
  const valid = validParameter(row.kind, row.value);
  // Una lettura in uso si mostra come fonte; più letture, o una non inserita, sono una scelta.
  const inUse = row.origin === "interview";
  const choices = inUse ? [] : row.alternatives;
  const { measured } = row;
  const gap = row.gap === null ? 0 : Math.round(row.gap * 100);

  return (
    <li data-parameter={row.key} className="grid gap-2 rounded-lg border border-border bg-card p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="break-words text-sm font-medium text-foreground">{subject || label}</p>
          <p className="text-xs text-muted-foreground">{[subject ? label : null, t(`simulation.review.origin.${row.origin}`)].filter(Boolean).join(" · ")}</p>
        </div>
        <StatusIndicator tone={TONE[row.status]} label={t(`simulation.review.status.${row.status}`)} />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <ValueInput key={row.value} value={row.value} label={full} valid={valid} onCommit={(value) => onChange(editParameter(draft, row.key, value))} />
        <span className="text-sm text-muted-foreground">{t(`simulation.review.unit.${row.kind}`)}</span>
        {row.status !== "confirmed" && (choices.length === 0 || row.origin === "log") && (
          <Button type="button" size="sm" variant="outline" disabled={!valid} aria-label={`${t("simulation.review.confirm")} ${full}`} onClick={() => onChange(confirmParameter(draft, row.key))}>
            <Check aria-hidden className="size-4" />{t("simulation.review.confirm")}
          </Button>
        )}
        {row.restorable !== null && (
          <Button type="button" size="sm" variant="ghost" aria-label={`${t("simulation.review.restore")} ${full}`} onClick={() => onChange(editParameter(draft, row.key, row.restorable!))}>
            <RotateCcw aria-hidden className="size-4" />{t("simulation.review.restore")} ({amount(row.restorable)})
          </Button>
        )}
      </div>
      {!valid && <p role="alert" className="text-xs font-medium text-destructive">{t(`simulation.review.invalid.${row.kind}`)}</p>}
      {row.reasons.map((reason) => <p key={reason} className="text-xs text-[var(--state-warning-text)]">{t(`simulation.review.reason.${reason}`)}</p>)}
      {inUse && row.alternatives.map((a) => <Quote key={a.claim_id} text={a.quote || a.statement} file={a.source_name} />)}
      {choices.length > 0 && (
        <ul aria-label={`${t("simulation.review.choices")} ${full}`} className="grid gap-2">
          {choices.map((a) => (
            <li key={`${a.claim_id}-${a.value}`} className="grid gap-1.5 rounded-md border border-dashed border-border p-2.5">
              <Quote text={a.quote || a.statement} file={a.source_name} />
              <Button type="button" size="sm" variant="outline" className="justify-self-start" disabled={!validParameter(row.kind, a.value)}
                aria-label={`${t("simulation.review.use", { value: amount(a.value) })} ${full}`} onClick={() => onChange(applyAlternative(draft, row.key, a, true))}>
                {t("simulation.review.use", { value: amount(a.value) })}
              </Button>
            </li>
          ))}
        </ul>
      )}
      {measured && log && (
        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-2 text-xs text-muted-foreground" data-measured>
          <span>
            <span className="font-medium text-foreground">{t("simulation.review.measured", { value: amount(measured.value) })}</span>
            {gap ? ` (${gap > 0 ? "+" : "−"}${Math.abs(gap)}%)` : ""} · {t(`simulation.review.observations.${row.kind}`, { count: measured.observations })}
          </span>
          {row.origin !== "log" && (
            <Button type="button" size="sm" variant="ghost" disabled={!validParameter(row.kind, measured.value)} aria-label={`${t("simulation.review.useMeasured")} ${full}`}
              onClick={() => onChange(applyMeasured(draft, row.key, measured, log, true))}>
              {t("simulation.review.useMeasured")}
            </Button>
          )}
          {row.origin !== "log" && measured.reasons.map((reason) => <p key={reason} className="w-full">{t(`simulation.review.reason.${reason}`)}</p>)}
        </div>
      )}
    </li>
  );
}

/** Si salva uscendo dal campo o con Invio: a metà numero la riga cambierebbe gruppo sotto le dita. */
function ValueInput({ value, label, valid, onCommit }: { value: number; label: string; valid: boolean; onCommit: (value: number) => void }) {
  const [text, setText] = React.useState(String(value));
  const commit = () => {
    // Un campo svuotato torna al valore di prima.
    if (text.trim() === "" || !Number.isFinite(Number(text))) setText(String(value));
    else if (Number(text) !== value) onCommit(Number(text));
  };
  return (
    <Input className="h-9 w-28" type="number" step="any" min={0} value={text} aria-label={label} aria-invalid={valid ? undefined : true}
      onChange={(event) => setText(event.target.value)} onBlur={commit} onKeyDown={(event) => { if (event.key === "Enter") commit(); }} />
  );
}

function Quote({ text, file }: { text: string; file: string }) {
  return <p className="text-xs text-muted-foreground"><q className="text-foreground">{text}</q> · {file}</p>;
}
