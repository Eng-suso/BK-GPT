import { useTranslation } from "react-i18next";
import { ChevronRight, CircleAlert } from "lucide-react";

import type { Quantity, Statement } from "./api";

/** Le frasi che dicono un punto del modello, con la fonte e le sue parole. */
export function Statements({ items }: { items: { statement: Statement; quantity?: Quantity | null }[] }): React.JSX.Element | null {
  const { t } = useTranslation("projects");
  if (items.length === 0) return null;
  return (
    <details className="group min-w-0 text-xs">
      <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded-sm text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
        <ChevronRight aria-hidden className="size-3 group-open:rotate-90" />
        {t("objectModel.sources", { count: items.length })}
      </summary>
      <ul className="mt-1.5 flex flex-col gap-2">
        {items.map(({ statement, quantity }) => (
          <li key={statement.id} className="flex flex-col gap-0.5 border-l-2 border-border pl-3">
            <p className="text-body-sm leading-relaxed text-foreground">
              {quantity ? <strong className="font-medium">{t(`objectModel.quantity.${quantity}`)}: </strong> : null}
              {statement.text}
            </p>
            <p className="flex flex-wrap items-baseline gap-x-1.5 text-micro text-muted-foreground">
              <span>{[statement.source, statement.said_by].filter(Boolean).join(" · ")}</span>
              {statement.quote ? <q className="italic">{statement.quote}</q> : null}
              {statement.quote_verified ? null : (
                <span className="inline-flex items-center gap-0.5 text-[var(--amber-700)]">
                  <CircleAlert aria-hidden className="size-3" />{t("detail.sources.claims.unverified")}
                </span>
              )}
            </p>
          </li>
        ))}
      </ul>
    </details>
  );
}
