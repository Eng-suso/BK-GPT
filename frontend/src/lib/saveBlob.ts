/** Fa salvare al browser un file gia' scaricato. */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  // Firefox e alcune versioni di Safari scaricano solo da un link nella pagina,
  // e annullano il download se l'URL sparisce subito dopo il clic.
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
