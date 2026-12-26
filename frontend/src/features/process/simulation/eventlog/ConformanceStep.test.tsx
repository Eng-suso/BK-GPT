import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { i18n } from "@/lib/i18n";
import { HttpError } from "@/lib/http";

import { CONFORMANCE } from "./conformanceFixture";

const http = vi.fn();
vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (path: string, options?: unknown) => http(path, options) };
});

const { ConformanceStep } = await import("./ConformanceStep");

function renderStep(onDecorations = vi.fn(), onReviewActivities = vi.fn(), onNext = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ConformanceStep eventLogId="elog_1" mappedAt="2026-11-23T10:05:00Z" onDecorations={onDecorations} onReviewActivities={onReviewActivities} onNext={onNext} />
    </QueryClientProvider>,
  );
  return { onDecorations, onReviewActivities, onNext };
}

describe("ConformanceStep", () => {
  it("says how many cases follow the design and where the others leave it", async () => {
    await i18n.changeLanguage("it");
    http.mockResolvedValueOnce(CONFORMANCE);
    const { onDecorations, onNext } = renderStep();

    expect(await screen.findByText("Una parte dei casi esce dal processo disegnato")).toBeInTheDocument();
    expect(screen.getByText("7 casi su 10 seguono il disegno (70%).")).toBeInTheDocument();
    expect(http).toHaveBeenCalledWith("/v1/workspace/event-logs/elog_1/conformance", undefined);
    const table = screen.getByRole("table");
    expect(table).toHaveTextContent("Approvazione CFO");
    expect(table).not.toHaveTextContent("Gateway_1");
    expect(screen.getByText("Manca: Approvazione CFO")).toBeInTheDocument();
    // La precision a parole: quale strada il disegno prevede e nessuno prende.
    expect(screen.getByText(/delle 40 possibilità offerte dal disegno ne succedono 30/)).toBeInTheDocument();
    expect(screen.getByText("Dopo «Richiesta» il disegno permette «Rifiuto»")).toBeInTheDocument();
    expect(screen.getByText("Mai successo: 10 casi sono arrivati lì e hanno fatto altro.")).toBeInTheDocument();
    expect(screen.getByText("0.750")).not.toBeVisible();
    // Il gergo resta nei dettagli.
    expect(screen.getByText("Fitness")).not.toBeVisible();

    await userEvent.click(screen.getByRole("button", { name: "Mostra sul disegno" }));
    expect(onDecorations).toHaveBeenLastCalledWith({
      items: [expect.objectContaining({ elementId: "T2", badge: "30%" }), expect.objectContaining({ elementId: "T3", badge: "30%" })],
      legend: { label: "simulation.eventLog.conformance.legend", levels: "simulation.eventLog.conformance.legendLevel" },
    });
    await userEvent.click(screen.getByRole("button", { name: "Avanti" }));
    expect(onNext).toHaveBeenCalled();
  });

  it("compares how long finished cases take with and without a step the design lacks", async () => {
    await i18n.changeLanguage("it");
    http.mockResolvedValueOnce({
      ...CONFORMANCE,
      unmodeled_activities: { "Sblocca pagamento": 1859, "Riattiva ordine": 2 },
      step_impacts: [{ activity: "Sblocca pagamento", cases_with: 1851, cases_without: 2427, typical_with: 105 * 86400, typical_without: 84 * 86400 }],
    });
    renderStep();

    const row = (await screen.findByRole("rowheader", { name: /Sblocca pagamento/ })).closest("tr")!;
    expect(row).toHaveTextContent("Sblocca pagamento1859 casi105gsu 1851 casi84gsu 2427 casi");
    expect(screen.getByText("È un legame, non la prova che il passo causi la differenza.")).toBeInTheDocument();
    // Chi ha pochi casi resta elencato, senza una durata inventata.
    expect(screen.getByText("Riattiva ordine · 2 casi")).toBeInTheDocument();
    expect(screen.queryByText("Sblocca pagamento · 1859 casi")).toBeNull();
  });

  it("tells unusual behaviour from rule violations when the model comes from the log", async () => {
    await i18n.changeLanguage("it");
    http.mockResolvedValueOnce({
      ...CONFORMANCE,
      reference: { activities: 6, shown: 4, hidden: [
        { activity: "Controlla scorte", cases: 240, after: "Richiesta", before: "Emissione ordine" },
        { activity: "Archivia", cases: 12, after: "Emissione ordine", before: null },
      ] },
      deviations: [...CONFORMANCE.deviations, { element_id: "model:Passo_9", name: "Controlla scorte", executed_out_of_order: 2, left_waiting: 0, cases_affected: 2, on_drawing: false }],
    });
    const { onDecorations, onNext } = renderStep();

    expect(await screen.findByText("Una parte dei casi si discosta dal comportamento abituale")).toBeInTheDocument();
    expect(screen.getByText("7 casi su 10 seguono il comportamento abituale (70%).")).toBeInTheDocument();
    expect(screen.queryByText(/seguono il disegno/)).toBeNull();
    // Dove si fa cio' che il disegno non mostra.
    const hidden = screen.getByRole("table", { name: "Attività non rappresentate nel disegno" });
    expect(hidden).toHaveTextContent("Controlla scortetra «Richiesta» e «Emissione ordine»240");
    expect(hidden).toHaveTextContent("Archiviadopo «Emissione ordine»12");
    expect(screen.getByText("Non rappresentata nel disegno")).toBeInTheDocument();
    // Sul canvas solo i riquadri che ci sono.
    await userEvent.click(screen.getByRole("button", { name: "Mostra sul disegno" }));
    const { items } = onDecorations.mock.lastCall![0] as { items: { elementId: string }[] };
    expect(items.map((item) => item.elementId)).toEqual(["T2", "T3"]);
    await userEvent.click(screen.getByRole("button", { name: "Verifica le regole" }));
    expect(onNext).toHaveBeenCalled();
  });

  it("explains why conformance is unavailable instead of failing", async () => {
    await i18n.changeLanguage("it");
    http.mockRejectedValueOnce(new HttpError(409, "conflict", { ok: false, error: { code: "no_model", message: "server text" } }));
    renderStep();

    expect(await screen.findByText("Aderenza non calcolabile")).toBeInTheDocument();
    expect(screen.getByText("Il processo non ha ancora un disegno BPMN da confrontare con il log.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Riprova" })).toBeNull();
  });

  it("leads to the activity match when the log is not matched yet", async () => {
    await i18n.changeLanguage("en");
    http.mockRejectedValueOnce(new HttpError(409, "conflict", { ok: false, error: { code: "not_mapped", message: "testo italiano" } }));
    const { onReviewActivities } = renderStep();

    expect(await screen.findByText("Complete and confirm the match between log activities and design steps.")).toBeInTheDocument();
    expect(screen.queryByText("testo italiano")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Review activities" }));
    expect(onReviewActivities).toHaveBeenCalled();
  });

  it("uses the plural of the fitting cases and translates the warnings", async () => {
    await i18n.changeLanguage("it");
    http.mockResolvedValueOnce({
      ...CONFORMANCE, cases: 3, fitting_cases: 1, fitting_share: 1 / 3,
      warnings: [{ code: "variants_truncated", params: { kept: 50, dropped: 4 } }, { code: "variants_truncated", params: { kept: 50, dropped: 4 } }],
    });
    renderStep();

    expect(await screen.findByText("1 caso su 3 segue il disegno (33%).")).toBeInTheDocument();
    expect(screen.getAllByText("Rigiocate le 50 varianti più frequenti; 4 varianti rare escluse.")).toHaveLength(2);
  });

  it("does not judge a log with no case to replay", async () => {
    await i18n.changeLanguage("it");
    http.mockResolvedValueOnce({ ...CONFORMANCE, cases: 0, fitting_cases: 0, fitting_share: 0, variants: [], deviations: [] });
    renderStep();

    expect(await screen.findByText("Nessun caso del log da rigiocare sul disegno.")).toBeInTheDocument();
    expect(screen.queryByText("Il processo reale è diverso da quello disegnato")).toBeNull();
  });

  it("sends the consultant back to the activity match when the design changed", async () => {
    await i18n.changeLanguage("it");
    http.mockResolvedValueOnce({ ...CONFORMANCE, bpmn_version_id: 4 });
    const { onReviewActivities } = renderStep();

    await userEvent.click(await screen.findByRole("button", { name: "Rivedi le attività" }));
    expect(onReviewActivities).toHaveBeenCalled();
  });
});
