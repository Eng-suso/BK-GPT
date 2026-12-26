import { useId, useRef, useState } from "react";
import { ArrowRight, Check, Database, X } from "lucide-react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { ROUTES } from "@/app/routes";
import { InlineNotice } from "@/components/feedback";
import { useLang } from "@/features/process/simulation/eventlog/useLang";
import { formatCount, formatDuration } from "@/features/process/simulation/simulationResults";
import type { ProjectProcess } from "@/contracts/workspace";
import { httpErrorMessage } from "@/lib/http";
import { Badge } from "@/ui/badge";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";
import {
  LINKED_CASES_PER_PAGE, PASSAGE_TONES, useChooseLink, useLinkedCases,
  type LinkFinding, type Passage, type ProcessLink, type ProcessLog, type SetAside,
} from "../processLinks";
import type { HandoffContent } from "../handoffContents";
import { useDecideHandoff } from "../savedHandoffs";
import { AddPassage } from "./AddPassage";
import { PassageContent } from "./PassageContent";

/** Prima cio' che puo' costare di piu'; i casi regolari in fondo. */
const FINDINGS: LinkFinding[] = ["before", "not_arrived", "no_origin", "during", "after"];
const SIGNALS = new Set<LinkFinding>(["before", "not_arrived", "no_origin"]);

const countOf = (link: ProcessLink, finding: LinkFinding) =>
  finding === "not_arrived" ? link.sent.missing : finding === "no_origin" ? link.received.missing : link[finding];

type Logs = Map<string, ProcessLog>;

function PassageBadge({ passage }: { passage: Passage }) {
  const { t } = useTranslation("projects");
  return <Badge variant="outline" className="passage-badge" data-state={passage.state}>{t(`passages.state.${passage.state}`)}</Badge>;
}

/** Che cosa vogliono dire i tratti delle frecce che si vedono. */
export function PassageLegend({ passages }: { passages: Passage[] }) {
  const { t } = useTranslation("projects");
  const has = (tone: "green" | "blue" | "red" | undefined) => passages.some(({ state }) => PASSAGE_TONES[state] === tone);
  return <>
    {has("green") && <span className="flex items-center gap-2"><span className="architecture-legend-line" data-tone="green" aria-hidden="true" />{t("passages.legend.seen")}</span>}
    {has("blue") && <span className="flex items-center gap-2"><span className="architecture-legend-line" data-tone="blue" aria-hidden="true" />{t("passages.state.agreed")}</span>}
    {has("red") && <span className="flex items-center gap-2"><span className="architecture-legend-line" data-tone="red" aria-hidden="true" />{t("passages.legend.contradicted")}</span>}
    {has(undefined) && <span className="flex items-center gap-2"><span className="architecture-legend-line" aria-hidden="true" />{t("architecture.suggestedLegend")}</span>}
  </>;
}

type PassageListProps = { clientId: string; passages: Passage[]; indirect: number; setAside: SetAside; rejected: SetAside; logs: Logs;
  /** Fra quali processi il consulente puo' aggiungere un collegamento, e quelli gia' disegnati. */
  processes: ProjectProcess[]; drawn: Passage[]; focusId?: string;
  /** Che cosa passa fra i processi; manca finche' non si e' letto, e allora non si puo' scrivere. */
  contents?: HandoffContent[];
};

