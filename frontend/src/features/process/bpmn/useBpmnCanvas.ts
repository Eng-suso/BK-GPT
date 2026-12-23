import { useBpmnCanvasUi } from "./useBpmnCanvasUi";
import { useCallback, useEffect, useRef, useState } from "react";
import type { RefObject } from "react";
import Modeler from "../canvas-engine/DeliRCanvas";
import { readSelectedElement, type EnterpriseMetadata } from "./enterprise";

import { readCanvasElements, readCreationTools, type CanvasElement, type CreationTool, type PaletteService } from "./elements";
import { HttpError, httpErrorMessage } from "@/lib/http";
import { i18n } from "@/lib/i18n";
import type { BpmnVersion } from "@/contracts/workspace";
import { onWorkspaceChanged } from "@/lib/workspaceEvents";
import {
  fetchBpmnVersions,
  restoreBpmnVersion as restoreBpmnVersionRequest,
  saveBpmnModelXml,
} from "../api";
import {
  clearLocalBpmnDraft,
  draftBaseVersion,
  readLocalBpmnDraft,
  writeLocalBpmnDraft,
} from "./draft";
import {
  canvas,
  fitCanvas,
  frameCanvasForReading,
  hasDiagramContent,
} from "./viewport";
import { applyProvenanceMarkers, splitTraceability, withTraceability } from "./provenance";
import { assertBpmnXml, downloadBpmn, loadInitialModel } from "./xml";
import { normalizeImportedBpmn } from "./normalizeImportedBpmn";
import type { CanvasSheets } from "../components/CanvasSheetBar";
import { diffCanvasModels, hasCanvasChanges, type CanvasChanges } from "./canvasChanges";

/** A change that reached the canvas from outside (the agent, another tab). */
export type RecentCanvasChange = {
  changes: CanvasChanges;
  /** The saved version before the change: what "Annulla" restores. */
  previousVersionId: number | null;
};

const OVERVIEW: CanvasSheets = { open: null, trail: [], siblings: [] };
const RECENT_CHANGE_MARKER = "delir-recent-change";
import type {
  BpmnCanvasService,
  BpmnElementRegistry,
  BpmnElementSelection,
  BpmnEventBus,
  BpmnFactory,
  BpmnModeler,
  BpmnModeling,
  BpmnSheetModeler,
  SelectedBpmnElement,
} from "./types";

type UseBpmnCanvasArgs = {
  bpmnModelId: string;
  processName: string;
  onCurrentXmlChange?: (xml: string) => void;
  /** The saved version the canvas XML comes from, for the canvas chat. */
  onBaseVersionChange?: (versionId: number | null) => void;
};

export type UseBpmnCanvas = ReturnType<typeof useBpmnCanvasUi> & {
  containerRef: RefObject<HTMLDivElement | null>;
  fileInputRef: RefObject<HTMLInputElement | null>;
  isReady: boolean;
  elements: CanvasElement[];
  creationTools: CreationTool[];
  activateTool: (id: string, action: "click" | "dragstart", event: Event) => void;
  selectElement: (id: string) => boolean;
  retryLoad: () => void;
  /** The model has no elements yet: a process recorded but not reconstructed. */
  isEmptyModel: boolean;
  status: string;
  error: string | null;
  isSaving: boolean;
  hasUnsavedChanges: boolean;
  versions: BpmnVersion[];
  restoringVersionId: number | null;
  isHistoryOpen: boolean;
  setIsHistoryOpen: (updater: boolean | ((prev: boolean) => boolean)) => void;
  selectedElement: SelectedBpmnElement | null;
  renameTarget: {id:string;name:string} | null;
  commitRename: (id:string,name:string)=>void;
  cancelRename: ()=>void;
  clearSelection: () => void;
  updateSelectedNodeName: (name: string) => void;
  updateSelectedNodeDoc: (doc: string) => void;
  updateSelectedMetadata: (patch: Partial<EnterpriseMetadata>) => void;
  deleteSelectedElement: () => void;
  save: () => void;
  /** The last save hit a newer version (409): `reloadLatest` loads it. */
  hasConflict: boolean;
  reloadLatest: () => void;
  restoreVersion: (versionId: number) => void;
  exportXml: () => void;
  importFile: (file: File | undefined) => void;
  /** Why the last import was refused; the diagram on the canvas is untouched. */
  importError: string | null;
  dismissImportError: () => void;
  recentChange: RecentCanvasChange | null;
  dismissRecentChange: () => void;
  undoRecentChange: () => void;
  showRecentChange: () => void;
  zoomIn: () => void;
  zoomOut: () => void;
  zoomFit: () => void;
  zoomReadable: () => void;
  /**
   * Seleziona e porta in vista il nodo che rappresenta un elemento del piano.
   * `false` quando il disegno non lo contiene: il pannello delle evidenze lo
   * dice invece di non fare niente.
   */
  focusSourceRef: (sourceRef: string) => boolean;
  sheets: CanvasSheets;
  /** Apre una fase, o torna alla vista d'insieme con `null`. */
  openSheet: (sheet: string | null) => void;
};

