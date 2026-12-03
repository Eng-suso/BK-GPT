import React from "react";
import { useTranslation } from "react-i18next";

import { mermaidToFlow } from "../../lib/mermaidFlow";
import type { VisualFormat } from "../../lib/visualSegments";
import { parseVisual, type ParsedVisual } from "../../lib/visualSpec";
import {
  CardsBlock,
  CompareBlock,
  MatrixBlock,
  StatsBlock,
  StepsBlock,
} from "./BlockVisuals";

/**
 * One visual block inside an agent answer: the frame (title, caption), the
 * drawing that fits its type, a placeholder while the agent is still writing
 * it, and a quiet note when the block is not drawable. The consultant never
 * sees the JSON: a broken block is the agent's defect, counted by the backend,
 * not something to read.
 */

// The flow needs a layout engine; the other types are plain HTML. Loading it
// on first use keeps it out of every chat that never draws one.
const FlowVisual = React.lazy(() => import("./FlowVisual"));

/**
 * A visual that throws while drawing (or whose chunk fails to load after a
 * deploy) must not take the whole answer down with it.
 */
class VisualBoundary extends React.Component<
  { fallback: React.ReactNode; children: React.ReactNode },
  { failed: boolean }
> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: unknown) {
    console.warn("chat visual not drawn:", error);
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

interface ChatVisualProps {
  source: string;
  /** False while the agent is still writing the block. */
  complete: boolean;
  format?: VisualFormat;
}

function parseBlock(source: string, format: VisualFormat): ParsedVisual {
  if (format === "delir") return parseVisual(source);
  const flow = mermaidToFlow(source);
  return flow ? { ok: true, spec: flow } : { ok: false, reason: "mermaid non convertibile" };
}

export const ChatVisual: React.FC<ChatVisualProps> = ({
  source,
  complete,
  format = "delir",
}) => {
  const { t } = useTranslation("chat");
  const parsed = React.useMemo(
    () => (complete ? parseBlock(source, format) : null),
    [source, complete, format],
  );

  if (!parsed) {
    return (
      <div className="chat-visual chat-visual-pending" role="status">
        <span className="chat-visual-shimmer" aria-hidden="true" />
        {t("visual.drawing")}
      </div>
    );
  }

  const unavailable = (
    <p className="chat-visual-unavailable">{t("visual.unavailable")}</p>
  );
  if (!parsed.ok) return unavailable;

  const { spec } = parsed;
  let body: React.ReactNode;
  switch (spec.type) {
    case "flow":
      body = (
        <React.Suspense fallback={<div className="chat-visual-loading" />}>
          <FlowVisual spec={spec} />
        </React.Suspense>
      );
      break;
    case "cards":
      body = <CardsBlock spec={spec} />;
      break;
    case "steps":
      body = <StepsBlock spec={spec} />;
      break;
    case "matrix":
      body = <MatrixBlock spec={spec} />;
      break;
    case "compare":
      body = <CompareBlock spec={spec} />;
      break;
    case "stats":
      body = <StatsBlock spec={spec} />;
      break;
  }

  return (
    <VisualBoundary fallback={unavailable}>
      <figure
        className="chat-visual"
        data-type={spec.type}
        aria-label={spec.title ?? t(`visual.types.${spec.type}`)}
      >
        {spec.title ? <p className="chat-visual-title">{spec.title}</p> : null}
        {body}
        {spec.caption ? (
          <figcaption className="chat-visual-caption">
            {spec.caption}
          </figcaption>
        ) : null}
      </figure>
    </VisualBoundary>
  );
};
