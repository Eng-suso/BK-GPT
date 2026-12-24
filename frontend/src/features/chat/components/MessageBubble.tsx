import React from "react";
import {
  BrainCircuit,
  Check,
  CheckCircle2,
  ChevronDown,
  Circle,
  CircleDot,
  CircleHelp,
  Copy,
  DraftingCompass,
  FileSpreadsheet,
  FileText,
  FolderOpen,
  GitBranch,
  GitCompare,
  Hammer,
  History,
  LoaderCircle,
  Map,
  Paperclip,
  PenLine,
  PencilRuler,
  Presentation,
  Quote,
  RefreshCw,
  Route,
  Search,
  SearchCheck,
  Sparkles,
  TriangleAlert,
  Workflow,
  Wrench,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button } from "@/ui/button";
import { Surface } from "@/ui/surface";
import { cn } from "@/lib/utils";
import type { AgentActivity, AgentPlanStep, ChatMessage } from "../types";
import { activityDurationMs, formatElapsed } from "../lib/agentActivity";
import { renderMarkdown } from "../lib/markdown";
import { copyableText, splitChatContent } from "../lib/visualSegments";
import { ChatVisual } from "./visuals/ChatVisual";

interface MessageBubbleProps {
  message: ChatMessage;
  /** True for the last message in the list — gates the retry action. */
  isLast?: boolean;
  /**
   * The answer is still arriving. Once it is not, an unclosed visual block
   * (stopped turn, cut-off answer) is judged as it is instead of waiting.
   */
  isStreaming?: boolean;
  onRetry?: () => void;
}

function formatClock(iso: string | undefined, locale: string): string {
  if (!iso) return "";
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "";
  return new Intl.DateTimeFormat(locale, {
    hour: "2-digit",
    minute: "2-digit",
  }).format(ms);
}

const META_LABEL_CLASS =
  "text-xs font-medium text-muted-foreground";

function ActivityIcon({ icon, running }: { icon?: string; running: boolean }) {
  const className = cn("size-3.5 flex-none", running ? "text-primary" : "text-muted-foreground");
  switch (icon) {
    case "layout":
      return <Map className={className} aria-hidden="true" />;
    case "route":
      return <Route className={className} aria-hidden="true" />;
    case "edit":
      return <Wrench className={className} aria-hidden="true" />;
    case "build":
      return <Hammer className={className} aria-hidden="true" />;
    case "compass":
      return <DraftingCompass className={className} aria-hidden="true" />;
    case "draw":
      return <PencilRuler className={className} aria-hidden="true" />;
    case "check":
      return <SearchCheck className={className} aria-hidden="true" />;
    case "help":
      return <CircleHelp className={className} aria-hidden="true" />;
    case "recall":
      return <History className={className} aria-hidden="true" />;
    case "folder":
      return <FolderOpen className={className} aria-hidden="true" />;
    case "document":
      return <FileText className={className} aria-hidden="true" />;
    case "search":
      return <Search className={className} aria-hidden="true" />;
    case "extract":
      return <Sparkles className={className} aria-hidden="true" />;
    case "compare":
      return <GitCompare className={className} aria-hidden="true" />;
    case "pen":
      return <PenLine className={className} aria-hidden="true" />;
    default:
      return <BrainCircuit className={className} aria-hidden="true" />;
  }
}

/**
 * La traccia di lavoro che il consulente puo' leggere.
 *
 * Una riga per fase, con quanto e' durata. Il passo in corso ha un cronometro
 * che scorre: e' l'informazione che mancava quando l'agente restava zitto per
 * venti secondi dentro una ricerca in memoria.
 */