export function useBpmnCanvas({
  bpmnModelId,
  processName,
  onCurrentXmlChange,
  onBaseVersionChange,
}: UseBpmnCanvasArgs): UseBpmnCanvas {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const modelerRef = useRef<BpmnSheetModeler | null>(null);
  const focusedElementIdRef = useRef<string | null>(null);
  const hasUnsavedChangesRef = useRef(false);
  const isImportingRef = useRef(false);
  const isSavingRef = useRef(false);
  const draftSaveTimerRef = useRef<number | null>(null);
  const changeCheckTimerRef = useRef<number | null>(null);
  const fitTimerRef = useRef<number | null>(null);
  const lastSavedXmlRef = useRef<string | null>(null);
  // The saved version the canvas started from: a save sends it back, and the
  // backend refuses (409) if someone saved a newer one in the meantime.
  const savedVersionIdRef = useRef<number | null>(null);
  const onCurrentXmlChangeRef = useRef(onCurrentXmlChange);
  const onBaseVersionChangeRef = useRef(onBaseVersionChange);
  // Riferimento di tracciabilita' -> nodi del disegno. Si ricostruisce a ogni
  // import: un disegno nuovo puo' rappresentare lo stesso passaggio altrove.
  const provenanceIndexRef = useRef<Map<string, string[]>>(new Map());

  const [creationTools, setCreationTools] = useState<CreationTool[]>([]);
  const [elements, setElements] = useState<CanvasElement[]>([]);
  const [reloadKey, setReloadKey] = useState(0);
  const [status, setStatus] = useState("Caricamento canvas...");
  const [error, setError] = useState<string | null>(null);
  // Kept apart from `error`: a refused file leaves the canvas usable, so it
  // must not hide the empty-process actions or read as a broken canvas.
  const [importError, setImportError] = useState<string | null>(null);
  const [recentChange, setRecentChange] = useState<RecentCanvasChange | null>(null);
  const [isReady, setIsReady] = useState(false);
  const [isEmptyModel, setIsEmptyModel] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [restoringVersionId, setRestoringVersionId] = useState<number | null>(
    null,
  );
  const [versions, setVersions] = useState<BpmnVersion[]>([]);
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);
  const [hasUnsavedChanges, setHasUnsavedChanges] = useState(false);
  const [hasConflict, setHasConflict] = useState(false);
  const [selectedElement, setSelectedElement] =
    useState<SelectedBpmnElement | null>(null);
  const [sheets, setSheets] = useState<CanvasSheets>(OVERVIEW);
  const recentChangeRef = useRef<RecentCanvasChange | null>(null);
  const [renameTarget,setRenameTarget]=useState<{id:string;name:string}|null>(null);
  const presentation = useBpmnCanvasUi(modelerRef, isReady);

  useEffect(() => {
    onCurrentXmlChangeRef.current = onCurrentXmlChange;
  }, [onCurrentXmlChange]);

  useEffect(() => {
    onBaseVersionChangeRef.current = onBaseVersionChange;
  }, [onBaseVersionChange]);

  useEffect(() => { recentChangeRef.current = recentChange; }, [recentChange]);

  function markRecentChange(modeler: BpmnModeler, changes: CanvasChanges | null) {
    const canvas = modeler.get("canvas") as { addMarker: (id: string, marker: string) => void };
    const registry = modeler.get("elementRegistry") as BpmnElementRegistry;
    for (const item of changes ? [...changes.added, ...changes.changed] : []) {
      if (registry.get?.(item.id)) canvas.addMarker(item.id, RECENT_CHANGE_MARKER);
    }
  }

  function clearRecentChangeMarkers() {
    const modeler = modelerRef.current;
    if (!modeler) return;
    const canvas = modeler.get("canvas") as { removeMarker: (id: string, marker: string) => void };
    const registry = modeler.get("elementRegistry") as BpmnElementRegistry;
    for (const item of recentChange ? [...recentChange.changes.added, ...recentChange.changes.changed] : []) {
      if (registry.get?.(item.id)) canvas.removeMarker(item.id, RECENT_CHANGE_MARKER);
    }
    setRecentChange(null);
  }

  function setBaseVersion(versionId: number | null) {
    savedVersionIdRef.current = versionId;
    onBaseVersionChangeRef.current?.(versionId);
  }

  function markUnsaved(value: boolean) {
    hasUnsavedChangesRef.current = value;
    setHasUnsavedChanges(value);
  }

  function clearDraftTimer() {
    if (draftSaveTimerRef.current) {
      window.clearTimeout(draftSaveTimerRef.current);
      draftSaveTimerRef.current = null;
    }
  }

  function clearChangeCheckTimer() {
    if (changeCheckTimerRef.current) {
      window.clearTimeout(changeCheckTimerRef.current);
      changeCheckTimerRef.current = null;
    }
  }

  function clearFitTimer() {
    if (fitTimerRef.current) {
      window.clearTimeout(fitTimerRef.current);
      fitTimerRef.current = null;
    }
  }

  const scheduleLocalDraftSave = useCallback(() => {
    clearDraftTimer();
    draftSaveTimerRef.current = window.setTimeout(async () => {
      if (!modelerRef.current || !hasUnsavedChangesRef.current) return;

      try {
        const { xml } = await modelerRef.current.saveXML({ format: true });
        if (xml) {
          writeLocalBpmnDraft(bpmnModelId, xml, savedVersionIdRef.current);
          onCurrentXmlChangeRef.current?.(xml);
        }
      } catch (err) {
        console.warn("[bpmn] local draft save failed", err);
      }
    }, 350);
  }, [bpmnModelId]);

  const scheduleUnsavedCheck = useCallback(() => {
    clearChangeCheckTimer();
    changeCheckTimerRef.current = window.setTimeout(async () => {
      if (
        !modelerRef.current ||
        isImportingRef.current ||
        isSavingRef.current
      )
        return;

      try {
        const { xml } = await modelerRef.current.saveXML({ format: true });
        if (xml) onCurrentXmlChangeRef.current?.(xml);
        if (xml && lastSavedXmlRef.current === xml) {
          clearDraftTimer();
          clearLocalBpmnDraft(bpmnModelId);
          markUnsaved(false);
          setStatus("Salvato");
          return;
        }
      } catch (err) {
        console.warn("[bpmn] unsaved-state check failed", err);
      }

      markUnsaved(true);
      setStatus("Modifiche non salvate");
      scheduleLocalDraftSave();
    }, 120);
  }, [bpmnModelId, scheduleLocalDraftSave]);

  // Open imported and restored diagrams at their authored 1:1 scale.
  const scheduleCanvasOpening = useCallback(() => {
    if (fitTimerRef.current) window.clearTimeout(fitTimerRef.current);
    fitTimerRef.current = window.setTimeout(() => {
      fitTimerRef.current = null;
      if (document.hidden || !modelerRef.current) return;
      const { open, siblings } = modelerRef.current.sheets;
      frameCanvasForReading(modelerRef.current, !open && siblings.length > 0);
      if (focusedElementIdRef.current) {
        const registry = modelerRef.current.get("elementRegistry") as BpmnElementRegistry;
        const element = registry.get?.(focusedElementIdRef.current);
        const service = modelerRef.current.get("canvas") as { scrollToElement?: (element: unknown, padding?: number) => void };
        if (element) service.scrollToElement?.(element, 40);
      }
    }, 100);
  }, []);

  const syncEmptiness = useCallback(() => {
    if (!modelerRef.current) return;
    setIsEmptyModel(!hasDiagramContent(modelerRef.current));
    setElements(readCanvasElements(modelerRef.current));
    setSheets(modelerRef.current.sheets);
    setCreationTools(readCreationTools(modelerRef.current));
    const registry = modelerRef.current.get("elementRegistry") as BpmnElementRegistry;
    setSelectedElement((previous) => {
      if (!previous) return null;
      const current = registry.get?.(previous.id) as BpmnElementSelection | undefined;
      if (!current) return null;
      return readSelectedElement(current);
    });
    // Ogni punto che importa un XML passa di qui: e' il momento in cui i segni
    // di provenance vanno riletti dal disegno appena caricato.
    try {
      provenanceIndexRef.current = applyProvenanceMarkers(modelerRef.current, modelerRef.current.offSheet());
    } catch (err) {
      console.warn("[bpmn] provenance markers failed", err);
      provenanceIndexRef.current = new Map();
    }
  }, []);

  /**
   * Cambia foglio. Le modifiche fatte su quello di prima restano nel disegno,
   * salvate o no; `focus` e' l'elemento da mostrare sul foglio nuovo.
   */
  const openSheet = useCallback(async (sheet: string | null, focus: string | null = null) => {
    const modeler = modelerRef.current;
    if (!modeler || isImportingRef.current) return;
    isImportingRef.current = true;
    try {
      await modeler.openSheet(sheet);
      if (modelerRef.current !== modeler) return;
      setRenameTarget(null);
      setSelectedElement(null);
      setError(null);
      focusedElementIdRef.current = focus;
    } catch (err) {
      setError(err instanceof Error ? err.message : i18n.t("process:canvas.sheets.openFailed"));
    } finally {
      isImportingRef.current = false;
    }
    if (modelerRef.current !== modeler) return;
    syncEmptiness();
    markRecentChange(modeler, recentChangeRef.current?.changes ?? null);
    scheduleCanvasOpening();
    // Il pannello e la tastiera ripartono dal foglio nuovo.
    const element = focus && (modeler.get("elementRegistry") as BpmnElementRegistry).get?.(focus);
    if (element) (modeler.get("selection") as { select: (element: unknown) => void }).select(element);
    (modeler.get("canvas") as { focus?: () => void }).focus?.();
    scheduleUnsavedCheck();
  }, [scheduleCanvasOpening, scheduleUnsavedCheck, syncEmptiness]);

  const loadVersions = useCallback(async () => {
    try {
      const owner = modelerRef.current;
      const loaded = await fetchBpmnVersions(bpmnModelId);
      if (modelerRef.current === owner) setVersions(loaded);
    } catch (err) {
      console.warn("[bpmn] version history load failed", err);
    }
  }, [bpmnModelId]);

  useEffect(() => {
    if (!containerRef.current) return;

    let isMounted = true;
    let ownedModeler: BpmnSheetModeler | null = null;
    setIsReady(false);
    focusedElementIdRef.current = null;
    setVersions([]);
    setSelectedElement(null);
    setRenameTarget(null);
    setElements([]);
    setCreationTools([]);
    setError(null);
    async function mountCanvas() {
      try {
        if (!isMounted || !containerRef.current) return;

        const modeler = new Modeler({
          container: containerRef.current,
        });

        ownedModeler = modeler;
        modelerRef.current = modeler;

        const localDraft = readLocalBpmnDraft(bpmnModelId);
        let xml: string;
        if (localDraft) {
          // Una bozza con la sua base non ha bisogno del server; senza base
          // dimostrabile salva contro una base che nessuna versione ha.
          const serverVersion =
            localDraft.baseVersionId === null
              ? (await loadInitialModel(bpmnModelId, processName)).versionId
              : null;
          xml = localDraft.xml;
          setBaseVersion(draftBaseVersion(localDraft.baseVersionId, serverVersion));
        } else {
          const initial = await loadInitialModel(bpmnModelId, processName);
          xml = initial.xml;
          setBaseVersion(initial.versionId);
        }
        if (!isMounted || modelerRef.current !== modeler) return;
        lastSavedXmlRef.current = localDraft ? null : xml;
        isImportingRef.current = true;
        await modeler.importXML(xml);
        if (!isMounted || modelerRef.current !== modeler) return;
        onCurrentXmlChangeRef.current?.(xml);
        isImportingRef.current = false;
        syncEmptiness();

        const eventBus = modeler.get("eventBus") as BpmnEventBus;
        eventBus.on("commandStack.changed", () => {
          syncEmptiness();
          if (!isImportingRef.current && !isSavingRef.current) {
            scheduleUnsavedCheck();
          }
        });

        eventBus.on("selection.changed", (event?: unknown) => {
          const e = event as { newSelection?: BpmnElementSelection[] };
          const selected = e.newSelection?.[0];
          if (!selected || selected.id === "__implicitroot") {
            setSelectedElement(null);
            return;
          }

          setSelectedElement(readSelectedElement(selected));
        });

        eventBus.on("delir.rename",(event?:unknown)=>{
          const selected=(event as {element?:BpmnElementSelection&{labelTarget?:BpmnElementSelection}}).element;
          const element=selected?.labelTarget??selected;
          if(element?.businessObject&&!["bpmn:Process","bpmn:Collaboration"].includes(element.type))setRenameTarget({id:element.id,name:element.businessObject.name??""});
        });
        eventBus.on("delir.sheet.open", (event?: unknown) => {
          const element = (event as { element?: { id: string } }).element;
          if (element) void openSheet(element.id);
        });
        scheduleCanvasOpening();

        if (isMounted) {
          setIsReady(true);
          markUnsaved(Boolean(localDraft));
          setStatus(localDraft ? "Bozza locale non salvata" : "Bozza BPMN salvata");
          setError(null);
        }
        void loadVersions();
      } catch (err) {
        if (!isMounted) return;
        isImportingRef.current = false;
        if (isMounted) {
          setError(
            err instanceof Error ? err.message : "Canvas BPMN non disponibile",
          );
          setStatus("Errore canvas");
        }
      }
    }

    void mountCanvas();

    return () => {
      isMounted = false;
      clearChangeCheckTimer();
      clearFitTimer();
      ownedModeler?.destroy();
      if (modelerRef.current === ownedModeler) modelerRef.current = null;
      setIsReady(false);
    };
  }, [
    bpmnModelId,
    processName,
    reloadKey,
    loadVersions,
    scheduleUnsavedCheck,
    scheduleCanvasOpening,
    syncEmptiness,
    openSheet,
  ]);

  useEffect(() => {
    if (!containerRef.current) return;

    const resizeObserver = new ResizeObserver(() => {
      if (modelerRef.current) canvas(modelerRef.current).resized?.();
    });
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      clearFitTimer();
    };
  }, []);

  useEffect(() => {
    return onWorkspaceChanged(async (detail) => {
      if (detail.bpmnModelId && detail.bpmnModelId !== bpmnModelId) return;
      if (
        !modelerRef.current ||
        (hasUnsavedChangesRef.current && !detail.forceCanvasReload)
      )
        return;

      try {
        if (detail.forceCanvasReload) {
          clearDraftTimer();
          clearChangeCheckTimer();
          clearLocalBpmnDraft(bpmnModelId);
          markUnsaved(false);
        }

        const owner = modelerRef.current;
        const previousXml = lastSavedXmlRef.current;
        const previousVersionId = savedVersionIdRef.current;
        const loaded = await loadInitialModel(bpmnModelId, processName);
        if (modelerRef.current !== owner) return;
        const { xml } = loaded;
        setBaseVersion(loaded.versionId);
        setHasConflict(false);
        isImportingRef.current = true;
        await owner.importXML(xml);
        if (modelerRef.current !== owner) return;
        onCurrentXmlChangeRef.current?.(xml);
        isImportingRef.current = false;
        syncEmptiness();
        scheduleCanvasOpening();
        lastSavedXmlRef.current = xml;
        markUnsaved(false);
        // Show what the agent changed instead of swapping the drawing silently.
        const changes = previousXml && previousXml !== xml ? diffCanvasModels(previousXml, xml) : null;
        if (hasCanvasChanges(changes)) {
          markRecentChange(owner, changes);
          setRecentChange({ changes, previousVersionId });
        } else {
          // The re-import dropped the highlights: an old summary would point at nothing.
          setRecentChange(null);
        }
        setStatus("Aggiornato dal backend");
        setError(null);
        void loadVersions();
      } catch (err) {
        isImportingRef.current = false;
        setError(
          err instanceof Error
            ? err.message
            : "Aggiornamento canvas non riuscito",
        );
      }
    });
  }, [bpmnModelId, processName, loadVersions, scheduleCanvasOpening, syncEmptiness]);

  const save = useCallback(async () => {
    if (!modelerRef.current) return;

    isSavingRef.current = true;
    clearDraftTimer();
    clearChangeCheckTimer();
    setIsSaving(true);
    setError(null);

    try {
      const { xml } = await modelerRef.current.saveXML({ format: true });
      if (!xml) throw new Error("Il canvas non ha restituito XML BPMN.");
      onCurrentXmlChangeRef.current?.(xml);

      const saved = await saveBpmnModelXml(
        bpmnModelId,
        xml,
        savedVersionIdRef.current,
      );
      setBaseVersion(saved.versionId);
      setHasConflict(false);

      clearDraftTimer();
      clearLocalBpmnDraft(bpmnModelId);
      lastSavedXmlRef.current = xml;
      markUnsaved(false);
      setStatus("Salvato");
      void loadVersions();
    } catch (err) {
      if (err instanceof HttpError && err.status === 409) setHasConflict(true);
      setError(httpErrorMessage(err, "Salvataggio BPMN non riuscito"));
      setStatus("Errore salvataggio");
    } finally {
      setIsSaving(false);
      window.setTimeout(() => {
        isSavingRef.current = false;
        // Recheck gestures made during the save guard, including immediate undo.
        scheduleUnsavedCheck();
      }, 250);
    }
  }, [bpmnModelId, loadVersions, scheduleUnsavedCheck]);

  // After a 409 the local edits are behind a newer saved version: the way
  // out is to load that version, dropping the local draft.
  const reloadLatest = useCallback(async () => {
    if (!modelerRef.current) return;
    clearDraftTimer();
    clearChangeCheckTimer();
    try {
      const loaded = await loadInitialModel(bpmnModelId, processName);
      isImportingRef.current = true;
      await modelerRef.current.importXML(loaded.xml);
      // Solo adesso: se l'import fallisce, le modifiche in conflitto restano
      // nella bozza e si possono ancora recuperare.
      clearLocalBpmnDraft(bpmnModelId);
      onCurrentXmlChangeRef.current?.(loaded.xml);
      isImportingRef.current = false;
      syncEmptiness();
      scheduleCanvasOpening();
      lastSavedXmlRef.current = loaded.xml;
      setBaseVersion(loaded.versionId);
      markUnsaved(false);
      setHasConflict(false);
      setStatus(i18n.t("process:canvas.conflict.reloaded"));
      setError(null);
      void loadVersions();
    } catch (err) {
      isImportingRef.current = false;
      setError(err instanceof Error ? err.message : i18n.t("process:canvas.conflict.reloadFailed"));
    }
  }, [bpmnModelId, processName, loadVersions, scheduleCanvasOpening, syncEmptiness]);

  const restoreVersion = useCallback(
    async (versionId: number) => {
      if (!modelerRef.current) return;

      if (hasUnsavedChangesRef.current) {
        setError(
          "Salva o scarta la bozza locale prima di ripristinare una versione.",
        );
        return;
      }

      setRestoringVersionId(versionId);
      setError(null);
      setRecentChange(null);

      try {
        const model = await restoreBpmnVersionRequest(bpmnModelId, versionId);
        setBaseVersion(model.versionId);
        setHasConflict(false);
        const xml = model.xml;
        if (!xml) throw new Error("La versione ripristinata non contiene XML BPMN.");

        isImportingRef.current = true;
        await modelerRef.current.importXML(xml);
        onCurrentXmlChangeRef.current?.(xml);
        isImportingRef.current = false;
        syncEmptiness();
        clearLocalBpmnDraft(bpmnModelId);
        lastSavedXmlRef.current = xml;
        markUnsaved(false);
        scheduleCanvasOpening();
        setStatus(`Ripristinata versione ${versionId}`);
        await loadVersions();
      } catch (err) {
        isImportingRef.current = false;
        setError(httpErrorMessage(err, "Ripristino versione non riuscito"));
      } finally {
        setRestoringVersionId(null);
      }
    },
    [bpmnModelId, loadVersions, scheduleCanvasOpening, syncEmptiness],
  );

  const exportXml = useCallback(async () => {
    if (!modelerRef.current) return;

    try {
      const { xml } = await modelerRef.current.saveXML({ format: true });
      if (!xml) throw new Error("Il canvas non ha restituito XML BPMN.");
      onCurrentXmlChangeRef.current?.(xml);
      downloadBpmn(xml, processName);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export BPMN non riuscito");
    }
  }, [processName]);

  const importFile = useCallback(
    async (file: File | undefined) => {
      if (!file || !modelerRef.current) return;

      setImportError(null);
      setRecentChange(null);
      try {
        const xml = await file.text();
        assertBpmnXml(xml);
        const importedXml = normalizeImportedBpmn(xml);
        isImportingRef.current = true;
        await modelerRef.current.importXML(importedXml);
        onCurrentXmlChangeRef.current?.(importedXml);
        isImportingRef.current = false;
        syncEmptiness();
        scheduleCanvasOpening();
        markUnsaved(true);
        writeLocalBpmnDraft(bpmnModelId, importedXml, savedVersionIdRef.current);
        setStatus("Importato, non salvato");
        setError(null);
      } catch (err) {
        isImportingRef.current = false;
        setImportError(err instanceof Error ? err.message : "Import BPMN non riuscito");
        setStatus("Errore import");
      } finally {
        if (fileInputRef.current) {
          fileInputRef.current.value = "";
        }
      }
    },
    [bpmnModelId, scheduleCanvasOpening, syncEmptiness],
  );

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void save();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [save]);

  const commitRename=useCallback((id:string,name:string)=>{
    const modeler=modelerRef.current;
    if(modeler){const element=(modeler.get("elementRegistry") as BpmnElementRegistry).get?.(id) as BpmnElementSelection|undefined;
      if(element&&element.businessObject?.name!==name)(modeler.get("modeling") as BpmnModeling).updateProperties(element,{name});
    }
    setRenameTarget(null);
  },[]);
  const cancelRename=useCallback(()=>setRenameTarget(null),[]);

  const updateSelectedNodeName = useCallback(
    (newName: string) => {
      if (!modelerRef.current || !selectedElement) return;
      setSelectedElement((prev) => (prev ? { ...prev, name: newName } : null));

      try {
        const elementRegistry = modelerRef.current.get(
          "elementRegistry",
        ) as BpmnElementRegistry;
        const modeling = modelerRef.current.get("modeling") as BpmnModeling;
        const elem = elementRegistry.get?.(selectedElement.id);
        if (elem) {
          modeling.updateProperties(elem, { name: newName });
          scheduleUnsavedCheck();
        }
      } catch (err) {
        console.warn("[bpmn] inline name update failed", err);
      }
    },
    [selectedElement, scheduleUnsavedCheck],
  );

  const updateSelectedNodeDoc = useCallback(
    (newDoc: string) => {
      if (!modelerRef.current || !selectedElement) return;
      setSelectedElement((prev) =>
        prev ? { ...prev, documentation: newDoc } : null,
      );

      try {
        const elementRegistry = modelerRef.current.get(
          "elementRegistry",
        ) as BpmnElementRegistry;
        const bpmnFactory = modelerRef.current.get(
          "bpmnFactory",
        ) as BpmnFactory;
        const modeling = modelerRef.current.get("modeling") as BpmnModeling;
        const elem = elementRegistry.get?.(selectedElement.id) as
          | { businessObject?: { documentation?: Array<{ text?: string }> } }
          | undefined;
        if (elem) {
          const { traceability } = splitTraceability(
            elem.businessObject?.documentation?.[0]?.text,
          );
          const docObj = bpmnFactory.create("bpmn:Documentation", {
            text: withTraceability(newDoc, traceability),
          });
          modeling.updateProperties(elem, { documentation: [docObj] });
          scheduleUnsavedCheck();
        }
      } catch (err) {
        console.warn("[bpmn] inline documentation update failed", err);
      }
    },
    [selectedElement, scheduleUnsavedCheck],
  );

  const zoomBy = useCallback((delta: number) => {
    if (!modelerRef.current) return;
    const canvasService: BpmnCanvasService = canvas(modelerRef.current);
    const currentZoom = (canvasService.zoom() as number) || 1;
    canvasService.zoom(
      // Match diagram-js wheel/keyboard zoom's native 20–400% range.
      Math.min(Math.max(currentZoom + delta, 0.2), 4),
    );
  }, []);

  const updateSelectedMetadata = (patch: Partial<EnterpriseMetadata>) => {
    const modeler = modelerRef.current;
    if (!modeler || !selectedElement) return;
    const element = (modeler.get("elementRegistry") as BpmnElementRegistry).get?.(selectedElement.id);
    if (!element) return;
    try {
      (modeler.get("modeling") as BpmnModeling).updateProperties(element, Object.fromEntries(Object.entries(patch).map(([field, value]) => [`delir:${field}`, value])));
      scheduleUnsavedCheck();
    } catch (err) { setError(httpErrorMessage(err, "Aggiornamento proprietà non riuscito")); }
  };
  const deleteSelectedElement = () => {
    const modeler = modelerRef.current;
    if (!modeler || !selectedElement) return;
    const element = (modeler.get("elementRegistry") as BpmnElementRegistry).get?.(selectedElement.id);
    if (!element) return;
    try { (modeler.get("modeling") as BpmnModeling).removeElements([element]); scheduleUnsavedCheck(); }
    catch (err) { setError(httpErrorMessage(err, "Eliminazione elemento non riuscita")); }
  };

  const zoomIn = useCallback(() => zoomBy(0.2), [zoomBy]);
  const zoomOut = useCallback(() => zoomBy(-0.2), [zoomBy]);
  const zoomFit = useCallback(() => {
    if (modelerRef.current) fitCanvas(modelerRef.current);
  }, []);
  const zoomReadable = useCallback(() => {
    if (modelerRef.current) frameCanvasForReading(modelerRef.current);
  }, []);

  const clearSelection = useCallback(() => {
    focusedElementIdRef.current = null;
    const selection = modelerRef.current?.get("selection") as { select: (elements: unknown[]) => void } | undefined;
    selection?.select([]);
    setSelectedElement(null);
  }, []);

  const selectElement = useCallback((elementId: string) => {
    const modeler = modelerRef.current;
    if (!modeler) return false;
    const registry = modeler.get("elementRegistry") as BpmnElementRegistry;
    const element = registry.get?.(elementId);
    if (!element) {
      // Sta su un altro foglio: si apre quello, e si mostra l'elemento li'.
      const sheet = modeler.sheetOf(elementId);
      if (sheet === undefined || sheet === modeler.sheets.open) return false;
      void openSheet(sheet, elementId);
      return true;
    }
    const selection = modeler.get("selection") as { select: (element: unknown) => void };
    const canvasService = modeler.get("canvas") as {
      scrollToElement?: (element: unknown, padding?: number) => void;
    };
    focusedElementIdRef.current = elementId;
    selection.select(element);
    canvasService.scrollToElement?.(element, 40);
    return true;
  }, [openSheet]);

  const focusSourceRef = useCallback((sourceRef: string) => {
    const id = provenanceIndexRef.current.get(sourceRef)?.[0];
    return id ? selectElement(id) : false;
  }, [selectElement]);

  const activateTool = useCallback((id: string, action: "click" | "dragstart", event: Event) => {
    const palette = modelerRef.current?.get("palette") as PaletteService | undefined;
    palette?.triggerEntry(id, action, event);
  }, []);

  return {
    ...presentation,
    creationTools,
    activateTool,
    elements,
    selectElement,
    retryLoad: () => setReloadKey((value) => value + 1),
    containerRef,
    fileInputRef,
    isReady,
    isEmptyModel,
    status,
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
    save: () => void save(),
    hasConflict,
    reloadLatest: () => void reloadLatest(),
    restoreVersion: (versionId: number) => void restoreVersion(versionId),
    exportXml: () => void exportXml(),
    importFile: (file: File | undefined) => void importFile(file),
    importError,
    dismissImportError: () => setImportError(null),
    recentChange,
    dismissRecentChange: clearRecentChangeMarkers,
    undoRecentChange: () => {
      const versionId = recentChange?.previousVersionId;
      clearRecentChangeMarkers();
      if (versionId != null) void restoreVersion(versionId);
    },
    showRecentChange: () => {
      const target = recentChange && [...recentChange.changes.added, ...recentChange.changes.changed]
        .find((item) => !item.connection);
      if (target) selectElement(target.id);
    },
    zoomIn,
    zoomOut,
    zoomFit,
    zoomReadable,
    focusSourceRef,
    sheets,
    openSheet: (sheet: string | null) => {
      // Tornando indietro si ritrova la fase da cui si viene.
      const { trail } = sheets;
      const at = trail.findIndex((step) => step.id === sheet);
      void openSheet(sheet, trail[at + 1]?.id ?? null);
    },
  };
}
