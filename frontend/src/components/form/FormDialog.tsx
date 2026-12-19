import { useRef, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/ui/dialog";
import { Button } from "@/ui/button";
import { cn } from "@/lib/utils";

type FormDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  /** Cosa cambia salvando. Letta dagli screen reader insieme al titolo. */
  description?: string;
  submitLabel: string;
  isSubmitting: boolean;
  /** Tiene spento il pulsante finche' manca una conferma (per esempio una spunta). */
  submitDisabled?: boolean;
  /** `destructive` per le operazioni che non si annullano. */
  submitVariant?: "default" | "destructive";
  /** Messaggio dell'errore di salvataggio, gia' tradotto. */
  error?: string | null;
  onSubmit: () => void | Promise<void>;
  children: ReactNode;
  className?: string;
};

/**
 * Renders a reusable dialog for workspace record forms.
 *
 * The dialog provides a fixed header and footer with a scrollable form body,
 * displays backend errors, and prevents duplicate submissions while saving.
 *
 * @param error - An optional error message displayed in the form footer.
 * @param onSubmit - Called when the form is submitted and no submission is in progress.
 * @returns The form dialog element.
 */
export function FormDialog({
  open,
  onOpenChange,
  title,
  description,
  submitLabel,
  isSubmitting,
  submitDisabled = false,
  submitVariant = "default",
  error,
  onSubmit,
  children,
  className,
}: FormDialogProps): React.JSX.Element {
  const { t } = useTranslation("common");

  const submitting = useRef(false);
  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting || submitting.current) return;
    // Lock synchronously: a second submit can arrive before the parent's busy
    // prop is committed. Failed validation and completed saves release it.
    submitting.current = true;
    try { await onSubmit(); }
    finally { submitting.current = false; }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {/* `flex` sostituisce il `grid` del primitive: in griglia la riga si
          dimensiona sul contenuto, il form sfondava il `max-h` del dialog e il
          corpo non scrollava mai — su un form lungo il footer finiva fuori
          schermo. In colonna flex il corpo prende lo spazio che resta. */}
      <DialogContent
        className={cn(
          "flex max-h-[min(90vh,44rem)] flex-col gap-0 p-0 sm:max-w-xl",
          className,
        )}
      >
        <form onSubmit={handleSubmit} className="flex min-h-0 flex-1 flex-col">
          <DialogHeader className="gap-1 border-b border-border px-6 py-4">
            <DialogTitle className="text-body">{title}</DialogTitle>
            {description ? (
              <DialogDescription className="text-xs">
                {description}
              </DialogDescription>
            ) : null}
          </DialogHeader>

          <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-6 py-5">
            {children}
          </div>

          <DialogFooter className="items-center border-t border-border px-6 py-4 sm:justify-between">
            <p
              role="alert"
              aria-live="polite"
              className={cn(
                "min-h-4 text-left text-xs",
                error ? "text-[var(--color-status-danger)]" : "sr-only",
              )}
            >
              {error ?? ""}
            </p>
            <div className="flex gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => onOpenChange(false)}
                disabled={isSubmitting}
              >
                {t("actions.cancel")}
              </Button>
              <Button
                type="submit"
                size="sm"
                variant={submitVariant}
                disabled={isSubmitting || submitDisabled}
              >
                {isSubmitting ? t("state.loading") : submitLabel}
              </Button>
            </div>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