/** Le frecce una per una, a parole: lo stato, quanti casi, quanto si aspetta, e la decisione del consulente. */
export function PassageList({ clientId, passages, indirect, setAside, rejected, logs, processes, drawn, focusId, contents }: PassageListProps) {
  const { t } = useTranslation("projects");
  const title = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  // La riga decisa cambia posto o sparisce: chi usa la tastiera riparte dall'elenco.
  const toList = () => heading.current?.focus();
  const agreed = passages.filter(passage => passage.saved?.state === "confirmed").length;
  const seen = passages.filter(passage => passage.state === "confirmed" || passage.state === "found").length;
  return (
    <section aria-labelledby={title} className="passage-list grid gap-3 border-t border-border p-4 sm:px-5">
      <div>
        <h3 id={title} ref={heading} tabIndex={-1} className="text-sm font-semibold outline-none">{t("passages.title")}</h3>
        {passages.length ? <p className="text-xs text-muted-foreground">{t("passages.summary", { seen, total: passages.length })} {agreed > 0 ? t("passages.agreed", { count: agreed }) : null} {t("passages.hint")}</p> : <p className="text-xs text-muted-foreground">{t("passages.none")}</p>}
      </div>
      <AddPassage key={focusId} clientId={clientId} processes={processes} passages={drawn} focusId={focusId} onAdded={toList} />
      <ul className="grid gap-2">
        {passages.map(passage => (
          <li key={passage.from.id + ">" + passage.to.id} className="passage-item grid grid-cols-[minmax(0,1fr)] gap-2 p-3" data-state={passage.state}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong className="flex min-w-0 flex-wrap items-center gap-1.5 text-sm font-medium">
                <span className="break-words">{passage.from.name}</span><ArrowRight aria-hidden className="size-3.5 shrink-0 text-muted-foreground" /><span className="break-words">{passage.to.name}</span>
              </strong>
              <PassageBadge passage={passage} />
            </div>
            {passage.events.length > 0 && <p className="text-xs font-medium">{passage.events.join(" · ")}</p>}
            <PassageOrigin passage={passage} />
            {contents && <PassageContent clientId={clientId} from={passage.from} to={passage.to} content={contents.find(one => one.from_process_id === passage.from.id && one.to_process_id === passage.to.id)} />}
            <PassageEvidence clientId={clientId} passage={passage} logs={logs} onRejected={toList} />
          </li>
        ))}
      </ul>
      {indirect > 0 && <p className="text-xs text-muted-foreground">{t("passages.indirect", { count: indirect })}</p>}
      {setAside.map(([one, other]) => <SetAsidePair key={`${one.id}>${other.id}`} clientId={clientId} one={one} other={other} />)}
      {rejected.map(([from, to]) => <RejectedPair key={`${from.id}>${to.id}`} clientId={clientId} from={from} to={to} onRestored={toList} />)}
    </section>
  );
}

/** La freccia c'e' solo perche' l'ha messa il consulente: tolta la sua parola, non resta. */
const byHand = ({ saved, state, events, link }: Passage) =>
  saved?.origin === "consultant" && saved.state === "confirmed" && state === "agreed" && !events.length && !link?.chosen;

/** Da dove viene una freccia che nessun evento comune spiega, o perche' e' di nuovo da confermare. */
function PassageOrigin({ passage }: { passage: Passage }) {
  const { t } = useTranslation("projects");
  const { saved } = passage;
  if (!saved) return null;
  if (saved.missing_events.length) return <p className="text-xs font-medium">{t("passages.eventGone", { count: saved.missing_events.length, names: saved.missing_events.join(", ") })}</p>;
  if (byHand(passage)) return <p className="text-xs text-muted-foreground">{t("passages.byHand")}</p>;
  return saved.origin === "split" ? <p className="text-xs text-muted-foreground">{t(saved.goes_back ? "passages.fromSplitBack" : "passages.fromSplit")}</p> : null;
}

/** I pulsanti della decisione, primi nella riga: vale anche senza dati, e si puo' cambiare quando si vuole. */
function Decision({ clientId, passage, onRejected }: { clientId: string; passage: Passage; onRejected: () => void }) {
  const { t } = useTranslation("projects");
  const { from, to, saved } = passage;
  const decide = useDecideHandoff(clientId, from.id, to.id);
  const added = byHand(passage);
  const pair = t("passages.pair", { from: from.name, to: to.name });
  const confirmed = saved?.state === "confirmed";
  return (
    <>
      {added ? null : <Button size="sm" variant="outline" aria-label={`${t(confirmed ? "passages.undo" : "passages.confirm")}: ${pair}`} disabled={decide.isPending} onClick={() => decide.mutate(confirmed ? "undo" : "confirmed")}>
        {confirmed ? null : <Check aria-hidden />}{t(confirmed ? "passages.undo" : "passages.confirm")}
      </Button>}
      <Button size="sm" variant="outline" aria-label={`${t(added ? "passages.remove" : "passages.reject")}: ${pair}`} disabled={decide.isPending} onClick={() => decide.mutate(added ? "undo" : "rejected", { onSuccess: onRejected })}>
        <X aria-hidden />{t(added ? "passages.remove" : "passages.reject")}
      </Button>
      {decide.isError ? <InlineNotice tone="error" className="order-last basis-full" title={t("passages.saveFailed")}>{httpErrorMessage(decide.error, t("passages.saveFailed"))}</InlineNotice> : null}
    </>
  );
}

