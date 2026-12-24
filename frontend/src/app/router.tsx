import { createBrowserRouter, Navigate } from "react-router-dom";

import { AppLayout } from "@/app/AppLayout";
import { NotFoundPage } from "@/app/NotFoundPage";
import { StandaloneLayout } from "@/app/StandaloneLayout";
import { DEFAULT_ROUTE } from "@/app/routes";
import {
  ArchivePage,
  ClientDetailPage,
  ClientsListPage,
  ConsultantPage,
  HandoverPage,
  HomePage,
  MacroProcessPage,
  ModelsPage,
  OwnerDashboardPage,
  ProcessStudioPage,
  ProjectDetailPage,
  ProjectsListPage,
  SettingsPage,
  SimulationLayout,
} from "@/app/screens";

/**
 * Library-mode router. Data is owned by TanStack Query, not RR loaders.
 * `/projects` is migrated (Step 6); the other routes still mount the
 * pre-migration feature pages, swapped one at a time.
 */
export const router = createBrowserRouter([
  {
    // Il cruscotto del responsabile lo legge il cliente: niente navigazione
    // di DeliR intorno.
    element: <StandaloneLayout />,
    children: [
      {
        path: "projects/:projectId/processes/:processId/handover/dashboard",
        element: <OwnerDashboardPage />,
      },
    ],
  },
  {
    element: <AppLayout />,
    children: [
      { index: true, element: <Navigate to={DEFAULT_ROUTE} replace /> },
      { path: "home", element: <HomePage /> },
      { path: "consultant", element: <ConsultantPage /> },
      { path: "clients", element: <ClientsListPage /> },
      { path: "clients/:clientId", element: <ClientDetailPage /> },
      { path: "clients/:clientId/macro-processes/:macroId", element: <MacroProcessPage /> },
      { path: "projects", element: <ProjectsListPage /> },
      { path: "projects/:projectId", element: <ProjectDetailPage /> },
      {
        path: "projects/:projectId/processes/:processId",
        element: <ProcessStudioPage />,
      },
      {
        path: "projects/:projectId/processes/:processId/simulation",
        element: <SimulationLayout />,
        // Il layout non ha <Outlet/>: legge la sezione e il run dall'URL e
        // disegna sempre lo stesso spazio di lavoro. Le sotto-rotte esistono
        // solo perche' gli indirizzi profondi (anche quelli vecchi) non
        // finiscano su "pagina inesistente".
        children: [
          { index: true, element: null },
          ...[
            "workspace", "workspace/:runId", "overview", "scenario",
            "replay", "replay/:runId", "dashboard", "dashboard/:runId",
            "heatmap", "heatmap/:runId", "compare", "insights", "insights/:runId",
          ].map((path) => ({ path, element: null })),
        ],
      },
      {
        path: "projects/:projectId/processes/:processId/handover",
        element: <HandoverPage />,
      },
      { path: "models", element: <ModelsPage /> },
      { path: "archive", element: <ArchivePage /> },
      { path: "settings", element: <SettingsPage /> },
      // Non un `Navigate`: un indirizzo che non esiste lo dice, e resta nella
      // cronologia, cosi' il tasto indietro torna da dove si veniva.
      { path: "*", element: <NotFoundPage /> },
    ],
  },
]);
