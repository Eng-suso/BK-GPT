import React from "react";
import { useTranslation } from "react-i18next";

import { InlineNotice } from "@/components/feedback";
import { HttpError, httpErrorMessage } from "@/lib/http";
import { Button } from "@/ui/button";

/** Una scelta non salvata; se intanto l'ha cambiata un altro consulente, si ricarica la sua. */
export function SaveFailed({ save, onReload }: { save: { isError: boolean; error: unknown; reset: () => void }; onReload: () => void }): React.JSX.Element | null {
  const { t } = useTranslation("process");
  if (!save.isError) return null;
  const title = t("simulation.eventLog.performance.saveFailed");
  return (
    <InlineNotice tone="error" title={title}
      action={save.error instanceof HttpError && save.error.status === 409
        ? <Button size="sm" variant="outline" onClick={() => { save.reset(); onReload(); }}>{t("simulation.eventLog.rules.reload")}</Button>
        : undefined}>
      {httpErrorMessage(save.error, title)}
    </InlineNotice>
  );
}
