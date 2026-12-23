import { ROUTES } from "@/app/routes";

/** Il pannello degli scenari, aperto su questa proposta: chiede solo cio' che manca, poi la simula. */
export function measureProposal(projectId: string, processId: string, proposalId: string): string {
  return `${ROUTES.projects.simulation(projectId, processId)}?${new URLSearchParams({ panel: "scenarios", proposal: proposalId })}`;
}
