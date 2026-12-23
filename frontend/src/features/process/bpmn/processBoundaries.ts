import { NS } from "../canvas-engine/types";

export type ProcessBoundary = { id: string; label: string; direction: "input" | "output" };

export function readProcessBoundaries(xml: string | null | undefined): ProcessBoundary[] | null {
  if (!xml) return null;
  const document = new DOMParser().parseFromString(xml, "text/xml");
  if (document.querySelector("parsererror")) return null;
  const processes = Array.from(document.getElementsByTagNameNS(NS.bpmn, "process"));
  if (!processes.length) return null;
  return processes.flatMap(process => Array.from(process.children).flatMap(element => {
    if (element.namespaceURI !== NS.bpmn || !["startEvent", "endEvent"].includes(element.localName)) return [];
    const id = element.getAttribute("id");
    const label = element.getAttribute("name")?.trim();
    return id && label ? [{ id, label, direction: element.localName === "startEvent" ? "input" : "output" } as const] : [];
  }));
}

export function boundaryKey(label: string): string {
  return label.normalize("NFC").trim().replace(/\s+/gu, " ").toLowerCase();
}
