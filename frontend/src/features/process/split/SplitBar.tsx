import { useEffect, useRef } from "react";
import { FileText, Layers, Split } from "lucide-react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";

import { ROUTES } from "@/app/routes";
import type { Project, ProjectProcess } from "@/contracts/workspace";
import { Button } from "@/ui/button";
import type { ProcessView } from "../ProcessWorkspace";
import type { SplitState } from "./api";
import { familyOf } from "./splitPlan";
import "./split.css";

/**
 * I processi nati da uno solo, come schede: ognuna apre il suo, e si torna alla vista
 * d'insieme. Finché il consulente non ha scelto, al loro posto c'è la proposta.
 */
export function SplitBar({ project, process, view, split }: { project: Project; process: ProjectProcess; view: ProcessView; split?: SplitState }) {
  const { t } = useTranslation("process");
  const strip = useRef<HTMLOListElement>(null);
  const family = familyOf(project.processItems, process.id);
  useEffect(() => {
    // Su uno schermo stretto la scheda aperta può stare fuori dalla riga.
    const list = strip.current;
    const open = list?.querySelector<HTMLElement>('[aria-current="page"]');
    if (list && open) list.scrollLeft = open.offsetLeft - (list.clientWidth - open.offsetWidth) / 2;
  }, [process.id, view]);
  const hrefOf = (id: string, target: ProcessView) => `${ROUTES.projects.process(project.id, id)}?view=${target}`;

  if (!family) {
    if (view === "split" || !split || split.decision || split.recommended !== "separate") return null;
    return <div className="split-notice" role="status">
      <Split aria-hidden className="size-4" />
      <p><strong>{t("split.notice", { count: split.proposal.length })}</strong> <span>{t("split.noticeHelp", { count: new Set(split.proposal.map(one => one.unit)).size })}</span></p>
      <Button size="sm" variant="outline" className="min-h-9" asChild><Link to={hrefOf(process.id, "split")}>{t("split.review")}</Link></Button>
    </div>;
  }

  const { origin, parts } = family;
  const here = view === "split" ? "canvas" : view;
  const tab = (key: string, to: string, current: boolean, content: React.ReactNode) =>
    <li key={key}><Link to={to} className="split-tab" aria-current={current ? "page" : undefined}>{content}</Link></li>;
  return <nav className="split-tabs" aria-label={t("split.tabs", { name: origin.name })}>
    <ol ref={strip}>
      {tab("overview", hrefOf(origin.id, "split"), process.id === origin.id && view === "split", <><Layers aria-hidden className="size-4" />{t("split.overview")}</>)}
      {parts.map((part, index) => tab(part.id, hrefOf(part.id, here), part.id === process.id, <><span className="split-number" aria-hidden>{index + 1}</span><span className="split-tab-name" title={part.name}>{part.name}</span></>))}
      {tab("whole", hrefOf(origin.id, here), process.id === origin.id && view !== "split", <><FileText aria-hidden className="size-4" />{t("split.whole")}</>)}
    </ol>
  </nav>;
}