function RejectedPair({ clientId, from, to, onRestored }: { clientId: string; from: Passage["from"]; to: Passage["from"]; onRestored: () => void }) {
  const { t } = useTranslation("projects");
  const decide = useDecideHandoff(clientId, from.id, to.id);
  const names = { from: from.name, to: to.name };
  return (
    <div className="grid gap-2">
      <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        {t("passages.rejected", names)}
        <Button size="sm" variant="ghost" disabled={decide.isPending} aria-label={`${t("passages.restore")}: ${t("passages.pair", names)}`} onClick={() => decide.mutate("undo", { onSuccess: onRestored })}>{t("passages.restore")}</Button>
      </p>
      {decide.isError ? <InlineNotice tone="error" title={t("passages.saveFailed")}>{httpErrorMessage(decide.error, t("passages.saveFailed"))}</InlineNotice> : null}
    </div>
  );
}

function SetAsidePair({ clientId, one, other }: { clientId: string; one: Passage["from"]; other: Passage["from"] }) {
  const { t } = useTranslation("projects");
  const choose = useChooseLink(clientId, one.id, other.id);
  return (
    <div className="grid gap-2">
      <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        {t("passages.setAside", { one: one.name, other: other.name })}
        <Button size="sm" variant="ghost" disabled={choose.isPending} aria-label={`${t("passages.auto")}: ${one.name}, ${other.name}`} onClick={() => choose.mutate("auto")}>{t("passages.auto")}</Button>
      </p>
      {choose.isError && <InlineNotice tone="error" title={t("passages.saveFailed")}>{httpErrorMessage(choose.error, t("passages.saveFailed"))}</InlineNotice>}
    </div>
  );
}

/** Che cosa dicono i dati di una freccia, e un clic per vedere i casi o correggere il codice. */
export function PassageEvidence({ clientId, passage, logs, onRejected }: { clientId: string; passage: Passage; logs: Logs; onRejected: () => void }) {
  const { t } = useTranslation("projects");
  const lang = useLang();
  const [open, setOpen] = useState(false);
  const { link, reason, state, missing } = passage;
  const names = { from: passage.from.name, to: passage.to.name };
  const pair = t("passages.pair", names);
  const bothRead = [passage.from, passage.to].every(process => logs.get(process.id)?.state === "ready");
  const duration = (seconds: number) => formatDuration(seconds, lang);
  return (
    <div className="passage-evidence grid gap-2">
      <p className="text-xs leading-relaxed text-muted-foreground empty:hidden">
        {reason && t(`passages.reason.${reason}`, { ...names, names: missing.map(process => process.name).join(", ") })}
        {!reason && link && <>
          {t("passages.passed", { ...names, linked: formatCount(link.received.linked, lang), cases: formatCount(link.received.cases, lang) })}{" "}
          {link.wait ? t("passages.wait", { typical: duration(link.wait.typical), p90: duration(link.wait.p90) }) : t("passages.noWait", names)}
          {state === "found" && <> {t("passages.notDrawn")}</>}
        </>}
      </p>
      <div className="flex flex-wrap items-center gap-1.5">
        <Decision clientId={clientId} passage={passage} onRejected={onRejected} />
        {bothRead && <Button size="sm" variant="outline" aria-expanded={open} aria-label={`${t(open ? "passages.close" : link ? "passages.details" : "passages.choose")}: ${pair}`} onClick={() => setOpen(!open)}>
            {t(open ? "passages.close" : link ? "passages.details" : "passages.choose")}
        </Button>}
        {reason === "no_data" && missing.map(process => (
          <Button key={process.id} size="sm" variant="ghost" className="h-auto min-h-8 max-w-full whitespace-normal text-start" asChild>
            <Link to={ROUTES.projects.simulation(process.projectId, process.id, "workspace?panel=eventLog")}><Database aria-hidden />{t(logs.get(process.id)?.state === "no_log" ? "passages.addData" : "passages.finishData", { name: process.name })}</Link>
          </Button>
        ))}
      </div>
      {open && bothRead && <div className="passage-detail grid gap-3 border-t border-border pt-3">
        {link && link.codes > 0 && <LinkCases clientId={clientId} passage={passage} link={link} logs={logs} />}
        <CodeChoice clientId={clientId} passage={passage} logs={logs} />
      </div>}
    </div>
  );
}

