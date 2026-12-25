import type { BoardView } from "@/components/canvas/Board";

/** Dov'era il consulente nella pagina di un macroprocesso quando ha aperto un processo. */
type Place = { top: number; view: BoardView | null; processId: string | null };

const START: Place = { top: 0, view: null, processId: null };
const places = new Map<string, Place>();

export const placeIn = (macroId: string): Place => places.get(macroId) ?? START;

export function keepPlace(macroId: string, change: Partial<Place>): void {
  places.set(macroId, { ...placeIn(macroId), ...change });
}

export function forgetPlace(macroId: string): void {
  places.delete(macroId);
}
