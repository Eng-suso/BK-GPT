import { useCallback, useEffect, useRef, useState } from "react";
import type { DeliRCanvas } from "./DeliRCanvas";
import type { Sheet } from "./sheets";

type SheetViewer = Pick<DeliRCanvas, "sheets" | "openSheet" | "sheetOf" | "on">;
type Sheets = { open: string | null; trail: Sheet[]; siblings: Sheet[] };
const NONE: Sheets = { open: null, trail: [], siblings: [] };

/**
 * I fogli di un disegno in sola lettura: si apre una fase con un doppio clic o
 * dalla barra, e chi sceglie un elemento da fuori si ritrova sul suo foglio.
 */
export function useViewerSheets({ getViewer, onLeave, onOpened, onError }: {
  getViewer: () => SheetViewer | null;
  /** Prima del cambio: cio' che sta sopra il disegno va tolto. */
  onLeave: () => void;
  onOpened: () => void;
  onError: (error: unknown) => void;
}) {
  const [sheets, setSheets] = useState<Sheets>(NONE);
  const callbacks = useRef({ getViewer, onLeave, onOpened, onError });
  useEffect(() => { callbacks.current = { getViewer, onLeave, onOpened, onError }; });

  const refresh = useCallback(() => setSheets(callbacks.current.getViewer()?.sheets ?? NONE), []);
  const openSheet = useCallback(async (sheet: string | null) => {
    const viewer = callbacks.current.getViewer();
    if (!viewer || viewer.sheets.open === sheet) return;
    callbacks.current.onLeave();
    try {
      await viewer.openSheet(sheet);
      if (callbacks.current.getViewer() !== viewer) return;
      setSheets(viewer.sheets);
      callbacks.current.onOpened();
    } catch (error) {
      callbacks.current.onError(error);
    }
  }, []);
  const revealed = useRef<string | null>(null);
  /**
   * Porta sul foglio dell'elemento appena scelto. Una volta sola per scelta: chi
   * poi cambia foglio da se' non viene riportato indietro.
   */
  const reveal = useCallback((id: string | null) => {
    if (revealed.current === id) return;
    revealed.current = id;
    const sheet = id ? callbacks.current.getViewer()?.sheetOf(id) : undefined;
    if (sheet !== undefined) void openSheet(sheet);
  }, [openSheet]);
  /** Da chiamare una volta su ogni visualizzatore nuovo. */
  const listen = useCallback((viewer: SheetViewer) => {
    viewer.on("delir.sheet.open", (event) => {
      const id = (event as { element?: { id: string } }).element?.id;
      if (id) void openSheet(id);
    });
  }, [openSheet]);
  return { sheets, refresh, openSheet, reveal, listen };
}
