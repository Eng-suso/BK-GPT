import { useMemo, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { CircleAlert, Columns3, Download, Plus, Undo2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { DataTable, DataTablePagination } from "@/components/data";
import { InlineNotice } from "@/components/feedback";
import { VocabularySelect } from "@/components/form";
import type { ProjectSource } from "@/contracts/workspace";
import { useLang } from "@/features/process/simulation/eventlog/useLang";
import { httpErrorMessage } from "@/lib/http";
import { saveBlob } from "@/lib/saveBlob";
import { Button } from "@/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/ui/dialog";
import {
  downloadTidy, showValue, tidyFileName, TIDY_PAGE, useChangeTidy, useSourceTidy, useTidyRows, useTidyUnplaced,
  type Doubt, type TidyChange, type TidyRow, type TidyView,
} from "../sourceTidy";
import { TidyColumnsDialog, TidyRowDialog } from "./SourceTidyForms";

const KEY = "tidy";

/** La tabella ordinata: si legge accanto alle celle di origine, si corregge riga per riga, si scarica. */
export default function SourceTidyDialog({ source, onClose }: { source: ProjectSource; onClose: () => void }): React.JSX.Element {
  const { t } = useTranslation("projects");
  const lang = useLang();
  const [view, setView] = useState<TidyView>("kept");
  const [asked, setPage] = useState(1);
  const [editing, setEditing] = useState<TidyRow | "new" | null>(null);
  const [renaming, setRenaming] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const tidy = useSourceTidy(source.id).data;
  const counts: Record<TidyView, number> = {
    kept: tidy?.rows ?? 0, to_check: tidy?.to_check ?? 0, removed: tidy?.removed ?? 0, unplaced: tidy?.unplaced ?? 0,
  };
  // Una correzione puo' svuotare l'ultima pagina: si torna a quella che c'e'.
  const page = Math.min(asked, Math.max(1, Math.ceil(counts[view] / TIDY_PAGE)));
  const rows = useTidyRows(source.id, view === "unplaced" ? "kept" : view, page, view !== "unplaced");
  const unplaced = useTidyUnplaced(source.id, page, view === "unplaced");
  const change = useChangeTidy(source.id);
  const columns = useMemo(() => tidy?.columns ?? [], [tidy?.columns]);
  const show = (next: TidyView) => { setView(next); setPage(1); };

  const run = async (what: TidyChange, done: string) => {
    setFailure(null);
    try {
      await change.mutateAsync(what);
      toast.success(done);
    } catch (cause) {
      setFailure(httpErrorMessage(cause, t(`${KEY}.saveFailed`)));
    }
  };
  const download = async () => {
    setFailure(null);
    try {
      saveBlob(await downloadTidy(source.id, lang), tidyFileName(source.name, lang));
    } catch (cause) {
      setFailure(httpErrorMessage(cause, t(`${KEY}.downloadFailed`)));
    }
  };

  const table = useMemo<ColumnDef<TidyRow>[]>(() => [
    { id: "number", enableSorting: false, header: () => t(`${KEY}.number`), cell: ({ row }) => <span className="tabular-nums">{row.original.removed ? "–" : row.original.number}</span> },
    ...columns.map((column): ColumnDef<TidyRow> => ({
      id: column.key,
      enableSorting: false,
      header: () => column.title,
      cell: ({ row }) => {
        const { values, doubts } = row.original;
        const doubt = doubts[column.key];
        return (
          <span className={column.kind === "text" ? "block max-w-md min-w-44 whitespace-normal" : "block whitespace-nowrap tabular-nums"}>
            <span className="line-clamp-4 break-words text-foreground">{showValue(values[column.key] ?? "", column.kind, lang) || "–"}</span>
            {doubt && <span className="mt-0.5 flex items-center gap-1 text-micro text-[var(--color-status-warning)]"><CircleAlert className="size-3 shrink-0" aria-hidden />{t(`${KEY}.doubt.${doubt}`)}</span>}
          </span>
        );
      },
    })),
    ...(view === "removed" ? [{
      id: "restore", enableSorting: false, header: () => <span className="sr-only">{t(`${KEY}.restore`)}</span>,
      cell: ({ row }) => <Button size="sm" variant="ghost" disabled={change.isPending} aria-label={`${t(`${KEY}.restore`)}: ${Object.values(row.original.values)[0]}`}
        onClick={() => void run({ do: "remove", row: row.original.id, removed: false }, t(`${KEY}.restored`))}><Undo2 aria-hidden />{t(`${KEY}.restore`)}</Button>,
    } satisfies ColumnDef<TidyRow>] : []),
    // `run` cambia a ogni disegno, ma fa sempre la stessa cosa.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  ], [columns, view, lang, t, change.isPending]);

  const listed = view === "unplaced" ? unplaced : rows;
  const total = listed.data?.total ?? 0;
  const footer = total > TIDY_PAGE
    ? <DataTablePagination page={page} pageCount={Math.ceil(total / TIDY_PAGE)} totalLabel={t(`${KEY}.${view === "unplaced" ? "cells" : "rows"}`, { count: total })} onPageChange={setPage} />
    : null;
  return (
    <Dialog open onOpenChange={next => { if (!next) onClose(); }}>
      <DialogContent className="flex h-[90dvh] max-h-[90dvh] flex-col gap-3 sm:max-w-[min(76rem,calc(100vw-2rem))]">
        <DialogHeader className="pr-8">
          <DialogTitle>{t(`${KEY}.heading`)}</DialogTitle>
          <DialogDescription className="break-words">{source.name}</DialogDescription>
        </DialogHeader>
        <div className="flex flex-wrap items-center gap-2">
          <VocabularySelect className="w-full sm:w-64" aria-label={t(`${KEY}.view.label`)} value={view} onChange={next => show(next as TidyView)}
            options={(Object.entries(counts) as [TidyView, number][]).map(([value, count]) => ({ value, label: `${t(`${KEY}.view.${value}`)} (${count})` }))} />
          <div className="flex flex-wrap gap-2 sm:ml-auto">
            <Button size="sm" variant="ghost" onClick={() => setRenaming(true)}><Columns3 aria-hidden />{t(`${KEY}.columns`)}</Button>
            <Button size="sm" variant="outline" onClick={() => setEditing("new")}><Plus aria-hidden />{t(`${KEY}.addRow`)}</Button>
            <Button size="sm" onClick={() => void download()}><Download aria-hidden />{t(`${KEY}.download`)}</Button>
          </div>
        </div>
        {failure && <p role="alert" className="text-body-sm text-destructive">{failure}</p>}
        {tidy && tidy.left_out > 0 && <InlineNotice tone="warning" title={t(`${KEY}.leftOut`, { count: tidy.left_out })}>{t(`${KEY}.leftOutDetail`)}</InlineNotice>}
        {view === "to_check" && tidy && tidy.to_check > 0 && (
          <ul className="flex max-h-32 flex-wrap gap-2 overflow-y-auto" aria-label={t(`${KEY}.confirmHeading`)}>
            {(Object.entries(tidy.doubts) as [Doubt, number][]).map(([doubt, count]) => (
              <li key={doubt} className="flex items-center gap-2 rounded-md border border-border py-1 pr-1 pl-3 text-xs">
                <span>{t(`${KEY}.doubt.${doubt}`)} ({count})</span>
                <Button size="sm" variant="ghost" disabled={change.isPending} aria-label={`${t(`${KEY}.confirmAll`)}: ${t(`${KEY}.doubt.${doubt}`)}`}
                  onClick={() => void run({ do: "confirm", doubt }, t(`${KEY}.confirmed`))}>{t(`${KEY}.confirmAll`)}</Button>
              </li>
            ))}
          </ul>
        )}
        {listed.isError ? <p role="alert" className="text-body-sm text-destructive">{t(`${KEY}.loadFailed`)}</p>
          : view === "unplaced" ? (
            <DataTable className="flex-1" columns={UNPLACED(t(`${KEY}.cell`), t(`${KEY}.text`))} data={unplaced.data?.cells ?? []} getRowId={cell => cell.ref} isLoading={unplaced.isLoading}
              emptyState={<Empty>{t(`${KEY}.empty.unplaced`)}</Empty>} footer={footer} />
          ) : (
            <DataTable className="flex-1" columns={table} data={rows.data?.rows ?? []} getRowId={row => String(row.id)} isLoading={rows.isLoading}
              onRowClick={view === "removed" ? undefined : setEditing} emptyState={<Empty>{t(`${KEY}.empty.${view}`)}</Empty>} footer={footer} />
          )}
        {editing && <TidyRowDialog sourceId={source.id} columns={columns} row={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
        {renaming && <TidyColumnsDialog sourceId={source.id} columns={columns} onClose={() => setRenaming(false)} />}
      </DialogContent>
    </Dialog>
  );
}

const UNPLACED = (cell: string, text: string): ColumnDef<{ ref: string; text: string }>[] => [
  { id: "ref", enableSorting: false, header: () => cell, cell: ({ row }) => <span className="font-mono text-micro whitespace-nowrap">{row.original.ref}</span> },
  { id: "text", enableSorting: false, header: () => text, cell: ({ row }) => <span className="block min-w-44 break-words whitespace-normal text-foreground">{row.original.text}</span> },
];

function Empty({ children }: { children: string }): React.JSX.Element {
  return <p className="px-4 py-8 text-center text-body-sm text-muted-foreground">{children}</p>;
}
