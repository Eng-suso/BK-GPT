import { useState } from "react";
import { CircleAlert, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Field, FormDialog } from "@/components/form";
import { useLang } from "@/features/process/simulation/eventlog/useLang";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Input } from "@/ui/input";
import { Textarea } from "@/ui/textarea";
import {
  isDate, readTyped, showValue, TIDY_LIMITS, useChangeTidy, type Lang, type TidyChange, type TidyColumn, type TidyRow,
} from "../sourceTidy";

const KEY = "tidy";
type Draft = Record<string, string>;

/** Quello che c'e' da salvare, o la colonna con un valore che non va. */
function readRow(columns: TidyColumn[], row: TidyRow | null, draft: Draft, lang: Lang): { values: Draft } | { wrong: TidyColumn } {
  const values: Draft = {};
  for (const column of columns) {
    const text = (draft[column.key] ?? "").trim();
    const before = row?.values[column.key] ?? "";
    // Un valore che non si legge come data o numero resta com'e' finche' non lo si riscrive.
    if (text === showValue(before, column.kind, lang) && column.kind === "number" && readTyped(text, lang) === null) continue;
    if (column.kind === "date" && text === "" && before && !isDate(before) && draft[column.key] === undefined) continue;
    const read = column.kind === "number" && text ? readTyped(text, lang) : text;
    if (read === null) return { wrong: column };
    values[column.key] = read;
  }
  return { values };
}

export function TidyRowDialog({ sourceId, columns, row, onClose }: {
  sourceId: string; columns: TidyColumn[]; row: TidyRow | null; onClose: () => void;
}): React.JSX.Element {
  const { t } = useTranslation("projects");
  const lang = useLang();
  const [draft, setDraft] = useState<Draft>(() => Object.fromEntries(
    columns.filter(column => column.kind !== "date" || isDate(row?.values[column.key] ?? "")).map(column => {
      const value = row?.values[column.key] ?? "";
      return [column.key, column.kind === "date" ? value : showValue(value, column.kind, lang)];
    }),
  ));
  const [wrong, setWrong] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const change = useChangeTidy(sourceId);
  const set = (key: string, value: string) => { setWrong(null); setFailure(null); setDraft(before => ({ ...before, [key]: value })); };
  const store = async (what: TidyChange, done: string) => {
    setFailure(null);
    try {
      await change.mutateAsync(what);
      toast.success(done);
      onClose();
    } catch (cause) {
      setFailure(httpErrorMessage(cause, t(`${KEY}.saveFailed`)));
    }
  };
  const submit = () => {
    const read = readRow(columns, row, draft, lang);
    if ("wrong" in read) {
      setWrong(read.wrong.key);
      return setFailure(t(`${KEY}.problem.number`, { column: read.wrong.title }));
    }
    if (!row && !Object.values(read.values).some(Boolean)) return setFailure(t(`${KEY}.problem.emptyRow`));
    return row ? store({ do: "change", row: row.id, values: read.values }, t(`${KEY}.rowSaved`)) : store({ do: "add", values: read.values }, t(`${KEY}.rowAdded`));
  };
  return (
    <FormDialog open onOpenChange={next => { if (!next) onClose(); }} title={row ? t(`${KEY}.row.title`, { number: row.number }) : t(`${KEY}.addRow`)}
      description={t(row ? `${KEY}.row.description` : `${KEY}.row.newDescription`)} submitLabel={t("form.save")} isSubmitting={change.isPending} error={failure} onSubmit={submit}>
      {columns.map(column => {
        const doubt = row?.doubts[column.key];
        const before = row?.values[column.key] ?? "";
        return (
          <div key={column.key} className="flex flex-col gap-1.5">
            <Field label={column.title}>
              {props => {
                const shared = { ...props, "aria-invalid": wrong === column.key || undefined, value: draft[column.key] ?? "" };
                if (column.kind === "text") return <Textarea {...shared} className="min-h-10" maxLength={TIDY_LIMITS.cell} onChange={event => set(column.key, event.target.value)} />;
                return <Input {...shared} type={column.kind === "date" ? "date" : "text"} inputMode={column.kind === "number" ? "decimal" : undefined}
                  max={column.kind === "date" ? "9999-12-31" : undefined} maxLength={24} className="w-full sm:w-48" onChange={event => set(column.key, event.target.value)} />;
              }}
            </Field>
            {doubt && <p className="flex items-start gap-1 text-micro text-[var(--color-status-warning)]"><CircleAlert className="mt-px size-3 shrink-0" aria-hidden />
              {t(`${KEY}.doubt.${doubt}`)}{column.kind === "date" && !isDate(before) ? `: ${before}` : ""}</p>}
            {row?.origins[column.key]?.map(origin => (
              <p key={origin.ref} className="text-micro break-words text-muted-foreground"><span className="font-mono">{origin.ref}</span> <q className="line-clamp-3 inline italic">{origin.text}</q></p>
            ))}
          </div>
        );
      })}
      {row && <Button type="button" variant="ghost" className="self-start text-destructive" disabled={change.isPending}
        onClick={() => void store({ do: "remove", row: row.id, removed: true }, t(`${KEY}.rowRemoved`))}><Trash2 aria-hidden />{t(`${KEY}.removeRow`)}</Button>}
    </FormDialog>
  );
}

export function TidyColumnsDialog({ sourceId, columns, onClose }: { sourceId: string; columns: TidyColumn[]; onClose: () => void }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const [titles, setTitles] = useState(() => columns.map(column => column.title));
  const [failure, setFailure] = useState<string | null>(null);
  const change = useChangeTidy(sourceId);
  const submit = async () => {
    const clean = titles.map(title => title.trim().replace(/\s+/g, " "));
    if (clean.some(title => !title)) return setFailure(t(`${KEY}.problem.titleRequired`));
    if (new Set(clean.map(title => title.toLowerCase())).size < clean.length) return setFailure(t(`${KEY}.problem.sameTitle`));
    try {
      await change.mutateAsync({ do: "rename", columns: columns.map((column, index) => ({ key: column.key, title: clean[index]! })) });
      toast.success(t(`${KEY}.columnsSaved`));
      onClose();
    } catch (cause) {
      setFailure(httpErrorMessage(cause, t(`${KEY}.saveFailed`)));
    }
  };
  return (
    <FormDialog open onOpenChange={next => { if (!next) onClose(); }} title={t(`${KEY}.columns`)} description={t(`${KEY}.columnsDescription`)}
      submitLabel={t("form.save")} isSubmitting={change.isPending} error={failure} onSubmit={submit}>
      {columns.map((column, index) => (
        <Field key={column.key} label={t(`${KEY}.columnLabel`, { number: index + 1, kind: t(`${KEY}.kind.${column.kind}`) })} required>
          {props => <Input {...props} value={titles[index]} maxLength={TIDY_LIMITS.title}
            onChange={event => { setFailure(null); setTitles(titles.map((title, at) => (at === index ? event.target.value : title))); }} />}
        </Field>
      ))}
    </FormDialog>
  );
}
