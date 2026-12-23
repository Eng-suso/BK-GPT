import { ArrowLeft, ArrowUpRight, FlaskConical, GitBranch, Plus } from "lucide-react";
import { Link } from "react-router-dom";
import { ROUTES } from "@/app/routes";
import { useTranslation } from "react-i18next";
import { WorkspaceCommandBar } from "@/components/layout/CanvasWorkspace";
import { Button } from "@/ui/button";
import { Surface } from "@/ui/surface";
import { InlineNotice } from "@/components/feedback/InlineNotice";
import { ReviewMascot } from "./ReviewMascot";
import { measureProposal } from "./measureProposal";
import type { ReviewState, ReviewAction } from "./reviewModel";

export function ReviewHypotheses({ state, projectId, onReturn, onInspect, onPreview, onStart }: {
  state: ReviewState; onReturn: () => void; onInspect: (id: string) => void; onPreview: (action: ReviewAction) => void;
  projectId: string; onStart: () => void;
}) {
  const { t, i18n } = useTranslation("process");
  const candidates = state.actions.filter(action => action.kind === "candidate" || action.kind === "as_is_proposal");
  const taskCount = new Set(candidates.map(action => action.node_id)).size;
  const date = (value: string) => {
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? "" : new Intl.DateTimeFormat(i18n.language, { day: "numeric", month: "short", year: "numeric" }).format(parsed);
  };
  return <section className="review-hypotheses ui-scrollbar" aria-label={t("review.hypothesesTitle")}>
    <WorkspaceCommandBar material="floating" className="m-2" label={t("review.hypothesesTitle")}><Button variant="ghost" size="sm" onClick={onReturn}><ArrowLeft aria-hidden />{t("review.backToReview")}</Button><span className="ml-auto text-xs text-muted-foreground">{t("review.candidateCount", { count: candidates.length })}</span></WorkspaceCommandBar>
    <div className="review-proposal-register">
      <header className="review-register-heading"><div><h2>{t("review.proposalCompare.design")}</h2><p>{t("review.proposalCompare.designHint")}</p></div></header>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button size="sm" onClick={onStart}><Plus aria-hidden />{t("review.proposalCompare.new")}</Button>
        <Button variant="outline" size="sm" asChild><Link to={ROUTES.projects.detail(projectId) + "?tab=architecture&" + new URLSearchParams({ process: state.process_id })}><GitBranch aria-hidden />{t("review.proposalCompare.chain")}</Link></Button>
        <Button variant="outline" size="sm" asChild><Link to={ROUTES.projects.simulation(projectId, state.process_id) + "?panel=scenarios"}><FlaskConical aria-hidden />{t("review.proposalCompare.scenarios")}</Link></Button>
      </div>
      {candidates.length > 0 && <p className="review-register-summary">{t("review.candidateTaskCount", { count: taskCount })}<span aria-hidden> · </span>{t("review.pendingDecision")}</p>}
      <ul className="review-proposal-list">{candidates.map(item => <li key={item.id}><Surface asChild variant="panel"><article className="review-proposal-record review-proposal-record--designed">
        <span className="review-compare-icon" aria-hidden><GitBranch /></span>
        <div className="review-proposal-content"><div className="review-proposal-context"><span>{item.node_name}</span><span>{t(`review.kind.${item.kind}`)}</span></div><h3>{item.title}</h3><p className="review-proposal-detail">{item.detail}</p>{item.base_revision !== state.base_revision && <InlineNotice className="mt-3" tone="warning" title={t("review.staleAction")} />}<footer className="review-proposal-footer"><time dateTime={item.created_at}>{date(item.created_at)}</time>{item.proposal_xml && <Button variant="outline" size="sm" onClick={() => onPreview(item)}>{t("review.proposalCompare.title")}</Button>}{item.kind === "candidate" && item.proposal_xml && item.base_revision === state.base_revision && <Button size="sm" asChild><Link aria-label={t("simulation.scenarios.proposal.measureFor", { name: item.title })} to={measureProposal(projectId, state.process_id, item.id)}><FlaskConical aria-hidden />{t("simulation.scenarios.proposal.measure")}</Link></Button>}<Button variant="ghost" size="sm" onClick={() => onInspect(item.node_id)}>{t("review.openTask")}<ArrowUpRight aria-hidden /></Button></footer></div>
      </article></Surface></li>)}</ul>
      {!candidates.length && <Surface variant="inset" className="review-register-empty"><ReviewMascot /><div><h3>{t("review.noCandidates")}</h3><p>{t("review.noCandidatesDescription")}</p><Button variant="link" size="sm" onClick={onReturn}>{t("review.startReview")}<ArrowUpRight aria-hidden /></Button></div></Surface>}
      <p className="review-register-note">{t("review.hypothesesDescription")}</p>
    </div>
  </section>;
}
