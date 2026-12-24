import { ChevronDown, ChevronLeft, ChevronRight, Layers } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/ui/button";
import { DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuTrigger } from "@/ui/dropdown-menu";
import type { Sheet } from "../canvas-engine/sheets";
import "./canvasSheetBar.css";

export type CanvasSheets = { open: string | null; trail: Sheet[]; siblings: Sheet[] };

/**
 * Dove si e' in un processo diviso in fasi, e come si passa da una all'altra.
 * Un processo senza fasi non la mostra.
 */
export function CanvasSheetBar({ sheets, disabled, onOpen }: { sheets: CanvasSheets; disabled?: boolean; onOpen: (sheet: string | null) => void }) {
  const { t } = useTranslation("process");
  const { open, trail, siblings } = sheets;
  if (!open && !siblings.length) return null;
  const name = (sheet: Sheet) => sheet.name || t("canvas.sheets.unnamed");
  const at = siblings.findIndex(sheet => sheet.id === open);
  const beside = (index: number, icon: React.ReactNode, key: "previous" | "next") => {
    const sheet = siblings[index];
    const label = sheet ? t(`canvas.sheets.${key}`, { name: name(sheet) }) : t(`canvas.sheets.${key}None`);
    return <Button type="button" variant="ghost" size="icon" className="min-h-11 min-w-11" disabled={disabled || !sheet} aria-label={label} title={label} onClick={() => onOpen(sheet.id)}>{icon}</Button>;
  };
  return <nav className="process-sheet-bar" aria-label={t("canvas.sheets.label")}>
    <ol>
      <li><Button type="button" variant="ghost" className="min-h-11" disabled={disabled} aria-current={open ? undefined : "page"} onClick={() => { if (open) onOpen(null); }}><Layers aria-hidden />{t("canvas.sheets.overview")}</Button></li>
      {trail.slice(0, -1).map(sheet => <li key={sheet.id}><ChevronRight aria-hidden className="size-4" /><Button type="button" variant="ghost" className="process-sheet-name min-h-11" disabled={disabled} onClick={() => onOpen(sheet.id)}><span>{name(sheet)}</span></Button></li>)}
      <li className="process-sheet-current"><ChevronRight aria-hidden className="size-4" />
        <DropdownMenu>
          <DropdownMenuTrigger asChild><Button type="button" variant="ghost" className="process-sheet-name min-h-11" disabled={disabled} aria-current={open ? "page" : undefined}><span>{open ? name(trail[trail.length - 1]) : t("canvas.sheets.choose", { count: siblings.length })}</span><ChevronDown aria-hidden className="size-3" /></Button></DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="process-sheet-menu">
            {siblings.map(sheet => <DropdownMenuCheckboxItem key={sheet.id} className="min-h-11" checked={sheet.id === open} onSelect={() => onOpen(sheet.id)}>{name(sheet)}</DropdownMenuCheckboxItem>)}
          </DropdownMenuContent>
        </DropdownMenu>
      </li>
    </ol>
    {open ? siblings.length > 1 && <div className="process-sheet-steps">{beside(at - 1, <ChevronLeft aria-hidden />, "previous")}{beside(at + 1, <ChevronRight aria-hidden />, "next")}</div>
      : <p className="process-sheet-hint">{t("canvas.sheets.hint")}</p>}
  </nav>;
}
