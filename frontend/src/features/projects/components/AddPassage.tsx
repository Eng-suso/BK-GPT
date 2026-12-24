import { useMemo, useState } from "react";
import { Plus } from "lucide-react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import type { ProjectProcess } from "@/contracts/workspace";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import type { Passage } from "../processLinks";
import { useDecideHandoff } from "../savedHandoffs";

type AddPassageProps = {
  clientId: string;
  processes: ProjectProcess[];
  /** Le frecce che ci sono gia': non si propongono di nuovo. */
  passages: Passage[];
  /** Nella catena di un processo, uno dei due e' sempre lui. */
  focusId?: string;
  onAdded: () => void;
};

/** Un collegamento che nessun evento e nessun dato suggerisce: lo indica il consulente. */
export function AddPassage({ clientId, processes, passages, focusId, onAdded }: AddPassageProps) {
  const { t } = useTranslation("projects");
  const [open, setOpen] = useState(false);
  const [from, setFrom] = useState(focusId ?? "");
  const [to, setTo] = useState("");
  const decide = useDecideHandoff(clientId, from, to);
  const names = useMemo(() => {
    const count = new Map<string, number>();
    for (const { name } of processes) count.set(name, (count.get(name) ?? 0) + 1);
    // Due processi con lo stesso nome, in tutta l'azienda, si distinguono dal progetto.
    return new Map(processes.map(({ id, name, projectName }) => [id, count.get(name)! > 1 && projectName ? `${name} · ${projectName}` : name]));
  }, [processes]);
  const drawn = useMemo(() => new Set(passages.map((passage) => JSON.stringify([passage.from.id, passage.to.id]))), [passages]);
  const targetsOf = (source: string) => processes.filter(({ id }) =>
    id !== source && !drawn.has(JSON.stringify([source, id])) && (!focusId || source === focusId || id === focusId));
  const targets = from ? targetsOf(from) : [];

  if (processes.length < 2) return null;
  if (!open) return <Button size="sm" variant="outline" className="justify-self-start" onClick={() => setOpen(true)}><Plus aria-hidden />{t("passages.add")}</Button>;

  const close = () => { setOpen(false); setFrom(focusId ?? ""); setTo(""); decide.reset(); };
  const pickFrom = (source: string) => {
    const next = targetsOf(source);
    setFrom(source);
    setTo(focusId && source !== focusId && next.length ? focusId : next.some(({ id }) => id === to) ? to : "");
  };
  const field = (label: string, value: string, options: ProjectProcess[], onPick: (id: string) => void, first: boolean) => (
    <label className="passage-field">
      <span>{label}</span>
      <select autoFocus={first} value={value} disabled={decide.isPending || (!first && !from)} onChange={(event) => onPick(event.target.value)}>
        <option value="">{t("passages.pickProcess")}</option>
        {options.map(({ id }) => <option key={id} value={id}>{names.get(id)}</option>)}
      </select>
    </label>
  );
  return (
    <form
      aria-label={t("passages.add")}
      className="passage-add grid gap-2 p-3 sm:grid-cols-2"
      onSubmit={(event) => { event.preventDefault(); decide.mutate("confirmed", { onSuccess: () => { close(); onAdded(); } }); }}
    >
      {field(t("passages.addFrom"), from, processes, pickFrom, true)}
      {field(t("passages.addTo"), to, targets, setTo, false)}
      {from && !targets.length ? <p className="text-xs text-muted-foreground sm:col-span-2">{t("passages.addNone")}</p> : null}
      <div className="flex flex-wrap gap-1.5 sm:col-span-2">
        <Button size="sm" type="submit" disabled={!from || !to || decide.isPending}>{t("passages.addSave")}</Button>
        <Button size="sm" type="button" variant="outline" disabled={decide.isPending} onClick={close}>{t("passages.addCancel")}</Button>
      </div>
      {decide.isError ? <InlineNotice tone="error" className="sm:col-span-2" title={t("passages.addFailed")}>{httpErrorMessage(decide.error, t("passages.addFailed"))}</InlineNotice> : null}
    </form>
  );
}
