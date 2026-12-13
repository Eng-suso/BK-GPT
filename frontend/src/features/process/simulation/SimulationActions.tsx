import { ConsultingPlan } from "../consulting/ConsultingPlan";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { Bot, Send } from "lucide-react";
import { ROUTES } from "@/app/routes";
import { ChatExperience } from "@/features/chat/ChatExperience";
import { Button } from "@/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "@/ui/dialog";
import { useDeliveryRun } from "../handover/ownerDashboardApi";
import { useSimulationSection } from "./useSimulationSection";
import { formatCurrency, formatDuration } from "./simulationResults";

export function SimulationActions() {
  const { t, i18n } = useTranslation("process");
  const { projectId, processId, process, activeRunId, runs } = useSimulationSection();
  const run = runs.find((item) => item.id === activeRunId);
  const summary = run?.status === "completed" ? run.summary : null;
  const lang = i18n.language.startsWith("it") ? "it" : "en";
  const delivery = useDeliveryRun(processId);
  const navigate = useNavigate();
  const [agents, setAgents] = useState(false);
  const handover = () => navigate(ROUTES.projects.handover(projectId, processId));
  const scenario = run?.scenario_name ?? t("simulation.flow.draft");
  const context = run ? t("simulation.flow.context", { id: run.id }) : t("simulation.flow.noRun");
  return (
    <>
      <Dialog open={agents} onOpenChange={setAgents}>
        <DialogTrigger asChild>
          <Button size="sm" variant="outline" aria-label={t("simulation.flow.agents")} title={t("simulation.flow.agents")}>
            <Bot aria-hidden /><span className="hidden xl:inline">{t("simulation.flow.agents")}</span>
          </Button>
        </DialogTrigger>
        <DialogContent className="flex h-[92dvh] flex-col gap-3 overflow-hidden p-3 sm:max-w-3xl sm:p-5">
          <div className="min-w-0 pr-10">
            <DialogTitle>{t("simulation.flow.agents")}</DialogTitle>
            <DialogDescription className="truncate">{process.name} · {scenario}</DialogDescription>
          </div>
          <ChatExperience
            chrome="panel"
            layout="embedded"
            scope={{ type: "process", projectId, processId, processName: process.name, bpmnModelId: process.bpmnModelId }}
            simulationContext={context}
            taskBar={(send, busy) => (
              <div className="flex flex-wrap gap-1">
                {(["twin", "compare", "brief"] as const).map((task) => (
                  <Button key={task} size="sm" variant="outline" disabled={busy || (task === "brief" && !summary)}
                    onClick={() => send(t(`simulation.flow.${task}Prompt`))}>
                    {t(`simulation.flow.${task}`)}
                  </Button>
                ))}
              </div>
            )}
          />
        </DialogContent>
      </Dialog>
      <Dialog onOpenChange={() => delivery.reset()}>
        <DialogTrigger asChild>
          <Button size="sm" variant="outline" aria-label={t("simulation.flow.delivery")} title={t("simulation.flow.delivery")}>
            <Send aria-hidden /><span className="hidden xl:inline">{t("simulation.flow.delivery")}</span>
          </Button>
        </DialogTrigger>
        <DialogContent>
          <DialogTitle className="pr-8">{t("simulation.flow.delivery")}</DialogTitle>
          <DialogDescription>{process.name} · {scenario}</DialogDescription>
          {run && summary ? (
            <>
              <dl className="grid gap-2 text-sm">
                {[
                  [t("handover.simulation.cycle"), formatDuration(summary.cycle.avg, lang)],
                  [t("handover.simulation.waiting"), formatDuration(summary.waiting.avg, lang)],
                  [t("handover.simulation.cost"), formatCurrency(summary.cost.perCase, lang)],
                  [t("handover.simulation.cases"), summary.casesCompleted.toLocaleString(i18n.language)],
                ].map(([label, value]) => (
                  <div key={label} className="flex justify-between gap-2 border-b border-border pb-2">
                    <dt>{label}</dt><dd className="font-semibold">{value}</dd>
                  </div>
                ))}
              </dl>
              <p className="text-sm">{t("simulation.flow.publish")}</p>
              {delivery.isError && <p role="alert">{t("simulation.flow.unavailable")}</p>}
              <Button disabled={delivery.isPending} onClick={() => delivery.mutate(run.id, { onSuccess: handover })}>
                {t("simulation.flow.choose")}
              </Button>
            </>
          ) : <p className="text-sm">{t("simulation.flow.incomplete")}</p>}
          <ConsultingPlan key={process.id} process={process} start="business" />
          <Button variant="outline" disabled={delivery.isPending} onClick={handover}>{t("simulation.flow.open")}</Button>
        </DialogContent>
      </Dialog>
    </>
  );
}
