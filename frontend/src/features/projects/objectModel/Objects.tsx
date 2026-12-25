import { useTranslation } from "react-i18next";
import { Pencil, Plus, Trash2, X } from "lucide-react";

import { Field, VocabularySelect } from "@/components/form";
import { Button } from "@/ui/button";
import { DETAIL_KINDS, type ConceptItem, type ConceptObject, type LogComparison, type Statement } from "./api";
import type { Change } from "./useChange";
import { Statements } from "./Statements";
import { capital } from "./view";

const AUTO = "\u0000auto";

type ObjectsProps = {
  objects: ConceptObject[];
  logs: LogComparison[];
  statements: Map<string, Statement>;
  change: Change;
  onEdit: (one: ConceptObject) => void;
  onAddDetail: (one: ConceptObject) => void;
};

/** Gli oggetti di lavoro, con attività, ruoli, stati e regole che le fonti dichiarano. */
export function Objects({ objects, ...rest }: ObjectsProps): React.JSX.Element {
  return (
    <ul className="grid grid-cols-1 gap-3 xl:grid-cols-2">
      {objects.map((one) => <ObjectCard key={one.key} one={one} {...rest} />)}
    </ul>
  );
}

function ObjectCard({ one, logs, statements, change, onEdit, onAddDetail }: Omit<ObjectsProps, "objects"> & { one: ConceptObject }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const name = capital(one.name);
  const matches = logs.flatMap((log) => log.matches.filter((match) => match.key === one.key));
  const types = [...new Set(logs.flatMap((log) => log.types.map((type) => type.type)))];
  const cited = (ids: string[]) => ids.flatMap((id) => statements.get(id) ?? []).map((statement) => ({ statement }));
  const chooseType = (type: string) => {
    if (type !== AUTO) change.decide({ fact: { kind: "in_data", object: one.name, name: type }, replaces: one.data_type_decision_id });
    else if (one.data_type_decision_id) change.forget(one.data_type_decision_id);
  };
  return (
    <li className="ui-surface ui-surface-panel flex min-w-0 flex-col gap-3 px-4 py-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h4 className="text-body-sm font-semibold break-words text-foreground">{name}</h4>
          {one.other_names.length > 0 ? <p className="text-micro text-muted-foreground">{t("objectModel.objects.otherNames", { names: one.other_names.join(", ") })}</p> : null}
        </div>
        <div className="flex flex-none">
          <Button variant="ghost" size="icon-sm" aria-label={t("objectModel.objects.edit", { name })} onClick={() => onEdit(one)}><Pencil aria-hidden /></Button>
          <Button variant="ghost" size="icon-sm" disabled={change.pending} aria-label={t("objectModel.objects.remove", { name })}
            onClick={() => change.decide({ fact: { kind: "object", object: one.name }, accepted: false, replaces: one.decision_id })}>
            <Trash2 aria-hidden />
          </Button>
        </div>
      </div>
      {types.length > 0 ? (
        <Field label={t("objectModel.objects.dataType")} hint={matches.length > 0 ? matches.map((match) => t("objectModel.objects.matched", { type: match.type, count: match.objects })).join(" · ") : t("objectModel.objects.unmatched")}>
          {(props) => (
            <VocabularySelect {...props} value={one.data_type ?? AUTO} onChange={chooseType}
              options={[{ value: AUTO, label: t("objectModel.objects.dataTypeAuto") }, ...types.map((type) => ({ value: type, label: type }))]} />
          )}
        </Field>
      ) : null}
      {DETAIL_KINDS.map((kind) => {
        const items = one.items.filter((item) => item.kind === kind);
        return items.length === 0 ? null : (
          <section key={kind} className="flex flex-col gap-1">
            <h5 className="text-micro font-medium text-muted-foreground">{t(`objectModel.kind.${kind}`)}</h5>
            <ul className="flex flex-col gap-1.5">
              {items.map((item) => (
                <Detail key={`${item.name ?? ""}|${item.detail ?? ""}`} item={item} change={change} cited={cited(item.statement_ids)}
                  onRemove={(label) => ({
                    label: t("objectModel.objects.remove", { name: label }),
                    run: () => change.decide({
                      fact: { kind, object: one.name, name: item.name ?? undefined, detail: item.detail ?? undefined }, accepted: false, replaces: item.decision_id,
                    }),
                  })} />
              ))}
            </ul>
          </section>
        );
      })}
      {one.items.length === 0 ? <p className="text-xs text-muted-foreground">{t("objectModel.objects.noDetails")}</p> : null}
      {one.joined.length > 0 ? (
        <div className="flex flex-wrap items-center gap-1.5 text-micro text-muted-foreground">
          {t("objectModel.joined.label")}:
          {one.joined.map((joined) => (
            <Button key={joined.decision_id} size="xs" variant="outline" disabled={change.pending} aria-label={t("objectModel.joined.split", { name: joined.name })} onClick={() => change.forget(joined.decision_id)}>
              {joined.name}<X aria-hidden />
            </Button>
          ))}
        </div>
      ) : null}
      <div className="mt-auto flex flex-wrap items-start justify-between gap-2">
        <Statements items={cited(one.statement_ids)} />
        <Button size="xs" variant="ghost" aria-label={`${t("objectModel.add.detail")}: ${name}`} onClick={() => onAddDetail(one)}><Plus aria-hidden />{t("objectModel.add.detail")}</Button>
      </div>
    </li>
  );
}

function Detail({ item, cited, change, onRemove }: {
  item: ConceptItem;
  cited: { statement: Statement }[];
  change: Change;
  onRemove: (label: string) => { label: string; run: () => void };
}): React.JSX.Element {
  const { t } = useTranslation("projects");
  const label = item.name ?? item.detail ?? "";
  const extra = item.name === null || !item.detail ? null : item.kind === "state" ? t("objectModel.after", { state: item.detail }) : item.detail;
  const remove = onRemove(label);
  // La frase di una regola è già il testo: sotto resta solo da chi viene.
  const source = item.name === null ? [...new Set(cited.map((one) => one.statement.source))].join(", ") : "";
  return (
    <li className="flex items-start justify-between gap-2">
      <div className="min-w-0">
        <p className="text-body-sm leading-relaxed break-words text-foreground">{capital(label)}{extra ? <span className="text-muted-foreground"> – {extra}</span> : null}</p>
        {source ? <p className="text-micro text-muted-foreground">{source}</p> : null}
      </div>
      <Button variant="ghost" size="icon-xs" disabled={change.pending} aria-label={remove.label} onClick={remove.run}><X aria-hidden /></Button>
    </li>
  );
}
