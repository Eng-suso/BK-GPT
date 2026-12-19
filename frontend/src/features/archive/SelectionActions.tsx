import { useTranslation } from "react-i18next";
import { Archive, Trash2, X } from "lucide-react";

import { Button } from "@/ui/button";

type SelectionActionsProps = {
  count: number;
  onArchive: () => void;
  onDelete: () => void;
  onClear: () => void;
};

/**
 * Le azioni sui record spuntati: le stesse del menu di riga, per tutti insieme.
 *
 * Compare solo quando c'e' qualcosa di selezionato, sopra l'elenco: chi non
 * seleziona non vede niente di nuovo.
 */
export function SelectionActions({
  count,
  onArchive,
  onDelete,
  onClear,
}: SelectionActionsProps): React.JSX.Element | null {
  const { t } = useTranslation("common");
  if (count === 0) return null;
  return (
    <div
      role="toolbar"
      aria-label={t("lifecycle.bulk.toolbar")}
      className="ui-surface ui-surface-panel flex flex-wrap items-center gap-2 px-3 py-2"
    >
      <span className="text-body-sm font-semibold text-foreground tabular-nums" aria-live="polite">
        {count === 1 ? t("lifecycle.bulk.selectedOne") : t("lifecycle.bulk.selected", { count })}
      </span>
      <div className="ml-auto flex flex-wrap items-center gap-2">
        <Button type="button" variant="outline" size="sm" onClick={onArchive}>
          <Archive /> {t("lifecycle.actions.archive")}
        </Button>
        <Button type="button" variant="destructive" size="sm" onClick={onDelete}>
          <Trash2 /> {t("lifecycle.actions.delete")}
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={onClear}>
          <X /> {t("lifecycle.bulk.clear")}
        </Button>
      </div>
    </div>
  );
}
