import { ChevronRight } from "lucide-react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { ROUTES } from "@/app/routes";
import type { MacroProcess, ProjectProcess } from "@/contracts/workspace";
import { processesInside } from "../macroProcesses";

type MacroProcessLinksProps = { macros: MacroProcess[]; shown: MacroProcess[]; processes: ProjectProcess[]; label: string };

/** Ogni macroprocesso con chi ne risponde e quanti processi contiene; quelli contenuti in un altro rientrano. */
export function MacroProcessLinks({ macros, shown, processes, label }: MacroProcessLinksProps): React.JSX.Element {
  const { t } = useTranslation("projects");
  const top = Math.min(...shown.map((macro) => macro.level));
  return (
    <ul aria-label={label} className="grid gap-2">
      {shown.map((macro) => (
        <li key={macro.id} style={{ paddingInlineStart: `${Math.min(macro.level - top, 3) * 20}px` }}>
          <Link to={ROUTES.clients.macroProcess(macro.client_id, macro.id)} className="macro-link">
            <span className="min-w-0 flex-1">
              <span className="block break-words text-sm font-medium">{macro.name}</span>
              <span className="block text-xs text-muted-foreground">{macro.owner || t("architecture.noOwner")} · {t("architecture.processCount", { count: processesInside(macros, macro, processes).length })}</span>
            </span>
            <ChevronRight aria-hidden className="size-4 shrink-0 text-muted-foreground" />
          </Link>
        </li>
      ))}
    </ul>
  );
}
