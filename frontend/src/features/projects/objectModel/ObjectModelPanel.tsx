import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Boxes, Plus, ScanText } from "lucide-react";

import { EmptyState, ErrorState, InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";
import { useObjectComparison, useObjectModel, useReadSources, type LogComparison, type ObjectModel } from "./api";
import { ModelDialog, type Opened } from "./ModelDialogs";
import { Objects } from "./Objects";
import { Relations } from "./Relations";
import { useChange } from "./useChange";
import { checkedLinks, removedName, urgency } from "./view";

const NO_LOGS: LogComparison[] = [];

/** Il modello a oggetti del progetto: si apre dalle interviste, si corregge, e i dati lo verificano quando arrivano. */
export function ObjectModelPanel({ projectId }: { projectId: string }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const model = useObjectModel(projectId);
  if (model.isError && !model.data) return <ErrorState description={t("objectModel.loadFailed")} onRetry={() => void model.refetch()} />;
  if (!model.data) return <Skeleton className="h-48 w-full" />;
  return <Model projectId={projectId} model={model.data} />;
}

function Model({ projectId, model }: { projectId: string; model: ObjectModel }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const comparison = useObjectComparison(projectId);
  const read = useReadSources(projectId);
  const change = useChange(projectId);
  const [opened, setOpened] = useState<Opened | null>(null);
  const logs = comparison.data?.logs ?? NO_LOGS;
  const statements = useMemo(() => new Map(model.statements.map((one) => [one.id, one])), [model.statements]);
  const links = useMemo(() => checkedLinks(model, logs).sort((a, b) => urgency(a) - urgency(b)), [model, logs]);
  const sides = links.flat();
  const broken = sides.flatMap((side) => side.checks).filter((check) => check.finding === "broken").length;
  const disputed = sides.filter((side) => side.disputed).length;
  const undeclared = logs.flatMap((log) => log.undeclared.map((type) => ({ ...type, log: log.name })));
  const summary = [
    t("objectModel.summary.objects", { count: model.objects.length }), t("objectModel.summary.links", { count: model.links.length }),
    broken > 0 && t("objectModel.summary.broken", { count: broken }), disputed > 0 && t("objectModel.summary.disputed", { count: disputed }),
  ].filter(Boolean).join(" · ");

  return (
    <div className="flex min-w-0 flex-col gap-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="max-w-[72ch] text-body-sm leading-relaxed text-muted-foreground">{t("objectModel.intro")}</p>
          {model.objects.length > 0 ? <p className="mt-1.5 text-body-sm font-medium text-foreground">{summary}</p> : null}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={() => setOpened({ form: "object" })}><Plus aria-hidden />{t("objectModel.add.object")}</Button>
          <Button size="sm" variant="outline" onClick={() => setOpened({ form: "link" })}><Plus aria-hidden />{t("objectModel.add.link")}</Button>
        </div>
      </div>

      {read.isError ? (
        <InlineNotice tone="error" title={t("objectModel.read.failed")}>{httpErrorMessage(read.error, t("objectModel.saveFailed"))}</InlineNotice>
      ) : null}
      {model.unread > 0 ? (
        <InlineNotice title={t(read.isPending ? "objectModel.read.running" : "objectModel.read.pending", { count: model.unread })}
          action={<Button size="sm" disabled={read.isPending} onClick={() => read.mutate()}><ScanText aria-hidden />{t("objectModel.read.action", { count: model.unread })}</Button>} />
      ) : null}
      {comparison.isError ? (
        <InlineNotice tone="warning" title={t("objectModel.comparisonFailed")} action={<Button size="sm" variant="outline" onClick={() => void comparison.refetch()}>{t("objectModel.retry")}</Button>} />
      ) : null}
      {logs.filter((log) => log.unreadable).map((log) => (
        <InlineNotice key={log.event_log_id} tone="warning" title={t("objectModel.unreadable", { name: log.name })}>{log.unreadable}</InlineNotice>
      ))}

      {model.objects.length === 0 ? (
        <EmptyState icon={Boxes} title={t("objectModel.empty.title")} description={t("objectModel.empty.description")} />
      ) : (
        <>
          <section className="flex flex-col gap-2" aria-label={t("objectModel.links.title")}>
            <h3 className="eyebrow">{t("objectModel.links.title")}</h3>
            <Relations links={links} statements={statements} change={change} />
          </section>
          <section className="flex flex-col gap-2" aria-label={t("objectModel.objects.title")}>
            <h3 className="eyebrow">{t("objectModel.objects.title")}</h3>
            <Objects objects={model.objects} logs={logs} statements={statements} change={change}
              onEdit={(one) => setOpened({ form: "edit", one })} onAddDetail={(one) => setOpened({ form: "detail", one })} />
          </section>
        </>
      )}

      {undeclared.length > 0 ? (
        <section className="flex flex-col gap-1.5" aria-label={t("objectModel.undeclared.title")}>
          <h3 className="eyebrow">{t("objectModel.undeclared.title")}</h3>
          <ul className="flex flex-col divide-y divide-border/60">
            {undeclared.map((one) => (
              <li key={`${one.log}|${one.type}`} className="flex flex-wrap items-center justify-between gap-2 py-1.5 text-body-sm">
                {t("objectModel.undeclared.item", { type: one.type, count: one.objects, log: one.log })}
                <Button size="xs" variant="ghost" disabled={change.pending} aria-label={`${t("objectModel.add.object")}: ${one.type}`}
                  onClick={() => change.decide({ adds: true, fact: { kind: "object", object: one.type } })}><Plus aria-hidden />{t("objectModel.add.object")}</Button>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {model.removed.length > 0 ? (
        <details className="text-body-sm">
          <summary className="w-fit cursor-pointer rounded-sm text-xs text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">{t("objectModel.removed.title", { count: model.removed.length })}</summary>
          <ul className="mt-1 flex flex-col divide-y divide-border/60">
            {model.removed.map((one) => (
              <li key={one.decision_id} className="flex items-center justify-between gap-2 py-1.5">
                <span className="min-w-0 break-words">{t(`objectModel.kind.${one.fact.kind}`)}: {removedName(one)}</span>
                <Button size="xs" variant="ghost" disabled={change.pending} aria-label={`${t("objectModel.removed.restore")}: ${removedName(one)}`} onClick={() => change.forget(one.decision_id)}>{t("objectModel.removed.restore")}</Button>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {opened ? <ModelDialog projectId={projectId} opened={opened} names={model.objects.map((one) => one.name)} onClose={() => setOpened(null)} /> : null}
    </div>
  );
}
