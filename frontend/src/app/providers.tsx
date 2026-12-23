import React, { useEffect } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "react-router-dom";
import { I18nextProvider } from "react-i18next";

import { router } from "@/app/router";
import { LocalAuthGate } from "@/app/LocalAuthGate";
import { ErrorBoundary } from "@/components/feedback";
import { PeriodProvider } from "@/features/period/PeriodContext";
import { i18n } from "@/lib/i18n";
import { queryClient } from "@/lib/query";
import { onWorkspaceChanged } from "@/lib/workspaceEvents";

export const AppProviders: React.FC = () => {
  // Un turno di chat puo' cambiare progetti, processi e clienti: le schermate
  // aperte li rileggono, senza che il consulente ricarichi la pagina.
  useEffect(
    () =>
      onWorkspaceChanged(() => {
        void queryClient.invalidateQueries({ queryKey: ["projects"] });
        void queryClient.invalidateQueries({ queryKey: ["clients"] });
      }),
    [],
  );
  return (
    <QueryClientProvider client={queryClient}>
      <I18nextProvider i18n={i18n}>
        {/* La seconda rete, per quello che si rompe sopra le rotte: un
            provider, il router stesso. Dentro la shell c'è già quella che
            tiene in piedi la navigazione. */}
        <ErrorBoundary>
          <LocalAuthGate>
            <PeriodProvider>
              <RouterProvider router={router} />
            </PeriodProvider>
          </LocalAuthGate>
        </ErrorBoundary>
      </I18nextProvider>
    </QueryClientProvider>
  );
};
