import { ConsultingPlan } from "../consulting/ConsultingPlan";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import {
  ArrowLeft, CircleCheck, CircleHelp, CircleX, Eye, FlaskConical, GitPullRequest, TriangleAlert, Undo2, UserRound, Workflow,
} from "lucide-react";

import { ROUTES } from "@/app/routes";
import { ConfirmDialog, ErrorState } from "@/components/feedback";
import { Meter, StatTile } from "@/components/data";
import { WorkspaceContextBar } from "@/components/layout/CanvasWorkspace";
import type { ProcessStatus, ProjectProcess } from "@/contracts/workspace";
import { useProjectQuery, useUpdateProcessMutation } from "@/features/projects/api";
import { Badge } from "@/ui/badge";
import { Button } from "@/ui/button";
import { Skeleton } from "@/ui/skeleton";
import { Surface } from "@/ui/surface";
import { formatCurrency, formatDuration } from "../simulation/simulationResults";
import { STATUS_FOR_STAGE, type ReadinessCheck } from "./handoverModel";
import { formatDay, useHandoverData } from "./useHandoverData";
import { HandoverStepper } from "./HandoverStepper";
import { useDeliveryRun, useOwnerLink } from "./ownerDashboardApi";
import { OwnerLinkPanel } from "./OwnerLinkPanel";
import { SendToClient } from "./SendToClient";
import { RequestChangesDialog } from "./RequestChangesDialog";
import "./handover.css";

const CHECK_ICON = { pass: CircleCheck, warning: TriangleAlert, fail: CircleX } as const;

type Confirm = "approve" | "reopen" | null;
// I problemi prima: chi apre la pagina vede subito cosa manca.
const OUTCOME_ORDER = { fail: 0, warning: 1, pass: 2 } as const;

/**
 * La consegna del processo al cliente: cosa cambia, perche', con quali fonti,
 * e la sua risposta. DeliR lo usano solo i consulenti: il cliente non entra
 * nell'app, e' il consulente che registra cosa ha deciso. Non e' una quarta
 * vista del disegno, ma il punto in cui il processo si trova dopo il disegno
 * e la simulazione.
 */
export function HandoverPage(): React.JSX.Element {
  const { projectId = "", processId = "" } = useParams();
  const { t } = useTranslation("process");
  const navigate = useNavigate();
  const projectQ = useProjectQuery(projectId);
  const process = projectQ.data?.processItems.find((item) => item.id === processId);

  if (projectQ.isLoading) {
    return (
      <div className="flex flex-col gap-4 px-7 py-6" aria-busy="true" aria-label={t("handover.loading")}>
        <Skeleton className="h-8 w-72" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-[50vh] w-full" />
      </div>
    );
  }
  if (projectQ.isError || !projectQ.data || !process) {
    return (
      <div className="flex flex-1 items-center justify-center">
        <ErrorState
          description={projectQ.isError ? t("state.loadError") : t("state.processNotFound")}
          onRetry={projectQ.isError ? () => void projectQ.refetch() : undefined}
          action={<Button variant="ghost" size="sm" onClick={() => navigate(ROUTES.projects.detail(projectId))}>{t("actions.backToProject")}</Button>}
        />
      </div>
    );
  }
  return <Handover projectId={projectId} process={process} />;
}

