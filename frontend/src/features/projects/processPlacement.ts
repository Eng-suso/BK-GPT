import type { VisualTone } from "@/features/chat/lib/visualSpec";

const AREA_TONES = ["blue", "violet", "green", "amber", "red"] as const;

export function placementKey(label: string): string {
  return label.normalize("NFC").trim().toLowerCase();
}

export function processAreaTones(processes: { processArea?: string }[]) {
  const keys = [...new Set(processes.map(process => placementKey(process.processArea ?? "")).filter(Boolean))].sort();
  const tones = new Map<string, VisualTone>(keys.map((key, index) => [key, AREA_TONES[index % AREA_TONES.length]]));
  return (label: string | undefined): VisualTone => tones.get(placementKey(label ?? "")) ?? "neutral";
}
