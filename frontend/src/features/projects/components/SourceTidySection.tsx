import { lazy, Suspense, useState } from "react";
import { Download, Loader2, RefreshCw, Table2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { FormDialog, ListField } from "@/components/form";
import type { ProjectSource } from "@/contracts/workspace";
import { useLang } from "@/features/process/simulation/eventlog/useLang";
import { httpErrorMessage } from "@/lib/http";
import { saveBlob } from "@/lib/saveBlob";
import { Button } from "@/ui/button";
import { downloadTidy, isSheet, tidyFileName, TIDY_LIMITS, useChangeTidy, useSourceTidy, type SourceTidy } from "../sourceTidy";

const KEY = "tidy";
const SourceTidyDialog = lazy(() => import("./SourceTidyDialog"));

/** Un foglio usato come diario, rimesso in tabella: si chiede qui, si corregge nella finestra della tabella. */
export function SourceTidySection({ source }: { source: ProjectSource }): React.JSX.Element | null {
  const { t } = useTranslation("projects");
  const lang = useLang();
  // Prima si legge il file: la domanda si rifa' quando la lettura e' finita.
  const shown = isSheet(source.name) && source.acquisitionStatus !== "pending";
  const tidy = useSourceTidy(source.id, shown);
  const [asking, setAsking] = useState(false);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const state = tidy.data;
  if (!shown || (state && !state.available && state.status === "none")) return null;

  const download = async () => {
    setBusy(true);
    setFailure(null);
    try {
      saveBlob(await downloadTidy(source.id, lang), tidyFileName(source.name, lang));
    } catch (cause) {
      setFailure(httpErrorMessage(cause, t(`${KEY}.downloadFailed`)));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="flex shrink-0 flex-col gap-2" aria-labelledby={`tidy-${source.id}`}>
      <h3 id={`tidy-${source.id}`} className="text-micro font-medium tracking-wide text-muted-foreground uppercase">{t(`${KEY}.heading`)}</h3>
      {tidy.isError && <p role="alert" className="text-body-sm text-destructive">{t(`${KEY}.loadFailed`)}</p>}
      {tidy.isLoading && <p className="text-body-sm text-muted-foreground">{t(`${KEY}.loading`)}</p>}
      {state?.status === "none" && <p className="text-body-sm text-muted-foreground">{t(`${KEY}.intro`)}</p>}
      {state?.status === "pending" && (
        <p role="status" className="flex items-center gap-1.5 text-body-sm text-muted-foreground">
          {!state.paused && <Loader2 className="size-3.5 animate-spin" aria-hidden />}
          {t(state.paused ? `${KEY}.paused` : `${KEY}.pending`)}
        </p>
      )}
      {state?.status === "failed" && <InlineNotice tone="error" title={t(`${KEY}.failed`)}>{state.error}</InlineNotice>}
      {state && state.columns.length > 0 && (
        <p className="text-body-sm text-foreground tabular-nums">
          {t(`${KEY}.rows`, { count: state.rows })}
          {state.to_check > 0 && <span className="text-[var(--color-status-warning)]"> · {t(`${KEY}.toCheck`, { count: state.to_check })}</span>}
          {state.unplaced > 0 && <span className="text-muted-foreground"> · {t(`${KEY}.unplaced`, { count: state.unplaced })}</span>}
        </p>
      )}
      {state && state.status !== "pending" && (
        <div className="flex flex-wrap gap-2">
          {state.columns.length > 0 && <>
            <Button size="sm" onClick={() => setOpen(true)}><Table2 aria-hidden />{t(`${KEY}.open`)}</Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => void download()}><Download aria-hidden />{t(`${KEY}.download`)}</Button>
          </>}
          {state.available && (
            <Button size="sm" variant={state.columns.length ? "ghost" : "outline"} onClick={() => setAsking(true)}>
              {state.columns.length ? <RefreshCw aria-hidden /> : <Table2 aria-hidden />}{t(state.columns.length ? `${KEY}.again` : `${KEY}.start`)}
            </Button>
          )}
        </div>
      )}
      {failure && <p role="alert" className="text-body-sm text-destructive">{failure}</p>}
      {asking && state && <RequestDialog sourceId={source.id} state={state} onClose={() => setAsking(false)} />}
      {open && <Suspense fallback={null}><SourceTidyDialog source={source} onClose={() => setOpen(false)} /></Suspense>}
    </section>
  );
}

function RequestDialog({ sourceId, state, onClose }: { sourceId: string; state: SourceTidy; onClose: () => void }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const [titles, setTitles] = useState(state.titles);
  const [failure, setFailure] = useState<string | null>(null);
  const change = useChangeTidy(sourceId);
  const submit = async () => {
    const wanted = titles.map(title => title.trim().replace(/\s+/g, " ")).filter(Boolean);
    if (wanted.length > TIDY_LIMITS.columns) return setFailure(t(`${KEY}.problem.tooMany`, { max: TIDY_LIMITS.columns }));
    if (wanted.some(title => title.length > TIDY_LIMITS.title)) return setFailure(t(`${KEY}.problem.titleTooLong`, { max: TIDY_LIMITS.title }));
    if (new Set(wanted.map(title => title.toLowerCase())).size < wanted.length) return setFailure(t(`${KEY}.problem.sameTitle`));
    try {
      await change.mutateAsync({ do: "request", titles: wanted });
      onClose();
    } catch (cause) {
      setFailure(httpErrorMessage(cause, t(`${KEY}.requestFailed`)));
    }
  };
  return (
    <FormDialog open onOpenChange={next => { if (!next) onClose(); }} title={t(`${KEY}.request.title`)} description={t(`${KEY}.request.description`)}
      submitLabel={t(`${KEY}.request.submit`)} isSubmitting={change.isPending} error={failure} onSubmit={submit}>
      {state.edited + state.removed > 0 && <InlineNotice tone="warning" title={t(`${KEY}.request.replaces`)}>{t(`${KEY}.request.replacesDetail`, { count: state.edited + state.removed })}</InlineNotice>}
      <ListField label={t(`${KEY}.request.columns`)} hint={t(`${KEY}.request.columnsHint`)} values={titles}
        onChange={next => { setFailure(null); setTitles(next); }} placeholder={t(`${KEY}.request.columnPlaceholder`)}
        addLabel={t(`${KEY}.request.addColumn`)} removeLabel={t(`${KEY}.request.removeColumn`)} emptyLabel={t(`${KEY}.request.proposed`)} />
    </FormDialog>
  );
}
