import { useTranslation } from "react-i18next";

import { Button } from "@/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/ui/dialog";

/** "Sei ancora qui?", due minuti prima che la sessione si chiuda da sola. */
export function IdleWarning({ onStay, onLeave }: { onStay: () => void; onLeave: () => void }): React.JSX.Element {
  const { t } = useTranslation("common");
  return (
    <Dialog open onOpenChange={(open) => { if (!open) onStay(); }}>
      <DialogContent showCloseButton={false} className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{t("session.idleTitle")}</DialogTitle>
          <DialogDescription>{t("session.idleBody")}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" onClick={onLeave}>{t("session.leaveNow")}</Button>
          <Button autoFocus onClick={onStay}>{t("session.stay")}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
