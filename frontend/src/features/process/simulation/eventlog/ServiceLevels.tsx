import React from "react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";

import { Choice } from "./ConcludedCases";
import type { EventLog } from "./eventLogTypes";
import type { ObjectTimes } from "./performanceApi";
import { RuleCard } from "./RuleCard";
import { ruleFromDraft, EMPTY_RULE } from "./ruleView";
import type { SavedRule } from "./rulesApi";
import { useCompliance, useRuleWords, useSaveRules } from "./useRules";

const KEY = "simulation.eventLog.performance.sla";

/** I limiti di tempo del cliente: sono regole del processo, controllate oggetto per oggetto. */
export function ServiceLevels({ log, types }: { log: EventLog; types: ObjectTimes[] }): React.JSX.Element {
  const { t } = useTranslation("process");
  const check = useCompliance(log);
  const words = useRuleWords(log);
  const save = useSaveRules(log);
  const [object, setObject] = React.useState("");
  const [days, setDays] = React.useState("");
  const pending = save.isPending || check.isFetching;
  const saved = check.data?.rules ?? [];
  const limits = saved.filter(({ rule }) => rule.within_days !== null);
  const chosen = types.find((one) => one.name === object) ?? types[0];
  const rule = ruleFromDraft({ ...EMPTY_RULE, kind: "completed_within", withinDays: days, objectType: chosen.is_case ? "" : chosen.name });
  const store = (rules: SavedRule[]) => save.mutateAsync({ revision: check.data?.revision ?? 0, closedBy: null, endings: null, rules });
  return (
    <div className="sim-comparison-part">
      <h4 className="sim-eventlog-title">{t(`${KEY}.title`)}</h4>
      <p className="sim-eventlog-hint">{t(`${KEY}.hint`)}</p>
      <form className="sim-rule-form" onSubmit={(event) => {
        event.preventDefault();
        if (rule && !pending && check.data) void store([...saved, { id: crypto.randomUUID(), text: "", rule }]).then(() => setDays(""), () => undefined);
      }}>
        <div className="sim-comparison-choices">
          {types.length > 1 && <Choice label={t("simulation.eventLog.performance.column.object")} value={chosen.name} options={types.map((one) => one.name)} onChange={setObject} />}
          <label className="sim-field"><span>{t(`${KEY}.days`)}</span>
            <input type="number" min="0" step="any" value={days} onChange={(event) => setDays(event.target.value)} />
          </label>
          <Button type="submit" size="sm" variant="outline" disabled={!rule || pending || !check.data}>{t(`${KEY}.add`)}</Button>
        </div>
      </form>
      {save.isError && <InlineNotice tone="error" title={t(`${KEY}.failed`)}>{httpErrorMessage(save.error, t(`${KEY}.failed`))}</InlineNotice>}
      {check.data && words.data && (limits.length === 0 ? <p className="sim-eventlog-hint">{t(`${KEY}.empty`)}</p> : (
        <ul className="sim-rules">
          {limits.map((one) => (
            <RuleCard key={one.id} log={log} rule={one} revision={check.data.revision} words={words.data} pending={pending}
              onChange={(changed) => store(saved.map((item) => (item.id === one.id ? { ...item, text: "", rule: changed } : item)))}
              onDelete={() => store(saved.filter((item) => item.id !== one.id))} />
          ))}
        </ul>
      ))}
    </div>
  );
}
