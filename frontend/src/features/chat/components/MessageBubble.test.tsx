import { act, fireEvent, render, screen, within } from "@testing-library/react";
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

const visual = (spec: object) => "```delir-visual\n" + JSON.stringify(spec) + "\n```";

describe("visuals in an answer", () => {
  it("draws a cards visual between the prose, as a list", () => {
    render(
      <MessageBubble
        message={{
          role: "assistant",
          content: `Prima\n\n${visual({ type: "cards", title: "Le parti", items: [{ title: "Disney", points: ["Marketing"] }, { title: "Pixar" }] })}\n\nDopo`,
        }}
      />,
    );
    expect(screen.getByRole("figure", { name: "Le parti" })).toBeInTheDocument();
    expect(screen.getByText("Disney")).toBeInTheDocument();
    expect(screen.getByText("Marketing")).toBeInTheDocument();
    expect(screen.getByText("Prima")).toBeInTheDocument();
    expect(screen.getByText("Dopo")).toBeInTheDocument();
  });

  it("draws a flow with a text summary for screen readers", async () => {
    render(
      <MessageBubble
        message={{
          role: "assistant",
          content: visual({
            type: "flow",
            nodes: [
              { id: "q", kind: "question", label: "Basta un contratto?" },
              { id: "c", kind: "outcome", label: "Contract" },
            ],
            edges: [{ from: "q", to: "c", label: "Sì" }],
          }),
        }}
      />,
    );
    expect(await screen.findByText("Basta un contratto? → Sì: Contract")).toBeInTheDocument();
  });

  it("turns a flow too wide for a phone into a numbered outline", async () => {
    const observers: ResizeObserverCallback[] = [];
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(callback: ResizeObserverCallback) {
          observers.push(callback);
        }
        observe() {}
        disconnect() {}
      },
    );
    render(
      <MessageBubble
        message={{
          role: "assistant",
          content: visual({
            type: "flow",
            nodes: [
              { id: "q1", kind: "question", label: "Risorsa strategica?" },
              { id: "c", kind: "outcome", label: "Contratto" },
              { id: "q2", kind: "question", label: "Partner affidabile?" },
              { id: "a", kind: "outcome", label: "Alleanza" },
              { id: "b", kind: "outcome", label: "Acquisizione" },
            ],
            edges: [
              { from: "q1", to: "c", label: "No" },
              { from: "q1", to: "q2", label: "Sì" },
              { from: "q2", to: "a", label: "Sì" },
              { from: "q2", to: "b", label: "No" },
            ],
          }),
        }}
      />,
    );
    await screen.findByText("Risorsa strategica? → No: Contratto; Sì: Partner affidabile?");
    act(() => {
      for (const notify of observers) {
        notify([{ contentRect: { width: 120 } } as ResizeObserverEntry], {} as ResizeObserver);
      }
    });
    expect(document.querySelector(".visual-flow-node")).toBeNull();
    const outline = within(document.querySelector<HTMLElement>(".visual-outline")!);
    expect(outline.getByText("2. Partner affidabile?")).toBeInTheDocument();
    expect(outline.getByText("Alleanza")).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("keeps a loop no start reaches in the numbered outline", async () => {
    const observers: ResizeObserverCallback[] = [];
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(callback: ResizeObserverCallback) {
          observers.push(callback);
        }
        observe() {}
        disconnect() {}
      },
    );
    render(
      <MessageBubble
        message={{
          role: "assistant",
          content: visual({
            type: "flow",
            nodes: [
              { id: "s", kind: "start", label: "Richiesta" },
              { id: "o", kind: "outcome", label: "Evasa" },
              { id: "q", kind: "question", label: "Documenti completi?" },
              { id: "r", kind: "step", label: "Integrazione documenti" },
            ],
            edges: [
              { from: "s", to: "o" },
              { from: "q", to: "r", label: "No" },
              { from: "r", to: "q" },
            ],
          }),
        }}
      />,
    );
    await screen.findByText("Richiesta → Evasa");
    act(() => {
      for (const notify of observers) {
        notify([{ contentRect: { width: 60 } } as ResizeObserverEntry], {} as ResizeObserver);
      }
    });
    const outline = within(document.querySelector<HTMLElement>(".visual-outline")!);
    expect(outline.getByText("Documenti completi?")).toBeInTheDocument();
    expect(outline.getByText("Integrazione documenti")).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("shows a placeholder while the block is still being written", () => {
    render(<MessageBubble isStreaming message={{ role: "assistant", content: "```delir-visual\n{\"type\": \"flow\"," }} />);
    expect(screen.getByRole("status")).toHaveTextContent("visual.drawing");
  });

  it("does not wait forever for a block that a stopped turn left open", () => {
    render(<MessageBubble message={{ role: "assistant", content: "```delir-visual\n{\"type\": \"flow\",", stoppedByUser: true }} />);
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.getByText("visual.unavailable")).toBeInTheDocument();
  });

  it("never shows the raw block when it cannot be drawn", () => {
    render(<MessageBubble message={{ role: "assistant", content: "```delir-visual\n{\"type\": \"pie\"}\n```" }} />);
    expect(screen.getByText("visual.unavailable")).toBeInTheDocument();
    expect(screen.queryByText(/pie/)).toBeNull();
  });
});

describe("task plan", () => {
  it("shows every step with its state and why a step is blocked", () => {
    render(
      <MessageBubble
        message={{
          role: "assistant",
          content: "",
          plan: [
            { title: "Leggi le interviste", status: "done" },
            { title: "Confronta le versioni", status: "in_progress" },
            { title: "Leggi il contratto", status: "blocked", note: "Manca il file del contratto" },
            { title: "Scrivi il brief", status: "pending" },
          ],
        }}
      />,
    );
    const plan = screen.getByRole("region", { name: "status.planLabel" });
    const steps = within(plan).getAllByRole("listitem");
    expect(steps).toHaveLength(4);
    expect(steps[1]).toHaveTextContent("status.planStatus.in_progress");
    expect(steps[2]).toHaveTextContent("Manca il file del contratto");
    expect(within(plan).getByText("status.planCount")).toBeInTheDocument();
  });

  it("stops the spinner of an open step once the turn is over", () => {
    const plan = [{ title: "Scrivi il brief", status: "in_progress" as const }];
    const { container, rerender } = render(
      <MessageBubble message={{ role: "assistant", content: "", plan }} isStreaming />,
    );
    expect(container.querySelector(".chat-task-plan .animate-spin")).not.toBeNull();
    rerender(<MessageBubble message={{ role: "assistant", content: "Ecco", plan }} />);
    expect(container.querySelector(".chat-task-plan .animate-spin")).toBeNull();
  });

  it("is absent without a plan", () => {
    render(<MessageBubble message={{ role: "assistant", content: "Ciao" }} />);
    expect(screen.queryByRole("region", { name: "status.planLabel" })).toBeNull();
  });
});

describe("sources of an answer", () => {
  it("stay closed under the answer until the reader opens them", () => {
    render(
      <MessageBubble
        message={{ role: "assistant", content: "Sotto i 2.000 € basta il responsabile.\n\n<!-- delir:sources -->\n\n**Da dove viene**\n\n**Sara Conti**\n\n- Limite 2.000 €" }}
      />,
    );
    const details = screen.getByText("message.sources").closest("details")!;
    expect(details).not.toHaveAttribute("open");
    expect(within(details).getByText("Sara Conti")).toBeInTheDocument();
    expect(screen.getByText("Sotto i 2.000 € basta il responsabile.").closest("details")).toBeNull();
  });
});
