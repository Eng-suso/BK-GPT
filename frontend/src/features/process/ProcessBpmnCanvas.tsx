import React from "react";
import { createPortal } from "react-dom";
import type { RefObject } from "react";
import { useTranslation } from "react-i18next";
import { MessagesSquare, Upload, Maximize2, Plus, Minus, Undo2, Redo2, ChevronDown } from "lucide-react";

import "diagram-js/assets/diagram-js.css";
import "@/features/process/canvas-engine/canvas.css";

import type { StatusTone } from "@/components/status";
import { Button } from "@/ui/button";
import { useElementWidth } from "@/lib/useElementWidth";
import { Surface } from "@/ui/surface";
import { WorkspaceDisclosure } from "@/components/layout/CanvasWorkspace";
import { CanvasToolButton, CanvasToolGroup } from "@/components/canvas/CanvasTools";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/ui/dropdown-menu";
import { BpmnSelectionSummary } from "./components/BpmnSelectionSummary";
import { BpmnCanvasContextMenu } from "./components/BpmnCanvasContextMenu";
import { BpmnSelectionActions } from "./components/BpmnSelectionActions";
import { BpmnCreationTools } from "./components/BpmnCreationTools";
import { BpmnElementNavigator } from "./components/BpmnElementNavigator";
import { useBpmnCanvas } from "./bpmn/useBpmnCanvas";
import { BpmnCanvasToolbar } from "./components/BpmnCanvasToolbar";
import { BpmnRecentChange } from "./components/BpmnRecentChange";
import { BpmnInlineRename } from "./components/BpmnInlineRename";
import { BpmnTechnicalProperties } from "./components/BpmnTechnicalProperties";
import { BpmnNodeInspector } from "./components/BpmnNodeInspector";
import { BpmnVersionHistory } from "./components/BpmnVersionHistory";
import { Dialog, DialogContent, DialogTitle, DialogDescription } from "@/ui/dialog";
import { useQueryClient } from "@tanstack/react-query";
import { onWorkspaceChanged } from "@/lib/workspaceEvents";
import { provenanceKeys, useProcessProvenanceQuery } from "./api";
import { EvidenceReviewPanel } from "./components/EvidenceReviewPanel";
import "./bpmn/canvasIdentity.css";
import "./bpmn/canvasUi.css";
import { CanvasSheetBar } from "./components/CanvasSheetBar";
import { BpmnConnectionControl } from "./components/BpmnConnectionControl";

type ProcessBpmnCanvasProps = {
  bpmnModelId: string;
  /** Il processo del disegno: serve al confronto con le fonti. */
  processId?: string;
  processName: string;
  technicalPropertiesHost: HTMLDivElement | null;
  enterprisePropertiesHost?: RefObject<HTMLDivElement | null>;
  inspectorHost?: RefObject<HTMLDivElement | null>;
  onInspectorChange?: (inspector: { title: string; closeLabel: string; close: () => void; showOnCompact: boolean } | null) => void;
  onCurrentXmlChange?: (xml: string) => void;
  onBaseVersionChange?: (versionId: number | null) => void;
  /** Sends the consultant to the discussion, where the model is reconstructed. */
  onOpenDiscussion?: () => void;
  /** Canvas-chat rail toggle (owned by ProcessWorkspace). */
  isCanvasChatOpen?: boolean;
  onToggleCanvasChat?: () => void;
  /** BPMN properties dock toggle (owned by the route, URL `?panel=properties`). */
  isPropertiesOpen?: boolean;
  onTogglePropertiesPanel?: () => void;
  isFocusMode?: boolean;
  onToggleFocusMode?: () => void;
};

/**
 * Thin shell around the BPMN canvas: `useBpmnCanvas` owns the DeliR canvas lifecycle,
 * persistence and version history; this component wires that state to the
 * toolbar, canvas host, node inspector and history panel.
 */
