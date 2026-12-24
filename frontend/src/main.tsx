import React from "react";
import ReactDOM from "react-dom/client";

// Fonts (self-hosted, replaces the Inter <link> in index.html)
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "@fontsource-variable/hanken-grotesk";

// Design token system — order matters: primitive -> semantic -> Tailwind bridge -> legacy
import "../styles/tokens/primitive.css";
import "../styles/tokens/semantic.css";
import "./styles/globals.css";
import "./styles/theme.css";
import "./styles/materials.css";
import "./features/process/process.css";
import "./features/process/simulation/simulation.css";
import "./features/chat/chat.css";

import { AppProviders } from "./app/providers";
import { warmLandingScreens } from "./app/warmScreens";
import { translationsReady } from "./lib/i18n";

const rootElement = document.getElementById("root");
if (rootElement) {
  void translationsReady.then(() =>
    ReactDOM.createRoot(rootElement).render(
      <React.StrictMode>
        <AppProviders />
      </React.StrictMode>,
    ),
  );
  // Le schermate d'ingresso si chiedono appena il browser e' libero: caricare a
  // richiesta non deve diventare un'attesa su `/projects`, dove si atterra
  // sempre.
  warmLandingScreens();
}