function Handover({ projectId, process }: { projectId: string; process: ProjectProcess }): React.JSX.Element {
  const { t, i18n } = useTranslation("process");
  const lang = i18n.language?.startsWith("it") ? "it" : "en";
  const navigate = useNavigate();
  const {
    stage, owner, review, reviewLoading, hasConformanceReport, runs, runsLoading, checksLoading,
    readiness, changes, points, nodes, latestRun: latestCompleted, latestVersion, findings,
  } = useHandoverData(process);
  const updateProcess = useUpdateProcessMutation();
  const linkQuery = useOwnerLink(process.id);
  const delivery = useDeliveryRun(process.id);
  const link = linkQuery.data;
  const selectedId = link?.delivery_run_id;
  const latestRun = selectedId == null ? latestCompleted : runs.find((run) => run.id === selectedId);
  const [confirm, setConfirm] = useState<Confirm>(null);
  const [requesting, setRequesting] = useState(false);
  const date = (value: string | null | undefined) => formatDay(value, i18n.language);

  const moveTo = async (status: ProcessStatus, done: string) => {
    await updateProcess.mutateAsync({
      id: process.id,
      draft: { name: process.name, stage: process.stage, status, owner: process.owner, readiness: process.readiness },
    });
    toast.success(done);
  };

  const headline = stage === "approved" ? t("handover.headline.approved")
    : stage === "review" ? t("handover.headline.review", { owner: owner || t("handover.noOwner") })
      : checksLoading ? t("handover.loading")
        : readiness.ready ? t("handover.headline.ready") : t("handover.headline.notReady");

  return (
    <div className="flex h-full min-h-0 flex-col">
      <WorkspaceContextBar
        title={process.name}
        section={t("handover.title")}
        navigation={<div className="flex shrink-0 items-center gap-2">
          <Button variant="ghost" size="icon-sm" onClick={() => navigate(ROUTES.projects.process(projectId, process.id))} aria-label={t("handover.back")} title={t("handover.back")}><ArrowLeft aria-hidden className="size-4" /></Button>
          <Badge variant="secondary">{process.stage}</Badge>
        </div>}
        actions={<><ConsultingPlan key={process.id} process={process} start={stage === "approved" ? "actions" : "feedback"} compact /><Button variant="outline" size="sm" onClick={() => navigate(ROUTES.projects.handoverDashboard(projectId, process.id))} aria-label={t("handover.actions.preview")} title={t("handover.actions.preview")}><Eye aria-hidden /><span className="handover-preview-label">{t("handover.actions.preview")}</span></Button></>}
      />
      <div className="handover ui-scrollbar">
        <div className="handover-body">
          <Surface variant="panel" className="handover-status" data-stage={stage} data-ready={String(readiness.ready)} aria-live="polite">
            <div className="min-w-0">
              <h2>{headline}</h2>
              <div className="handover-status-meta">
                <span className="inline-flex items-center gap-1.5"><UserRound aria-hidden className="size-3.5" />{owner || t("handover.noOwner")}</span>
                <span>{latestVersion ? t("handover.version", { id: latestVersion.id }) : t("handover.noVersion")}</span>
                {latestVersion && <span>{t("handover.updated", { date: date(latestVersion.createdAt) })}</span>}
              </div>
              {stage !== "design" && link?.active && (
                <p className="handover-status-viewed"><Eye aria-hidden className="size-3.5" />{link.view_count > 0
                  ? t("handover.headline.viewed", { owner: owner || t("handover.noOwner"), count: link.view_count, date: date(link.last_viewed_at) })
                  : t("handover.headline.notViewed", { owner: owner || t("handover.noOwner") })}</p>
              )}
              {stage === "review" && link?.expired_at && (
                <p className="mt-1 text-xs text-[var(--domain-validation-fail-text)]">{t("handover.headline.linkExpired", { date: date(link.expired_at) })}</p>
              )}
              {stage === "approved" && process.bpmnModelId && (
                <p className="mt-2 max-w-prose text-sm text-muted-foreground">
                  {t("handover.measureGuide")}
                </p>
              )}
              {stage === "design" && !checksLoading && !readiness.ready && (
                <p className="mt-1 text-xs text-[var(--domain-validation-fail-text)]">{t("handover.notReadyDetail", { count: readiness.blocking })}</p>
              )}
            </div>
            <div className="handover-status-actions" role="group" aria-label={t("handover.actions.group")}>
              {stage === "design" && (
                <SendToClient
                  processId={process.id}
                  owner={owner || t("handover.noOwner")}
                  disabled={checksLoading || !readiness.ready || updateProcess.isPending}
                  onSent={() => moveTo(STATUS_FOR_STAGE.review, t("handover.done.sent"))}
                />
              )}
              {stage === "review" && <>
                <Button variant="outline" onClick={() => setRequesting(true)} disabled={updateProcess.isPending}><GitPullRequest aria-hidden />{t("handover.actions.requestChanges")}</Button>
                <Button onClick={() => setConfirm("approve")} disabled={updateProcess.isPending}><CircleCheck aria-hidden />{t("handover.actions.approve")}</Button>
              </>}
              {stage === "approved" && process.bpmnModelId && (
                <Button onClick={() => navigate(ROUTES.projects.simulation(projectId, process.id, "workspace?panel=scenarios"))}>
                  <FlaskConical aria-hidden />{t("handover.actions.measure")}
                </Button>
              )}
              {stage === "approved" && (
                <Button variant="outline" onClick={() => setConfirm("reopen")} disabled={updateProcess.isPending}><Undo2 aria-hidden />{t("handover.actions.reopen")}</Button>
              )}
            </div>
            <HandoverStepper stage={stage} />
          </Surface>

          <div className="handover-grid">
            <div className="handover-main">
              <section className="handover-section" aria-labelledby="handover-readiness">
                <header className="handover-section-heading"><h2 id="handover-readiness">{t("handover.readiness.title")}</h2><p>{t("handover.readiness.description")}</p></header>
                {checksLoading ? <Skeleton className="h-64 w-full" /> : (
                  <Surface variant="panel" className="handover-readiness">
                    <div className="handover-readiness-summary">
                      <span>{t("handover.readiness.summary", { passed: readiness.checks.filter((check) => check.outcome === "pass").length, total: readiness.checks.length })}</span>
                      <Meter
                        value={(readiness.checks.filter((check) => check.outcome === "pass").length / readiness.checks.length) * 100}
                        label={t("handover.readiness.title")}
                        tone={readiness.ready ? "ok" : "danger"}
                        showValue={false}
                        className="handover-readiness-meter"
                      />
                    </div>
                    <ul className="handover-checks">
                      {[...readiness.checks].sort((a, b) => OUTCOME_ORDER[a.outcome] - OUTCOME_ORDER[b.outcome]).map((check) => <CheckRow key={check.id} check={check} owner={owner} hasReport={hasConformanceReport} />)}
                    </ul>
                  </Surface>
                )}
              </section>

              <section className="handover-section" aria-labelledby="handover-changes">
                <header className="handover-section-heading"><h2 id="handover-changes">{t("handover.changes.title")}</h2><p>{t("handover.changes.description")}</p></header>
                {reviewLoading ? <Skeleton className="h-40 w-full" /> : changes.length === 0 ? (
                  <Surface variant="inset" className="handover-empty">{t("handover.changes.empty")}</Surface>
                ) : (
                  <ol className="handover-list">
                    {changes.map((change) => (
                      <li key={change.id}><Surface asChild variant="panel"><article className="handover-change">
                        <div className="handover-change-context"><Workflow aria-hidden className="size-3.5" /><span>{t("handover.changes.activity")}: {change.node_name}</span></div>
                        <h3>{change.title}</h3>
                        <dl>
                          {change.detail && <div><dt>{t("handover.changes.why")}</dt><dd>{change.detail}</dd></div>}
                          <div><dt>{t("handover.changes.sources")}</dt><dd>
                            {change.evidence.length === 0 ? <span className="text-muted-foreground">{t("handover.changes.noSources")}</span> : (
                              <div className="grid gap-2">{change.evidence.slice(0, 3).map((item, index) => (
                                <blockquote key={`${item.sourceName}-${index}`} className="handover-quote">{item.quote}<cite>{item.sourceName}</cite></blockquote>
                              ))}</div>
                            )}
                          </dd></div>
                        </dl>
                        {review && change.base_revision !== review.base_revision && <p className="text-xs text-[var(--domain-validation-warning-text)]">{t("handover.changes.outdated")}</p>}
                        <p className="handover-change-footer">{t("handover.changes.proposedBy", { who: change.created_by, date: date(change.created_at) })}</p>
                      </article></Surface></li>
                    ))}
                  </ol>
                )}
              </section>

              <section className="handover-section" aria-labelledby="handover-simulation">
                <header className="handover-section-heading">
                  <h2 id="handover-simulation">{t("handover.simulation.title")}</h2>
                  {latestRun && !linkQuery.isError && !linkQuery.isLoading && <p>{t(selectedId == null ? "handover.simulation.description" : "simulation.flow.selected", { scenario: latestRun.scenario_name })}</p>}
                </header>
                {runsLoading || linkQuery.isLoading ? <Skeleton className="h-20 w-full" /> : linkQuery.isError || (selectedId != null && !latestRun?.summary) ? (
                  <Surface variant="inset" role="alert">{t("simulation.flow.unavailable")}</Surface>
                ) : latestRun?.summary ? (
                  <div className="handover-stats">
                    <StatTile label={t("handover.simulation.cycle")} value={formatDuration(latestRun.summary.cycle.avg, lang)} />
                    <StatTile label={t("handover.simulation.waiting")} value={formatDuration(latestRun.summary.waiting.avg, lang)} />
                    <StatTile label={t("handover.simulation.cost")} value={formatCurrency(latestRun.summary.cost.perCase, lang)} />
                    <StatTile label={t("handover.simulation.cases")} value={latestRun.summary.casesCompleted.toLocaleString(i18n.language)} />
                  </div>
                ) : (
                  <Surface variant="inset" className="handover-empty">{t("handover.simulation.empty")}</Surface>
                )}
                <div><Button variant="link" size="sm" className="px-0" onClick={() => navigate(ROUTES.projects.simulation(projectId, process.id, latestRun ? `workspace/${latestRun.id}?view=final` : "scenario"))}><FlaskConical aria-hidden />{t("handover.actions.openSimulation")}</Button></div>
                {selectedId != null && (
                  <div className="grid gap-1">
                    <p className="max-w-prose text-xs text-muted-foreground">{t("simulation.flow.useLatestHint")}</p>
                    <div>
                      <Button variant="outline" size="sm" disabled={delivery.isPending}
                        onClick={() => delivery.mutate(null, { onError: () => toast.error(t("simulation.flow.unavailable")) })}>
                        {t("simulation.flow.useLatest")}
                      </Button>
                    </div>
                  </div>
                )}
              </section>

              <section className="handover-section" aria-labelledby="handover-open">
                <header className="handover-section-heading"><h2 id="handover-open">{t("handover.openPoints.title")}</h2></header>
                {points.length === 0 ? <Surface variant="inset" className="handover-empty">{t("handover.openPoints.empty")}</Surface> : (
                  <Surface asChild variant="panel"><ul className="handover-checks">
                    {points.map((point) => (
                      <li key={point.id} className="handover-point">
                        <CircleHelp aria-hidden className="mt-0.5 size-4 shrink-0 text-[var(--domain-validation-warning-icon)]" />
                        <div className="min-w-0">
                          <p className="handover-point-title">{point.title}</p>
                          <p className="handover-point-detail">{t(`handover.openPoints.kind.${point.kind}`)} · {point.node_name}{point.detail ? ` · ${point.detail}` : ""}</p>
                        </div>
                      </li>
                    ))}
                  </ul></Surface>
                )}
              </section>
            </div>

            <aside className="handover-side">
              <OwnerLinkPanel processId={process.id} />

              <section className="handover-section" aria-labelledby="handover-summary">
                <header className="handover-section-heading"><h2 id="handover-summary">{t("handover.summary.title")}</h2></header>
                <div className="handover-stats">
                  <StatTile label={t("handover.summary.problems")} value={findings.length} />
                  <StatTile label={t("handover.summary.changes")} value={changes.length} />
                  <StatTile label={t("handover.summary.openPoints")} value={points.length} tone={points.length ? "warning" : "neutral"} />
                  <StatTile label={t("handover.summary.simulation")} value={runs.filter((run) => run.status === "completed").length} />
                </div>
                <Surface variant="panel" className="handover-owner">
                  <h3 className="text-body-sm font-semibold">{t("handover.summary.findings")}</h3>
                  {findings.length === 0 ? <p className="text-xs text-muted-foreground">{t("handover.summary.noFindings")}</p> : (
                    <ul className="handover-findings">{findings.slice(0, 5).map((item) => <li key={item.id}>{item.finding}</li>)}</ul>
                  )}
                </Surface>
              </section>

              <section className="handover-section" aria-labelledby="handover-owner">
                <header className="handover-section-heading"><h2 id="handover-owner">{t("handover.ownership.title")}</h2></header>
                <Surface variant="panel" className="handover-owner">
                  <div>
                    <span className="eyebrow block">{t("handover.ownership.owner")}</span>
                    <p className="handover-owner-name"><UserRound aria-hidden className="size-4" />{owner || t("handover.noOwner")}</p>
                  </div>
                  <Button variant="outline" size="sm" onClick={() => navigate(`${ROUTES.projects.process(projectId, process.id)}?view=canvas`)}><Workflow aria-hidden />{t("handover.actions.openModel")}</Button>
                </Surface>
              </section>
            </aside>
          </div>
        </div>
      </div>

      <ConfirmDialog
        open={confirm === "approve"}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={t("handover.confirm.approveTitle")}
        description={t("handover.confirm.approveBody")}
        confirmLabel={t("handover.actions.approve")}
        onConfirm={() => moveTo(STATUS_FOR_STAGE.approved, t("handover.done.approved"))}
      />
      <ConfirmDialog
        open={confirm === "reopen"}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={t("handover.confirm.reopenTitle")}
        description={t("handover.confirm.reopenBody")}
        confirmLabel={t("handover.actions.reopen")}
        onConfirm={() => moveTo(STATUS_FOR_STAGE.design, t("handover.done.reopened"))}
      />
      {review && (
        <RequestChangesDialog
          processId={process.id}
          revision={review.base_revision}
          nodes={nodes}
          open={requesting}
          onOpenChange={setRequesting}
          onSaved={() => moveTo(STATUS_FOR_STAGE.design, t("handover.done.changes"))}
        />
      )}
    </div>
  );
}

