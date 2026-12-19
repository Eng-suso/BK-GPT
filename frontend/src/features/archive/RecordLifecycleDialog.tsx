import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { AlertTriangle } from "lucide-react";

import { Field, FormDialog } from "@/components/form";
import { Checkbox } from "@/ui/checkbox";
import { Textarea } from "@/ui/textarea";
import { httpErrorMessage } from "@/lib/http";
import {
  useRecordLifecycleMutation,
  useRecordsImpact,
  type LifecycleAction,
  type RecordKind,
} from "./api";
import type { ArchiveImpact } from "@/contracts/workspace";

export type { LifecycleAction };

export type LifecycleTarget = {
  kind: RecordKind;
  id: string;
  name: string;
};

type RecordLifecycleDialogProps = {
  /** Record dello stesso tipo. Vuoto tiene il dialog chiuso. */
  targets: LifecycleTarget[];
  action: LifecycleAction;
  onOpenChange: (open: boolean) => void;
  /** Gli id andati a buon fine, anche quando qualcun altro non e' riuscito. */
  onDone?: (doneIds: string[]) => void;
};

/** Quanti nomi elencare prima di riassumere il resto in "e altri N". */
const NAMES_SHOWN = 5;

/**
 * Chiudere, riaprire o eliminare uno o piu' record del workspace.
 *
 * Le tre operazioni condividono un dialog perche' condividono la domanda a cui
 * il consulente deve rispondere — cosa succede ai record collegati — ma non il
 * peso: archiviare chiede un motivo facoltativo, eliminare chiede di spuntare
 * "non si torna indietro". In entrambi i casi l'impatto e' contato dal backend
 * e sommato su tutti i record scelti: un "sei sicuro?" senza numeri non e' una
 * conferma informata. Uno o dieci record, il gesto e' lo stesso.
 */
export function RecordLifecycleDialog(
  props: RecordLifecycleDialogProps,
): React.JSX.Element | null {
  // Chiuso, il corpo si smonta: chi lo riapre riparte senza spunta ne' motivo.
  // Un riprova dopo un errore parziale invece rimanda tutti i record: eliminare
  // e archiviare sono idempotenti, quelli gia' fatti restano fatti.
  if (props.targets.length === 0) return null;
  return <LifecycleDialogBody {...props} />;
}

function LifecycleDialogBody({
  targets,
  action,
  onOpenChange,
  onDone,
}: RecordLifecycleDialogProps): React.JSX.Element {
  const { t } = useTranslation("common");
  const [reason, setReason] = useState("");
  const [understood, setUnderstood] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const kind = targets[0].kind;
  const impact = useRecordsImpact(
    kind,
    action === "restore" ? [] : targets.map((target) => target.id),
  );
  const lifecycle = useRecordLifecycleMutation();

  const single = targets.length === 1 ? targets[0] : null;
  const count = targets.length;
  const kindLabel = single
    ? t(`lifecycle.kind.${kind}`)
    : t(`lifecycle.kindMany.${kind}`);

  const submit = () => {
    setError(null);
    if (action === "delete" && !understood) {
      setError(t("lifecycle.delete.mustConfirm"));
      return;
    }
    lifecycle.mutate(
      { action, kind, ids: targets.map((target) => target.id), reason },
      {
        onSuccess: ({ done, failed }) => {
          if (done.length > 0) onDone?.(done);
          if (failed.length === 0) {
            toast.success(
              single
                ? t(`lifecycle.toast.${action}`, { name: single.name })
                : t(`lifecycle.toast.${action}Many`, { count, kind: kindLabel }),
            );
            onOpenChange(false);
            return;
          }
          const names = new Map(targets.map((target) => [target.id, target.name]));
          const details = failed
            .map(
              (item) =>
                `${names.get(item.id) ?? item.id}: ${httpErrorMessage(item.cause, t("lifecycle.error"))}`,
            )
            .join("; ");
          setError(t("lifecycle.partial", { failed: failed.length, total: count, details }));
        },
        onError: (cause) => setError(httpErrorMessage(cause, t("lifecycle.error"))),
      },
    );
  };

  return (
    <FormDialog
      open
      onOpenChange={onOpenChange}
      title={
        single
          ? t(`lifecycle.${action}.title`, { kind: kindLabel })
          : t(`lifecycle.${action}.titleMany`, { count, kind: kindLabel })
      }
      description={
        single
          ? t(`lifecycle.${action}.description`, { name: single.name })
          : t(`lifecycle.${action}.descriptionMany`)
      }
      submitLabel={t(`lifecycle.${action}.submit`)}
      isSubmitting={lifecycle.isPending}
      submitDisabled={action === "delete" && (!understood || impact.isLoading)}
      submitVariant={action === "delete" ? "destructive" : "default"}
      error={error}
      onSubmit={submit}
    >
      {single ? null : <SelectedNames targets={targets} />}

      {action !== "restore" ? (
        <ImpactSummary
          impact={impact.impact}
          isLoading={impact.isLoading}
          isError={impact.isError}
          destructive={action === "delete"}
        />
      ) : null}

      {action === "archive" ? (
        <Field label={t("lifecycle.archive.reason")} hint={t("lifecycle.archive.reasonHint")}>
          {(props) => (
            <Textarea
              {...props}
              rows={3}
              value={reason}
              placeholder={t("lifecycle.archive.reasonPlaceholder")}
              onChange={(event) => setReason(event.target.value)}
            />
          )}
        </Field>
      ) : null}

      {action === "delete" ? (
        <label className="flex cursor-pointer items-start gap-2 text-body-sm text-foreground">
          <Checkbox
            checked={understood}
            onCheckedChange={(checked) => setUnderstood(checked === true)}
            className="mt-0.5"
          />
          <span>{t("lifecycle.delete.understand")}</span>
        </label>
      ) : null}
    </FormDialog>
  );
}