function ActivityDisclosure({
  activity,
  label,
  hasBody,
}: {
  activity: AgentActivity[];
  label: string;
  hasBody: boolean;
}): React.JSX.Element {
  const panelId = React.useId();
  const running = activity.some((item) => item.status === "running");
  const [now, setNow] = React.useState(() => Date.now());
  React.useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [running]);
  const startedAt = Math.min(...activity.map((item) => item.startedAtMs));
  const endedAt = running
    ? now
    : Math.max(...activity.map((item) => item.endedAtMs ?? item.startedAtMs));
  const totalElapsed = formatElapsed(Math.max(0, endedAt - startedAt));
  const [choice, setChoice] = React.useState<{ hasBody: boolean; open: boolean } | null>(null);
  if (choice && choice.hasBody !== hasBody) {
    setChoice(null);
  }
  // A manual choice belongs to this phase. The first response text starts a
  // new phase, collapsing once without fighting subsequent manual toggles.
  const open = choice?.hasBody === hasBody ? choice.open : !hasBody;

  return (
    <div className="mb-3">
      <button
        type="button"
        className="flex min-h-9 w-full items-center gap-2 rounded-md px-2 text-left text-xs text-muted-foreground hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setChoice({ hasBody, open: !open })}
      >
        <BrainCircuit className="size-3.5 flex-none" aria-hidden="true" />
        <span className="min-w-0 flex-1">{label}</span>
        <span className="flex-none tabular-nums">{totalElapsed}</span>
        <ChevronDown
          className={cn("size-4 flex-none transition-transform duration-200 motion-reduce:transition-none", open && "rotate-180")}
          aria-hidden="true"
        />
      </button>
      <div
        id={panelId}
        className={cn(
          "grid transition-[grid-template-rows,opacity] duration-200 ease-out motion-reduce:transition-none",
          open ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0",
        )}
        aria-hidden={!open}
        inert={!open}
      >
        <div className="min-h-0 overflow-hidden">
          <ActivityTimeline activity={activity} label={label} />
        </div>
      </div>
    </div>
  );
}

