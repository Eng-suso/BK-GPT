import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { fetchDocumentCases, fetchDocuments, type DocumentChoices, type Finding } from "./documentsApi";
import { CASES_PER_PAGE } from "./useRules";

const FRESH = 5 * 60_000;
type LogRef = { id: string; mapped_at: string | null };

const keys = {
  all: (log: LogRef, choices: DocumentChoices) => ["workspace", "event-log-documents", log.id, log.mapped_at, choices] as const,
};

/** Ogni scelta e' una domanda nuova: intanto resta a schermo la risposta di prima, con le scelte a cui risponde. */
export function useDocuments(log: LogRef, choices: DocumentChoices) {
  return useQuery({
    queryKey: keys.all(log, choices),
    queryFn: async () => ({ ...(await fetchDocuments(log.id, choices)), asked: choices }),
    placeholderData: keepPreviousData,
    staleTime: FRESH,
    retry: false,
  });
}

export function useDocumentCases(log: LogRef, choices: DocumentChoices, pair: number, finding: Finding, page: number) {
  return useQuery({
    queryKey: [...keys.all(log, choices), "cases", pair, finding, page] as const,
    queryFn: () => fetchDocumentCases(log.id, choices, pair, finding, page * CASES_PER_PAGE, CASES_PER_PAGE),
    placeholderData: keepPreviousData,
    staleTime: FRESH,
    retry: false,
  });
}
