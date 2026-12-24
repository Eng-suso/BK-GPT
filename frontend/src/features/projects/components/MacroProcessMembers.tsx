import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { StatusIndicator } from "@/components/status";
import type { MacroProcess, ProjectProcess } from "@/contracts/workspace";
import { flowInside } from "../macroProcesses";
import type { Passage } from "../processLinks";
import { processStatusTone } from "../types";

type MacroProcessMembersProps = { macro: MacroProcess; processes: ProjectProcess[]; passages: Passage[]; selectedId?: string };

/** I processi nell'ordine in cui si lavora: chi ne risponde, a che punto sono, da chi ricevono e a chi consegnano. */
export function MacroProcessMembers({ macro, processes, passages, selectedId }: MacroProcessMembersProps): React.JSX.Element {
  const { t } = useTranslation("projects");
  const manyProjects = new Set(processes.map((process) => process.projectId)).size > 1;
  return (
    <ol className="grid gap-2">
      {processes.map((process, index) => {
        const onward = passages.filter(({ saved }) => !saved?.goes_back);
        const rows = [
          ["receives", onward.filter(({ to }) => to.id === process.id).map(({ from }) => from.name)],
          ["delivers", onward.filter(({ from }) => from.id === process.id).map(({ to }) => to.name)],
          ["sendsBack", passages.filter(({ from, saved }) => saved?.goes_back && from.id === process.id).map(({ to }) => to.name)],
        ] as const;
        return (
          <li key={process.id} className="macro-member" data-selected={process.id === selectedId || undefined}>
            <span aria-hidden className="macro-member-number">{index + 1}</span>
            <div className="min-w-0">
              <Link to={flowInside(macro.id, process)} data-process={process.id} className="macro-member-name">{process.name}<ArrowRight aria-hidden className="ms-1.5 inline size-3.5 align-[-2px] text-muted-foreground" /></Link>
              <p className="text-xs text-muted-foreground">{[process.owner || t("architecture.noOwner"), process.processArea !== process.owner && process.processArea, manyProjects && process.projectName].filter(Boolean).join(" · ")}</p>
              <StatusIndicator className="mt-1 text-xs" tone={processStatusTone(process.status)} label={process.status} />
            </div>
            <dl className="macro-member-flow">
              {rows.map(([key, names]) => names.length ? (
                <div key={key}><dt>{t(`macroPage.${key}`)}</dt><dd>{names.join(", ")}</dd></div>
              ) : null)}
            </dl>
          </li>
        );
      })}
    </ol>
  );
}
