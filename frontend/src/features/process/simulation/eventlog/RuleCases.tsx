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
import { caseFacts, reasonWords } from "./ruleView";
import type { RuleOutcome, SavedRule } from "./rulesApi";
import { CASES_PER_PAGE, useOpenedCase, useRuleCases } from "./useRules";

const KEY = "simulation.eventLog.rules";

/** I casi con un certo esito di una regola: perche', e un clic per aprirli. */
export function RuleCases({ log, revision, rule, outcome }: { log: EventLog; revision: number; rule: SavedRule; outcome: RuleOutcome }): React.JSX.Element {
  const { t } = useTranslation("process");
  const [page, setPage] = React.useState(0);
  const query = useRuleCases(log, revision, rule.id, outcome, page);
  return <CaseList log={log} objectType={rule.rule.object_type ?? null} linkedType={rule.rule.linked?.type ?? null}
    label={t(`${KEY}.${rule.rule.object_type ? "objectsOf" : "casesOf"}.${outcome}`)} query={query} page={page} onPage={setPage} />;
}

type CasePage = { total: number; cases: { case_id: string; reason?: string | null; notes?: string[]; rows: number[]; linked?: string[] }[] };

/** Una pagina di casi; ognuno si apre sulle righe che provano perche' e' nell'elenco. */
export function CaseList({ log, objectType = null, linkedType = null, label, query, page, onPage }: {
  log: EventLog;
  /** Il tipo di oggetto elencato, se non sono i casi del log. */
  objectType?: string | null;
  /** Il tipo degli oggetti collegati che provano l'esito. */
  linkedType?: string | null;
  label: string;
  query: Pick<UseQueryResult<CasePage>, "data" | "error" | "isError" | "isFetching"> & { refetch: () => unknown };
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
              {item.reason && <span>{reasonWords(t, item.reason, objectType)}</span>}
              {item.notes?.map((note) => <span key={note}>{note}</span>)}
            </button>
            {opened === item.case_id && (
              <>
                <CaseTimeline log={log} caseId={item.case_id} objectType={objectType} proof={item.rows} />
                {linkedType && (item.linked?.length ?? 0) > 0 && <LinkedProof log={log} type={linkedType} codes={item.linked ?? []} proof={item.rows} />}
              </>
            )}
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

/** Gli oggetti collegati che provano l'esito, ognuno con la sua sequenza di eventi. */
export function LinkedProof({ log, type, codes, proof, label, open = false }: {
  log: EventLog; type: string; codes: string[]; proof: number[];
  /** Che cosa sono gli oggetti elencati; senza, quelli collegati che provano l'esito. */
  label?: string;
  open?: boolean;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const [opened, setOpened] = React.useState<string | null>(open ? codes[0] : null);
  const title = label ?? t(`${KEY}.linkedProof`, { object: type });
  return (
    <div className="sim-rule-case">
      <p className="sim-eventlog-hint">{title}</p>
      <div className="sim-rule-linked" role="group" aria-label={title}>
        {codes.map((code) => (
          <Button key={code} size="sm" variant="outline" aria-expanded={opened === code} onClick={() => setOpened(opened === code ? null : code)}>{code}</Button>
        ))}
      </div>
      {opened !== null && <CaseTimeline key={opened} log={log} caseId={opened} objectType={type} proof={proof} />}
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
function CaseTimeline({ log, caseId, objectType, proof }: { log: EventLog; caseId: string; objectType: string | null; proof: number[] }): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const query = useOpenedCase(log, caseId, objectType);
  const facts = React.useMemo(() => (query.data ? caseFacts(query.data) : null), [query.data]);
  // L'ora del file, non quella di chi guarda.
  const when = new Intl.DateTimeFormat(i18n.language, { dateStyle: "medium", timeStyle: "short", timeZone: log.mapping?.timestamps.timezone });
  if (query.isError) {
    return <InlineNotice tone="error" title={t(`${KEY}.caseFailed`)} action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("simulation.eventLog.retry")}</Button>} />;
  }
  if (!facts) return <Skeleton className="h-16 w-full" />;
  return (
    <div className="sim-rule-case">
      <div className="sim-rule-timeline" role="region" aria-label={t(`${KEY}.${objectType ? "objectTimeline" : "timeline"}`, { case: caseId, object: objectType })} tabIndex={0} ref={showProof}>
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
          <summary>{t(`${KEY}.${objectType ? "objectData" : "caseData"}`)}</summary>
          <dl className="sim-conformance-details">
            {facts.shared.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}
          </dl>
        </details>
      )}
    </div>
  );
}
