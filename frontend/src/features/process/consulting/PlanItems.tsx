import { useTranslation } from "react-i18next";
import { Button } from "@/ui/button";
import { Input } from "@/ui/input";
import { states, type PlanItem } from "./plan";

export function PlanItems({ section, items, change }: {
  section: "discovery" | "actions"; items: PlanItem[]; change: (items: PlanItem[]) => void;
}) {
  const { t } = useTranslation("process");
  const update = (index: number, patch: Partial<PlanItem>) =>
    change(items.map((item, i) => i === index ? { ...item, ...patch } : item));
  return (
    <div className="grid gap-3 text-sm">
      <p className="text-muted-foreground">{t(`plan.${section}Hint`)}</p>
      {items.length > 0 && <p>{t("plan.progress", { done: items.filter((item) => item.status === "done").length, total: items.length })}</p>}
      {items.map((item, i) => (
        <fieldset key={i} className="ui-surface ui-surface-panel grid min-w-0 gap-3 p-3">
          <legend className="px-1 text-xs font-medium">{t(`plan.${section}Item`)} {i + 1}</legend>
          <Input aria-label={t(`plan.${section}Item`)} placeholder={t(`plan.${section}Example`)}
            maxLength={300} value={item.title} onChange={(e) => update(i, { title: e.target.value })} />
          <div className="grid gap-3 sm:grid-cols-3">
            <label className="grid min-w-0 gap-1">{t("plan.role")}
              <Input maxLength={100} value={item.role} onChange={(e) => update(i, { role: e.target.value })} />
            </label>
            <label className="grid min-w-0 gap-1">{t("plan.due")}
              <Input type="date" value={item.due ?? ""} onChange={(e) => update(i, { due: e.target.value || null })} />
            </label>
            <label className="grid min-w-0 gap-1">{t("plan.state")}
              <select className="ui-field h-9 rounded-lg px-2" value={item.status}
                onChange={(e) => update(i, { status: e.target.value as PlanItem["status"] })}>
                {states.map((state) => <option key={state} value={state}>{t(`plan.${state}`)}</option>)}
              </select>
            </label>
          </div>
          <label className="grid gap-1">{t(`plan.${section}Note`)}
            <textarea className="ui-field min-h-16 rounded-lg p-2" maxLength={600} value={item.note}
              onChange={(e) => update(i, { note: e.target.value })} />
          </label>
          <Button type="button" size="sm" variant="ghost" className="justify-self-end"
            onClick={() => change(items.filter((_, n) => n !== i))}>{t("plan.remove")}</Button>
        </fieldset>
      ))}
      <Button type="button" variant="outline" disabled={items.length >= 100} onClick={() => change([
        ...items, { title: "", due: null, role: "", status: "todo", note: "" },
      ])}>{t(`plan.${section}Add`)}</Button>
    </div>
  );
}
