import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import "@/lib/i18n";
import type { ClaimRelation, ProjectSource } from "@/contracts/workspace";

const relationsQuery = vi.fn();

const decide = vi.fn();

vi.mock("../api", () => ({
  useDecideRelation: () => ({ mutateAsync: decide, isPending: false }),
  useSourceRelationsQuery: (...args: unknown[]) => relationsQuery(...args),
}));

const { SourceRelationsSection } = await import("./SourceRelationsSection");

const SOURCE: ProjectSource = {
  id: "src-procedura",
  projectId: "p-1",
  clientId: null,
  processId: "proc-1",
  name: "procedura.md",
  type: "File",
  meta: "",
  roles: ["process_evidence"],
  retention: "persistent",
  scopes: [],
  status: "approved",
  byteSize: 42,
  acquisitionStatus: "done",
  acquisitionError: null,
  claimsStatus: "done",
  claimsError: null,
  reconcileStatus: "done",
};

const DIVERGENCE: ClaimRelation = {
  id: 1,
  kind: "divergence",
  divergenceType: "incompatible",
  reasons: [],
  explanation: "Le soglie di approvazione sono diverse.",
  decision: null,
  claim: {
    claimId: 11,
    sourceId: "src-procedura",
    sourceName: "procedura.md",
    processName: "Acquisti",
    statement: "Il CFO approva gli ordini sopra i 30.000 EUR.",
    anchorRef: "§2",
    quote: "Il CFO approva gli ordini sopra i 30.000 EUR.",
    quoteVerified: true,
  },
  other: {
    claimId: 3,
    sourceId: "src-intervista",
    sourceName: "intervista.docx",
    processName: "Pagamenti",
    statement: "Il CFO approva solo oltre 50.000 EUR.",
    anchorRef: "p.2",
    quote: "sopra i cinquantamila li vede il CFO",
    quoteVerified: false,
  },
};

const CORROBORATION: ClaimRelation = {
  ...DIVERGENCE,
  id: 2,
  kind: "corroboration",
  divergenceType: null,
  claim: { ...DIVERGENCE.claim, claimId: 12, statement: "Le fatture si registrano in SAP." },
  other: { ...DIVERGENCE.other, claimId: 4, anchorRef: "p.5" },
};

