import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Input } from "@/ui/input";
import { listProsimosSimulationRuns } from "../simulation/simulationApi";
import { formatCurrency } from "../simulation/simulationResults";
import { formatRunOption } from "../simulation/useSimulationSection";
import { estimate, type Plan } from "./plan";

export function BusinessCase({ modelId, plan, change }: {
  modelId: string; plan: Plan; change: (patch: Partial<Plan>) => void;
}) {
  const { t, i18n } = useTranslation("process");
  const lang = i18n.language.startsWith("it") ? "it" : "en";
  const { data, isError, isLoading } = useQuery({
    queryKey: ["workspace", "simulation-runs", modelId],
    queryFn: () => listProsimosSimulationRuns(modelId),
  });
  const runs = data?.filter((r) => r.status === "completed" && r.summary?.casesCompleted) ?? [];
  const cost = (id: number | null) => runs.find((r) => r.id === id)?.summary?.cost.perCase;
  const result = estimate(plan, cost(plan.baseline), cost(plan.alternative));
  const number = new Intl.NumberFormat(lang, { maximumFractionDigits: 1 });
  return (
    <div className="grid gap-4 text-sm">
      <p className="text-muted-foreground">{t("plan.businessHint")}</p>
      {isError ? <p role="alert">{t("plan.error")}</p> : !isLoading && runs.length < 2 && <p>{t("plan.needRuns")}</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        {(["baseline", "alternative"] as const).map((field) => (
          <label key={field} className="grid min-w-0 gap-1">
            {t(`plan.${field}`)}
            <select className="ui-field h-9 w-full min-w-0 rounded-lg px-2" value={plan[field] ?? ""}
              onChange={(e) => change({ [field]: Number(e.target.value) || null })}>
              <option value="">{t("plan.choose")}</option>
              {runs.map((run) => (
                <option key={run.id} value={run.id} disabled={run.id === plan[field === "baseline" ? "alternative" : "baseline"]}>
                  {formatRunOption(run, lang)}
                </option>
              ))}
            </select>
            {cost(plan[field]) != null && <span className="text-xs text-muted-foreground [overflow-wrap:anywhere]">
              {runs.find((run) => run.id === plan[field])?.scenario_name} · {formatCurrency(cost(plan[field])!, lang)} · {t("handover.simulation.cost")}
            </span>}
          </label>
        ))}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {(["volume", "investment", "recurring"] as const).map((field) => (
          <label key={field} className="grid gap-1">{t(`plan.${field}`)}
            <Input type="number" step={field === "volume" ? 1 : 0.01} min={field === "volume" ? 1 : 0}
              max={field === "volume" ? 1e9 : 1e12} value={plan[field] ?? ""}
              onChange={(e) => change({ [field]: e.target.value === "" ? null : e.target.valueAsNumber })} />
          </label>
        ))}
      </div>
      {result && <dl className="ui-surface ui-surface-panel grid gap-3 p-4 sm:grid-cols-2" aria-live="polite">
        {Object.entries({
          annual: formatCurrency(result.annual, lang),
          firstYear: formatCurrency(result.firstYear, lang),
          roi: result.roi == null ? "—" : number.format(result.roi) + "%",
          months: result.months == null ? t("plan.noPayback") : number.format(result.months),
        }).map(([key, value]) => <div key={key}><dt className="text-xs text-muted-foreground">{t(`plan.${key}`)}</dt><dd className="font-semibold">{value}</dd></div>)}
      </dl>}
    </div>
  );
}
