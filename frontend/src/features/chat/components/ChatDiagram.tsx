import React from "react";
import { useTranslation } from "react-i18next";

/**
 * One diagram in a chat answer, drawn from the Mermaid text the agent wrote.
 *
 * Mermaid is loaded on first use (`import()`), so a conversation without
 * diagrams never downloads it and the entry bundle stays where it is. Colors
 * and font are read from the DeliR tokens at draw time, so the diagram looks
 * like the product around it rather than like Mermaid's default theme.
 *
 * A diagram that does not parse is not an error for the consultant to fix:
 * the answer stays readable, with the text description in place of the
 * drawing.
 */

type MermaidApi = typeof import("mermaid").default;

let mermaidPromise: Promise<MermaidApi> | null = null;
let renderCount = 0;

function token(name: string, fallback: string): string {
  if (typeof window === "undefined") return fallback;
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

function loadMermaid(): Promise<MermaidApi> {
  mermaidPromise ??= import("mermaid").then(({ default: mermaid }) => {
    const text = token("--color-text-primary", "#1d1d1f");
    const border = token("--color-border-strong", "#b9c3d0");
    const surface = token("--color-surface-secondary", "#fafafa");
    const muted = token("--color-surface-muted", "#f1f1f3");
    const primary = token("--color-action-primary", "#0068d9");
    mermaid.initialize({
      startOnLoad: false,
      // Strict: no click handlers, no raw HTML in labels; the SVG is sanitized.
      securityLevel: "strict",
      suppressErrorRendering: true,
      theme: "base",
      fontFamily: token("--font-family-geist", "system-ui, sans-serif"),
      themeVariables: {
        fontSize: "14px",
        background: "transparent",
        primaryColor: surface,
        primaryTextColor: text,
        primaryBorderColor: border,
        secondaryColor: muted,
        tertiaryColor: "#ffffff",
        lineColor: border,
        textColor: text,
        edgeLabelBackground: "#ffffff",
        clusterBkg: muted,
        clusterBorder: border,
        noteBkgColor: muted,
        noteBorderColor: border,
        actorBkg: surface,
        actorBorder: border,
        signalColor: text,
        pie1: primary,
      },
      flowchart: { htmlLabels: false, curve: "basis", padding: 12, useMaxWidth: true },
      sequence: { useMaxWidth: true },
    });
    return mermaid;
  });
  return mermaidPromise;
}

/** The outcome of drawing one exact source; anything else is still drawing. */
type DrawResult = { source: string; svg: string } | { source: string; svg: null };

type DrawState = { status: "drawing" } | { status: "drawn"; svg: string } | { status: "failed" };

interface ChatDiagramProps {
  source: string;
  /** False while the agent is still writing the block. */
  complete: boolean;
}

export const ChatDiagram: React.FC<ChatDiagramProps> = ({ source, complete }) => {
  const { t } = useTranslation("chat");
  const [result, setResult] = React.useState<DrawResult | null>(null);

  React.useEffect(() => {
    if (!complete) return;
    let cancelled = false;
    const id = `delir-diagram-${++renderCount}`;
    loadMermaid()
      .then((mermaid) => mermaid.render(id, source.trim()))
      .then(({ svg }) => {
        if (!cancelled) setResult({ source, svg });
      })
      .catch((error: unknown) => {
        console.warn("chat diagram not drawn:", error);
        if (!cancelled) setResult({ source, svg: null });
      });
    return () => {
      cancelled = true;
    };
  }, [source, complete]);

  let state: DrawState = { status: "drawing" };
  if (complete && result?.source === source) {
    state = result.svg === null ? { status: "failed" } : { status: "drawn", svg: result.svg };
  }

  return (
    <figure className="chat-diagram" aria-label={t("diagram.label")} data-state={state.status}>
      {state.status === "drawing" ? (
        <div className="chat-diagram-placeholder" role="status">
          {t("diagram.drawing")}
        </div>
      ) : null}
      {state.status === "drawn" ? (
        <div
          className="chat-diagram-canvas"
          role="img"
          aria-label={t("diagram.label")}
          dangerouslySetInnerHTML={{ __html: state.svg }}
        />
      ) : null}
      {state.status === "failed" ? (
        <p className="chat-diagram-failed">{t("diagram.failed")}</p>
      ) : null}
      {complete ? (
        <details className="chat-diagram-source" open={state.status === "failed"}>
          <summary>{t("diagram.showSource")}</summary>
          <pre>
            <code>{source}</code>
          </pre>
        </details>
      ) : null}
    </figure>
  );
};
