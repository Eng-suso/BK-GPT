import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { Project } from "@/contracts/workspace";
import { http } from "@/lib/http";
import { i18n } from "@/lib/i18n";
import { Milestones, NextSteps, ProjectStanding } from "./ProjectSections";

vi.mock("@/lib/http", async (original) => ({ ...(await original<typeof import("@/lib/http")>()), http: vi.fn() }));

const project: Project = {
  id: "p1", clientId: "c1", client: "Rossi", name: "Acquisti", objective: "", lead: null, startDate: null, endDate: null,
  phase: "AS-IS", status: "In corso", progress: 40, processes: 0, nextStep: "Sentire il magazzino\nRaccogliere le fatture",
  milestones: [{ title: "Avvio", status: "done", completedAt: "2026-10-01" }], openIssues: [], deliverables: [],
  tracking: { progress: { by: "delir", reason: "Le interviste sono finite." }, status: { by: "consultant", reason: "" } },
  processItems: [], archivedAt: null, archiveReason: null,
};

const mount = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);
const sent = () => vi.mocked(http).mock.calls[0];

describe("project sections", () => {
  beforeAll(async () => void (await i18n.changeLanguage("it")));
  beforeEach(() => {
    vi.mocked(http).mockReset().mockReturnValue(new Promise(() => {}));
  });

  it("shows one activity per line and saves only that field", async () => {
    mount(<NextSteps project={project} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    await userEvent.click(screen.getByRole("button", { name: "Modifica: Prossime attività" }));
    const first = screen.getByRole("textbox", { name: "Cosa fare 1" });
    await userEvent.clear(first);
    await userEvent.type(first, "Sentire gli acquisti");
    await userEvent.click(screen.getByRole("button", { name: "Salva" }));
    expect(sent()).toEqual(["/v1/workspace/projects/p1", { method: "PATCH", body: { next_step: "Sentire gli acquisti\nRaccogliere le fatture" } }]);
  });

  it("says who decided, and hands a field back to DeliR", async () => {
    mount(<ProjectStanding project={project} />);
    expect(screen.getByText("DeliR: Le interviste sono finite.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Lascia aggiornare a DeliR" }));
    expect(sent()[1]).toEqual({ method: "PATCH", body: { release: ["status"] } });
  });

  it("sends only what was touched, so an update by DeliR is not undone", async () => {
    mount(<ProjectStanding project={project} />);
    await userEvent.click(screen.getByRole("button", { name: "Modifica: A che punto siamo" }));
    fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "60" } });
    await userEvent.click(screen.getByRole("button", { name: "Salva" }));
    expect(sent()[1]).toEqual({ method: "PATCH", body: { progress: 60 } });
  });

  it("renames a milestone without losing that it was reached", async () => {
    mount(<Milestones project={project} />);
    await userEvent.click(screen.getByRole("button", { name: /^Modifica: Tappe/u }));
    await userEvent.type(screen.getByRole("textbox"), " lavori");
    await userEvent.click(screen.getByRole("button", { name: "Salva" }));
    expect(sent()[1]).toMatchObject({ body: { milestones: [{ title: "Avvio lavori", status: "done", completed_at: "2026-10-01" }] } });
  });
});
