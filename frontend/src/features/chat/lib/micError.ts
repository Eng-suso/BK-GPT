/**
 * Sceglie il messaggio da mostrare quando il microfono non parte.
 *
 * `getUserMedia` dice perche' ha fallito nel nome dell'errore: chi non ha un
 * microfono collegato non deve leggere che l'accesso e' stato negato.
 *
 * @param error - quello che ha lanciato `getUserMedia` o `MediaRecorder`
 * @returns la chiave di traduzione sotto `composer.audio`
 */
export function micErrorKey(error: unknown): "micMissing" | "micDenied" | "micUnavailable" {
  const name = error instanceof Error || error instanceof DOMException ? error.name : "";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "micMissing";
  if (name === "NotAllowedError" || name === "SecurityError") return "micDenied";
  return "micUnavailable";
}
