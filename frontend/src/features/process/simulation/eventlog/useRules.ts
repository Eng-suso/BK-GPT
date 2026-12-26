import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { fetchCase, fetchCompliance, fetchDeclaredRules, fetchRuleCases, fetchRuleWords, interpretRule, saveRules, type Compliance, type RuleOutcome, type RulesInput } from "./rulesApi";

const FRESH = 5 * 60_000;
export const CASES_PER_PAGE = 20;

/** Ciò che dipende dalle scelte salvate con le regole. */
export const complianceKey = ["workspace", "event-log-compliance"] as const;

const keys = {
  // Le regole sono del processo: salvandole si ricontrolla ogni suo log.
  all: complianceKey,
  check: (eventLogId: string, mappedAt: string | null) => [...keys.all, eventLogId, mappedAt] as const,
  cases: (eventLogId: string, revision: number, ruleId: string, outcome: RuleOutcome, page: number) => [...keys.all, eventLogId, "cases", revision, ruleId, outcome, page] as const,
  words: (eventLogId: string, mappedAt: string | null) => ["workspace", "event-log-rule-words", eventLogId, mappedAt] as const,
  case: (eventLogId: string, mappedAt: string | null, caseId: string, objectType: string | null) => ["workspace", "event-log-case", eventLogId, mappedAt, objectType, caseId] as const,
  declared: (eventLogId: string, mappedAt: string | null) => ["workspace", "event-log-declared-rules", eventLogId, mappedAt] as const,
};

type LogRef = { id: string; process_id: string; mapped_at: string | null };

export function useCompliance(log: LogRef) {
  return useQuery({
    queryKey: keys.check(log.id, log.mapped_at),
    queryFn: () => fetchCompliance(log.id),
    staleTime: FRESH,
    retry: false,
  });
}

export function useRuleWords(log: LogRef) {
  return useQuery({ queryKey: keys.words(log.id, log.mapped_at), queryFn: () => fetchRuleWords(log.id), staleTime: Infinity, retry: false });
}

export function useRuleCases(log: LogRef, revision: number, ruleId: string, outcome: RuleOutcome, page: number) {
  return useQuery({
    queryKey: keys.cases(log.id, revision, ruleId, outcome, page),
    queryFn: () => fetchRuleCases(log.id, ruleId, outcome, page * CASES_PER_PAGE, CASES_PER_PAGE),
    placeholderData: keepPreviousData,
    staleTime: FRESH,
    retry: false,
  });
}

export function useOpenedCase(log: LogRef, caseId: string, objectType: string | null = null) {
  return useQuery({ queryKey: keys.case(log.id, log.mapped_at, caseId, objectType), queryFn: () => fetchCase(log.id, caseId, objectType), staleTime: Infinity, retry: false });
}

/** Le fonti cambiano da un'altra pagina: si richiedono a ogni apertura. */
export function useDeclaredRules(log: LogRef) {
  return useQuery({ queryKey: keys.declared(log.id, log.mapped_at), queryFn: () => fetchDeclaredRules(log.id), staleTime: 0, retry: false });
}

export function useInterpretRule(eventLogId: string) {
  return useMutation({ mutationFn: (sentence: string) => interpretRule(eventLogId, sentence) });
}

/** Tutto com'è salvato: chi cambia una scelta sola rimanda il resto uguale. */
export function unchanged(saved: Compliance): RulesInput {
  return { revision: saved.revision, closedBy: null, endings: null, rules: saved.rules.map(({ id, text, rule, sources }) => ({ id, text, rule, sources })) };
}

/** Finisce quando il controllo e' rifatto: a schermo non restano numeri di prima accanto a regole nuove. */
export function useSaveRules(log: LogRef) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: RulesInput) => saveRules(log.process_id, input),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.all }),
  });
}