describe("SourceRelationsSection", () => {
  it("una divergenza mostra le due affermazioni, ognuna con file, ancora e citazione", () => {
    relationsQuery.mockReturnValue({ isLoading: false, isError: false, data: [DIVERGENCE, CORROBORATION] });
    render(<SourceRelationsSection source={SOURCE} />);

    const item = screen.getByText("Incompatibili").closest("li") as HTMLElement;
    expect(within(item).getByText("Questo file")).toBeInTheDocument();
    expect(within(item).getByText("intervista.docx")).toBeInTheDocument();
    expect(within(item).getByText("Il CFO approva solo oltre 50.000 EUR.")).toBeInTheDocument();
    expect(within(item).getByText("p.2")).toBeInTheDocument();
    expect(within(item).getByText("citazione da controllare")).toBeInTheDocument();
    expect(within(item).getByText("Le soglie di approvazione sono diverse.")).toBeInTheDocument();

    expect(screen.getByText("Divergenze (1)")).toBeInTheDocument();
    expect(screen.getByText("Confermate da altri file (1)")).toBeInTheDocument();
    expect(screen.getByText("Confermata da intervista.docx")).toBeInTheDocument();
  });

  it("dice quando le regole hanno indebolito una divergenza", () => {
    relationsQuery.mockReturnValue({
      isLoading: false,
      isError: false,
      data: [{ ...DIVERGENCE, divergenceType: "scope_difference", reasons: ["ambiti diversi"] }],
    });
    render(<SourceRelationsSection source={SOURCE} />);
    expect(screen.getByText("Ambiti diversi")).toBeInTheDocument();
    expect(screen.getByText(/più grave: ambiti diversi/)).toBeInTheDocument();
  });

  it("durante il confronto lo dice; finito senza relazioni lo dice; un errore di lettura e' un errore", () => {
    relationsQuery.mockReturnValue({ isLoading: false, isError: false, data: undefined });
    const { rerender } = render(<SourceRelationsSection source={{ ...SOURCE, reconcileStatus: "pending" }} />);
    expect(screen.getByRole("status")).toHaveTextContent("DeliR confronta");

    relationsQuery.mockReturnValue({ isLoading: false, isError: false, data: [] });
    rerender(<SourceRelationsSection source={SOURCE} />);
    expect(screen.getByText(/Nessun altro file/)).toBeInTheDocument();

    relationsQuery.mockReturnValue({ isLoading: false, isError: true, data: undefined });
    rerender(<SourceRelationsSection source={SOURCE} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Impossibile leggere il confronto");
  });

  it("un confronto fallito lo dice, e mostra le relazioni scritte da altri file", () => {
    relationsQuery.mockReturnValue({ isLoading: false, isError: false, data: [DIVERGENCE] });
    render(<SourceRelationsSection source={{ ...SOURCE, reconcileStatus: "failed" }} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Confronto non riuscito");
    expect(screen.getByText("Incompatibili")).toBeInTheDocument();
  });

  it("senza affermazioni o prima del confronto la sezione non c'e'", () => {
    relationsQuery.mockReturnValue({ isLoading: false, isError: false, data: undefined });
    const { container, rerender } = render(
      <SourceRelationsSection source={{ ...SOURCE, reconcileStatus: null }} />,
    );
    expect(container).toBeEmptyDOMElement();
    rerender(<SourceRelationsSection source={{ ...SOURCE, claimsStatus: "pending" }} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("la versione valida", () => {
  const show = (relation: Partial<ClaimRelation> = {}, source: Partial<ProjectSource> = {}) => {
    relationsQuery.mockReturnValue({ isLoading: false, isError: false, data: [{ ...DIVERGENCE, ...relation }, CORROBORATION] });
    render(<SourceRelationsSection source={{ ...SOURCE, ...source }} />);
    return userEvent.setup();
  };
  const open = async (user: ReturnType<typeof userEvent.setup>, label: RegExp) => {
    await user.click(screen.getByRole("button", { name: label }));
    return screen.getByRole("dialog", { name: "Versione valida" });
  };
  beforeEach(() => { decide.mockReset().mockResolvedValue(undefined); });

  it("senza scelta non salva; con la scelta manda la nota ripulita e chiude", async () => {
    const user = show();
    // Una conferma non ha niente da decidere: un pulsante solo.
    const dialog = await open(user, /Indica la versione valida/);
    await user.click(within(dialog).getByRole("button", { name: "Salva modifiche" }));
    expect(within(dialog).getByText("Seleziona una versione.")).toBeInTheDocument();
    expect(decide).not.toHaveBeenCalled();

    await user.click(within(dialog).getByRole("radio", { name: /intervista.docx/ }));
    await user.type(within(dialog).getByLabelText("Nota"), "  Confermato dal CFO ");
    await user.click(within(dialog).getByRole("button", { name: "Salva modifiche" }));
    expect(decide).toHaveBeenCalledWith({ holds: "other", note: "Confermato dal CFO" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("una scelta fatta si legge, si riapre com'era e si annulla", async () => {
    const user = show({ decision: { holds: "both", note: "Due sedi" } });
    expect(screen.getByText("Entrambe, in casi diversi")).toBeInTheDocument();
    expect(screen.getByText("Due sedi")).toBeInTheDocument();
    const dialog = await open(user, /Modifica/);
    expect(within(dialog).getByRole("radio", { name: /Entrambe/ })).toBeChecked();
    expect(within(dialog).getByLabelText("Nota")).toHaveValue("Due sedi");
    expect(within(dialog).getByLabelText("Nota")).toHaveAttribute("maxlength", "1000");
    await user.click(within(dialog).getByRole("button", { name: "Annulla la scelta" }));
    expect(decide).toHaveBeenCalledWith(null);
  });

  it("se il salvataggio non riesce lo dice e tiene cio' che era scritto", async () => {
    decide.mockRejectedValue(new Error("rete"));
    const user = show();
    const dialog = await open(user, /Indica la versione valida/);
    await user.click(within(dialog).getByRole("radio", { name: /Questo file/ }));
    await user.click(within(dialog).getByRole("button", { name: "Salva modifiche" }));
    expect(within(dialog).getByText(/Salvataggio non riuscito|rete/)).toBeInTheDocument();
    expect(within(dialog).getByRole("radio", { name: /Questo file/ })).toBeChecked();
  });

  it("dice di quale processo e' ogni versione e che cosa e' rimasto fuori dal confronto", () => {
    show({}, { reconcileError: "12 affermazioni non confrontate." });
    expect(screen.getByText("Processo: Pagamenti")).toBeInTheDocument();
    expect(screen.getByText("12 affermazioni non confrontate.")).toBeInTheDocument();
  });
});
