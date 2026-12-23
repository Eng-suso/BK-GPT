import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { ClipboardList, Flag } from "lucide-react";
import { http, HttpError } from "@/lib/http";
import type { ProjectProcess } from "@/contracts/workspace";
import { Button } from "@/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "@/ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/ui/tabs";
import { Surface } from "@/ui/surface";
import { BusinessCase } from "./BusinessCase";
import { PlanItems } from "./PlanItems";
import { MAX_REPLIES, recordSchema, type Plan } from "./plan";

const sections = ["discovery", "business", "feedback", "actions"] as const;
type Section = typeof sections[number];

export function ConsultingPlan({ process, start = "discovery", compact = false, pilot }: {
  process: ProjectProcess; start?: Section; compact?: boolean;
  pilot?: { name: string; baseline: number; alternative: number; metrics?: { label: string; before: string; after: string }[] };
}) {
  const { t, i18n } = useTranslation("process");
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<Plan | null>(null);
  const [section, setSection] = useState<Section>(start);
  const client = useQueryClient();
  const url = `/v1/workspace/processes/${process.id}/consulting-plan`;
  const queryKey = ["workspace", "consulting-plan", process.id];
  const query = useQuery({
    queryKey, enabled: open, retry: false,
    queryFn: async () => recordSchema.parse(await http(url, { cache: "no-store" })),
  });
  const save = useMutation({
    mutationFn: async (plan: Plan) => recordSchema.parse(await http(url, { method: "PUT", body: plan })),
    onSuccess: (record) => {
      client.setQueryData(queryKey, record);
      void client.invalidateQueries({ queryKey: ["workspace", "owner-dashboard", process.id] });
      setDraft(null);
    },
  });
  const plan = draft ?? query.data?.plan;
  const change = (patch: Partial<Plan>) => {
    if (plan) setDraft({ ...plan, ...patch });
  };
  const invalid = plan && [...plan.actions, ...plan.discovery].some((item) => !item.title.trim());
  const title = pilot ? t("review.proposalCompare.pilot") : t("plan.title");
  const pilotTitle = pilot ? t("review.proposalCompare.pilotTask", { name: pilot.name }) : "";
  const pilotAdded = pilot && plan?.baseline === pilot.baseline && plan.alternative === pilot.alternative && plan.actions.some(item => item.title === pilotTitle);
  return (
    <Dialog open={open} onOpenChange={(next) => {
      if (save.isPending || (!next && draft && !window.confirm(t("plan.discard")))) return;
      setOpen(next);
      setDraft(null);
      setSection(start);
      save.reset();
    }}>
      <DialogTrigger asChild>
        <Button size="sm" variant="outline" aria-label={title} title={title}>
          <ClipboardList aria-hidden /><span className={compact ? "hidden 2xl:inline" : undefined}>{title}</span>
        </Button>
      </DialogTrigger>
      <DialogContent className="flex max-h-[92dvh] flex-col gap-3 overflow-hidden p-4 sm:max-w-3xl sm:p-6">
        <div className="pr-10">
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription className="mt-1 truncate">{process.name}</DialogDescription>
        </div>
        {query.isError && <Button variant="outline" onClick={() => void query.refetch()}>{t("plan.retry")}</Button>}
        {query.isLoading && <p role="status">{t("handover.loading")}</p>}
        {plan && <form className="flex min-h-0 flex-col gap-3" onSubmit={(e) => {
          e.preventDefault();
          if (draft && !invalid && !save.isPending) save.mutate(draft);
        }}>
          <div className="min-h-0 min-w-0 overflow-y-auto overscroll-contain">
            <fieldset disabled={save.isPending} className="min-w-0">
              <Tabs value={section} onValueChange={(value) => setSection(value as Section)} className="gap-4">
                <TabsList variant="line" className="group-data-[orientation=horizontal]/tabs:h-auto w-full gap-y-2 max-sm:grid max-sm:grid-cols-2">
                  {sections.map((key) => <TabsTrigger key={key} value={key} className="h-8 text-xs">{t(`plan.${key}`)}</TabsTrigger>)}
                </TabsList>
                {(["discovery", "actions"] as const).map((key) => (
                  <TabsContent key={key} value={key}>
                    {pilot && key === "actions" && (
                      <Surface variant="inset" className="mb-4 grid gap-3 p-3 text-sm sm:p-4">
                        <div className="flex items-start gap-3">
                          <span className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg border border-primary/20 bg-primary/10 text-primary"><Flag aria-hidden className="size-4" /></span>
                          <div><p className="font-semibold">{pilot.name}</p><p className="mt-0.5 text-muted-foreground">{t("review.proposalCompare.pilotHint")}</p></div>
                        </div>
                        {pilot.metrics?.length ? <dl className="grid gap-2 sm:grid-cols-2">{pilot.metrics.map(metric => (
                          <Surface key={metric.label} variant="panel" className="grid gap-1 p-2.5">
                            <dt className="text-xs text-muted-foreground">{metric.label}</dt>
                            <dd className="font-medium tabular-nums"><span className="text-muted-foreground">{metric.before}</span> <span aria-hidden>→</span> <span className="font-semibold text-primary">{metric.after}</span></dd>
                          </Surface>
                        ))}</dl> : null}
                        <Button type="button" size="sm" variant="outline" className="w-fit" disabled={pilotAdded} onClick={() => {
                          change({
                            baseline: pilot.baseline,
                            alternative: pilot.alternative,
                            actions: plan.actions.some(item => item.title === pilotTitle) ? plan.actions : [...plan.actions, {
                              title: pilotTitle, role: process.owner, due: null, status: "todo", note: t("review.proposalCompare.pilotNote"),
                            }],
                          });
                        }}>{t(pilotAdded ? "review.proposalCompare.pilotAdded" : "review.proposalCompare.addPilot")}</Button>
                      </Surface>
                    )}
                    <PlanItems section={key} items={plan[key]} change={(items) => change({ [key]: items })} />
                  </TabsContent>
                ))}
                <TabsContent value="business">
                  <BusinessCase modelId={process.bpmnModelId} plan={plan} change={change} />
                </TabsContent>
                <TabsContent value="feedback" className="grid gap-3 text-sm">
                  <label className="flex items-start gap-2">
                    <input type="checkbox" checked={plan.feedback_enabled} onChange={(e) => change({ feedback_enabled: e.target.checked })} />
                    {t("plan.enable")}
                  </label>
                  <p className="text-muted-foreground">{t("plan.feedbackHint")}</p>
                  <Button type="button" variant="outline" size="sm" onClick={() => void query.refetch()}>{t("plan.refresh")}</Button>
                  {!query.data?.replies.length && <p>{t("plan.empty")}</p>}
                  {(query.data?.replies.length ?? 0) >= MAX_REPLIES && <p className="text-xs text-muted-foreground">{t("plan.latestOnly", { count: MAX_REPLIES })}</p>}
                  {query.data?.replies.slice().reverse().map((reply) => (
                    <div key={reply.id} className="border-t border-border py-2">
                      <p className="font-medium">{t(`plan.${reply.topic}`)}</p>
                      <p className="text-xs text-muted-foreground">
                        {[new Date(reply.received).toLocaleString(i18n.language), reply.scenario, reply.version && t("handover.version", { id: reply.version })].filter(Boolean).join(" · ")}
                      </p>
                    </div>
                  ))}
                </TabsContent>
              </Tabs>
            </fieldset>
          </div>
          <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
            <p className="max-w-prose text-xs text-muted-foreground" role="status">
              {invalid ? t("plan.required") : save.isError
                ? t(save.error instanceof HttpError && save.error.status === 409 ? "plan.conflict" : "plan.error")
                : draft ? t("plan.dirty") : save.isSuccess ? t("plan.saved") : t("plan.private")}
            </p>
            <Button type="submit" disabled={!draft || invalid || save.isPending}>{t("plan.save")}</Button>
          </div>
        </form>}
      </DialogContent>
    </Dialog>
  );
}
