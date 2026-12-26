import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { Button } from "@/ui/button";
import { useHandoffContents } from "../handoffContents";
import type { ProcessFlow } from "../processFlow";
import { PassageLegend, PassageList } from "./ProcessPassages";
import "./ProjectProcessArchitecture.css";

/** Sotto la lavagna: che cosa vogliono dire le frecce che si vedono. */
export function FlowNote({ state, empty, hint }: { state: ProcessFlow; empty: string; hint?: string }) {
  const { t } = useTranslation("projects");
  if (state.busy) return <span role="status">{t("architecture.loading")}</span>;
  return (
    <>
      {state.failed ? <span>{t("architecture.partial")}</span> : null}
      {state.passages.length ? <PassageLegend passages={state.passages} /> : <span>{t(empty)}</span>}
      {hint && state.passages.length ? <span>{t(hint)}</span> : null}
    </>
  );
}

/** Freccia per freccia: che cosa ne dicono i dati e che cosa ha deciso il consulente. */
export function PassageProof({ clientId, state, scoped = state, focusId }: { clientId: string; state: ProcessFlow; /** Tutti i processi in vista, quando `state` ne mostra una parte. */ scoped?: ProcessFlow; focusId?: string }) {
  const { t } = useTranslation("projects");
  const { links, handoffs, passages, setAside, rejected } = state;
  const contents = useHandoffContents(clientId);
  const some = passages.length + setAside.length + rejected.length > 0;
  // Senza le decisioni salvate una freccia rifiutata tornerebbe da sola: prima si dice che mancano.
  if (handoffs.isError) return <InlineNotice tone="error" className="m-3" title={t("passages.savedFailed")} action={<Button size="sm" variant="outline" onClick={() => void handoffs.refetch()}>{t("passages.retry")}</Button>} />;
  if (handoffs.isPending) return null;
  return (
    <>
      {links.isPending && some ? <p role="status" className="px-4 py-3 text-xs text-muted-foreground">{t("passages.checking")}</p> : null}
      {links.isError ? <InlineNotice tone="error" className="m-3" title={t("passages.failed")} action={<Button size="sm" variant="outline" onClick={() => void links.refetch()}>{t("passages.retry")}</Button>} /> : null}
      {contents.isError ? <InlineNotice tone="error" className="m-3" title={t("passages.content.readFailed")} action={<Button size="sm" variant="outline" onClick={() => void contents.refetch()}>{t("passages.retry")}</Button>} /> : null}
      {some || scoped.processes.length > 1 ? <PassageList clientId={clientId} passages={passages} indirect={state.indirect} setAside={setAside} rejected={rejected} logs={state.logs} processes={scoped.processes} drawn={scoped.passages} contents={contents.data} focusId={focusId} /> : null}
    </>
  );
}
