import { useState } from "react";
import { FileText, Pencil, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Field, FormDialog, VocabularySelect } from "@/components/form";
import { useLang } from "@/features/process/simulation/eventlog/useLang";
import { formatDuration } from "@/features/process/simulation/simulationResults";
import type { ProjectProcess } from "@/contracts/workspace";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Input } from "@/ui/input";
import { Textarea } from "@/ui/textarea";
import {
  CONTENT_LIMITS, WAIT_UNITS, draftOf, readDraft, useSaveHandoffContent,
  type DraftProblem, type HandoffContent, type HandoffContentDraft, type WaitUnit,
} from "../handoffContents";

const KEY = "passages.content";
const FIELD_OF: Record<DraftProblem, keyof HandoffContentDraft> = {
  whatRequired: "what", waitInvalid: "wait", waitTooLong: "wait", incompleteInvalid: "incomplete",
};

type PassageContentProps = { clientId: string; from: ProjectProcess; to: ProjectProcess; content: HandoffContent | undefined };

/** Che cosa passa fra i due processi, sotto la freccia: si legge qui e si scrive in una finestra. */
export function PassageContent({ clientId, from, to, content }: PassageContentProps): React.JSX.Element {
  const { t } = useTranslation("projects");
  const lang = useLang();
  const [editing, setEditing] = useState(false);
  const pair = t("passages.pair", { from: from.name, to: to.name });
  const facts = content ? [
    [t(`${KEY}.channel`), content.channel],
    [t(`${KEY}.wait`), content.wait_minutes === null ? "" : content.wait_minutes === 0 ? t(`${KEY}.noWait`) : formatDuration(content.wait_minutes * 60, lang)],
    [t(`${KEY}.incomplete`), content.incomplete_percent === null ? "" : t(`${KEY}.incompleteValue`, { value: content.incomplete_percent })],
    [t(`${KEY}.note`), content.note],
  ].filter(([, value]) => value) : [];
  return (
    <>
      {content ? (
        <div className="passage-content grid gap-2 rounded-md bg-muted/40 p-3">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="text-xs text-muted-foreground">{t(`${KEY}.what`)}</p>
              <p className="text-sm break-words whitespace-pre-line">{content.what}</p>
            </div>
            <Button size="sm" variant="ghost" aria-label={`${t(`${KEY}.edit`)}: ${pair}`} onClick={() => setEditing(true)}><Pencil aria-hidden />{t(`${KEY}.edit`)}</Button>
          </div>
          {facts.length > 0 && <dl className="flex flex-wrap gap-x-6 gap-y-2 text-xs">
            {facts.map(([label, value]) => (
              <div key={label} className="min-w-0"><dt className="text-muted-foreground">{label}</dt><dd className="font-medium break-words whitespace-pre-line">{value}</dd></div>
            ))}
          </dl>}
        </div>
      ) : (
        <Button size="sm" variant="ghost" className="justify-self-start" aria-label={`${t(`${KEY}.add`)}: ${pair}`} onClick={() => setEditing(true)}><FileText aria-hidden />{t(`${KEY}.add`)}</Button>
      )}
      {editing && <PassageContentDialog clientId={clientId} from={from} to={to} content={content} onClose={() => setEditing(false)} />}
    </>
  );
}

function PassageContentDialog({ clientId, from, to, content, onClose }: PassageContentProps & { onClose: () => void }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const [draft, setDraft] = useState(() => draftOf(content));
  const [problem, setProblem] = useState<DraftProblem | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const save = useSaveHandoffContent(clientId, from.id, to.id);
  const set = (change: Partial<HandoffContentDraft>) => {
    setProblem(null);
    setFailure(null);
    setDraft(before => ({ ...before, ...change }));
  };
  const invalid = (field: keyof HandoffContentDraft) => (problem && FIELD_OF[problem] === field) || undefined;
  const store = async (input: Parameters<typeof save.mutateAsync>[0]) => {
    setFailure(null);
    try {
      await save.mutateAsync(input);
      toast.success(t(input ? `${KEY}.saved` : `${KEY}.removed`));
      onClose();
    } catch (cause) {
      setFailure(httpErrorMessage(cause, t(`${KEY}.saveFailed`)));
    }
  };
  const submit = async () => {
    const read = readDraft(draft);
    if ("problem" in read) return setProblem(read.problem);
    await store(read.input);
  };
  return (
    <FormDialog open onOpenChange={open => { if (!open) onClose(); }} title={t(`${KEY}.title`)}
      description={t("passages.pair", { from: from.name, to: to.name })} submitLabel={t("form.save")}
      isSubmitting={save.isPending} error={problem ? t(`${KEY}.problem.${problem}`) : failure} onSubmit={submit}>
      <Field label={t(`${KEY}.what`)} hint={t(`${KEY}.whatHint`)} required>
        {props => <Textarea {...props} autoFocus aria-invalid={invalid("what")} value={draft.what} maxLength={CONTENT_LIMITS.what} placeholder={t(`${KEY}.whatPlaceholder`)} onChange={event => set({ what: event.target.value })} />}
      </Field>
      <Field label={t(`${KEY}.channel`)}>
        {props => <Input {...props} value={draft.channel} maxLength={CONTENT_LIMITS.channel} placeholder={t(`${KEY}.channelPlaceholder`)} onChange={event => set({ channel: event.target.value })} />}
      </Field>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label={t(`${KEY}.wait`)} hint={t(`${KEY}.waitHint`)}>
          {props => <div className="flex gap-2">
            <Input {...props} inputMode="decimal" className="min-w-0 flex-1" aria-invalid={invalid("wait")} value={draft.wait} maxLength={12} placeholder="4" onChange={event => set({ wait: event.target.value })} />
            <VocabularySelect className="w-28 shrink-0" aria-label={t(`${KEY}.waitUnit`)} value={draft.unit} onChange={unit => set({ unit: unit as WaitUnit })}
              options={Object.keys(WAIT_UNITS).map(unit => ({ value: unit, label: t(`${KEY}.unit.${unit}`) }))} />
          </div>}
        </Field>
        <Field label={t(`${KEY}.incomplete`)} hint={t(`${KEY}.incompleteHint`)}>
          {props => <Input {...props} inputMode="numeric" aria-invalid={invalid("incomplete")} value={draft.incomplete} maxLength={5} placeholder="20" onChange={event => set({ incomplete: event.target.value })} />}
        </Field>
      </div>
      <Field label={t(`${KEY}.note`)}>
        {props => <Textarea {...props} value={draft.note} maxLength={CONTENT_LIMITS.note} placeholder={t(`${KEY}.notePlaceholder`)} onChange={event => set({ note: event.target.value })} />}
      </Field>
      {content && <Button type="button" variant="ghost" className="self-start text-destructive" disabled={save.isPending} onClick={() => void store(null)}><Trash2 aria-hidden />{t(`${KEY}.remove`)}</Button>}
    </FormDialog>
  );
}
