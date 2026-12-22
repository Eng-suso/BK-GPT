import { http, httpStream } from "@/lib/http";

import type { ApiChatAttachment, ApiChatScope, ChatTurnChoices } from "../../contracts/chat";
import type {
  BpmnReview,
  BpmnReviewVersion,
  ChatSession,
  ChatSessionHit,
} from "./types";
import { normalizeSession, type RawSession } from "./lib/normalizeSession";

/**
 * Backend seam for the chat feature. Components never call `fetch` — hooks build
 * TanStack Query queries/mutations on top of these functions. See
 * docs/frontend-stack.md.
 */

export const chatKeys = {
  all: ["chat"] as const,
  sessions: (scopeKey: string) => [...chatKeys.all, "sessions", scopeKey] as const,
  session: (threadId: string) => [...chatKeys.all, "session", threadId] as const,
  deletionRequest: (threadId: string) =>
    [...chatKeys.all, "deletion-request", threadId] as const,
  sessionSearch: (scopeKey: string, query: string) =>
    [...chatKeys.all, "session-search", scopeKey, query] as const,
  review: (bpmnModelId: string) => [...chatKeys.all, "review", bpmnModelId] as const,
  reviewVersions: (bpmnModelId: string) =>
    [...chatKeys.all, "review-versions", bpmnModelId] as const,
};

const SESSIONS_BASE = "/v1/consultant-chat/sessions";

export async function fetchChatSessions(scopeKey: string): Promise<ChatSession[]> {
  const params = new URLSearchParams({ scope_key: scopeKey });
  const data = await http<RawSession[]>(`${SESSIONS_BASE}?${params}`);
  return data.map(normalizeSession);
}

export async function fetchChatSession(threadId: string): Promise<ChatSession> {
  const data = await http<RawSession>(`${SESSIONS_BASE}/${threadId}`);
  return normalizeSession(data);
}

type RawSessionHit = RawSession & {
  snippet?: string;
  snippet_role?: string | null;
  match_count?: number;
};

/**
 * Searches the conversations of a scope by title and by what was said in them.
 *
 * @param scopeKey - The surface the search runs inside (process, project, consultant)
 * @param query - The words to look for; the caller decides when it is long enough to ask
 * @returns The matching conversations, newest first, each with the line that matched
 */
export async function searchChatSessions(
  scopeKey: string,
  query: string,
): Promise<ChatSessionHit[]> {
  const params = new URLSearchParams({ q: query, scope_key: scopeKey });
  const data = await http<RawSessionHit[]>(`${SESSIONS_BASE}/search?${params}`);
  return data.map((row) => ({
    ...normalizeSession(row),
    snippet: row.snippet ?? "",
    snippetRole: row.snippet_role === "assistant" ? "assistant" : row.snippet_role === "user" ? "user" : null,
    matchCount: row.match_count ?? 0,
  }));
}

export async function createChatSession(input: {
  modelName: string;
  scope: ApiChatScope;
}): Promise<ChatSession> {
  const data = await http<RawSession>(SESSIONS_BASE, {
    method: "POST",
    body: { model_name: input.modelName, scope: input.scope },
  });
  return normalizeSession(data);
}

export function deleteChatSession(threadId: string): Promise<void> {
  return http<void>(`${SESSIONS_BASE}/${threadId}`, {
    method: "DELETE",
  });
}

export function clearChatSessions(scopeKey: string): Promise<void> {
  const params = new URLSearchParams({ scope_key: scopeKey });
  return http<void>(`${SESSIONS_BASE}?${params}`, {
    method: "DELETE",
  });
}

/** What the agent proposes to delete. Only the person reading it can go ahead. */
export type DeletionRequest = {
  id: string;
  kind: "forget_memory" | "delete_evidence";
  items: string[];
};

export type DeletionOutcome = {
  status: "deleted" | "partial";
  deleted: number;
  total: number;
};

export async function fetchDeletionRequest(
  threadId: string,
): Promise<DeletionRequest | null> {
  const data = await http<{ request?: DeletionRequest | null } | null>(
    `${SESSIONS_BASE}/${threadId}/deletion-request`,
  );
  return data?.request ?? null;
}

