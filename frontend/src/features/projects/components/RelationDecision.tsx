import { useId, useState } from "react";
import { CircleCheck, Pencil, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Field, FormDialog } from "@/components/form";
import { RELATION_NOTE_MAX, type ClaimRelation, type RelationHolds } from "@/contracts/workspace";
import { httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";
import { Textarea } from "@/ui/textarea";
import { useDecideRelation } from "../api";

const KEY = "detail.sources.relations.decision";
const CHOICES: readonly RelationHolds[] = ["claim", "other", "both"];

/** Quale delle due versioni vale: si legge sotto la divergenza, si sceglie e si cambia in una finestra. */
export function RelationDecision({ relation }: { relation: ClaimRelation }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const [editing, setEditing] = useState(false);
  const { decision } = relation;
  return (
    <>
      {decision ? (
        <div className="flex items-start justify-between gap-2 rounded-md bg-muted/40 p-3">
          <div className="min-w-0">
            <p className="flex items-center gap-1 text-micro font-medium text-[var(--color-status-success)]">
              <CircleCheck className="size-3 shrink-0" aria-hidden />{t(`${KEY}.title`)}
            </p>
            <p className="text-body-sm break-words text-foreground">{t(`${KEY}.chosen.${decision.holds}`, { source: relation.other.sourceName })}</p>
            {decision.note && <p className="text-micro break-words whitespace-pre-line text-muted-foreground">{decision.note}</p>}
          </div>
          <Button size="sm" variant="ghost" aria-label={`${t(`${KEY}.edit`)}: ${relation.claim.statement}`} onClick={() => setEditing(true)}><Pencil aria-hidden />{t(`${KEY}.edit`)}</Button>
        </div>
      ) : (
        <Button size="sm" variant="outline" className="self-start" aria-label={`${t(`${KEY}.add`)}: ${relation.claim.statement}`} onClick={() => setEditing(true)}><CircleCheck aria-hidden />{t(`${KEY}.add`)}</Button>
      )}
      {editing && <DecisionDialog relation={relation} onClose={() => setEditing(false)} />}
    </>
  );
}

function DecisionDialog({ relation, onClose }: { relation: ClaimRelation; onClose: () => void }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const name = useId();
  const [holds, setHolds] = useState<RelationHolds | null>(relation.decision?.holds ?? null);
  const [note, setNote] = useState(relation.decision?.note ?? "");
  const [failure, setFailure] = useState<string | null>(null);
  const decide = useDecideRelation(relation);
  const store = async (choice: { holds: RelationHolds; note: string } | null) => {
    setFailure(null);
    try {
      await decide.mutateAsync(choice);
      toast.success(t(choice ? `${KEY}.saved` : `${KEY}.removed`));
      onClose();
    } catch (cause) {
      setFailure(httpErrorMessage(cause, t(`${KEY}.saveFailed`)));
    }
  };
  const detail: Record<RelationHolds, string> = {
    claim: relation.claim.statement, other: relation.other.statement, both: t(`${KEY}.bothHint`),
  };
  return (
    <FormDialog open onOpenChange={open => { if (!open) onClose(); }} title={t(`${KEY}.title`)} description={t(`${KEY}.description`)}
      submitLabel={t("form.save")} isSubmitting={decide.isPending} error={failure}
      onSubmit={() => holds ? store({ holds, note: note.trim() }) : setFailure(t(`${KEY}.required`))}>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1.5 text-xs font-medium text-foreground">{t(`${KEY}.choice`)}</legend>
        {CHOICES.map(choice => (
          <label key={choice} className="flex cursor-pointer items-start gap-3 rounded-md border border-border p-3 has-checked:border-primary has-checked:bg-muted/40 has-focus-visible:outline-2 has-focus-visible:outline-ring">
            <input type="radio" name={name} value={choice} checked={holds === choice} className="mt-1 shrink-0 accent-[var(--primary)]"
              onChange={() => { setFailure(null); setHolds(choice); }} />
            <span className="min-w-0">
              <span className="block text-sm font-medium break-words">{t(`${KEY}.chosen.${choice}`, { source: relation.other.sourceName })}</span>
              <span className="block text-xs break-words text-muted-foreground">{detail[choice]}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <Field label={t(`${KEY}.note`)}>
        {props => <Textarea {...props} value={note} maxLength={RELATION_NOTE_MAX} placeholder={t(`${KEY}.notePlaceholder`)} onChange={event => { setFailure(null); setNote(event.target.value); }} />}
      </Field>
      {relation.decision && <Button type="button" variant="ghost" className="self-start text-destructive" disabled={decide.isPending} onClick={() => void store(null)}><Trash2 aria-hidden />{t(`${KEY}.remove`)}</Button>}
    </FormDialog>
  );
}
