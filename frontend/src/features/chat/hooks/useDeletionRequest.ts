import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { HttpError } from "@/lib/http";
import { notifyWorkspaceChanged } from "@/lib/workspaceEvents";

import {
  cancelDeletionRequest,
  chatKeys,
  confirmDeletionRequest,
  fetchDeletionRequest,
  type DeletionRequest,
} from "../api";

export type UseDeletionRequest = {
  request: DeletionRequest | null;
  /** Non si sa se ci sia una richiesta: dirlo, invece di non mostrare niente. */
  isUnreadable: boolean;
  isAnswering: boolean;
  answer: (confirm: boolean) => void;
  reload: () => void;
};

/**
 * La cancellazione che l'agente ha proposto in questa conversazione, se c'e'.
 *
 * Si rilegge a ogni fine turno, anche fermato a meta': la proposta sta nel
 * backend, non nella risposta. La conferma manda l'id dell'elenco mostrato, e se
 * intanto e' cambiato il backend rifiuta.
 */
export function useDeletionRequest(
  threadId: string | null,
  isBusy: boolean,
  onToast: (message: string) => void,
): UseDeletionRequest {
  const { t } = useTranslation("chat");
  const queryClient = useQueryClient();
  const queryKey = chatKeys.deletionRequest(threadId ?? "none");
  const query = useQuery({
    queryKey,
    queryFn: () => fetchDeletionRequest(threadId as string),
    enabled: Boolean(threadId) && !isBusy,
    staleTime: 0,
  });
  const request = query.data ?? null;

  const mutation = useMutation({
    mutationFn: async ({ thread, id, confirm }: { thread: string; id: string; confirm: boolean }) => {
      if (confirm) return confirmDeletionRequest(thread, id);
      await cancelDeletionRequest(thread, id);
      return null;
    },
    onSuccess: (outcome, { thread }) => {
      queryClient.setQueryData(chatKeys.deletionRequest(thread), null);
      if (!outcome) return onToast(t("deletion.kept"));
      notifyWorkspaceChanged();
      onToast(
        outcome.status === "deleted"
          ? t("deletion.done", { count: outcome.deleted })
          : t("deletion.partial", { deleted: outcome.deleted, total: outcome.total }),
      );
    },
    onError: (error, { thread }) => {
      const changed = error instanceof HttpError && error.status === 409;
      onToast(t(changed ? "deletion.changed" : "deletion.failed"));
      void queryClient.invalidateQueries({ queryKey: chatKeys.deletionRequest(thread) });
    },
  });

  return {
    request,
    isUnreadable: query.isError,
    isAnswering: mutation.isPending,
    answer: (confirm) => {
      if (threadId && request) mutation.mutate({ thread: threadId, id: request.id, confirm });
    },
    reload: () => void query.refetch(),
  };
}
