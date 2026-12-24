import { Minus, Plus, Scan } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/ui/button";
import { Surface } from "@/ui/surface";
import { cn } from "@/lib/utils";
import "./canvasViewControls.css";

export function CanvasViewControls({ disabled, onZoomIn, onZoomOut, onFit, className }: {
  disabled?: boolean;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onFit: () => void;
  className?: string;
}): React.JSX.Element {
  const { t } = useTranslation("process");
  return (
    <Surface variant="floating" className={cn("process-canvas-view-controls", className)} role="group" aria-label={t("canvas.zoomGroup")}>
      <Button type="button" variant="ghost" size="icon" disabled={disabled} aria-label={t("canvas.zoomOut")} title={t("canvas.zoomOut")} onClick={onZoomOut}>
        <Minus aria-hidden />
      </Button>
      <Button type="button" variant="ghost" size="icon" disabled={disabled} aria-label={t("canvas.zoomIn")} title={t("canvas.zoomIn")} onClick={onZoomIn}>
        <Plus aria-hidden />
      </Button>
      <span className="process-canvas-view-divider" aria-hidden />
      <Button type="button" variant="ghost" size="sm" disabled={disabled} aria-label={t("canvas.fitView")} title={t("canvas.fitView")} onClick={onFit}>
        <Scan aria-hidden />{t("canvas.fitShort")}
      </Button>
    </Surface>
  );
}
