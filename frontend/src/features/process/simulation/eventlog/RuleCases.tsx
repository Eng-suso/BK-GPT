import React from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";

import { formatCount } from "../simulationResults";
import { useLang } from "./useLang";
import type { EventLog } from "./eventLogTypes";
import { caseFacts } from "./ruleView";
import type { RuleOutcome } from "./rulesApi";
import { CASES_PER_PAGE, useOpenedCase, useRuleCases } from "./useRules";

const KEY = "simulation.eventLog.rules";

/** I casi con un certo esito di una regola: perche', e un clic per aprirli. */
export function RuleCases({ log, revision, ruleId, outcome }: { log: EventLog; revision: number; ruleId: string; outcome: RuleOutcome }): React.JSX.Element {
  const { t } = useTranslation("process");
  const [page, setPage] = React.useState(0);
  const query = useRuleCases(log, revision, ruleId, outcome, page);
  return <CaseList log={log} label={t(`${KEY}.casesOf.${outcome}`)} query={query} page={page} onPage={setPage} />;
}

type CasePage = { total: number; cases: { case_id: string; reason?: string | null; rows: number[] }[] };

/** Una pagina di casi; ognuno si apre sulle righe che provano perche' e' nell'elenco. */
export function CaseList({ log, label, query, page, onPage }: {
  log: EventLog;
  label: string;
  query: Pick<UseQueryResult<CasePage>, "data" | "error" | "isError" | "isFetching" | "refetch">;
  page: number;
  onPage: (page: number) => void;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const [opened, setOpened] = React.useState<string | null>(null);
  const turn = (next: number) => { onPage(next); setOpened(null); };
  if (query.isError) {
    return (
      <InlineNotice tone="error" title={t(`${KEY}.casesFailed`)} action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
        {httpErrorMessage(query.error, t(`${KEY}.casesFailed`))}
      </InlineNotice>
    );
  }
  if (!query.data) return <Skeleton className="h-16 w-full" />;
  const { total, cases } = query.data;
  const from = page * CASES_PER_PAGE;
  return (
    <div className="sim-rule-cases" aria-busy={query.isFetching || undefined}>
      <ul aria-label={label}>
        {cases.map((item) => (
          <li key={item.case_id}>
            <button type="button" aria-expanded={opened === item.case_id} onClick={() => setOpened(opened === item.case_id ? null : item.case_id)}>
              <strong>{item.case_id}</strong>
              {item.reason && <span>{t(`${KEY}.reason.${item.reason}`)}</span>}
            </button>
            {opened === item.case_id && <CaseTimeline log={log} caseId={item.case_id} proof={item.rows} />}
          </li>
        ))}
      </ul>
      {total > CASES_PER_PAGE && (
        <div className="sim-eventlog-pagination">
          <Button size="sm" variant="outline" disabled={page === 0} onClick={() => turn(page - 1)}>{t(`${KEY}.previous`)}</Button>
          <span>{t(`${KEY}.page`, { from: formatCount(from + 1, lang), to: formatCount(from + cases.length, lang), total: formatCount(total, lang) })}</span>
          <Button size="sm" variant="outline" disabled={from + CASES_PER_PAGE >= total} onClick={() => turn(page + 1)}>{t(`${KEY}.next`)}</Button>
        </div>
      )}
    </div>
  );
}

/** Porta in vista il primo evento che prova l'esito: in un caso lungo starebbe sotto il bordo, e nessuno lo cercherebbe. */
function showProof(list: HTMLDivElement | null): void {
  const proof = list?.querySelector<HTMLElement>("[data-proof]");
  if (list && proof) list.scrollTop += proof.getBoundingClientRect().top - list.getBoundingClientRect().top - proof.offsetHeight;
  // Un caso in fondo al pannello si apre sotto il bordo: si porta in vista solo quanto serve.
  list?.scrollIntoView?.({ block: "nearest" });
}

/** Tutto quello che il file dice del caso, in ordine di tempo; gli eventi che provano l'esito sono segnati. */
function CaseTimeline({ log, caseId, proof }: { log: EventLog; caseId: string; proof: number[] }): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const query = useOpenedCase(log, caseId);
  const facts = React.useMemo(() => (query.data ? caseFacts(query.data) : null), [query.data]);
  // L'ora del file, non quella di chi guarda.
  const when = new Intl.DateTimeFormat(i18n.language, { dateStyle: "medium", timeStyle: "short", timeZone: log.mapping?.timestamps.timezone });
  if (query.isError) {
    return <InlineNotice tone="error" title={t(`${KEY}.caseFailed`)} action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("simulation.eventLog.retry")}</Button>} />;
  }
  if (!facts) return <Skeleton className="h-16 w-full" />;
  return (
    <div className="sim-rule-case">
      <div className="sim-rule-timeline" role="region" aria-label={t(`${KEY}.timeline`, { case: caseId })} tabIndex={0} ref={showProof}>
        <ol>
          {facts.events.map((event, index) => (
            <li key={index} data-proof={(event.row !== null && proof.includes(event.row)) || undefined}>
              <time dateTime={event.end}>{when.format(new Date(event.end))}</time>
              <strong>{event.activity}</strong>
              {event.row !== null && proof.includes(event.row) && <em>{t(`${KEY}.proof`)}</em>}
              <small>{[event.person, ...event.details.map(([name, value]) => `${name}: ${value}`), event.row !== null && t(`${KEY}.row`, { row: event.row })].filter(Boolean).join(" · ")}</small>
            </li>
          ))}
        </ol>
      </div>
      {facts.shared.length > 0 && (
        <details className="sim-eventlog-advanced">
          <summary>{t(`${KEY}.caseData`)}</summary>
          <dl className="sim-conformance-details">
            {facts.shared.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}
          </dl>
        </details>
      )}
    </div>
  );
}
