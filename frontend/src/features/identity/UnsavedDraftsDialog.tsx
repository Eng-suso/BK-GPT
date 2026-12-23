import { useTranslation } from "react-i18next";

import { Button } from "@/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/ui/dialog";

/** Uscire cancella le copie di lavoro da questo computer: se una non e' salvata, lo si dice prima. */
export function UnsavedDraftsDialog({ onStay, onLeave }: { onStay: () => void; onLeave: () => void }): React.JSX.Element {
  const { t } = useTranslation("common");
  return (
    <Dialog open onOpenChange={(open) => { if (!open) onStay(); }}>
      <DialogContent showCloseButton={false} className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{t("session.unsavedTitle")}</DialogTitle>
          <DialogDescription>{t("session.unsavedBody")}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          {/* Prima nel documento la scelta che non perde niente: e' li' che arriva il fuoco. */}
          <Button variant="outline" onClick={onStay}>{t("session.unsavedStay")}</Button>
          <Button variant="destructive" onClick={onLeave}>{t("session.unsavedLeave")}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
