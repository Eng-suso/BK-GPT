import { useState } from "react";
import { useTranslation } from "react-i18next";

import { toBrief } from "@/lib/brief";
import { cn } from "@/lib/utils";

export type BriefListProps = {
  items: string[];
  /** Quante voci si vedono prima di chiedere le altre. */
  limit?: number;
  icon?: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
  iconClassName?: string;
  /** L'ordine conta: le voci si numerano. */
  ordered?: boolean;
  className?: string;
};

/**
 * Poche voci corte, con il resto a un clic: il testo intero di una voce lunga e
 * le voci oltre le prime. Niente si perde, niente si impone.
 */
export function BriefList({ items, limit = 3, icon: Icon, iconClassName, ordered, className }: BriefListProps): React.JSX.Element {
  const { t } = useTranslation("common");
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState<ReadonlySet<number>>(new Set());
  const List = ordered ? "ol" : "ul";
  const hidden = items.length - limit;
  const toggle = (index: number) =>
    setOpen((current) => {
      const next = new Set(current);
      if (!next.delete(index)) next.add(index);
      return next;
    });

  return (
    <div className={cn("flex flex-col items-start", className)}>
      <List className="flex w-full flex-col">
        {(all ? items : items.slice(0, limit)).map((item, index) => {
          const { title, detail } = toBrief(item);
          const expanded = open.has(index);
          return (
            <li key={`${index}-${item}`} className="flex items-start gap-2.5 border-b border-border/60 py-2 text-body-sm leading-snug text-foreground last:border-b-0">
              {ordered ? (
                <span aria-hidden className="grid size-5 flex-none place-items-center rounded-full bg-muted text-micro font-semibold tabular-nums text-muted-foreground">{index + 1}</span>
              ) : Icon ? (
                <Icon aria-hidden className={cn("mt-0.5 size-3.5 flex-none text-muted-foreground", iconClassName)} />
              ) : null}
              <span className="min-w-0 [overflow-wrap:anywhere]">
                {expanded && detail ? detail : title}
                {detail ? (
                  <button type="button" aria-expanded={expanded} onClick={() => toggle(index)} className="ml-1.5 rounded-sm text-xs font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring">
                    {t(expanded ? "brief.less" : "brief.more")}
                  </button>
                ) : null}
              </span>
            </li>
          );
        })}
      </List>
      {hidden > 0 ? (
        <button type="button" aria-expanded={all} onClick={() => setAll(!all)} className="mt-1 rounded-sm py-1 text-xs font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring">
          {all ? t("brief.showLess") : t("brief.showMore", { count: hidden })}
        </button>
      ) : null}
    </div>
  );
}
