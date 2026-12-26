import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { HttpError } from "@/lib/http";
import { i18n } from "@/lib/i18n";

import { CONFORMANCE } from "./conformanceFixture";
import type { SavedRule } from "./rulesApi";

const http = vi.fn();
vi.mock("@/lib/http", async () => {
  const actual = await vi.importActual<typeof import("@/lib/http")>("@/lib/http");
  return { ...actual, http: (path: string, options?: unknown) => http(path, options) };
});

const { RulesStep } = await import("./RulesStep");

const BEFORE = { kind: "before", step: "Merce", other: "Paga", within_days: null, times: null, when: null };
const SAVED = { id: "r1", text: "niente pagamento senza merce", rule: BEFORE } as SavedRule;
const WORDS = { steps: ["Ordine", "Merce", "Paga"], people: true, columns: [{ name: "Importo", number: true, minimum: 1, maximum: 90_000, values: [] }] };

/** Un backend finto con le sue regole: chi salva una versione vecchia riceve 409. */
let server: { revision: number; closed_by: string[]; rules: SavedRule[] };
let words: object;
let declared: object[];
let interpreted: { rules: unknown[]; not_understood: string | null };

function backend(path: string, options?: { method?: string; body?: { revision: number; closed_by: string[] | null; rules: SavedRule[] } }): unknown {
  if (options?.method === "PUT" && options.body) {
    if (options.body.revision !== server.revision) throw new HttpError(409, "Regole cambiate da un collega.");
    server = { revision: server.revision + 1, closed_by: options.body.closed_by ?? server.closed_by, rules: options.body.rules };
    return server;
  }
  if (path.endsWith("/interpret")) return interpreted;
  if (path.endsWith("/words")) return words;
  if (path.endsWith("/declared")) return declared;
  if (path.includes("/compliance/cases")) return { total: 1, cases: [{ case_id: "PO-7", reason: "missing", rows: [9] }] };
  if (path.includes("/case?")) {
    return { case_id: "PO-7", events: [
      { activity: "Ordine", start: null, end: "2026-01-01T09:00:00Z", person: "anna", row: 8, details: { Importo: "120" } },
      { activity: "Paga", start: null, end: "2026-01-03T09:00:00Z", person: null, row: 9, details: { Importo: "120" } },
    ] };
  }
  return {
    ...server, cases: 100, concluded: 90, closed_by: server.closed_by.length ? server.closed_by : ["Paga"], other_endings: [{ activity: "Annulla", cases: 4 }], steps: WORDS.steps,
    rules: server.rules.map((rule) => ({ ...rule, counts: { violated: 1, respected: 89, unknown: 10, not_applicable: 0 }, reasons: { missing: 1, still_open: 10 }, problem: null })),
  };
}

function renderStep() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><RulesStep log={CONFORMANCE.event_log} onNext={vi.fn()} /></QueryClientProvider>);
  return userEvent.setup();
}

