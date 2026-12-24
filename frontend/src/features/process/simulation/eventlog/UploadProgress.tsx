import { ProgressBar } from "@/components/data";

export function Progress({ label, share, note }: { label: string; share: number; note?: string }): React.JSX.Element {
  return (
    <div className="sim-eventlog-progress">
      <strong role="status">{label}</strong>
      <ProgressBar value={Math.round(share * 100)} label={label} width={220} />
      {note && <p className="sim-eventlog-hint">{note}</p>}
    </div>
  );
}