export const ProcessBpmnCanvas: React.FC<ProcessBpmnCanvasProps> = ({
  bpmnModelId,
  processId,
  processName,
  technicalPropertiesHost,
  enterprisePropertiesHost,
  inspectorHost,
  onInspectorChange,
  onCurrentXmlChange,
  onBaseVersionChange,
  onOpenDiscussion,
  isCanvasChatOpen,
  onToggleCanvasChat,
  isPropertiesOpen,
  onTogglePropertiesPanel,
  isFocusMode,
  onToggleFocusMode,
}) => {
  const { t } = useTranslation("process");
  const { ref: shellRef, width: shellWidth } = useElementWidth<HTMLElement>();
  const elementsButtonRef = React.useRef<HTMLButtonElement>(null);
  const [elementsOpen, setElementsOpen] = React.useState(false);
  const [coloursEnabled, setColoursEnabled] = React.useState(true);
  const restoreElementsFocus = React.useRef(false);
  React.useLayoutEffect(() => {
    if (!elementsOpen && restoreElementsFocus.current) {
      restoreElementsFocus.current = false;
      elementsButtonRef.current?.focus({ preventScroll: true });
    }
  }, [elementsOpen]);
  const closeElements = () => { restoreElementsFocus.current = true; setElementsOpen(false); };
  const menuButtonRef = React.useRef<HTMLButtonElement>(null);
  const [isEvidenceOpen, setIsEvidenceOpen] = React.useState(false);
  // Un pannello aperto su un processo non resta aperto sul successivo: le
  // evidenze sono di quel disegno.
  const [evidenceIdentity, setEvidenceIdentity] = React.useState(`${processId}:${bpmnModelId}`);
  if (evidenceIdentity !== `${processId}:${bpmnModelId}`) {
    setEvidenceIdentity(`${processId}:${bpmnModelId}`);
    setIsEvidenceOpen(false);
  }
  const queryClient = useQueryClient();
  const provenanceQuery = useProcessProvenanceQuery(processId ?? "", {
    enabled: Boolean(processId),
  });

  // Il disegno cambia anche da fuori - la chat genera una bozza, un'altra
  // scheda salva - e il confronto con le fonti cambia con lui.
  React.useEffect(() => {
    if (!processId) return;
    return onWorkspaceChanged((detail) => {
      if (detail.bpmnModelId && detail.bpmnModelId !== bpmnModelId) return;
      void queryClient.invalidateQueries({ queryKey: provenanceKeys.process(processId) });
    });
  }, [bpmnModelId, processId, queryClient]);
  const {
    elements,
    creationTools,
    activateTool,
    selectElement,
    retryLoad,
    containerRef,
    fileInputRef,
    isReady,
    isEmptyModel,
    error,
    isSaving,
    hasUnsavedChanges,
    versions,
    restoringVersionId,
    isHistoryOpen,
    setIsHistoryOpen,
    selectedElement,
    renameTarget,commitRename,cancelRename,
    clearSelection,
    updateSelectedNodeName,
    updateSelectedNodeDoc,
    updateSelectedMetadata,
    deleteSelectedElement,
    save,
    hasConflict,
    reloadLatest,
    restoreVersion,
    exportXml,
    importFile,
    importError,
    dismissImportError,
    recentChange,
    dismissRecentChange,
    undoRecentChange,
    showRecentChange,
    zoomIn,
    zoomOut,
    zoomFit,
    zoomReadable,
    focusSourceRef,
    sheets, openSheet,
    canvasUi, contextMenu,closeContextMenu,selectTool, panTool, prepareTool, setNavigationMode, contextAction, undo, redo, zoomTo,
  } = useBpmnCanvas({
    bpmnModelId,
    processName,
    onCurrentXmlChange,
    onBaseVersionChange,
  });

  const inspectorTitle = isEvidenceOpen ? t("canvas.evidence.title") : selectedElement && !canvasUi.isMultiple ? t("canvas.inspectorLabel") : null;
  React.useLayoutEffect(() => {
    onInspectorChange?.(!isPropertiesOpen && inspectorTitle ? { title: inspectorTitle, closeLabel: isEvidenceOpen ? t("canvas.evidence.close") : t("canvas.inspectorClose"), close: () => { setIsEvidenceOpen(false); clearSelection(); }, showOnCompact: isEvidenceOpen } : null);
  }, [onInspectorChange, isPropertiesOpen, inspectorTitle, isEvidenceOpen, clearSelection, t]);
  React.useEffect(() => () => onInspectorChange?.(null), [onInspectorChange]);
  const propertyContent = selectedElement ? canvasUi.isMultiple ? <BpmnSelectionSummary items={canvasUi.selectionItems} onSelect={selectElement} /> : <BpmnNodeInspector key={selectedElement.id} embedded={Boolean(inspectorHost)} element={selectedElement} onNameChange={updateSelectedNodeName} onDocChange={updateSelectedNodeDoc} onMetadataChange={updateSelectedMetadata} onDelete={deleteSelectedElement} versions={versions} onAsk={onOpenDiscussion} onClose={clearSelection} /> : <p className="p-4 text-sm text-muted-foreground">{t("properties.vendor.noSelection")}</p>;
  const inspectorContent = !isPropertiesOpen && (processId && isEvidenceOpen ? (
    <EvidenceReviewPanel embedded={Boolean(inspectorHost)} processId={processId} bpmnModelId={bpmnModelId} hasUnsavedChanges={hasUnsavedChanges} onLocate={focusSourceRef} onClose={() => setIsEvidenceOpen(false)} />
  ) : selectedElement && !canvasUi.isMultiple ? (
    propertyContent
  ) : null);

  const isError = Boolean(error);
  const saveTone: StatusTone = isError
    ? "danger"
    : hasUnsavedChanges
      ? "warning"
      : "ok";
  // Keep it to one short chip so the toolbar stays on a single row; the full
  // error text still renders in the canvas error banner.
  const saveLabel = isError
    ? t("canvas.errorStatus")
    : hasUnsavedChanges
      ? t("canvas.unsaved")
      : t("canvas.saved");

  return (
    <section ref={shellRef} data-multiple-selection={canvasUi.isMultiple} data-connecting={Boolean(canvasUi.connectionSourceId)} className={`process-bpmn-shell ${coloursEnabled ? "process-bpmn--colours" : ""}`} aria-label={t("canvas.toolbarLabel")} onKeyDown={(event) => { if (event.key === "Escape" && elementsOpen) { event.preventDefault(); closeElements(); } }}>
      <BpmnCanvasToolbar
        elements={{ isOpen: elementsOpen, onToggle: () => { setIsEvidenceOpen(false); setElementsOpen((prev) => !prev); } }}
        elementsButtonRef={elementsButtonRef}
        elementCount={elements.length}
        coloursEnabled={coloursEnabled}
        onToggleColours={() => setColoursEnabled((value) => !value)}
        saveTone={saveTone}
        saveLabel={saveLabel}
        isReady={isReady}
        isSaving={isSaving}
        hasUnsavedChanges={hasUnsavedChanges}
        isHistoryOpen={isHistoryOpen}
        versionCount={versions.length}
        fileInputRef={fileInputRef}
        menuButtonRef={menuButtonRef}
        canvasChat={{ isOpen: isCanvasChatOpen, onToggle: onToggleCanvasChat }}
        properties={{
          isOpen: isPropertiesOpen,
          onToggle: onTogglePropertiesPanel,
        }}
        focusMode={onToggleFocusMode ? { isOpen: isFocusMode, onToggle: () => { setElementsOpen(false); setIsEvidenceOpen(false); onToggleFocusMode(); } } : undefined}
        evidence={
          processId
            ? {
                isOpen: isEvidenceOpen,
                onToggle: () => { setElementsOpen(false); if (isPropertiesOpen) onTogglePropertiesPanel?.(); setIsEvidenceOpen((prev) => !prev); },
                awaitingCount: provenanceQuery.data?.awaitingConfirmation ?? 0,
              }
            : undefined
        }
        navigationMode={canvasUi.navigationMode}
        onNavigationModeChange={setNavigationMode}
        onSave={save}
        onZoomIn={zoomIn}
        onZoomOut={zoomOut}
        onZoomFit={zoomFit}
        onZoomReadable={zoomReadable}
        onImportClick={() => fileInputRef.current?.click()}
        onImportFile={importFile}
        onExport={exportXml}
        onToggleHistory={() => setIsHistoryOpen((prev) => !prev)}
      />

      <CanvasSheetBar sheets={sheets} disabled={!isReady} onOpen={openSheet} />

      <div className={`process-bpmn-body ${elementsOpen ? "process-bpmn-body--elements" : ""}`}>
        {elementsOpen && <BpmnElementNavigator elements={elements} selectedId={selectedElement?.id} isReady={isReady} onClose={closeElements} onSelect={(id) => { if (selectElement(id) && shellWidth < 820) closeElements(); }} />}
        <div className="process-bpmn-stage">
        <BpmnCreationTools tools={creationTools} isReady={isReady} onActivate={(id, action, event) => { if (id === "hand-tool") panTool(); else { prepareTool(id); activateTool(id, action, event); } }} activeTool={canvasUi.activeTool} onSelectTool={selectTool} />
        <div className={`process-bpmn-canvas ${coloursEnabled ? "delir-canvas--colours" : ""}`} ref={containerRef}>
          <BpmnConnectionControl host={containerRef} geometryKey={canvasUi.geometryKey} selectedId={canvasUi.selectionCount === 1 ? canvasUi.selectionItems[0]?.id : undefined} enabled={!contextMenu && canvasUi.contextActions.some(action=>action.id === "connect")} connecting={Boolean(canvasUi.connectionSourceId)} targetState={canvasUi.connectionTargetState} onAction={contextAction} onCancel={selectTool} />
          <BpmnSelectionActions host={containerRef} geometryKey={canvasUi.geometryKey} actions={contextMenu ? [] : canvasUi.contextActions} count={canvasUi.selectionCount} multiple={canvasUi.isMultiple} onClear={() => { clearSelection(); selectTool(); }} items={canvasUi.selectionItems} onSelect={selectElement} name={selectedElement?.name} onAction={(id,event) => {
            contextAction(id,event);
            if(id === "delete" || id.startsWith("append.")) requestAnimationFrame(()=>containerRef.current?.querySelector<SVGSVGElement>(".djs-container > svg")?.focus());
          }}/>
          <BpmnCanvasContextMenu point={contextMenu} host={containerRef} actions={canvasUi.contextActions} canUndo={canvasUi.canUndo} canRedo={canvasUi.canRedo} canSelectAll={!isEmptyModel} onClose={closeContextMenu} onUndo={undo} onRedo={redo} onAction={contextAction} onCreate={event=>{prepareTool("create.task");activateTool("create.task","click",event);}}/>
          {/* Un processo appena creato non ha un modello: prima il canvas
              apriva su un diagramma finto che nessuno aveva descritto. Qui la
              tela resta vuota e dice da dove si parte — la libreria DeliR
              rimane raggiungibile a sinistra. */}
          {isReady && isEmptyModel && !error && (
            <div className="process-bpmn-blank">
              <h3 className="text-sm font-semibold text-foreground">
                {t("canvas.blank.title")}
              </h3>
              <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">
                {t("canvas.blank.description")}
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                {onOpenDiscussion && (
                  <Button size="sm" onClick={onOpenDiscussion}>
                    <MessagesSquare aria-hidden className="size-4" />
                    {t("canvas.blank.openDiscussion")}
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => fileInputRef.current?.click()}
                >
                  <Upload aria-hidden className="size-4" />
                  {t("canvas.blank.import")}
                </Button>
              </div>
            </div>
          )}
        </div>
        {renameTarget && <BpmnInlineRename key={renameTarget.id} target={renameTarget} host={containerRef} geometryKey={canvasUi.geometryKey} onCommit={commitRename} onCancel={cancelRename} onDone={selectTool} onSave={save} />}
        <CanvasToolGroup label={t("canvas.interactions.history")} className="process-canvas-history">
          <CanvasToolButton label={t("canvas.interactions.undo")} disabled={!isReady || !canvasUi.canUndo} onClick={undo}><Undo2 aria-hidden /></CanvasToolButton>
          <CanvasToolButton label={t("canvas.interactions.redo")} disabled={!isReady || !canvasUi.canRedo} onClick={redo}><Redo2 aria-hidden /></CanvasToolButton>
        </CanvasToolGroup>
        <Surface variant="toolbar" className="process-canvas-navigation" role="group" aria-label={t("canvas.zoomGroup")}>
          {coloursEnabled && <WorkspaceDisclosure label={t("canvas.colours")} contentClassName="process-canvas-legend-popover"><div className="process-bpmn-legend">{(["task", "automation", "gateway", "start", "end"] as const).map((kind) => <span key={kind}><i aria-hidden className={`process-element-swatch--${kind}`} />{t(`canvas.legend.${kind}`)}</span>)}</div></WorkspaceDisclosure>}
          <Button variant="ghost" size="sm" disabled={!isReady} onClick={zoomReadable} aria-label={t("canvas.readableTitle")} title={t("canvas.readableTitle")}>{t("canvas.readable")}</Button>
          <Button variant="ghost" size="sm" disabled={!isReady} onClick={zoomFit} aria-label={t("canvas.fitTitle")} title={t("canvas.fitTitle")}><Maximize2 aria-hidden />{t("canvas.fit")}</Button>
          <Button variant="ghost" size="icon-sm" onClick={zoomOut} aria-label={t("canvas.zoomOut")}><Minus aria-hidden /></Button>
          <DropdownMenu><DropdownMenuTrigger asChild><Button variant="ghost" disabled={!isReady} className="min-h-11 tabular-nums" aria-label={t("canvas.interactions.zoomMenu", { value: canvasUi.zoomPercent })}>{canvasUi.zoomPercent}%<ChevronDown aria-hidden className="size-3" /></Button></DropdownMenuTrigger><DropdownMenuContent align="end">{[50, 100, 200].map(value => <DropdownMenuItem key={value} onSelect={() => zoomTo(value)}>{value}%</DropdownMenuItem>)}<DropdownMenuItem onSelect={zoomFit}>{t("canvas.fit")}</DropdownMenuItem></DropdownMenuContent></DropdownMenu>
          <Button variant="ghost" size="icon-sm" onClick={zoomIn} aria-label={t("canvas.zoomIn")}><Plus aria-hidden /></Button>
        </Surface>
        </div>
        {inspectorContent && (inspectorHost?.current ? createPortal(inspectorContent, inspectorHost.current) : inspectorContent)}
        {isPropertiesOpen && enterprisePropertiesHost?.current && createPortal(propertyContent, enterprisePropertiesHost.current)}
        {isPropertiesOpen && technicalPropertiesHost && createPortal(<BpmnTechnicalProperties element={canvasUi.isMultiple ? null : selectedElement} onNameChange={updateSelectedNodeName} />, technicalPropertiesHost)}
      </div>

      <Dialog open={isHistoryOpen} onOpenChange={setIsHistoryOpen}>
        <DialogContent onCloseAutoFocus={(event) => { event.preventDefault(); menuButtonRef.current?.focus(); }} className="flex max-h-[85dvh] flex-col overflow-hidden border-border sm:max-w-xl">
          <DialogTitle>{t("canvas.versionHistory")}</DialogTitle>
          <DialogDescription>{t("canvas.versionHistoryDescription")}</DialogDescription>
          <BpmnVersionHistory
            versions={versions}
            restoringVersionId={restoringVersionId}
            isReady={isReady}
            hasUnsavedChanges={hasUnsavedChanges}
            onRestore={restoreVersion}
          />
        </DialogContent>
      </Dialog>
      {recentChange && !error && !importError && <BpmnRecentChange change={recentChange} onShow={showRecentChange} onUndo={undoRecentChange} onDismiss={dismissRecentChange} />}
      {importError && !error && <Surface variant="floating" className="process-bpmn-load-error" role="alert"><p>{importError}</p><div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" onClick={() => fileInputRef.current?.click()}><Upload aria-hidden className="size-4" />{t("canvas.importError.chooseAnother")}</Button><Button size="sm" variant="ghost" onClick={dismissImportError}>{t("canvas.importError.dismiss")}</Button></div></Surface>}
      {error && <Surface variant="floating" className="process-bpmn-load-error" role="alert"><p>{error}</p>{!isReady && <Button size="sm" variant="outline" onClick={retryLoad}>{t("canvas.retryLoad")}</Button>}{hasConflict && <Button size="sm" variant="outline" onClick={reloadLatest}>{t("canvas.conflict.reloadLatest")}</Button>}</Surface>}
    </section>
  );
};
