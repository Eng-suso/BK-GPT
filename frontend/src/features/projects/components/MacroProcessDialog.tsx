import { useId, useState } from "react";
import { ArrowDown, ArrowUp, Trash2, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/feedback";
import { Field, FormDialog, VocabularySelect } from "@/components/form";
import type { MacroProcess, ProjectProcess } from "@/contracts/workspace";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Input } from "@/ui/input";

import { useDeleteMacroProcessMutation, useSaveMacroProcessMutation } from "../api";
import { macroChange, parentChoices, siblingsOf, type MacroDraft } from "../macroProcesses";

const KEY = "architecture.macro";
/** Il menu non ammette una voce vuota. */
const TOP = "top";

/** Crea un macroprocesso (`macro` null) o cambia nome, responsabile, posto e processi di uno. */
export function MacroProcessDialog({ clientId, macro, macros: current, processes, onClose, onSaved }: {
  clientId: string;
  macro: MacroProcess | null;
  macros: MacroProcess[];
  processes: ProjectProcess[];
  onClose: () => void;
  onSaved: (id: string) => void;
}): React.JSX.Element {
  const { t } = useTranslation("projects");
  // Fermo a quando si e' aperta la finestra: un aggiornamento in sottofondo non sposta le scelte gia' fatte.
  const [macros] = useState(current);
  const [draft, setDraft] = useState<MacroDraft>(() => {
    const parent = macro?.parent_id ?? null;
    const siblings = siblingsOf(macros, parent, macro);
    const next = macro ? macros.filter(one => one.parent_id === parent).findIndex(one => one.id === macro.id) : siblings.length;
    return { name: macro?.name ?? "", owner: macro?.owner ?? "", parentId: parent, position: next, processIds: macro?.process_ids ?? [] };
  });
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const listTitle = useId();
  const save = useSaveMacroProcessMutation(clientId);
  const remove = useDeleteMacroProcessMutation();

  const set = (change: Partial<MacroDraft>) => {
    setError(null);
    setDraft(before => ({ ...before, ...change }));
  };
  const siblings = siblingsOf(macros, draft.parentId, macro);
  const names = new Map(processes.map(process => [process.id, process.name]));
  const addable = processes.filter(process => !draft.processIds.includes(process.id));
  const move = (index: number, step: -1 | 1) => {
    const processIds = [...draft.processIds];
    [processIds[index], processIds[index + step]] = [processIds[index + step], processIds[index]];
    set({ processIds });
  };

  const submit = async () => {
    if (!draft.name.trim()) return setError(t(`${KEY}.nameRequired`));
    setError(null);
    try {
      const saved = await save.mutateAsync({ id: macro?.id, change: macroChange(draft, macro, macros) });
      toast.success(t(`${KEY}.saved`, { name: saved.name }));
      onSaved(saved.id);
      onClose();
    } catch (cause) {
      setError(httpErrorMessage(cause, t(`${KEY}.saveError`)));
    }
  };

  return (
    <>
      <FormDialog open onOpenChange={open => { if (!open) onClose(); }}
        title={t(macro ? `${KEY}.editTitle` : `${KEY}.new`)} description={t(`${KEY}.description`)}
        submitLabel={t(macro ? "form.save" : `${KEY}.create`)} isSubmitting={save.isPending} error={error} onSubmit={submit}>
        <Field label={t(`${KEY}.name`)} required>
          {props => <Input {...props} autoFocus value={draft.name} maxLength={120} placeholder={t(`${KEY}.namePlaceholder`)} onChange={event => set({ name: event.target.value })} />}
        </Field>
        <Field label={t(`${KEY}.owner`)} hint={t(`${KEY}.ownerHint`)}>
          {props => <Input {...props} value={draft.owner} maxLength={120} placeholder={t(`${KEY}.ownerPlaceholder`)} onChange={event => set({ owner: event.target.value })} />}
        </Field>
        {(macros.length > 1 || (!macro && macros.length > 0)) && <div className={`grid gap-5 ${siblings.length ? "sm:grid-cols-2" : ""}`}>
          <Field label={t(`${KEY}.parent`)} hint={t(`${KEY}.parentHint`)}>
            {props => <VocabularySelect {...props} value={draft.parentId ?? TOP}
              onChange={value => {
                const parentId = value === TOP ? null : value;
                set({ parentId, position: siblingsOf(macros, parentId, macro).length });
              }}
              options={[{ value: TOP, label: t(`${KEY}.top`) }, ...parentChoices(macros, macro).map(one => ({ value: one.id, label: one.name }))]} />}
          </Field>
          {siblings.length > 0 && <Field label={t(`${KEY}.place`)}>
            {props => <VocabularySelect {...props} value={String(draft.position)} onChange={value => set({ position: Number(value) })}
              options={[{ value: "0", label: t(`${KEY}.first`) }, ...siblings.map((one, index) => ({ value: String(index + 1), label: t(`${KEY}.after`, { name: one.name }) }))]} />}
          </Field>}
        </div>}
        <section className="grid gap-2" aria-labelledby={listTitle}>
          <h3 id={listTitle} className="text-xs font-medium">{t(`${KEY}.processes`)}</h3>
          {draft.processIds.length > 0 && <ol className="grid gap-1.5">
            {draft.processIds.map((id, index) => {
              const name = names.get(id) ?? id;
              return <li key={id} className="flex items-center gap-1 rounded-md border border-border py-1 ps-3 pe-1">
                <span className="w-5 shrink-0 text-xs tabular-nums text-muted-foreground">{index + 1}</span>
                <span className="min-w-0 flex-1 break-words text-sm">{name}</span>
                <Button type="button" size="icon-sm" variant="ghost" disabled={index === 0} aria-label={t(`${KEY}.up`, { name })} onClick={() => move(index, -1)}><ArrowUp aria-hidden /></Button>
                <Button type="button" size="icon-sm" variant="ghost" disabled={index === draft.processIds.length - 1} aria-label={t(`${KEY}.down`, { name })} onClick={() => move(index, 1)}><ArrowDown aria-hidden /></Button>
                <Button type="button" size="icon-sm" variant="ghost" aria-label={t(`${KEY}.remove`, { name })} onClick={() => set({ processIds: draft.processIds.filter(one => one !== id) })}><X aria-hidden /></Button>
              </li>;
            })}
          </ol>}
          {addable.length > 0
            ? <VocabularySelect value="" aria-label={t(`${KEY}.addProcess`)} placeholder={t(`${KEY}.addProcess`)}
                onChange={id => set({ processIds: [...draft.processIds, id] })}
                options={addable.map(process => ({ value: process.id, label: process.name, meaning: process.processArea || process.projectName || undefined }))} />
            : <p className="text-xs text-muted-foreground">{t(`${KEY}.allAdded`)}</p>}
          <p className="text-xs text-muted-foreground">{t(`${KEY}.processesHint`)}</p>
        </section>
        {macro && <Button type="button" variant="ghost" className="self-start text-destructive" onClick={() => setDeleting(true)}><Trash2 aria-hidden />{t(`${KEY}.delete`)}</Button>}
      </FormDialog>
      {macro && <ConfirmDialog open={deleting} onOpenChange={setDeleting} destructive
        title={t(`${KEY}.deleteTitle`, { name: macro.name })} description={t(`${KEY}.deleteDescription`)} confirmLabel={t(`${KEY}.delete`)}
        onConfirm={async () => {
          await remove.mutateAsync(macro.id);
          toast.success(t(`${KEY}.deleted`, { name: macro.name }));
          onClose();
        }} />}
    </>
  );
}
