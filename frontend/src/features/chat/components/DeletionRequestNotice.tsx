import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { Button } from "@/ui/button";

import type { UseDeletionRequest } from "../hooks/useDeletionRequest";

/**
 * Quello che l'agente propone di eliminare, con la decisione in mano a chi legge.
 *
 * L'agente non puo' eliminare: mostra l'elenco e si ferma qui (SEC-15).
 */
export function DeletionRequestNotice({ deletion }: { deletion: UseDeletionRequest }) {
  const { t } = useTranslation("chat");
  const { request, isUnreadable, isAnswering, answer, reload } = deletion;

  if (isUnreadable) {
    return (
      <InlineNotice
        className="chat-service-notice"
        tone="warning"
        title={t("deletion.unreadable")}
        action={
          <Button type="button" size="sm" variant="outline" onClick={reload}>
            {t("actions.retry")}
          </Button>
        }
      />
    );
  }
  if (!request) return null;

  return (
    <InlineNotice
      className="mx-auto w-full max-w-(--chat-measure)"
      tone="warning"
      title={t(`deletion.${request.kind}`, { count: request.items.length })}
      action={
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={isAnswering}
            onClick={() => answer(false)}
          >
            {t("deletion.keep")}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="destructive"
            disabled={isAnswering}
            onClick={() => answer(true)}
          >
            {t(isAnswering ? "deletion.working" : "deletion.confirm")}
          </Button>
        </div>
      }
    >
      <ul className="max-h-20 list-disc overflow-y-auto ps-4 text-foreground">
        {request.items.map((item, index) => (
          <li key={`${index}-${item}`}>{item}</li>
        ))}
      </ul>
      <p className="mt-1">{t(`deletion.gone_${request.kind}`)}</p>
    </InlineNotice>
  );
}
