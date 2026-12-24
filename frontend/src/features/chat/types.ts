export type MessageRole = "user" | "assistant" | "system" | "error";

export type AgentActivityStatus = "running" | "completed";

/** Un passo di lavoro come lo vede il consulente: fase, non nodo. */
export interface AgentActivity {
  key: string;
  /** Identificativo stabile della fase (`recalling`, `reading_sources`, ...). */
  phase?: string;
  label: string;
  /** Il nome di dominio su cui la fase sta lavorando, quando esiste. */
  detail?: string;
  status: AgentActivityStatus;
  icon?: string;
  startedAtMs: number;
  endedAtMs?: number;
}

export type AgentPlanStepStatus = "pending" | "in_progress" | "done" | "blocked";

/** Un passo del piano del compito, come l'agente lo ha scritto con `plan_update`. */
export interface AgentPlanStep {
  title: string;
  status: AgentPlanStepStatus;
  /** Per un passo bloccato: perche'. */
  note?: string;
}

/** Un allegato com'e' partito con un messaggio: quanto basta per mostrarlo. */
export interface MessageAttachment {
  kind: string;
  id: string;
  label: string;
}

export interface ChatMessage {
  id?: number | string;
  role: MessageRole;
  content: string;
  /** I file e gli oggetti partiti con il messaggio: restano a vista nella conversazione. */
  attachments?: MessageAttachment[];
  createdAt?: string;
  activity?: AgentActivity[];
  /** Il piano del compito, l'ultimo che l'agente ha scritto in questo turno. */
  plan?: AgentPlanStep[];
  /** Il consulente ha fermato il turno: la risposta e' quello che era arrivato. */
  stoppedByUser?: boolean;
  /** Messaggio scritto durante un turno in corso, non ancora inviato. */
  pending?: boolean;
}

export type ChatStatus = "idle" | "sending" | "streaming" | "error";

export interface ChatSession {
  threadId: string;
  title: string;
  modelName?: string | null;
  createdAt?: string;
  updatedAt?: string;
  messageCount?: number;
  messages: ChatMessage[];
}

/** Una conversazione trovata cercando, con il perche' e' stata trovata. */
export interface ChatSessionHit extends ChatSession {
  /** Il pezzo di messaggio intorno alla parola cercata; vuoto se ha corrisposto il titolo. */
  snippet: string;
  /** Chi aveva scritto quel messaggio. */
  snippetRole: "user" | "assistant" | null;
  /** Quanti messaggi corrispondono nella conversazione. */
  matchCount: number;
}

export interface PromptSuggestion {
  icon: string;
  title: string;
  description: string;
  prompt: string;
}

export type ProcessUnderstandingSummary = {
  actors?: Array<{ id: string; label: string; kind: string }>;
  decisions?: Array<{ id: string; label: string; outcomes?: string[] }>;
  exceptions?: Array<{
    id: string;
    label: string;
    handling?: string | null;
    is_defined?: boolean;
  }>;
  data_objects?: Array<{ id: string; label: string; kind: string }>;
  handoffs?: Array<{
    id: string;
    from_actor_id?: string | null;
    to_actor_id?: string | null;
    artifact?: string | null;
    trigger?: string | null;
  }>;
  alternative_paths?: Array<{ id: string; label: string; is_confirmed?: boolean }>;
  unknowns?: Array<{ question: string; severity: string }>;
};

export type ReviewQualityIssue = {
  id: string;
  message: string;
  category?: string;
  recommendation?: string | null;
};

export type ProcessQualityReportSummary = {
  overall_score?: number;
  approval_recommendation?: string;
  dimension_scores?: Array<{
    dimension: string;
    score: number;
    findings?: string[];
    blocking?: boolean;
  }>;
  blocking_issues?: ReviewQualityIssue[];
  warnings?: ReviewQualityIssue[];
  improvement_actions?: Array<{
    id: string;
    target_field: string;
    action: string;
    priority?: string;
  }>;
};

export type BpmnSemanticModelSummary = {
  lanes?: Array<{ id: string; name: string; flowNodeRefs?: string[] }>;
  flowNodes?: Array<{
    id: string;
    type: string;
    name: string;
    laneId?: string | null;
  }>;
  sequenceFlows?: Array<{
    id: string;
    sourceRef: string;
    targetRef: string;
    name?: string | null;
  }>;
  model_warnings?: string[];
};

/** One alternative the agent proposed for an open question. */
export type ReviewOption = {
  label: string;
  implication?: string;
};

/** A gap in the plan the consultant can close, rather than only read. */
export type ReviewOpenQuestion = {
  question_id: string;
  question: string;
  affects?: string;
  severity?: string;
  /** La lacuna dell'evidenza da cui la domanda nasce: chi ha detto cosa, e cosa resta scoperto. */
  grounded_in?: string;
  options?: ReviewOption[];
  answer?: string | null;
  answered_at?: string | null;
};

export type ReviewAnswer = {
  question_id: string;
  question: string;
  answer: string;
  answered_at: string;
};

export type BpmnReview = {
  bpmn_model_id: string;
  process_id: string;
  version?: number;
  source_text: string;
  process_understanding?: ProcessUnderstandingSummary;
  bpmn_semantic_model?: BpmnSemanticModelSummary;
  quality_report?: ProcessQualityReportSummary;
  bpmn_brief: string;
  readiness_score: number;
  missing_information: string[];
  open_questions?: ReviewOpenQuestion[];
  answers?: ReviewAnswer[];
  status?: string;
  created_at: string;
  updated_at: string;
};

/** One recorded state of a review, with why it was written. */
export type BpmnReviewVersion = BpmnReview & {
  version: number;
  status: string;
  change_summary: string;
  source: string;
};
