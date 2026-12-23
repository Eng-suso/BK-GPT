import { useMemo, useState } from "react";
import { ArrowLeftRight, Download, Focus, GitBranch, GitFork } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/ui/dialog";
import { Button } from "@/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/ui/tabs";
import { Badge } from "@/ui/badge";
import { Surface } from "@/ui/surface";
import { boundaryKey, readProcessBoundaries } from "../bpmn/processBoundaries";
import { ReviewCanvas } from "./ReviewCanvas";
import { readReviewGraph, type ReviewAction, type ReviewNode } from "./reviewModel";
import { reviewProposalChanges } from "./reviewProposalChanges";

function Diagram({ xml, comparison }: { xml: string | null | undefined; comparison?: { ids: string[]; tone: "before" | "after"; focused?: string } }) {
  const nodes = useMemo((): ReviewNode[] => {
    try { return readReviewGraph(xml ?? null).nodes; } catch { return []; }
  }, [xml]);
  return xml ? <ReviewCanvas xml={xml} nodes={nodes} selected={null} upstream={[]} downstream={[]} documents={[]} focusImpact={false} onSelect={() => {}} comparison={comparison} /> : null;
}

export function ReviewProposalViewer({ action, baseline, onClose }: { action: ReviewAction; baseline: string | null; onClose: () => void }) {
  const { t } = useTranslation("process");
  const [version, setVersion] = useState(action.kind === "as_is_proposal" ? "proposal" : "comparison");
  const [pickedChange, setPickedChange] = useState<{ id: string; tone: "before" | "after" } | null>(null);
  const changes = useMemo(() => reviewProposalChanges(baseline, action.proposal_xml), [baseline, action.proposal_xml]);
  const marks = useMemo(() => ({
    before: { tone: "before" as const, ids: (changes ?? []).filter(change => ["removed", "routeRemoved", "changed"].includes(change.kind)).map(change => change.id) },
    after: { tone: "after" as const, ids: (changes ?? []).filter(change => ["added", "routeAdded", "changed"].includes(change.kind)).map(change => change.id) },
  }), [changes]);
  const before = readProcessBoundaries(baseline);
  const after = readProcessBoundaries(action.proposal_xml);
  const signature = (ports: NonNullable<typeof before>) => JSON.stringify(ports.map(port => [port.direction, boundaryKey(port.label)]).sort());
  const boundaryStatus = !before?.length || !after?.length ? "unknown" : signature(before) === signature(after) ? "same" : "changed";
  const download = () => {
    if (!action.proposal_xml) return;
    const url = URL.createObjectURL(new Blob([action.proposal_xml], { type: "application/xml" }));
    const link = document.createElement("a"); link.href = url; link.download = `review-${action.id}.bpmn`; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return <Dialog open onOpenChange={open => { if (!open) onClose(); }}><DialogContent className="review-proposal-viewer sm:max-w-6xl">
    <div className="review-compare-heading flex items-start gap-3 pr-9">
      <span className="review-compare-icon" aria-hidden><GitFork /></span>
      <div className="min-w-0"><DialogTitle>{action.title}</DialogTitle><DialogDescription className="mt-1">{t("review.agent.separateProposal")}</DialogDescription></div>
    </div>
    <Tabs value={version} onValueChange={setVersion} className="flex min-h-0 flex-1 flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <TabsList aria-label={t("review.proposalCompare.title")}>
          <TabsTrigger value="comparison" aria-label={t("review.proposalCompare.title")}>{t("review.proposalCompare.short")}</TabsTrigger>
          <TabsTrigger value="baseline">{t("review.agent.baseline")}</TabsTrigger>
          <TabsTrigger value="proposal">{t("review.proposalCompare.toBe")}</TabsTrigger>
        </TabsList>
        <Button variant="outline" size="sm" onClick={download} aria-label={t("review.agent.download")}><Download aria-hidden /><span className="hidden sm:inline">{t("review.agent.download")}</span></Button>
      </div>
      <TabsContent value="comparison" className="mt-0 min-h-0 flex-1 overflow-y-auto overscroll-contain">
        <div className="grid gap-3">
          <div className="grid gap-3 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
            <Surface asChild variant="panel"><section aria-label={t("review.proposalCompare.changes")} className="review-compare-summary flex min-w-0 items-start gap-3 p-3 text-sm">
              <span className="review-compare-icon"><GitBranch aria-hidden /></span>
              <div className="min-w-0"><h3 className="font-semibold">{t("review.proposalCompare.changes")}</h3>
                <p className="mt-1 whitespace-pre-wrap break-words text-muted-foreground">{action.detail}</p></div>
            </section></Surface>
          <div className="grid min-w-0 gap-3 sm:grid-cols-2 md:col-span-2 md:row-start-2">
            {[{ label: t("review.agent.baseline"), xml: baseline, comparison: marks.before }, { label: t("review.proposalCompare.toBe"), xml: action.proposal_xml, comparison: marks.after }].map(item => (
              <Surface key={item.label} variant="panel" className="review-compare-diagram min-w-0 overflow-hidden" data-version={item.comparison.tone}>
                <h3 className="flex min-h-11 items-center gap-2 border-b border-border px-3 text-sm font-semibold"><span aria-hidden className="review-compare-swatch" />{item.label}</h3>
                <div className="relative h-36 sm:h-56"><Diagram xml={item.xml} comparison={{
                  ...item.comparison,
                  focused: pickedChange?.tone === item.comparison.tone ? pickedChange.id : undefined,
                }} /></div>
              </Surface>
            ))}
          </div>
            <Surface variant="inset" className="flex min-w-0 items-start gap-3 p-3 text-sm md:col-start-2 md:row-start-1">
              <span className="review-compare-icon"><ArrowLeftRight aria-hidden /></span>
              <div className="min-w-0"><h3 className="font-semibold">{t("review.proposalCompare.handoff")}</h3>
                <p className="mt-1 text-muted-foreground">{t(`review.proposalCompare.boundary.${boundaryStatus}`)}</p></div>
            </Surface>
          </div>
          <section aria-label={t("review.proposalCompare.diagramChanges")} className="grid gap-2">
            <h3 className="text-sm font-semibold">{t("review.proposalCompare.diagramChanges")}</h3>
            {changes?.length ? <ul className="review-compare-changes grid overflow-hidden">
              {changes.map(change => {
                const tone = change.kind === "removed" || change.kind === "routeRemoved" ? "before" : "after";
                const pressed = pickedChange?.id === change.id && pickedChange.tone === tone;
                return <li key={`${change.kind}-${change.id}`}>
                  <Button variant="ghost" type="button" className="review-compare-change h-auto min-h-11 w-full justify-start whitespace-normal text-left" aria-pressed={pressed} onClick={() => setPickedChange(pressed ? null : { id: change.id, tone })}>
                    <Badge className="review-compare-change-badge" data-version={tone} variant="outline">{t(`review.proposalCompare.${change.kind}`)}</Badge>
                    {change.before && change.after && change.before !== change.after
                      ? <span>{change.before} → {change.after}{change.label && change.label !== change.after ? ` · ${change.label}` : ""}</span>
                      : <span>{change.label}</span>}
                    <Focus aria-hidden className="ml-auto shrink-0 text-muted-foreground" />
                  </Button>
                </li>;
              })}
            </ul> : <p className="text-sm text-muted-foreground">{t(changes ? "review.proposalCompare.noChanges" : "review.proposalCompare.unavailable")}</p>}
          </section>
        </div>
      </TabsContent>
      <TabsContent value="baseline" className="relative mt-0 min-h-0 flex-1"><Diagram xml={baseline} /></TabsContent>
      <TabsContent value="proposal" className="relative mt-0 min-h-0 flex-1"><Diagram xml={action.proposal_xml} /></TabsContent>
    </Tabs>
  </DialogContent></Dialog>;
}