export function confirmDeletionRequest(
  threadId: string,
  requestId: string,
): Promise<DeletionOutcome> {
  return http(
    `${SESSIONS_BASE}/${threadId}/deletion-request/${requestId}/confirm`,
    { method: "POST" },
  );
}

export function cancelDeletionRequest(
  threadId: string,
  requestId: string,
): Promise<void> {
  return http(
    `${SESSIONS_BASE}/${threadId}/deletion-request/${requestId}/cancel`,
    { method: "POST" },
  );
}

/**
 * Transcribes an audio file.
 *
 * @returns The trimmed transcription text, or an empty string when no text is provided.
 */
export async function transcribeAudio(file: File): Promise<string> {
  const formData = new FormData();
  formData.append("file", file);
  // No `language` field on purpose: the expected interview language is a
  // deployment setting (`openai_transcription_language`), not a UI constant.

  const data = await http<{ text?: string }>("/v1/audio/transcriptions", {
    method: "POST",
    body: formData,
  });
  return String(data.text || "").trim();
}

/**
 * Starts streaming a chat response for a thread.
 *
 * @param threadId - The thread receiving the message
 * @param input - The message, model, scope, turn choices, and optional attachments
 * @param signal - Aborts the request when the consultant stops the turn
 * @returns The response containing the NDJSON stream
 */
export function streamChatMessage(
  threadId: string,
  input: {
    message: string;
    modelName: string;
    scope: ApiChatScope;
    choices: ChatTurnChoices;
    attachments?: ApiChatAttachment[];
  },
  signal?: AbortSignal,
): Promise<Response> {
  return httpStream(`${SESSIONS_BASE}/${threadId}/messages/stream`, {
    method: "POST",
    signal,
    body: {
      message: input.message,
      model_name: input.modelName,
      scope: input.scope,
      posture: input.choices.posture,
      autonomy: input.choices.autonomy,
      reasoning_effort: input.choices.reasoning,
      attachments: input.attachments ?? [],
    },
  });
}

/**
 * Pending BPMN review for a canvas scope. The backend returns `200` with a
 * `null` body when nothing is waiting; a real failure (5xx / network) propagates
 * so the caller surfaces it instead of silently showing an empty state.
 */
export function fetchBpmnReview(
  bpmnModelId: string,
): Promise<BpmnReview | null> {
  return http<BpmnReview | null>(
    `/v1/workspace/bpmn-models/${bpmnModelId}/review`,
    { cache: "no-store" },
  );
}

/**
 * Approves the pending review for a BPMN model.
 *
 * @param bpmnModelId - The identifier of the BPMN model to approve
 */
export function approveBpmnReview(bpmnModelId: string): Promise<void> {
  return http<void>(
    `/v1/workspace/bpmn-models/${bpmnModelId}/review/approve`,
    { method: "POST" },
  );
}

/**
 * Retrieves the recorded review versions for a BPMN model in newest-first order.
 *
 * @param bpmnModelId - The BPMN model identifier
 * @returns The recorded review versions, ordered from newest to oldest
 */
export function fetchBpmnReviewVersions(
  bpmnModelId: string,
): Promise<BpmnReviewVersion[]> {
  return http<BpmnReviewVersion[]>(
    `/v1/workspace/bpmn-models/${bpmnModelId}/review/versions`,
    { cache: "no-store" },
  );
}

/**
 * Records an answer to an open BPMN review question.
 *
 * @param bpmnModelId - The BPMN model identifier
 * @param input - The question and its answer
 * @returns The updated BPMN review
 */
export function answerBpmnReviewQuestion(
  bpmnModelId: string,
  input: { question: string; answer: string },
): Promise<BpmnReview> {
  return http<BpmnReview>(
    `/v1/workspace/bpmn-models/${bpmnModelId}/review/answers`,
    { method: "POST", body: input },
  );
}

/**
 * Saves the BPMN brief for a model.
 *
 * @param bpmnModelId - The ID of the BPMN model
 * @param bpmnBrief - The BPMN brief to save
 * @returns The resulting BPMN review
 */
export function saveBpmnReview(
  bpmnModelId: string,
  bpmnBrief: string,
): Promise<BpmnReview> {
  return http<BpmnReview>(
    `/v1/workspace/bpmn-models/${bpmnModelId}/review`,
    {
      method: "PUT",
      body: { bpmn_brief: bpmnBrief },
    },
  );
}
