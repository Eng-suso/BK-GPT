import { useEffect, useRef } from "react";
import { Layers } from "lucide-react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";

import type { MacroProcess, ProjectProcess } from "@/contracts/workspace";
import "@/features/process/split/split.css";
import { flowInside } from "../macroProcesses";

type MacroProcessBarProps = { macro: MacroProcess; processes: ProjectProcess[]; back: string; processId: string; view: string };

/** Sopra il disegno, per chi arriva da un macroprocesso: il ritorno e gli altri processi, nell'ordine in cui si lavora. */
export function MacroProcessBar({ macro, processes, back, processId, view }: MacroProcessBarProps): React.JSX.Element {
  const { t } = useTranslation("projects");
  const strip = useRef<HTMLOListElement>(null);
  useEffect(() => {
    // Su uno schermo stretto la scheda aperta puo' stare fuori dalla riga.
    const list = strip.current;
    const open = list?.querySelector<HTMLElement>('[aria-current="page"]');
    if (list && open) list.scrollLeft = open.offsetLeft - (list.clientWidth - open.offsetWidth) / 2;
  }, [processId]);
  return (
    <nav className="split-tabs" aria-label={t("macroPage.tabs", { name: macro.name })}>
      <ol ref={strip}>
        <li><Link to={back} className="split-tab"><Layers aria-hidden className="size-4" /><span className="split-tab-name" title={macro.name}>{macro.name}</span></Link></li>
        {processes.map((process, index) => (
          <li key={process.id}>
            <Link to={flowInside(macro.id, process, view)} className="split-tab" aria-current={process.id === processId ? "page" : undefined}>
              <span className="split-number" aria-hidden>{index + 1}</span><span className="split-tab-name" title={process.name}>{process.name}</span>
            </Link>
          </li>
        ))}
      </ol>
    </nav>
  );
}
