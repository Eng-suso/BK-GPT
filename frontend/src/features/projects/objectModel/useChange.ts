import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { httpErrorMessage } from "@/lib/http";
import { useDecide, useForget, type Decision } from "./api";

export type Change = { decide: (decision: Decision) => void; forget: (decisionId: string) => void; pending: boolean };

/** Le modifiche al modello: un errore si vede sempre, anche quello di un collega arrivato prima. */
export function useChange(projectId: string): Change {
  const { t } = useTranslation("projects");
  const decide = useDecide(projectId);
  const forget = useForget(projectId);
  const onError = (error: Error) => void toast.error(httpErrorMessage(error, t("objectModel.saveFailed")));
  return {
    decide: (decision) => decide.mutate(decision, { onError }),
    forget: (decisionId) => forget.mutate(decisionId, { onError }),
    pending: decide.isPending || forget.isPending,
  };
}
