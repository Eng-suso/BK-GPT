import { useTranslation } from "react-i18next";
import { Undo2 } from "lucide-react";

import { VocabularySelect } from "@/components/form";
import { StatusIndicator, type StatusTone } from "@/components/status";
import { Button } from "@/ui/button";
import { QUANTITIES, type Quantity, type Statement } from "./api";
import type { Change } from "./useChange";
import { Statements } from "./Statements";
import { capital, type CheckedSide } from "./view";

const TONES: Record<string, StatusTone> = { holds: "ok", broken: "danger", never_more: "neutral", unstated: "pending" };

/** Le relazioni fra oggetti: quante per ognuno, chi lo dice e che cosa mostrano i dati. */
export function Relations({ links, statements, change }: {
  links: CheckedSide[][];
  statements: Map<string, Statement>;
  change: Change;
}): React.JSX.Element {
  const { t } = useTranslation("projects");
  if (links.length === 0) return <p className="py-2 text-xs text-muted-foreground">{t("objectModel.links.empty")}</p>;
  return (
    <ul className="flex flex-col gap-3">
      {links.map((sides) => (
        <li key={`${sides[0].object}|${sides[0].other}`} className="ui-surface ui-surface-panel flex flex-col px-4 py-3">
          <h4 className="text-body-sm font-semibold text-foreground">{capital(sides[0].objectName)} – {capital(sides[0].otherName)}</h4>
          {sides.map((side) => <Side key={side.object} side={side} statements={statements} change={change} />)}
        </li>
      ))}
    </ul>
  );
}

function Side({ side, statements, change }: { side: CheckedSide; statements: Map<string, Statement>; change: Change }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const { objectName: object, otherName: other } = side;
  const cited = side.stated.flatMap((one) => {
    const statement = statements.get(one.statement_id);
    return statement ? [{ statement, quantity: one.quantity }] : [];
  });
  return (
    <div className="grid grid-cols-1 gap-x-5 gap-y-2 border-t border-border/60 py-3 first-of-type:mt-2 last:pb-0 sm:grid-cols-[minmax(0,13rem)_minmax(0,1fr)]">
      <div className="flex min-w-0 flex-col gap-1.5">
        <span className="text-xs text-muted-foreground">{t("objectModel.links.per", { object, other: capital(other) })}</span>
        <VocabularySelect
          aria-label={t("objectModel.links.quantity", { object, other })}
          value={side.quantity ?? ""}
          placeholder={t("objectModel.links.undeclared")}
          options={QUANTITIES.map((value) => ({ value, label: t(`objectModel.quantity.${value}`) }))}
          onChange={(value) => change.decide({ fact: { kind: "link", object, name: other, quantity: value as Quantity }, replaces: side.decision_id })}
        />
      </div>
      <div className="flex min-w-0 flex-col items-start gap-1.5">
        {side.disputed ? <StatusIndicator tone="warning" label={t("objectModel.finding.disputed")} /> : null}
        {side.checks.map((check) => (
          <div key={check.log.event_log_id} className="flex min-w-0 flex-col gap-0.5">
            <StatusIndicator tone={TONES[check.finding]} label={t(`objectModel.finding.${check.finding}`)} />
            <p className="text-xs leading-relaxed text-muted-foreground"><Evidence check={check} object={object} other={other} /></p>
          </div>
        ))}
        {side.decision_id ? (
          <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
            {t("objectModel.byConsultant")}
            <Button size="xs" variant="ghost" disabled={change.pending} aria-label={`${t("objectModel.undo")}: ${object}, ${other}`} onClick={() => change.forget(side.decision_id!)}>
              <Undo2 aria-hidden />{t("objectModel.undo")}
            </Button>
          </p>
        ) : null}
        <Statements items={cited} />
      </div>
    </div>
  );
}

/** I numeri del confronto: quanti oggetti, quanti ne ha ognuno, e gli esempi che contraddicono la dichiarazione. */
function Evidence({ check, object, other }: { check: CheckedSide["checks"][number]; object: string; other: string }): string {
  const { t } = useTranslation("projects");
  const least = check.without > 0 ? 0 : 1;
  return [
    t("objectModel.evidence.objects", { count: check.objects, object: capital(object) }),
    least === check.most ? t("objectModel.evidence.always", { other }) : t("objectModel.evidence.range", { other, least, most: check.most }),
    check.without > 0 && t("objectModel.evidence.without", { count: check.without, other }),
    check.several > 0 && t("objectModel.evidence.several", { count: check.several, other }),
    check.examples.length > 0 && t("objectModel.evidence.examples", { codes: check.examples.join(", ") }),
    check.log.name,
  ].filter(Boolean).join(" · ");
}
