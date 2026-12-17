import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type React from "react";
import { describe, expect, it, vi } from "vitest";

import "@/lib/i18n";

const projectOptions: Array<{ id: string; enabled?: boolean }> = [];
const sourceOptions: Array<{ id: string; enabled?: boolean }> = [];

vi.mock("@/features/projects/api", () => ({
  useProjectsQuery: () => ({
    isLoading: false,
    isError: false,
    data: [{ id: "p-acquisti", name: "Riorganizzazione acquisti", client: "Esaote", processItems: [] }],
  }),
  useProjectQuery: (id: string, options: { enabled?: boolean } = {}) => {
    projectOptions.push({ id, enabled: options.enabled });
    return { isLoading: false, isError: false, data: undefined };
  },
  useProjectSourcesQuery: (id: string, options: { enabled?: boolean } = {}) => {
    sourceOptions.push({ id, enabled: options.enabled });
    return { isLoading: false, isError: false, data: [] };
  },
}));

const { AttachmentPicker } = await import("./AttachmentPicker");

function wrap(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

describe("AttachmentPicker", () => {
  it("dalla chat del consulente non legge un progetto finche' non e' scelto", async () => {
    projectOptions.length = 0;
    sourceOptions.length = 0;
    wrap(<AttachmentPicker kind="source" scope={{ type: "consultant" }} onPick={vi.fn()} onClose={vi.fn()} />);

    // Un id vuoto era `GET /projects/` e `GET /projects//sources`.
    expect(projectOptions.every((call) => call.id !== "" || call.enabled === false)).toBe(true);
    expect(sourceOptions.every((call) => call.id !== "" || call.enabled === false)).toBe(true);

    await userEvent.click(screen.getByText("Riorganizzazione acquisti"));

    await waitFor(() => expect(sourceOptions.at(-1)).toEqual({ id: "p-acquisti", enabled: true }));
  });

  it("chiuso non legge niente, anche con il progetto nello scope", () => {
    projectOptions.length = 0;
    sourceOptions.length = 0;
    wrap(
      <AttachmentPicker
        kind={null}
        scope={{ type: "project", projectId: "p-acquisti", projectName: "Acquisti" }}
        onPick={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    expect(projectOptions.at(-1)).toEqual({ id: "p-acquisti", enabled: false });
    expect(sourceOptions.at(-1)).toEqual({ id: "p-acquisti", enabled: false });
  });
});