/** I nomi nel verso dei dati: se smentiscono la freccia, chi viene prima e' l'altro. */
function inDataOrder(passage: Passage, link: ProcessLink) {
  const turned = link.from_process_id !== passage.from.id;
  return turned ? { from: passage.to, to: passage.from } : { from: passage.from, to: passage.to };
}

function LinkCases({ clientId, passage, link, logs }: { clientId: string; passage: Passage; link: ProcessLink; logs: Logs }) {
  const { t } = useTranslation("projects");
  const lang = useLang();
  const { from, to } = inDataOrder(passage, link);
  const names = { from: from.name, to: to.name };
  const [shown, setShown] = useState<LinkFinding | null>(null);
  const present = FINDINGS.filter(finding => countOf(link, finding) > 0);
  const unknown = link.sent.outside + link.sent.uncoded + link.received.outside + link.received.uncoded;
  return (
    <div className="grid gap-2">
      <ul className="grid gap-1.5" aria-label={t("passages.findings")}>
        {present.map(finding => (
          <li key={finding} className="grid gap-2">
            <button type="button" className="passage-finding" data-signal={SIGNALS.has(finding) || undefined} aria-expanded={shown === finding} onClick={() => setShown(shown === finding ? null : finding)}>
              <strong>{formatCount(countOf(link, finding), lang)}</strong><span>{t(`passages.finding.${finding}`, names)}</span>
            </button>
            {shown === finding && <CaseTable key={finding} clientId={clientId} from={from} to={to} finding={finding} logs={logs} />}
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted-foreground">
        {present.some(finding => SIGNALS.has(finding)) && t("passages.signals")}{" "}
        {unknown > 0 && t("passages.unknown", { count: unknown, value: formatCount(unknown, lang) })}
      </p>
    </div>
  );
}

function CaseTable({ clientId, from, to, finding, logs }: { clientId: string; from: Passage["from"]; to: Passage["to"]; finding: LinkFinding; logs: Logs }) {
  const { t, i18n } = useTranslation("projects");
  const lang = useLang();
  const [page, setPage] = useState(0);
  const query = useLinkedCases(clientId, from.id, to.id, finding, page);
  if (query.isError) {
    return <InlineNotice tone="error" title={t("passages.casesFailed")} action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("passages.retry")}</Button>}>{httpErrorMessage(query.error, t("passages.casesFailed"))}</InlineNotice>;
  }
  if (!query.data) return <Skeleton className="h-24 w-full" />;
  const { cases, total } = query.data;
  const begin = page * LINKED_CASES_PER_PAGE;
  // L'ora di ogni file, non quella di chi guarda.
  const when = (moment: string | null, process: Passage["from"]) => moment
    ? new Intl.DateTimeFormat(i18n.language, { dateStyle: "medium", timeStyle: "short", timeZone: logs.get(process.id)?.timezone ?? undefined }).format(new Date(moment)) : null;
  const shown = [finding !== "no_origin" && from, finding !== "not_arrived" && to].filter(process => process !== false);
  // Quando il codice e' gia' il nome del caso, una colonna in piu' ripete soltanto.
  const named = cases.every(row => [row.from_case, row.to_case].every(name => name === null || name.toUpperCase() === row.code?.toUpperCase()));
  return (
    <div className="grid gap-2" aria-busy={query.isFetching || undefined}>
      <div className="passage-cases" role="region" tabIndex={0} aria-label={t(`passages.finding.${finding}`, { from: from.name, to: to.name })}>
        <table>
          <thead><tr>
            {!named && <th scope="col">{t("passages.code")}</th>}
            {shown.map(process => <th key={process.id} scope="col">{t("passages.caseOf", { name: process.name })}</th>)}
            {finding === "after" && <th scope="col">{t("passages.waited")}</th>}
          </tr></thead>
          <tbody>
            {cases.map(row => (
              <tr key={`${row.from_case}>${row.to_case}`}>
                {!named && <th scope="row">{row.code?.toUpperCase()}</th>}
                {shown.map(process => (
                  <td key={process.id}>
                    {process.id === from.id ? row.from_case : row.to_case}
                    <small>{t(process.id === from.id ? "passages.endOf" : "passages.startOf")}: {when(process.id === from.id ? row.from_end : row.to_start, process)}</small>
                  </td>
                ))}
                {finding === "after" && row.from_end && row.to_start && <td>{formatDuration((Date.parse(row.to_start) - Date.parse(row.from_end)) / 1000, lang)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {total > LINKED_CASES_PER_PAGE && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <Button size="sm" variant="outline" disabled={page === 0} onClick={() => setPage(page - 1)}>{t("passages.previous")}</Button>
          <span>{t("passages.page", { from: formatCount(begin + 1, lang), to: formatCount(begin + cases.length, lang), total: formatCount(total, lang) })}</span>
          <Button size="sm" variant="outline" disabled={begin + LINKED_CASES_PER_PAGE >= total} onClick={() => setPage(page + 1)}>{t("passages.next")}</Button>
        </div>
      )}
    </div>
  );
}

function CodeChoice({ clientId, passage, logs }: { clientId: string; passage: Passage; logs: Logs }) {
  const { t } = useTranslation("projects");
  const { link, from, to, reason } = passage;
  const straight = link?.from_process_id === from.id;
  const columns = link ? { from: straight ? link.from_column : link.to_column, to: straight ? link.to_column : link.from_column } : null;
  const [editing, setEditing] = useState(!link);
  const [picked, setPicked] = useState(columns ?? { from: "", to: "" });
  const choose = useChooseLink(clientId, from.id, to.id);
  const save = (choice: Parameters<typeof choose.mutate>[0]) => choose.mutate(choice, { onSuccess: () => setEditing(false) });
  const corrected = reason === "separate" || Boolean(link?.chosen);
  return (
    <div className="grid gap-2">
      {columns && <p className="text-xs text-muted-foreground">{t(link?.chosen ? "passages.picked" : "passages.recognised", { from: columns.from, to: columns.to, fromName: from.name, toName: to.name })}</p>}
      {editing && reason !== "separate" && (
        <form className="grid gap-2 sm:grid-cols-2" onSubmit={event => { event.preventDefault(); save({ column: picked.from, other_column: picked.to }); }}>
          {([["from", from], ["to", to]] as const).map(([side, process]) => (
            <label key={side} className="passage-field">
              <span>{t("passages.columnOf", { name: process.name })}</span>
              <select value={picked[side]} disabled={choose.isPending} onChange={event => setPicked({ ...picked, [side]: event.target.value })}>
                <option value="">{t("passages.pick")}</option>
                {logs.get(process.id)?.columns.map(name => <option key={name} value={name}>{name}</option>)}
              </select>
            </label>
          ))}
          <div className="flex flex-wrap gap-1.5 sm:col-span-2">
            <Button size="sm" type="submit" disabled={!picked.from || !picked.to || choose.isPending}>{t("passages.save")}</Button>
            <Button size="sm" type="button" variant="outline" disabled={choose.isPending} onClick={() => save(null)}>{t("passages.separate")}</Button>
          </div>
        </form>
      )}
      <div className="flex flex-wrap gap-1.5">
        {!editing && reason !== "separate" && <Button size="sm" variant="ghost" onClick={() => { setPicked(columns ?? { from: "", to: "" }); setEditing(true); }}>{t("passages.change")}</Button>}
        {corrected && <Button size="sm" variant="ghost" disabled={choose.isPending} onClick={() => save("auto")}>{t("passages.auto")}</Button>}
      </div>
      {choose.isError && <InlineNotice tone="error" title={t("passages.saveFailed")}>{httpErrorMessage(choose.error, t("passages.saveFailed"))}</InlineNotice>}
    </div>
  );
}