function ActivityTimeline({
  activity,
  label,
}: {
  activity: AgentActivity[];
  label: string;
}): React.JSX.Element {
  const hasRunning = activity.some((item) => item.status === "running");
  const [now, setNow] = React.useState(() => Date.now());

  React.useEffect(() => {
    if (!hasRunning) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [hasRunning]);

  return (
    <div
      className="mb-3 flex flex-col gap-1.5 border-l-2 border-border pl-3"
      aria-label={label}
    >
      {activity.map((item) => {
        const running = item.status === "running";
        const elapsed = formatElapsed(activityDurationMs(item, now));
        return (
          <div
            key={item.key}
            className={cn(
              "flex items-center gap-2 text-xs",
              running ? "text-foreground" : "text-muted-foreground",
            )}
          >
            {running ? (
              <span className="flex size-4 flex-none items-center justify-center rounded-full bg-primary/10">
                <ActivityIcon icon={item.icon} running />
              </span>
            ) : (
              <CheckCircle2
                className="size-3.5 flex-none text-muted-foreground"
                aria-hidden="true"
              />
            )}
            <span className="min-w-0 truncate">
              {item.label}
              {item.detail ? (
                <span className="text-muted-foreground"> · {item.detail}</span>
              ) : null}
            </span>
            <span className="ml-auto flex-none tabular-nums text-micro text-muted-foreground">
              {elapsed}
            </span>
          </div>
        );
      })}
    </div>
  );
}

function PlanStepIcon({
  status,
  live,
}: {
  status: AgentPlanStep["status"];
  live: boolean;
}): React.JSX.Element {
  // A turno finito nessun passo e' piu' "in lavorazione": resta aperto, fermo.
  if (status === "in_progress" && !live) {
    return <CircleDot className="size-3.5 flex-none text-muted-foreground" aria-hidden="true" />;
  }
  switch (status) {
    case "done":
      return <CheckCircle2 className="size-3.5 flex-none text-muted-foreground" aria-hidden="true" />;
    case "in_progress":
      return (
        <LoaderCircle
          className="size-3.5 flex-none animate-spin text-primary motion-reduce:animate-none"
          aria-hidden="true"
        />
      );
    case "blocked":
      return <TriangleAlert className="size-3.5 flex-none text-warning" aria-hidden="true" />;
    default:
      return <Circle className="size-3.5 flex-none text-muted-foreground/60" aria-hidden="true" />;
  }
}

/**
 * Il piano del compito: i passi che l'agente si e' dato e a che punto sono.
 *
 * Sempre aperto, a differenza della traccia di lavoro: e' il contratto su cosa
 * l'agente sta facendo, e un passo bloccato dice perche' senza un clic in piu'.
 */
function TaskPlan({ plan, live }: { plan: AgentPlanStep[]; live: boolean }): React.JSX.Element {
  const { t } = useTranslation("chat");
  const done = plan.filter((step) => step.status === "done").length;
  return (
    <Surface asChild variant="inset">
      <section className="chat-task-plan mb-3 px-3 py-2" aria-label={t("status.planLabel")}>
        <div className="mb-1.5 flex items-center gap-2 text-xs">
          <span className="font-medium text-foreground">{t("status.planLabel")}</span>
          <span className="ml-auto tabular-nums text-micro text-muted-foreground">
            {t("status.planCount", { done, total: plan.length })}
          </span>
        </div>
        <ol className="flex flex-col gap-1">
          {plan.map((step, index) => (
            <li
              key={`${index}-${step.title}`}
              className={cn(
                "flex items-start gap-2 text-xs",
                step.status === "in_progress" && live ? "text-foreground" : "text-muted-foreground",
              )}
            >
              <span className="mt-px">
                <PlanStepIcon status={step.status} live={live} />
              </span>
              <span className="min-w-0 break-words">
                <span className={cn(step.status === "done" && "line-through decoration-muted-foreground/50")}>
                  {step.title}
                </span>
                <span className="sr-only"> · {t(`status.planStatus.${step.status}`)}</span>
                {step.status === "blocked" && step.note ? (
                  <span className="block text-micro text-muted-foreground">{step.note}</span>
                ) : null}
              </span>
            </li>
          ))}
        </ol>
      </section>
    </Surface>
  );
}

/**
 * Da dove viene la risposta: chiusa, perche' serve a verificare e non a capire.
 * Aperta sotto ogni messaggio, il consulente la rileggeva ogni volta.
 */
function AnswerSources({ html }: { html: string }): React.JSX.Element {
  const { t } = useTranslation("chat");
  return (
    <details className="answer-sources">
      <summary>
        <Quote className="size-3.5 flex-none" aria-hidden="true" />
        <span>{t("message.sources")}</span>
        <ChevronDown className="answer-sources-chevron size-4 flex-none" aria-hidden="true" />
      </summary>
      <div dangerouslySetInnerHTML={{ __html: html }} />
    </details>
  );
}

export const MessageBubble: React.FC<MessageBubbleProps> = ({
  message,
  isLast,
  isStreaming = false,
  onRetry,
}) => {
  const { t, i18n } = useTranslation("chat");
  const locale = i18n.language || "it";
  const [copied, setCopied] = React.useState(false);
  // Each streamed token re-renders the bubble: split and render the prose
  // only when the text changed, not on every state change around it.
  const segments = React.useMemo(
    () =>
      message.role === "assistant"
        ? splitChatContent(message.content).map((segment) =>
            segment.kind !== "visual" ? { ...segment, html: renderMarkdown(segment.source) } : segment,
          )
        : [],
    [message.role, message.content],
  );

  const copy = async () => {
    try {
      await navigator.clipboard?.writeText(copyableText(message.content));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      /* clipboard unavailable */
    }
  };

  if (message.role === "error") {
    return (
      <div className="message error-bubble w-full">
        <div className="flex items-center justify-between gap-3 rounded-lg border border-destructive/30 bg-destructive/5 px-3.5 py-3 text-body-sm text-destructive">
          <span className="flex items-center gap-2">
            <TriangleAlert className="size-4 flex-none" />
            {message.content ||
              t("message.emptyAnswer")}
          </span>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="flex-none border-destructive/30 text-destructive hover:bg-destructive/10"
            onClick={() => onRetry?.()}
          >
            {t("actions.retry")}
          </Button>
        </div>
      </div>
    );
  }

  const time = formatClock(message.createdAt, locale);

  if (message.role === "assistant") {
    const hasBody = Boolean(message.content?.trim());
    return (
      <div className="message assistant markdown group/msg w-full max-w-full text-base leading-relaxed text-foreground">
        <div className="mb-1.5 flex items-center gap-2 leading-none">
          <span className={META_LABEL_CLASS}>{t("message.assistant")}</span>
          {time ? (
            <span className="text-micro tabular-nums text-muted-foreground">
              {time}
            </span>
          ) : null}
          {hasBody ? (
            <div className="message-actions ml-auto flex items-center gap-0.5 opacity-0 transition-opacity duration-150 focus-within:opacity-100 group-hover/msg:opacity-100 motion-reduce:transition-none">
              <Button
                type="button"
                variant="ghost"
                size="icon-xs"
                onClick={copy}
                aria-label={t("actions.copyMessage")}
                title={t("actions.copyMessage")}
              >
                {copied ? <Check /> : <Copy />}
              </Button>
              {isLast && onRetry ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-xs"
                  onClick={() => onRetry()}
                  aria-label={t("actions.retry")}
                  title={t("actions.retry")}
                >
                  <RefreshCw />
                </Button>
              ) : null}
            </div>
          ) : null}
        </div>

        {message.plan && message.plan.length > 0 ? <TaskPlan plan={message.plan} live={isStreaming} /> : null}

        {message.activity && message.activity.length > 0 ? (
          <ActivityDisclosure
            activity={message.activity}
            label={t("status.progressLabel")}
            hasBody={hasBody}
          />
        ) : null}

        {segments.map((segment, index) =>
          segment.kind === "visual" ? (
            <ChatVisual key={index} source={segment.source} complete={segment.complete || !isStreaming} format={segment.format} />
          ) : segment.kind === "sources" ? (
            <AnswerSources key={index} html={segment.html} />
          ) : (
            <div key={index} dangerouslySetInnerHTML={{ __html: segment.html }} />
          ),
        )}

        {message.stoppedByUser ? (
          <p className="mt-2 text-xs text-muted-foreground">
            {t("status.stoppedByUser")}
          </p>
        ) : null}
      </div>
    );
  }

  return (
    <div className="message user ml-auto flex w-fit flex-col items-end">
      <div className="mb-1 flex items-center gap-2 pr-0.5 leading-none">
        <span className={META_LABEL_CLASS}>{t("message.you")}</span>
        {time ? (
          <span className="text-micro tabular-nums text-muted-foreground">
            {time}
          </span>
        ) : null}
      </div>
      {message.attachments && message.attachments.length > 0 ? (
        <ul className="mb-1.5 flex flex-wrap justify-end gap-1.5" aria-label={t("attach.sentLabel")}>
          {message.attachments.map((attachment) => (
            <li key={`${attachment.kind}:${attachment.id}`} className="composer-chip">
              <span className="composer-chip-icon">{attachmentIcon(attachment.kind, attachment.label)}</span>
              <span className="composer-chip-label" title={attachment.label}>
                {attachment.label}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      <div className="user-message-glass whitespace-pre-wrap px-4 py-3 text-base leading-relaxed text-foreground">
        {message.content}
      </div>
    </div>
  );
};

/** L'icona di un allegato partito: per i file, dal tipo; per gli oggetti, dal genere. */
function attachmentIcon(kind: string, label: string): React.ReactNode {
  if (kind === "process") return <GitBranch aria-hidden="true" />;
  if (kind === "simulation_run") return <Workflow aria-hidden="true" />;
  if (kind === "note") return <Paperclip aria-hidden="true" />;
  const extension = label.split(".").pop()?.toLowerCase() ?? "";
  if (extension === "xlsx" || extension === "csv") return <FileSpreadsheet aria-hidden="true" />;
  if (extension === "pptx") return <Presentation aria-hidden="true" />;
  return <FileText aria-hidden="true" />;
}