function CheckRow({ check, owner, hasReport }: { check: ReadinessCheck; owner: string; hasReport: boolean }): React.JSX.Element {
  const { t } = useTranslation("process");
  const Icon = CHECK_ICON[check.outcome];
  const base = `handover.readiness.${check.id}`;
  const detail = (() => {
    switch (check.id) {
      case "owner": return check.outcome === "pass" ? owner : t(`${base}.fail`);
      case "sources": return !hasReport && check.outcome === "warning" ? t(`${base}.unchecked`) : t(`${base}.${check.outcome}`, { count: check.count });
      case "evidence": return check.count == null ? t(`${base}.unknown`) : t(`${base}.${check.outcome}`, { count: check.count });
      default: return t(`${base}.${check.outcome}`, { count: check.count });
    }
  })();
  return (
    <li className="handover-check" data-outcome={check.outcome}>
      <Icon aria-hidden className="handover-check-icon size-4" />
      <div className="min-w-0">
        <p className="handover-check-label">{t(`${base}.label`)}<span className="sr-only"> · {t(`handover.readiness.outcome.${check.outcome}`)}</span></p>
        <p className="handover-check-detail">{detail}</p>
      </div>
      {check.critical && check.outcome === "fail" && <span className="handover-check-critical">{t("handover.readiness.critical")}</span>}
    </li>
  );
}
