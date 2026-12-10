import { fetchBpmnModel } from "../api";
import { buildInitialProcessDiagram } from "../initialProcessDiagram";

export function downloadBpmn(xml: string, processName: string): void {
  const fileName = `${processName || "processo"}.bpmn`
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
  const url = URL.createObjectURL(new Blob([xml], { type: "application/xml" }));
  const link = document.createElement("a");

  link.href = url;
  link.download = `${fileName || "processo"}.bpmn`;
  link.click();
  URL.revokeObjectURL(url);
}

/**
 * Accepts any file whose content is BPMN XML, whatever its extension: a valid
 * diagram saved as `.bpm` must still open. Only content that is not XML is
 * refused, with the way out for the common case (a Bizagi project archive).
 */
export function assertBpmnXml(xml: string): void {
  const content = xml.trimStart();

  if (content.startsWith("PK")) {
    throw new Error(
      "Questo file è un progetto compresso (per esempio Bizagi .bpm), non un BPMN. Aprilo nel programma che l'ha creato, esportalo come BPMN 2.0 (.bpmn) e importa quel file.",
    );
  }
  if (!content.startsWith("<") || !/<([\w-]+:)?definitions[\s/>]/.test(content)) {
    throw new Error(
      "Il file non contiene un diagramma BPMN 2.0. Scegli un file .bpmn o .xml esportato da un modellatore BPMN.",
    );
  }
}

export function formatVersionDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;

  return date.toLocaleString("it-IT", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export type InitialBpmnModel = {
  xml: string;
  /** The saved version the XML comes from; `null` for the starter diagram. */
  versionId: number | null;
};

/** The model's stored XML and version, or a starter diagram for an empty model. */
export async function loadInitialModel(
  bpmnModelId: string,
  processName: string,
): Promise<InitialBpmnModel> {
  // A failed request is not an empty process. Let the canvas show the error
  // instead of presenting an editable starter model over an existing diagram.
  const model = await fetchBpmnModel(bpmnModelId);
  return {
    xml: model.xml?.trim() || buildInitialProcessDiagram(processName),
    versionId: model.versionId,
  };
}
