import React from "react";
import { X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { StatTile } from "@/components/data";
import { InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";

import { formatCount, formatDuration, formatPercent } from "../simulationResults";
import { Choice } from "./ConcludedCases";
import { DocumentAmounts } from "./DocumentAmounts";
import type { DocumentChoices, DocumentKind, DocumentPair, Documents, Finding } from "./documentsApi";
import { freeSteps, isComplete, kindsOf, matched, MAX_KINDS, MIN_KINDS, toCheck, waiting, type FoundCases } from "./documentsView";
import type { EventLog } from "./eventLogTypes";
import { CaseList } from "./RuleCases";
import { useDocumentCases, useDocuments } from "./useDocuments";
import { useLang } from "./useLang";

const KEY = "simulation.eventLog.documents";

/**
 * Consegne, fatture e pagamenti: quale va con quale. I documenti si riconoscono dal nome
 * dei passi, quindi la risposta c'e' subito; il consulente cambia solo cio' che non va.
 */
export function DocumentsStep({ log, onNext }: { log: EventLog; onNext: () => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const [choices, setChoices] = React.useState<DocumentChoices>({ kinds: [], reference: "", amount: "", tolerance: { percent: 0, value: 0 }, once: false });
  const query = useDocuments(log, choices);
  const result = query.data ?? null;

  return (
    <section className="sim-eventlog-step" aria-label={t("simulation.eventLog.step.documents")} aria-busy={query.isFetching || undefined}>
      <p className="sim-eventlog-hint">{t(`${KEY}.intro`)}</p>
      {query.isError && (
        <InlineNotice tone="error" title={t(`${KEY}.failed`)}
          action={<Button size="sm" variant="outline" onClick={() => void query.refetch()}>{t("simulation.eventLog.retry")}</Button>}>
          {httpErrorMessage(query.error, t(`${KEY}.failed`))}
        </InlineNotice>
      )}
      {!result && !query.isError && <Skeleton className="h-24 w-full" />}
      {result && (
        <>
          <ChosenDocuments result={result} onChange={(next) => setChoices((current) => ({ ...current, ...next }))} />
          <DocumentAmounts result={result} onChange={(next) => setChoices((current) => ({ ...current, ...next }))} />
          {result.pairs.map((pair, index) => (
            <Pair key={`${pair.first}→${pair.second}`} log={log} pair={pair} index={index} asked={result.asked} />
          ))}
        </>
      )}
      <div className="sim-eventlog-actions"><Button size="sm" onClick={onNext}>{t("simulation.eventLog.next")}</Button></div>
    </section>
  );
}

function ChosenDocuments({ result, onChange }: { result: Documents; onChange: (choices: Partial<DocumentChoices>) => void }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  // Una scelta a meta' resta qui finche' non e' completa: intanto a schermo resta l'ultima risposta.
  const [draft, setDraft] = React.useState<DocumentKind[] | null>(null);
  const recognised = kindsOf(result);
  // Aperto da solo quando non riconosce niente, e non si chiude a meta' delle scelte.
  const [startsOpen] = React.useState(recognised.length === 0);
  const kinds = draft ?? (recognised.length ? recognised : Array.from({ length: MIN_KINDS }, () => ({ step: "", cancelledBy: "" })));
  const cancelled = result.kinds.reduce((sum, kind) => sum + kind.cancelled, 0);
  const edit = (next: DocumentKind[]) => {
    setDraft(next);
    // Un numero vale per i documenti con cui e' stato trovato.
    if (isComplete(next)) onChange({ kinds: next, reference: "", amount: "" });
  };
  const patch = (position: number, change: Partial<DocumentKind>) => edit(kinds.map((kind, index) => (index === position ? { ...kind, ...change } : kind)));
  const setReference = (reference: string) => onChange({ kinds: recognised, reference });

  return (
    <div className="sim-comparison-part">
      {recognised.length > 0 ? (
        <>
          <h3 className="sim-eventlog-title">{t(`${KEY}.recognised`)}</h3>
          <ol className="sim-documents-chain">{recognised.map((kind) => <li key={kind.step}>{kind.step}</li>)}</ol>
        </>
      ) : <InlineNotice title={t(`${KEY}.nothing`)} />}
      <details className="sim-eventlog-advanced" open={startsOpen || undefined}>
        <summary>{t(`${KEY}.change`)}</summary>
        <ol className="sim-documents-kinds">
          {kinds.map((kind, position) => (
            <li key={position}>
              <Choice label={t(`${KEY}.document`, { number: position + 1 })} value={kind.step} options={freeSteps(result.steps, kinds, kind.step)} empty={t(`${KEY}.choose`)} onChange={(step) => patch(position, { step })} />
              <Choice label={t(`${KEY}.cancelledBy`)} value={kind.cancelledBy} options={freeSteps(result.steps, kinds, kind.cancelledBy)} empty={t(`${KEY}.never`)} onChange={(cancelledBy) => patch(position, { cancelledBy })} />
              {kinds.length > MIN_KINDS && (
                <Button size="icon" variant="ghost" aria-label={t(`${KEY}.drop`, { number: position + 1 })} onClick={() => edit(kinds.filter((_, index) => index !== position))}>
                  <X aria-hidden className="size-4" />
                </Button>
              )}
            </li>
          ))}
        </ol>
        {kinds.length < MAX_KINDS && <Button size="sm" variant="outline" onClick={() => edit([...kinds, { step: "", cancelledBy: "" }])}>{t(`${KEY}.add`)}</Button>}
        {result.references.length > 0 && (
          <Choice label={t(`${KEY}.reference`)} value={result.reference ?? ""} options={result.references} empty={t(`${KEY}.noReference`)} onChange={setReference} />
        )}
      </details>
      {cancelled > 0 && <p className="sim-eventlog-hint">{t(`${KEY}.cancelled`, { count: cancelled, value: formatCount(cancelled, lang) })}</p>}
      {recognised.length > 0 && !result.reference && (result.references.length > 0 ? (
        <InlineNotice title={t(`${KEY}.referenceFound`)}
          action={<Button size="sm" onClick={() => setReference(result.references[0])}>{t(`${KEY}.useReference`, { column: result.references[0] })}</Button>}>
          {t(`${KEY}.referenceFoundHint`, { column: result.references[0] })}
        </InlineNotice>
      ) : <p className="sim-eventlog-hint">{t(`${KEY}.referenceMissing`)}</p>)}
    </div>
  );
}

function Pair({ log, pair, index, asked }: { log: EventLog; pair: DocumentPair; index: number; asked: DocumentChoices }): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const names = { first: pair.first, second: pair.second };
  const { total, proofs } = matched(pair);
  const problems = toCheck(pair);
  const later = waiting(pair);
  // Senza una coppia non si sa quanto ci vuole di solito: non si puo' dire che e' tardi.
  const why = (finding: Finding) => t(`${KEY}.why.${finding === "no_second" && !pair.wait ? "no_second_untimed" : finding}`);
  const shown = (item: FoundCases) => <FoundRow key={item.finding} log={log} pair={index} names={names} item={item} why={why(item.finding)} asked={asked} />;
  return (
    <div className="sim-comparison-part">
      <h3 className="sim-eventlog-title">{t(`${KEY}.pair`, names)}</h3>
      <div className="sim-eventlog-tiles">
        <StatTile label={t(`${KEY}.matched`)} value={pair.firsts ? formatPercent(total / pair.firsts) : "—"} hint={t(`${KEY}.matchedOf`, { value: formatCount(total, lang), total: formatCount(pair.firsts, lang) })} />
        {pair.balance && <StatTile label={t("simulation.eventLog.amounts.balanced")} value={pair.balance.cases ? formatPercent(pair.balance.balanced / pair.balance.cases) : "—"} hint={t("simulation.eventLog.amounts.balancedOf", { value: formatCount(pair.balance.balanced, lang), total: formatCount(pair.balance.cases, lang) })} />}
        {pair.wait && <StatTile label={t(`${KEY}.wait`)} value={formatDuration(pair.wait.typical, lang)} hint={t(`${KEY}.nineInTen`, { value: formatDuration(pair.wait.p90, lang) })} />}
      </div>
      {pair.balance && pair.balance.unknown > 0 && <p className="sim-eventlog-hint">{t("simulation.eventLog.amounts.unknown", { count: pair.balance.unknown, value: formatCount(pair.balance.unknown, lang) })}</p>}
      <h4 className="sim-documents-subtitle">{t(`${KEY}.check`)}</h4>
      {problems.length === 0 ? <p className="sim-eventlog-hint">{t(`${KEY}.allGood`)}</p> : (
        <>
          <p className="sim-eventlog-hint">{t(`${KEY}.caution`)}</p>
          <ul className="sim-documents-found">{problems.map(shown)}</ul>
        </>
      )}
      {later && <ul className="sim-documents-found">{shown(later)}</ul>}
      {proofs.length > 0 && (
        <details className="sim-eventlog-advanced">
          <summary>{t(`${KEY}.how`)}</summary>
          <table className="sim-gap-table">
            <thead><tr><th scope="col">{t(`${KEY}.how`)}</th><th scope="col">{t(`${KEY}.documentsHead`)}</th></tr></thead>
            <tbody>
              {proofs.map((item) => <tr key={item.proof}><th scope="row">{t(`${KEY}.proof.${item.proof}`)}</th><td>{formatCount(item.documents, lang)}</td></tr>)}
            </tbody>
          </table>
        </details>
      )}
    </div>
  );
}

function FoundRow({ log, pair, names, item, why, asked }: {
  log: EventLog;
  pair: number;
  names: { first: string; second: string };
  item: FoundCases;
  why: string;
  asked: DocumentChoices;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  const lang = useLang();
  const [open, setOpen] = React.useState(false);
  const title = t(`${KEY}.finding.${item.finding}`, names);
  return (
    <li>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        <strong>{title}</strong>
        <b>{t("simulation.eventLog.conformance.cases", { count: item.cases, value: formatCount(item.cases, lang) })}</b>
        <span>{why}</span>
      </button>
      {open && <FoundCasesList key={JSON.stringify(asked)} log={log} asked={asked} pair={pair} finding={item.finding} label={title} />}
    </li>
  );
}

function FoundCasesList({ log, asked, pair, finding, label }: { log: EventLog; asked: DocumentChoices; pair: number; finding: Finding; label: string }): React.JSX.Element {
  const [page, setPage] = React.useState(0);
  const query = useDocumentCases(log, asked, pair, finding, page);
  return <CaseList log={log} label={label} query={query} page={page} onPage={setPage} />;
}