describe("RulesStep", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("it");
    server = { revision: 0, closed_by: [], rules: [] };
    interpreted = { rules: [BEFORE], not_understood: null };
    words = WORDS;
    declared = [];
    http.mockReset();
    http.mockImplementation(async (path: string, options?: { method?: string }) => backend(path, options));
  });

  it("repeats the rule back before saving it, then says who breaks it", async () => {
    const user = renderStep();
    await user.type(await screen.findByLabelText("Nuova regola"), "niente pagamento senza merce");
    await user.click(screen.getByRole("button", { name: "Interpreta testo" }));

    const proposal = within(await screen.findByRole("region", { name: "Regola interpretata" }));
    expect(proposal.getByText("«Paga» richiede «Merce» come attività precedente.")).toBeInTheDocument();
    expect(server.rules).toEqual([]);

    await user.click(proposal.getByRole("button", { name: "Salva e verifica" }));
    expect(await screen.findByText("Violata")).toBeInTheDocument();
    expect(screen.getByText("Testo originale: «niente pagamento senza merce»")).toBeInTheDocument();
    expect(screen.getByText("10 casi: caso non concluso")).toBeInTheDocument();
    expect(screen.getByLabelText("Nuova regola")).toHaveValue("");
  });

  it("says which part of the sentence cannot be checked", async () => {
    interpreted = { rules: [], not_understood: "firmato dal direttore" };
    const user = renderStep();
    await user.type(await screen.findByLabelText("Nuova regola"), "firmato dal direttore{Enter}");
    expect(await screen.findByText("Parte non interpretata: «firmato dal direttore»")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Salva e verifica" })).toBeNull();
  });

  it("opens the case that proves the violation", async () => {
    server = { revision: 1, closed_by: [], rules: [SAVED] };
    const user = renderStep();
    await user.click(await screen.findByRole("button", { name: "1 caso in violazione" }));
    expect(screen.getByRole("button", { name: /esclusi/ })).toBeDisabled();
    await user.click(await screen.findByRole("button", { name: /PO-7/ }));

    const timeline = within(await screen.findByRole("region", { name: "Sequenza eventi del caso PO-7" }));
    expect(timeline.getAllByRole("listitem")).toHaveLength(2);
    expect(timeline.getByText("Evento determinante").closest("li")).toHaveTextContent("Paga");
    expect(timeline.queryByText(/Importo/)).toBeNull();
    expect(screen.getByText("Dati del caso")).toBeInTheDocument();
  });

  it("builds a rule with choices, without the model", async () => {
    const user = renderStep();
    await user.click(await screen.findByRole("button", { name: "Configura regola" }));
    const form = within(screen.getByRole("region", { name: "Configura regola" }));
    expect(form.getByRole("button", { name: "Salva e verifica" })).toBeDisabled();
    await user.selectOptions(form.getByLabelText("Tipo di regola"), "must_happen");
    await user.selectOptions(form.getByLabelText("Attività"), "Merce");
    await user.selectOptions(form.getByLabelText("Condizione"), "Importo");
    await user.type(form.getByLabelText("Valore"), "10000");
    expect(form.getByText("Attività obbligatoria: «Merce», se Importo almeno 10.000.")).toBeInTheDocument();
    await user.click(form.getByRole("button", { name: "Salva e verifica" }));

    expect(await screen.findByText("Violata")).toBeInTheDocument();
    expect(server.rules[0]?.rule).toMatchObject({ kind: "must_happen", step: "Merce", when: { column: "Importo", operator: "at_least", number: 10_000 } });
    expect(http).not.toHaveBeenCalledWith(expect.stringContaining("interpret"), expect.anything());
  });

  it("says when the rule is already there, and keeps one", async () => {
    server = { revision: 1, closed_by: [], rules: [SAVED] };
    http.mockImplementation(async (path: string, options?: { method?: string; body?: { revision: number; closed_by: string[] | null; rules: SavedRule[] } }) =>
      // Come il server vero: di due regole uguali ne tiene una.
      backend(path, options?.body ? { ...options, body: { ...options.body, rules: options.body.rules.slice(0, 1) } } : options));
    const user = renderStep();
    await user.click(await screen.findByRole("button", { name: "Configura regola" }));
    const form = within(screen.getByRole("region", { name: "Configura regola" }));
    await user.selectOptions(form.getByLabelText("Attività precedente"), "Merce");
    await user.selectOptions(form.getByLabelText("Attività successiva"), "Paga");
    await user.click(form.getByRole("button", { name: "Salva e verifica" }));
    expect(await screen.findByText("Regola già presente")).toBeInTheDocument();
    expect(server.rules).toHaveLength(1);
  });

  it("asks for a step of its own and for more conditions together", async () => {
    const user = renderStep();
    await user.click(await screen.findByRole("button", { name: "Configura regola" }));
    const form = within(screen.getByRole("region", { name: "Configura regola" }));
    await user.selectOptions(form.getByLabelText("Attività precedente"), "Merce");
    await user.selectOptions(form.getByLabelText("Attività successiva"), "Paga");
    await user.selectOptions(form.getByLabelText("Corrispondenza"), "Una a una");
    expect(form.queryByRole("button", { name: "Aggiungi condizione" })).toBeNull();
    await user.selectOptions(form.getByLabelText("Condizione"), "Importo");
    await user.type(form.getByLabelText("Valore"), "10000");
    await user.click(form.getByRole("button", { name: "Aggiungi condizione" }));
    await user.selectOptions(form.getByLabelText("Condizione aggiuntiva"), "Importo");
    await user.selectOptions(form.getAllByLabelText("Operatore")[1]!, "less_than");
    await user.type(form.getAllByLabelText("Valore")[1]!, "50000");
    expect(form.getByText("Ogni «Paga» richiede un «Merce» precedente distinto, se Importo almeno 10.000 e Importo minore di 50.000.")).toBeInTheDocument();
    await user.click(form.getByRole("button", { name: "Salva e verifica" }));

    expect(await screen.findByText("Violata")).toBeInTheDocument();
    expect(server.rules[0]?.rule).toMatchObject({ kind: "before", each: true, when: { number: 10_000 }, also: [{ operator: "less_than", number: 50_000 }] });
  });

  it("lets the consultant say which other step ends a case", async () => {
    server = { revision: 1, closed_by: [], rules: [SAVED] };
    const user = renderStep();
    await user.click(await screen.findByRole("button", { name: "«Annulla» è un finale" }));
    expect(await screen.findByText("oppure «Annulla»")).toBeInTheDocument();
    expect(server).toMatchObject({ closed_by: ["Paga", "Annulla"], rules: [{ id: "r1" }] });
  });

  it("does not overwrite a colleague and offers to reload", async () => {
    server = { revision: 1, closed_by: [], rules: [SAVED] };
    const user = renderStep();
    await screen.findByText("Violata");
    server.revision = 5;
    await user.click(screen.getByRole("button", { name: "Elimina" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Elimina" }));
    expect((await screen.findAllByText("Regole cambiate da un collega.")).length).toBeGreaterThan(0);
    expect(server.rules).toHaveLength(1);
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Annulla" }));
    await user.click(screen.getByRole("button", { name: "Ricarica le regole" }));
    await user.click(await screen.findByRole("button", { name: "Elimina" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Elimina" }));
    expect(await screen.findByText(/Nessuna regola configurata/)).toBeInTheDocument();
  });

  describe("with more than one object", () => {
    const column = (name: string) => ({ name, number: true, minimum: 1, maximum: 9, values: [] });
    beforeEach(() => {
      words = { ...WORDS, objects: [
        { name: "Pacco", is_case: true, steps: WORDS.steps, columns: [column("Importo")] },
        { name: "Articolo", is_case: false, steps: ["Preleva", "Merce"], columns: [column("Prezzo")] },
      ] };
    });

    it("compares an activity with those of the linked objects", async () => {
      const user = renderStep();
      await user.click(await screen.findByRole("button", { name: "Configura regola" }));
      const form = within(screen.getByRole("region", { name: "Configura regola" }));
      await user.selectOptions(form.getByLabelText("Oggetto collegato"), "Articolo");
      // L'attività che viene prima è degli articoli, quella dopo del pacco.
      await user.selectOptions(form.getByLabelText("Attività precedente (Articolo)"), "Preleva");
      await user.selectOptions(form.getByLabelText("Attività successiva (Pacco)"), "Paga");
      expect(form.queryByLabelText("Corrispondenza")).toBeNull();
      expect(form.getByText("«Paga» richiede «Preleva» come attività precedente su tutti gli oggetti «Articolo» collegati.")).toBeInTheDocument();
      await user.click(form.getByRole("button", { name: "Salva e verifica" }));
      expect(await screen.findByText("Violata")).toBeInTheDocument();
      expect(server.rules[0]?.rule).toMatchObject({ kind: "before", step: "Preleva", other: "Paga", linked: { type: "Articolo", every: true } });
    });

    it("reconciles amounts, with the numbers of each object", async () => {
      const user = renderStep();
      await user.click(await screen.findByRole("button", { name: "Configura regola" }));
      const form = within(screen.getByRole("region", { name: "Configura regola" }));
      await user.selectOptions(form.getByLabelText("Tipo di regola"), "linked_amount");
      expect(form.getByRole("button", { name: "Salva e verifica" })).toBeDisabled();
      await user.selectOptions(form.getByLabelText("Oggetto collegato"), "Articolo");
      await user.selectOptions(form.getByLabelText("Importo da sommare (Articolo)"), "Prezzo");
      await user.selectOptions(form.getByLabelText("Importo di riferimento (Pacco)"), "Importo");
      await user.click(form.getByRole("button", { name: "Salva e verifica" }));
      expect(await screen.findByText("Violata")).toBeInTheDocument();
      expect(server.rules[0]?.rule).toMatchObject({ step: null, amount: { column: "Importo", linked_column: "Prezzo", total: "equal", tolerance_percent: 0 } });
    });

    it("drops what the other object does not have", async () => {
      const user = renderStep();
      await user.click(await screen.findByRole("button", { name: "Configura regola" }));
      const form = within(screen.getByRole("region", { name: "Configura regola" }));
      await user.selectOptions(form.getByLabelText("Attività precedente"), "Merce");
      await user.selectOptions(form.getByLabelText("Attività successiva"), "Paga");
      await user.selectOptions(form.getByLabelText("Oggetto della regola"), "Articolo");
      expect(form.getByLabelText("Attività precedente")).toHaveValue("Merce");
      expect(form.getByLabelText("Attività successiva")).toHaveValue("");
    });

    it("adds a rule stated in an interview, keeps its source and stops proposing it", async () => {
      const sources = [{ quote: "Un pacco ha almeno un articolo", source: "Intervista.docx", said_by: "Responsabile" }];
      declared = [
        { rule: { ...BEFORE, kind: "linked_count", step: null, other: null, minimum: 1, linked: { type: "Articolo", every: true } }, sentence: null, sources },
        { rule: null, sentence: "Niente pagamento senza merce", sources: [{ ...sources[0], quote: "Niente pagamento senza merce" }] },
      ];
      const user = renderStep();
      const list = within(await screen.findByRole("region", { name: "Regole dichiarate nelle fonti" }));
      await user.click(list.getByRole("button", { name: /^Aggiungi e verifica/ }));
      expect(await screen.findByText("Violata")).toBeInTheDocument();
      expect(server.rules[0]?.sources).toEqual(sources);
      expect(screen.queryByRole("button", { name: /^Aggiungi e verifica/ })).toBeNull();

      await user.click(screen.getByRole("button", { name: /^Interpreta testo:/ }));
      expect(screen.getByLabelText("Nuova regola")).toHaveValue("Niente pagamento senza merce");
      await user.click(screen.getByRole("button", { name: "Interpreta testo" }));
      await user.click(within(await screen.findByRole("region", { name: "Regola interpretata" })).getByRole("button", { name: "Salva e verifica" }));
      await vi.waitFor(() => expect(server.rules).toHaveLength(2));
      expect(server.rules[1]?.sources).toEqual([{ ...sources[0], quote: "Niente pagamento senza merce" }]);
    });

    it("keeps proposing the second rule of the same sentence, and gives no source to a sentence that was rewritten", async () => {
      const sources = [{ quote: "Ogni pacco ha un ordine e un articolo", source: "Intervista.docx", said_by: "" }];
      const one = (type: string) => ({ rule: { ...BEFORE, kind: "linked_count", step: null, other: null, minimum: 1, linked: { type, every: true } }, sentence: null, sources });
      declared = [one("Articolo"), one("Ordine"), { rule: null, sentence: "Niente pagamento senza merce", sources }];
      const user = renderStep();
      await user.click((await screen.findAllByRole("button", { name: /^Aggiungi e verifica/ }))[0] as HTMLElement);
      await screen.findByText("Violata");
      expect(screen.getAllByRole("button", { name: /^Aggiungi e verifica/ })).toHaveLength(1);

      await user.click(screen.getByRole("button", { name: /^Interpreta testo:/ }));
      await user.clear(screen.getByLabelText("Nuova regola"));
      await user.type(screen.getByLabelText("Nuova regola"), "altra regola");
      await user.click(screen.getByRole("button", { name: "Interpreta testo" }));
      await user.click(within(await screen.findByRole("region", { name: "Regola interpretata" })).getByRole("button", { name: "Salva e verifica" }));
      await vi.waitFor(() => expect(server.rules).toHaveLength(2));
      expect(server.rules[1]?.sources).toEqual([]);
      expect(screen.getByRole("button", { name: /^Interpreta testo:/ })).toBeInTheDocument();
    });
  });
});