/** I nomi scelti, perche' il consulente veda cosa sta per toccare. */
function SelectedNames({ targets }: { targets: LifecycleTarget[] }): React.JSX.Element {
  const { t } = useTranslation("common");
  const hidden = targets.length - NAMES_SHOWN;
  return (
    <ul className="flex flex-col gap-0.5 text-body-sm text-foreground">
      {targets.slice(0, NAMES_SHOWN).map((target) => (
        <li key={target.id} className="truncate">
          {target.name}
        </li>
      ))}
      {hidden > 0 ? (
        <li className="text-xs text-muted-foreground">
          {t("lifecycle.andOthers", { count: hidden })}
        </li>
      ) : null}
    </ul>
  );
}

/** I record collegati, contati dal backend. */
function ImpactSummary({
  impact,
  isLoading,
  isError,
  destructive,
}: {
  impact: ArchiveImpact | undefined;
  isLoading: boolean;
  isError: boolean;
  destructive: boolean;
}): React.JSX.Element {
  const { t } = useTranslation("common");

  if (isLoading) {
    return <p className="text-xs text-muted-foreground">{t("state.loading")}</p>;
  }

  const rows: { label: string; value: number }[] = impact
    ? [
        { label: t("lifecycle.impact.projects"), value: impact.projects },
        { label: t("lifecycle.impact.processes"), value: impact.processes },
        { label: t("lifecycle.impact.sources"), value: impact.sources },
        { label: t("lifecycle.impact.decisions"), value: impact.decisions },
      ].filter((row) => row.value > 0)
    : [];

  return (
    <section
      className="flex flex-col gap-2 rounded-lg border border-border bg-muted/40 p-3"
      aria-label={t("lifecycle.impact.title")}
    >
      <p className="text-micro font-semibold uppercase tracking-[0.04em] text-muted-foreground">
        {t("lifecycle.impact.title")}
      </p>
      {isError ? (
        <p className="text-xs text-[var(--color-status-warning)]">
          {t("lifecycle.impact.unavailable")}
        </p>
      ) : null}
      {rows.length === 0 ? (
        isError ? null : (
          <p className="text-xs text-muted-foreground">{t("lifecycle.impact.none")}</p>
        )
      ) : (
        <ul className="flex flex-col gap-1 text-xs text-foreground">
          {rows.map((row) => (
            <li key={row.label} className="flex items-center justify-between gap-3">
              <span>{row.label}</span>
              <span className="tabular-nums font-semibold">{row.value}</span>
            </li>
          ))}
        </ul>
      )}
      {destructive ? (
        <p className="flex items-start gap-1.5 text-xs text-[var(--color-status-danger)]">
          <AlertTriangle className="mt-0.5 size-3.5 flex-none" aria-hidden="true" />
          {t("lifecycle.delete.warning")}
        </p>
      ) : null}
    </section>
  );
}
