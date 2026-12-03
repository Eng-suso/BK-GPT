import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MessageBubble } from "./MessageBubble";
import type { ChatMessage } from "../types";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: "it" } }),
}));

const message: ChatMessage = {
  role: "assistant",
  content: "",
  activity: [{ key: "search", label: "Ricerca in corso", status: "running", startedAtMs: 0 }],
};

describe("activity disclosure", () => {
  it("opens while working, collapses on first answer, and preserves manual reopening", () => {
    const { rerender } = render(<MessageBubble message={message} />);
    const toggle = screen.getByRole("button", { name: /status.progressLabel/ });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    rerender(<MessageBubble message={{ ...message, activity: [...message.activity!] }} />);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    rerender(<MessageBubble message={{ ...message, content: "Ecco" }} />);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(document.getElementById(toggle.getAttribute("aria-controls")!)).toHaveAttribute("inert");
    fireEvent.click(toggle);
    rerender(<MessageBubble message={{ ...message, content: "Ecco la risposta" }} />);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
  });

  it("starts collapsed for an existing answer and omits the control without activity", () => {
    const { rerender } = render(<MessageBubble message={{ ...message, content: "Risposta" }} />);
    expect(screen.getByRole("button", { name: /status.progressLabel/ })).toHaveAttribute("aria-expanded", "false");
    rerender(<MessageBubble message={{ role: "assistant", content: "Risposta" }} />);
    expect(screen.queryByRole("button", { name: /status.progressLabel/ })).toBeNull();
  });
});


describe("allegati del messaggio", () => {
  it("un messaggio inviato con un file lo mostra nella conversazione", () => {
    render(
      <MessageBubble
        message={{
          role: "user",
          content: "Ecco la procedura",
          attachments: [{ kind: "source", id: "src-1", label: "procedura.pdf" }],
        }}
      />,
    );
    const list = screen.getByRole("list", { name: "attach.sentLabel" });
    expect(list).toHaveTextContent("procedura.pdf");
  });
});

vi.mock("mermaid", () => ({
  default: {
    initialize: vi.fn(),
    render: vi.fn(async (_id: string, source: string) => {
      if (source.includes("rotto")) throw new Error("parse error");
      return { svg: '<svg data-testid="diagram-svg"><text>ok</text></svg>' };
    }),
  },
}));

describe("diagrams in an answer", () => {
  it("draws a closed mermaid block between the prose", async () => {
    render(
      <MessageBubble
        message={{ role: "assistant", content: "Prima\n\n```mermaid\nflowchart TD\n A-->B\n```\n\nDopo" }}
      />,
    );
    expect(await screen.findByTestId("diagram-svg")).toBeInTheDocument();
    expect(screen.getByText("Prima")).toBeInTheDocument();
    expect(screen.getByText("Dopo")).toBeInTheDocument();
  });

  it("waits for the closing fence before drawing", () => {
    render(<MessageBubble message={{ role: "assistant", content: "```mermaid\nflowchart TD\n A-->" }} />);
    expect(screen.getByRole("status")).toHaveTextContent("diagram.drawing");
  });

  it("falls back to the text description when the diagram does not parse", async () => {
    render(<MessageBubble message={{ role: "assistant", content: "```mermaid\nrotto\n```" }} />);
    expect(await screen.findByText("diagram.failed")).toBeInTheDocument();
    expect(screen.getByText("rotto")).toBeInTheDocument();
  });
});
