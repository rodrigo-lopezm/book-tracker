import { useEffect, useRef, useState } from "react";

import { ApiError, BookTrackerApiClient } from "../api/client";
import { useAnimatedPresence } from "../hooks/useAnimatedPresence";
import type {
  CloudStatusResponse,
  CsvImportPreviewResponse,
  CsvImportResponse,
  CsvSourceFormat,
  JsonBackupPreviewResponse,
  JsonBackupRestoreResponse,
} from "../types/api";
import {
  STATUS_LABELS,
  formatAuthors,
  formatRatingOutOfFive,
  formatSessionDate,
} from "../utils/formatters";

export type ImportExportTab = "import" | "restore" | "export";

export interface ImportExportSummary {
  imported: number;
  updated: number;
  enriched: number;
  sessionsRestored?: number;
  overridesRestored?: number;
  goalsRestored?: number;
  shelvesRestored?: number;
  quotesRestored?: number;
}

export interface ImportExportModalProps {
  open: boolean;
  client: BookTrackerApiClient;
  cloudStatus?: CloudStatusResponse;
  initialTab?: ImportExportTab;
  onClose: () => void;
  onImportCompleted: (summary: ImportExportSummary) => void;
  onExportJson?: () => Promise<void>;
}

type ImportStep = "upload" | "previewing" | "preview" | "importing" | "enriching" | "done";
type RestoreStep = "upload" | "previewing" | "preview" | "restoring" | "done";

const MAX_CSV_BYTES = 5 * 1024 * 1024;
const MAX_BACKUP_JSON_BYTES = 10 * 1024 * 1024;
const ENRICH_BATCH_SIZE = 25;

const SOURCE_FORMAT_LABELS: Record<CsvSourceFormat, string> = {
  goodreads: "Goodreads",
  storygraph: "StoryGraph",
  leafline: "Leafline",
  generic: "Generic",
};

function chunkIds(ids: number[], size: number): number[][] {
  const chunks: number[][] = [];
  for (let i = 0; i < ids.length; i += size) {
    chunks.push(ids.slice(i, i + size));
  }
  return chunks;
}

function isAbortError(err: unknown): boolean {
  if (err instanceof DOMException && err.name === "AbortError") {
    return true;
  }
  return err instanceof Error && err.name === "AbortError";
}

function getCsvByteLength(text: string): number {
  if (typeof TextEncoder !== "undefined") {
    return new TextEncoder().encode(text).byteLength;
  }
  return text.length;
}

function buildCsvFilename(date: Date = new Date()): string {
  return `leafline-library-${date.toISOString().slice(0, 10)}.csv`;
}

function formatError(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    return err.detail || fallback;
  }
  if (err instanceof Error && err.message.trim()) {
    return err.message;
  }
  return fallback;
}

export function ImportExportModal({
  open,
  client,
  cloudStatus,
  initialTab = "import",
  onClose,
  onImportCompleted,
  onExportJson,
}: ImportExportModalProps) {
  const [tab, setTab] = useState<ImportExportTab>(initialTab);

  // Import state
  const [step, setStep] = useState<ImportStep>("upload");
  const [dragActive, setDragActive] = useState(false);
  const [fileName, setFileName] = useState<string | null>(null);
  const [csvText, setCsvText] = useState<string | null>(null);
  const [preview, setPreview] = useState<CsvImportPreviewResponse | null>(null);
  const [updateExisting, setUpdateExisting] = useState(false);
  const [enrichAfterImport, setEnrichAfterImport] = useState(true);
  const [importResult, setImportResult] = useState<CsvImportResponse | null>(null);
  const [enrichTotal, setEnrichTotal] = useState(0);
  const [enrichProcessed, setEnrichProcessed] = useState(0);
  const [enrichEnriched, setEnrichEnriched] = useState(0);
  const [enrichNotFound, setEnrichNotFound] = useState(0);
  const [enrichAttempted, setEnrichAttempted] = useState(false);
  const [enrichStopped, setEnrichStopped] = useState(false);
  const [providerUnavailable, setProviderUnavailable] = useState(false);
  const [providerError, setProviderError] = useState<string | null>(null);
  const [enrichError, setEnrichError] = useState<string | null>(null);
  const [importError, setImportError] = useState<string | null>(null);

  // Restore JSON state
  const [restoreStep, setRestoreStep] = useState<RestoreStep>("upload");
  const [restoreDragActive, setRestoreDragActive] = useState(false);
  const [restoreFileName, setRestoreFileName] = useState<string | null>(null);
  const [restoreJsonText, setRestoreJsonText] = useState<string | null>(null);
  const [restorePreview, setRestorePreview] = useState<JsonBackupPreviewResponse | null>(null);
  const [restoreUpdateExisting, setRestoreUpdateExisting] = useState(false);
  const [restoreResult, setRestoreResult] = useState<JsonBackupRestoreResponse | null>(null);
  const [restoreError, setRestoreError] = useState<string | null>(null);

  // Export state
  const [exportingCsv, setExportingCsv] = useState(false);
  const [exportingJson, setExportingJson] = useState(false);
  const [exportStatus, setExportStatus] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const restoreFileInputRef = useRef<HTMLInputElement | null>(null);
  const previewAbortRef = useRef<AbortController | null>(null);
  const restoreAbortRef = useRef<AbortController | null>(null);
  const enrichAbortRef = useRef<AbortController | null>(null);
  const exportAbortRef = useRef<AbortController | null>(null);
  const stopEnrichRef = useRef(false);
  const openRef = useRef(open);

  const isBusy =
    step === "previewing" ||
    step === "importing" ||
    step === "enriching" ||
    restoreStep === "previewing" ||
    restoreStep === "restoring" ||
    exportingCsv ||
    exportingJson;

  const resetImportState = () => {
    previewAbortRef.current?.abort();
    previewAbortRef.current = null;
    enrichAbortRef.current?.abort();
    enrichAbortRef.current = null;
    stopEnrichRef.current = false;
    setStep("upload");
    setDragActive(false);
    setFileName(null);
    setCsvText(null);
    setPreview(null);
    setUpdateExisting(false);
    setEnrichAfterImport(true);
    setImportResult(null);
    setEnrichTotal(0);
    setEnrichProcessed(0);
    setEnrichEnriched(0);
    setEnrichNotFound(0);
    setEnrichAttempted(false);
    setEnrichStopped(false);
    setProviderUnavailable(false);
    setProviderError(null);
    setEnrichError(null);
    setImportError(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const resetRestoreState = () => {
    restoreAbortRef.current?.abort();
    restoreAbortRef.current = null;
    setRestoreStep("upload");
    setRestoreDragActive(false);
    setRestoreFileName(null);
    setRestoreJsonText(null);
    setRestorePreview(null);
    setRestoreUpdateExisting(false);
    setRestoreResult(null);
    setRestoreError(null);
    if (restoreFileInputRef.current) {
      restoreFileInputRef.current.value = "";
    }
  };

  useEffect(() => {
    openRef.current = open;
    if (!open) {
      previewAbortRef.current?.abort();
      previewAbortRef.current = null;
      restoreAbortRef.current?.abort();
      restoreAbortRef.current = null;
      enrichAbortRef.current?.abort();
      enrichAbortRef.current = null;
      exportAbortRef.current?.abort();
      exportAbortRef.current = null;
      return;
    }

    setTab(initialTab);
    resetImportState();
    resetRestoreState();
    setExportingCsv(false);
    setExportingJson(false);
    setExportStatus(null);
    setExportError(null);

    return () => {
      openRef.current = false;
      previewAbortRef.current?.abort();
      previewAbortRef.current = null;
      restoreAbortRef.current?.abort();
      restoreAbortRef.current = null;
      enrichAbortRef.current?.abort();
      enrichAbortRef.current = null;
      exportAbortRef.current?.abort();
      exportAbortRef.current = null;
    };
  }, [open, initialTab]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isBusy) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, isBusy, onClose]);

  const { rendered, closing } = useAnimatedPresence(open, 115);

  if (!rendered) {
    return null;
  }

  const handleFileSelected = async (file: File | null | undefined) => {
    if (!file) {
      return;
    }

    setImportError(null);
    setPreview(null);
    setImportResult(null);

    if (file.size > MAX_CSV_BYTES) {
      setFileName(null);
      setCsvText(null);
      setStep("upload");
      setImportError(
        "CSV file exceeds the 5 MiB limit. Split large exports into smaller files and try again.",
      );
      return;
    }

    let text: string;
    try {
      text = await file.text();
    } catch {
      setFileName(null);
      setCsvText(null);
      setStep("upload");
      setImportError("Could not read the selected CSV file.");
      return;
    }

    if (!text.trim()) {
      setFileName(null);
      setCsvText(null);
      setStep("upload");
      setImportError("The selected CSV file is empty.");
      return;
    }

    if (getCsvByteLength(text) > MAX_CSV_BYTES) {
      setFileName(null);
      setCsvText(null);
      setStep("upload");
      setImportError(
        "CSV file exceeds the 5 MiB limit. Split large exports into smaller files and try again.",
      );
      return;
    }

    previewAbortRef.current?.abort();
    const controller = new AbortController();
    previewAbortRef.current = controller;

    setFileName(file.name);
    setCsvText(text);
    setStep("previewing");

    try {
      const result = await client.previewCsvImport(text, controller.signal);
      if (controller.signal.aborted) {
        return;
      }
      setPreview(result);
      setStep("preview");
    } catch (err) {
      if (controller.signal.aborted || isAbortError(err)) {
        return;
      }
      setFileName(null);
      setCsvText(null);
      setStep("upload");
      setImportError(formatError(err, "Could not preview the CSV file."));
    } finally {
      if (previewAbortRef.current === controller) {
        previewAbortRef.current = null;
      }
    }
  };

  const handleStopEnriching = () => {
    stopEnrichRef.current = true;
    enrichAbortRef.current?.abort();
  };

  const handleStartImport = async () => {
    if (!csvText || !preview) {
      return;
    }

    setImportError(null);
    setEnrichError(null);
    setProviderUnavailable(false);
    setProviderError(null);
    setEnrichStopped(false);
    setEnrichAttempted(false);
    setEnrichProcessed(0);
    setEnrichEnriched(0);
    setEnrichNotFound(0);
    stopEnrichRef.current = false;
    setStep("importing");

    let result: CsvImportResponse;
    try {
      result = await client.importCsv({
        csv_text: csvText,
        update_existing: updateExisting,
      });
    } catch (err) {
      if (!openRef.current || (err instanceof ApiError && err.status === 401)) {
        return;
      }
      if (isAbortError(err)) {
        setStep("preview");
        return;
      }
      setStep("preview");
      setImportError(formatError(err, "Could not import the CSV file."));
      return;
    }

    if (!openRef.current) {
      return;
    }

    setImportResult(result);

    const recordIds = result.enrichable_record_ids;
    if (!enrichAfterImport || recordIds.length === 0) {
      setStep("done");
      onImportCompleted({
        imported: result.imported_count,
        updated: result.updated_count,
        enriched: 0,
      });
      return;
    }

    const batches = chunkIds(recordIds, ENRICH_BATCH_SIZE);
    setEnrichAttempted(true);
    setEnrichTotal(recordIds.length);
    setStep("enriching");

    let totalProcessed = 0;
    let totalEnriched = 0;
    let totalNotFound = 0;

    for (const batch of batches) {
      if (!openRef.current) {
        return;
      }
      if (stopEnrichRef.current) {
        setEnrichStopped(true);
        break;
      }

      const controller = new AbortController();
      enrichAbortRef.current = controller;

      try {
        const batchResult = await client.enrichCsvRecords(
          { record_ids: batch },
          controller.signal,
        );
        if (!openRef.current) {
          return;
        }
        totalProcessed += batchResult.processed_count;
        totalEnriched += batchResult.enriched_count;
        totalNotFound += batchResult.not_found_count;
        setEnrichProcessed(totalProcessed);
        setEnrichEnriched(totalEnriched);
        setEnrichNotFound(totalNotFound);

        if (batchResult.provider_unavailable) {
          setProviderUnavailable(true);
          setProviderError(batchResult.provider_error);
          break;
        }
      } catch (err) {
        if (!openRef.current || (err instanceof ApiError && err.status === 401)) {
          return;
        }
        if (stopEnrichRef.current || controller.signal.aborted || isAbortError(err)) {
          setEnrichStopped(true);
          break;
        }
        setEnrichError(
          formatError(err, "Metadata enrichment stopped early due to a network or API error."),
        );
        break;
      } finally {
        if (enrichAbortRef.current === controller) {
          enrichAbortRef.current = null;
        }
      }
    }

    if (!openRef.current) {
      return;
    }

    setStep("done");
    onImportCompleted({
      imported: result.imported_count,
      updated: result.updated_count,
      enriched: totalEnriched,
    });
  };

  const handleRestoreFileSelected = async (file: File | null | undefined) => {
    if (!file) {
      return;
    }

    setRestoreError(null);
    setRestorePreview(null);
    setRestoreResult(null);

    if (file.size > MAX_BACKUP_JSON_BYTES) {
      setRestoreFileName(null);
      setRestoreJsonText(null);
      setRestoreStep("upload");
      setRestoreError(
        "JSON backup exceeds the 10 MiB limit. Choose a smaller Leafline backup archive.",
      );
      return;
    }

    let text: string;
    try {
      text = await file.text();
    } catch {
      setRestoreFileName(null);
      setRestoreJsonText(null);
      setRestoreStep("upload");
      setRestoreError("Could not read the selected JSON backup file.");
      return;
    }

    if (!text.trim()) {
      setRestoreFileName(null);
      setRestoreJsonText(null);
      setRestoreStep("upload");
      setRestoreError("The selected JSON backup file is empty.");
      return;
    }

    if (getCsvByteLength(text) > MAX_BACKUP_JSON_BYTES) {
      setRestoreFileName(null);
      setRestoreJsonText(null);
      setRestoreStep("upload");
      setRestoreError(
        "JSON backup exceeds the 10 MiB limit. Choose a smaller Leafline backup archive.",
      );
      return;
    }

    restoreAbortRef.current?.abort();
    const controller = new AbortController();
    restoreAbortRef.current = controller;

    setRestoreFileName(file.name);
    setRestoreJsonText(text);
    setRestoreStep("previewing");

    try {
      const response = await client.previewJsonBackup(text, controller.signal);
      if (!openRef.current || controller.signal.aborted) {
        return;
      }
      setRestorePreview(response);
      setRestoreStep("preview");
    } catch (err) {
      if (
        !openRef.current ||
        controller.signal.aborted ||
        isAbortError(err) ||
        (err instanceof ApiError && err.status === 401)
      ) {
        return;
      }
      setRestoreFileName(null);
      setRestoreJsonText(null);
      setRestoreStep("upload");
      setRestoreError(formatError(err, "Could not preview this JSON backup file."));
    } finally {
      if (restoreAbortRef.current === controller) {
        restoreAbortRef.current = null;
      }
    }
  };

  const handleStartRestore = async () => {
    if (!restoreJsonText || !restorePreview) {
      return;
    }

    restoreAbortRef.current?.abort();
    const controller = new AbortController();
    restoreAbortRef.current = controller;

    setRestoreError(null);
    setRestoreStep("restoring");

    try {
      const result = await client.restoreJsonBackup(
        {
          json_text: restoreJsonText,
          update_existing: restoreUpdateExisting,
        },
        controller.signal,
      );
      if (!openRef.current || controller.signal.aborted) {
        return;
      }
      setRestoreResult(result);
      setRestoreStep("done");
      const restoreSummary: ImportExportSummary = {
        imported: result.imported_books_count,
        updated: result.updated_books_count,
        enriched: 0,
        sessionsRestored: result.sessions_restored_count,
        overridesRestored: result.overrides_restored_count,
      };
      if (result.goals_restored_count !== undefined) {
        restoreSummary.goalsRestored = result.goals_restored_count;
      }
      if (result.shelves_restored_count !== undefined) {
        restoreSummary.shelvesRestored = result.shelves_restored_count;
      }
      if (result.quotes_restored_count !== undefined) {
        restoreSummary.quotesRestored = result.quotes_restored_count;
      }
      onImportCompleted(restoreSummary);
    } catch (err) {
      if (
        !openRef.current ||
        controller.signal.aborted ||
        isAbortError(err) ||
        (err instanceof ApiError && err.status === 401)
      ) {
        return;
      }
      setRestoreStep("preview");
      setRestoreError(formatError(err, "Could not restore the JSON backup file."));
    } finally {
      if (restoreAbortRef.current === controller) {
        restoreAbortRef.current = null;
      }
    }
  };

  const handleDownloadCsv = async () => {
    exportAbortRef.current?.abort();
    const controller = new AbortController();
    exportAbortRef.current = controller;

    setExportError(null);
    setExportStatus(null);
    setExportingCsv(true);

    try {
      const csv = await client.exportBooksCsv(controller.signal);
      if (!openRef.current || controller.signal.aborted) {
        return;
      }
      const filename = buildCsvFilename();
      if (typeof window !== "undefined" && typeof URL.createObjectURL === "function") {
        const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
        const blobUrl = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = blobUrl;
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        window.setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
      }
      setExportStatus(`Downloaded ${filename}.`);
    } catch (err) {
      if (
        !openRef.current ||
        controller.signal.aborted ||
        isAbortError(err) ||
        (err instanceof ApiError && err.status === 401)
      ) {
        return;
      }
      setExportError(formatError(err, "Could not export your library as CSV."));
    } finally {
      if (exportAbortRef.current === controller) {
        exportAbortRef.current = null;
      }
      if (openRef.current) {
        setExportingCsv(false);
      }
    }
  };

  const handleDownloadJson = async () => {
    if (!onExportJson) {
      return;
    }
    setExportError(null);
    setExportStatus(null);
    setExportingJson(true);
    try {
      await onExportJson();
      if (openRef.current) {
        setExportStatus("Downloaded full JSON backup.");
      }
    } catch (err) {
      if (!openRef.current || (err instanceof ApiError && err.status === 401)) {
        return;
      }
      setExportError(formatError(err, "Could not export your JSON backup."));
    } finally {
      if (openRef.current) {
        setExportingJson(false);
      }
    }
  };

  const canImport =
    preview !== null &&
    (preview.ready_to_import > 0 || (updateExisting && preview.duplicate_count > 0));

  const enrichPercent =
    enrichTotal > 0 ? Math.min(100, Math.round((enrichProcessed / enrichTotal) * 100)) : 0;

  return (
    <div
      className={`fixed inset-0 z-50 flex items-center justify-center p-gutter-md bg-black/50 backdrop-blur-[2px] ${
        closing ? "animate-backdrop-out pointer-events-none" : "animate-backdrop-in"
      }`}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !isBusy && !closing) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="import-export-modal-title"
        className={`w-full max-w-3xl max-h-[90vh] overflow-y-auto rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant shadow-xl flex flex-col ${
          closing ? "animate-modal-out" : "animate-modal-in"
        }`}
      >
        {/* Header */}
        <div className="sticky top-0 z-10 bg-light-surface dark:bg-dark-surface border-b border-light-outline-variant dark:border-dark-outline-variant px-gutter-lg py-gutter-md flex items-start justify-between gap-gutter-md">
          <div>
            <h2
              id="import-export-modal-title"
              className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface"
            >
              Import &amp; Export Library
            </h2>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Move your reading history from Goodreads, StoryGraph, or a Leafline CSV/JSON backup.
            </p>
          </div>
          <button
            type="button"
            disabled={isBusy}
            onClick={onClose}
            aria-label="Close import and export modal"
            className="w-8 h-8 rounded-full inline-flex items-center justify-center text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high disabled:opacity-40 transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[20px]">
              close
            </span>
          </button>
        </div>

        {/* Tab Bar */}
        <div className="px-gutter-lg pt-gutter-md">
          <div
            role="tablist"
            aria-label="Library migration mode"
            className="inline-flex flex-wrap rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-0.5"
          >
            <button
              id="import-export-tab-import"
              type="button"
              role="tab"
              aria-selected={tab === "import"}
              aria-controls="import-export-panel-import"
              disabled={isBusy}
              onClick={() => setTab("import")}
              className={`inline-flex items-center gap-1.5 px-gutter-md py-1.5 rounded-full font-label text-label-md disabled:opacity-50 transition-colors duration-state-change ${
                tab === "import"
                  ? "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary"
                  : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
              }`}
            >
              <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                upload_file
              </span>
              <span>Import CSV</span>
            </button>
            <button
              id="import-export-tab-restore"
              type="button"
              role="tab"
              aria-selected={tab === "restore"}
              aria-controls="import-export-panel-restore"
              disabled={isBusy}
              onClick={() => setTab("restore")}
              className={`inline-flex items-center gap-1.5 px-gutter-md py-1.5 rounded-full font-label text-label-md disabled:opacity-50 transition-colors duration-state-change ${
                tab === "restore"
                  ? "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary"
                  : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
              }`}
            >
              <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                history
              </span>
              <span>Restore JSON</span>
            </button>
            <button
              id="import-export-tab-export"
              type="button"
              role="tab"
              aria-selected={tab === "export"}
              aria-controls="import-export-panel-export"
              disabled={isBusy}
              onClick={() => setTab("export")}
              className={`inline-flex items-center gap-1.5 px-gutter-md py-1.5 rounded-full font-label text-label-md disabled:opacity-50 transition-colors duration-state-change ${
                tab === "export"
                  ? "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary"
                  : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
              }`}
            >
              <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                download
              </span>
              <span>Export CSV</span>
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="p-gutter-lg flex flex-col gap-gutter-md">
          {tab === "import" ? (
            <div
              id="import-export-panel-import"
              role="tabpanel"
              aria-labelledby="import-export-tab-import"
              className="flex flex-col gap-gutter-md"
            >
              {importError && (
                <div
                  role="alert"
                  className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container"
                >
                  {importError}
                </div>
              )}

              {step === "upload" && (
                <div
                  onDragEnter={(event) => {
                    event.preventDefault();
                    setDragActive(true);
                  }}
                  onDragOver={(event) => {
                    event.preventDefault();
                    setDragActive(true);
                  }}
                  onDragLeave={(event) => {
                    event.preventDefault();
                    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
                      setDragActive(false);
                    }
                  }}
                  onDrop={(event) => {
                    event.preventDefault();
                    setDragActive(false);
                    const file = event.dataTransfer.files?.[0];
                    void handleFileSelected(file);
                  }}
                  className={`rounded-lg border-2 border-dashed p-gutter-xl text-center flex flex-col items-center gap-gutter-sm transition-colors duration-state-change ${
                    dragActive
                      ? "border-light-primary dark:border-dark-primary bg-light-surface-variant/60 dark:bg-dark-surface-variant/60"
                      : "border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-lowest dark:bg-dark-surface-container-low"
                  }`}
                >
                  <span
                    aria-hidden="true"
                    className="material-symbols-outlined text-[40px] text-light-primary dark:text-dark-primary"
                  >
                    upload_file
                  </span>
                  <h3 className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">
                    Drop your CSV export here
                  </h3>
                  <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-md">
                    Supports Goodreads, StoryGraph, Leafline, and generic CSV files with a{" "}
                    <span className="font-mono text-mono-sm">Title</span> column (up to 5 MiB and
                    5,000 rows).
                  </p>
                  <label
                    htmlFor="csv-import-file-input"
                    className="mt-gutter-xs inline-flex items-center gap-1.5 px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container font-label text-label-md cursor-pointer transition-colors duration-state-change"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                      folder_open
                    </span>
                    <span>Choose CSV file</span>
                  </label>
                  <input
                    ref={fileInputRef}
                    id="csv-import-file-input"
                    type="file"
                    accept=".csv,text/csv"
                    className="sr-only"
                    onChange={(event) => {
                      const file = event.target.files?.[0];
                      void handleFileSelected(file);
                      event.target.value = "";
                    }}
                  />
                </div>
              )}

              {step === "previewing" && (
                <div
                  role="status"
                  className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col items-center gap-gutter-sm text-center"
                >
                  <span
                    aria-hidden="true"
                    className="material-symbols-outlined text-[32px] text-light-primary dark:text-dark-primary animate-spin"
                  >
                    progress_activity
                  </span>
                  <p className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">
                    Analyzing {fileName ?? "CSV file"}...
                  </p>
                  <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Detecting format, checking ISBNs, and matching existing books in your library.
                  </p>
                </div>
              )}

              {step === "preview" && preview && (
                <div className="flex flex-col gap-gutter-md">
                  {/* Detected source header */}
                  <div className="flex flex-wrap items-center justify-between gap-gutter-sm rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm">
                    <div className="flex flex-wrap items-center gap-gutter-sm min-w-0">
                      <span className="px-gutter-sm py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary font-label text-label-sm">
                        {SOURCE_FORMAT_LABELS[preview.detected_format]}
                      </span>
                      <span className="font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface truncate">
                        {fileName}
                      </span>
                      <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                        {preview.total_rows} {preview.total_rows === 1 ? "row" : "rows"}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={resetImportState}
                      className="font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline"
                    >
                      Choose another file
                    </button>
                  </div>

                  {/* KPI Tiles */}
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-gutter-sm">
                    <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md">
                      <div className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Ready
                      </div>
                      <div className="font-headline text-headline-md text-light-primary dark:text-dark-primary tabular-nums">
                        {preview.ready_to_import}
                      </div>
                    </div>
                    <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md">
                      <div className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Duplicates
                      </div>
                      <div className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {preview.duplicate_count}
                      </div>
                    </div>
                    <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md">
                      <div className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Missing ISBN
                      </div>
                      <div className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {preview.missing_isbn_count}
                      </div>
                    </div>
                    <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md">
                      <div className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Invalid
                      </div>
                      <div className="font-headline text-headline-md text-light-error dark:text-dark-error tabular-nums">
                        {preview.invalid_count}
                      </div>
                    </div>
                  </div>

                  {/* Custom Shelves Notice */}
                  {preview.ignored_custom_shelves_count > 0 && (
                    <div
                      role="note"
                      className="rounded-md bg-light-surface-variant/60 dark:bg-dark-surface-variant/60 border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm flex items-start gap-gutter-sm font-body text-body-sm text-light-on-surface dark:text-dark-on-surface"
                    >
                      <span
                        aria-hidden="true"
                        className="material-symbols-outlined text-[18px] text-light-primary dark:text-dark-primary shrink-0"
                      >
                        info
                      </span>
                      <span>
                        {preview.ignored_custom_shelves_count} custom shelf or tag{" "}
                        {preview.ignored_custom_shelves_count === 1 ? "entry was" : "entries were"}{" "}
                        ignored so your personal notes stay clean.
                      </span>
                    </div>
                  )}

                  {/* Cloud Quota Notice */}
                  {preview.cloud_remaining_slots !== null && (
                    <div
                      role="note"
                      className="rounded-md bg-light-secondary-container/40 dark:bg-dark-secondary-container/40 border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm flex items-start gap-gutter-sm font-body text-body-sm text-light-on-surface dark:text-dark-on-surface"
                    >
                      <span
                        aria-hidden="true"
                        className="material-symbols-outlined text-[18px] text-light-primary dark:text-dark-primary shrink-0"
                      >
                        cloud_queue
                      </span>
                      <span>
                        Cloud quota:{" "}
                        <strong className="tabular-nums">{preview.cloud_remaining_slots}</strong>{" "}
                        {preview.cloud_remaining_slots === 1 ? "slot" : "slots"} remaining
                        {preview.cloud_max_books !== null
                          ? ` out of ${preview.cloud_max_books} free tracked books`
                          : ""}
                        .
                        {preview.ready_to_import > preview.cloud_remaining_slots
                          ? " Extra new books beyond the remaining limit will be skipped gracefully."
                          : ""}
                        {cloudStatus?.official_cloud_mode
                          ? " Self-hosted instances have no book limits."
                          : ""}
                      </span>
                    </div>
                  )}

                  {/* Sample Rows Preview Table */}
                  {preview.sample_rows.length > 0 && (
                    <div className="flex flex-col gap-gutter-xs">
                      <h3 className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
                        Preview rows ({preview.sample_rows.length} shown)
                      </h3>
                      <div className="overflow-x-auto rounded-md border border-light-outline-variant dark:border-dark-outline-variant">
                        <table className="w-full text-left border-collapse">
                          <thead className="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant">
                            <tr className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                              <th className="px-gutter-sm py-gutter-xs">#</th>
                              <th className="px-gutter-sm py-gutter-xs">Title &amp; Author</th>
                              <th className="px-gutter-sm py-gutter-xs">ISBN</th>
                              <th className="px-gutter-sm py-gutter-xs">Status</th>
                              <th className="px-gutter-sm py-gutter-xs">Rating</th>
                              <th className="px-gutter-sm py-gutter-xs">Date Read</th>
                              <th className="px-gutter-sm py-gutter-xs">Notes</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant font-body text-body-sm">
                            {preview.sample_rows.map((row) => (
                              <tr
                                key={row.row_number}
                                className="bg-light-surface-container-lowest dark:bg-dark-surface-container-low"
                              >
                                <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums align-top">
                                  {row.row_number}
                                </td>
                                <td className="px-gutter-sm py-gutter-xs align-top">
                                  <div className="font-medium text-light-on-surface dark:text-dark-on-surface">
                                    {row.title}
                                  </div>
                                  <div className="text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                                    {formatAuthors(row.authors)}
                                  </div>
                                </td>
                                <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums align-top">
                                  {row.isbn ?? "—"}
                                </td>
                                <td className="px-gutter-sm py-gutter-xs text-light-on-surface dark:text-dark-on-surface whitespace-nowrap align-top">
                                  {STATUS_LABELS[row.status]}
                                </td>
                                <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface tabular-nums whitespace-nowrap align-top">
                                  {row.rating !== null ? formatRatingOutOfFive(row.rating) : "—"}
                                </td>
                                <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant whitespace-nowrap align-top">
                                  {formatSessionDate(row.read_date)}
                                </td>
                                <td className="px-gutter-sm py-gutter-xs align-top">
                                  <div className="flex flex-col gap-0.5">
                                    {row.is_duplicate && (
                                      <span className="inline-flex w-fit px-1.5 py-0.5 rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                                        Duplicate
                                      </span>
                                    )}
                                    {row.warnings.map((warning, idx) => (
                                      <span
                                        key={`${row.row_number}-w-${idx}`}
                                        className="text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                                      >
                                        {warning}
                                      </span>
                                    ))}
                                    {!row.is_duplicate && row.warnings.length === 0 && (
                                      <span className="text-light-on-surface-variant dark:text-dark-on-surface-variant">
                                        —
                                      </span>
                                    )}
                                  </div>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}

                  {/* Invalid Rows List */}
                  {preview.invalid_rows.length > 0 && (
                    <div className="flex flex-col gap-gutter-xs">
                      <h3 className="font-label text-label-lg text-light-error dark:text-dark-error">
                        Invalid rows ({preview.invalid_rows.length}
                        {preview.invalid_count > preview.invalid_rows.length
                          ? ` of ${preview.invalid_count}`
                          : ""}
                        )
                      </h3>
                      <ul className="rounded-md bg-light-error-container/40 dark:bg-dark-error-container/40 border border-light-error/60 dark:border-dark-error/60 divide-y divide-light-error/30 dark:divide-dark-error/30 font-body text-body-sm">
                        {preview.invalid_rows.map((issue) => (
                          <li
                            key={`${issue.row_number}-${issue.reason}`}
                            className="px-gutter-md py-gutter-xs text-light-on-error-container dark:text-dark-on-error-container"
                          >
                            <span className="font-mono text-mono-sm font-medium">
                              Row {issue.row_number}
                            </span>
                            {issue.title ? ` (${issue.title})` : ""}: {issue.reason}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Import Options */}
                  <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-sm">
                    <label className="flex items-start gap-gutter-sm cursor-pointer">
                      <input
                        type="checkbox"
                        checked={updateExisting}
                        onChange={(event) => setUpdateExisting(event.target.checked)}
                        className="mt-0.5 rounded border-light-outline-variant dark:border-dark-outline-variant text-light-primary dark:text-dark-primary focus:ring-light-primary dark:focus:ring-dark-primary"
                      />
                      <span className="flex flex-col">
                        <span className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                          Update existing duplicates
                        </span>
                        <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          Non-destructively fill missing ratings, notes, and read dates, bump
                          rereads, and advance reading status for already-tracked books.
                        </span>
                      </span>
                    </label>

                    <label className="flex items-start gap-gutter-sm cursor-pointer">
                      <input
                        type="checkbox"
                        checked={enrichAfterImport}
                        onChange={(event) => setEnrichAfterImport(event.target.checked)}
                        className="mt-0.5 rounded border-light-outline-variant dark:border-dark-outline-variant text-light-primary dark:text-dark-primary focus:ring-light-primary dark:focus:ring-dark-primary"
                      />
                      <span className="flex flex-col">
                        <span className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                          Enrich missing covers &amp; genres after import
                        </span>
                        <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          Fetch missing cover images, genres, page counts, and languages in batches
                          of {ENRICH_BATCH_SIZE} from Open Library / Google Books.
                        </span>
                      </span>
                    </label>
                  </div>

                  {/* Preview Actions */}
                  <div className="flex flex-wrap items-center justify-end gap-gutter-sm pt-gutter-xs border-t border-light-outline-variant dark:border-dark-outline-variant">
                    <button
                      type="button"
                      onClick={onClose}
                      className="px-gutter-md py-gutter-sm rounded-full border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-label text-label-md hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      disabled={!canImport}
                      onClick={() => void handleStartImport()}
                      className="inline-flex items-center gap-1.5 px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container disabled:opacity-50 font-label text-label-md transition-colors duration-state-change"
                    >
                      <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                        library_add
                      </span>
                      <span>
                        {preview.ready_to_import > 0
                          ? `Import ${preview.ready_to_import} ${
                              preview.ready_to_import === 1 ? "book" : "books"
                            }`
                          : "Update duplicates"}
                      </span>
                    </button>
                  </div>
                </div>
              )}

              {step === "importing" && (
                <div
                  role="status"
                  className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col items-center gap-gutter-sm text-center"
                >
                  <span
                    aria-hidden="true"
                    className="material-symbols-outlined text-[32px] text-light-primary dark:text-dark-primary animate-spin"
                  >
                    progress_activity
                  </span>
                  <h3 className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">
                    Importing your library...
                  </h3>
                  <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Saving reading records to your account. Please keep this window open.
                  </p>
                </div>
              )}

              {step === "enriching" && (
                <div
                  role="status"
                  className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md"
                >
                  <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                    <div>
                      <h3 className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">
                        Enriching covers &amp; metadata...
                      </h3>
                      <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                        {enrichProcessed} of {enrichTotal} processed · {enrichEnriched} enriched
                      </p>
                    </div>
                    <span className="font-mono text-mono-sm text-light-primary dark:text-dark-primary tabular-nums">
                      {enrichPercent}%
                    </span>
                  </div>

                  <div
                    role="progressbar"
                    aria-label="Metadata enrichment progress"
                    aria-valuemin={0}
                    aria-valuemax={enrichTotal}
                    aria-valuenow={enrichProcessed}
                    className="h-2.5 w-full rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high overflow-hidden"
                  >
                    <div
                      className="h-full rounded-full bg-light-primary dark:bg-dark-primary transition-all duration-300"
                      style={{ width: `${enrichPercent}%` }}
                    />
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                    <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      Your imported books are already saved. You can stop enriching anytime.
                    </span>
                    <button
                      type="button"
                      onClick={handleStopEnriching}
                      className="inline-flex items-center gap-1.5 px-gutter-md py-gutter-xs rounded-full border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:border-light-error dark:hover:border-dark-error hover:text-light-error dark:hover:text-dark-error font-label text-label-md transition-colors duration-state-change"
                    >
                      <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                        stop_circle
                      </span>
                      <span>Stop enriching</span>
                    </button>
                  </div>
                </div>
              )}

              {step === "done" && importResult && (
                <div className="flex flex-col gap-gutter-md">
                  <div className="flex items-center gap-gutter-sm">
                    <span
                      aria-hidden="true"
                      className="material-symbols-outlined text-[28px] text-light-primary dark:text-dark-primary"
                    >
                      check_circle
                    </span>
                    <div>
                      <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                        Import complete
                      </h3>
                      <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Detected format: {SOURCE_FORMAT_LABELS[importResult.detected_format]}
                      </p>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-gutter-sm">
                    <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md">
                      <div className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Imported
                      </div>
                      <div className="font-headline text-headline-md text-light-primary dark:text-dark-primary tabular-nums">
                        {importResult.imported_count}
                      </div>
                    </div>
                    <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md">
                      <div className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Updated
                      </div>
                      <div className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {importResult.updated_count}
                      </div>
                    </div>
                    <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md">
                      <div className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Skipped duplicates
                      </div>
                      <div className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {importResult.skipped_duplicates_count}
                      </div>
                    </div>
                    <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md">
                      <div className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Enriched
                      </div>
                      <div className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {enrichAttempted ? enrichEnriched : 0}
                      </div>
                    </div>
                  </div>

                  {enrichAttempted && (
                    <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                      Enrichment summary: {enrichProcessed} of {enrichTotal} processed,{" "}
                      {enrichEnriched} enriched, {enrichNotFound} not found externally.
                    </p>
                  )}

                  {enrichStopped && (
                    <div
                      role="status"
                      className="rounded-md bg-light-surface-variant/60 dark:bg-dark-surface-variant/60 border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface dark:text-dark-on-surface"
                    >
                      Enrichment was stopped early. All imported books remain saved in your library.
                    </div>
                  )}

                  {providerUnavailable && (
                    <div
                      role="status"
                      className="rounded-md bg-light-secondary-container/40 dark:bg-dark-secondary-container/40 border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface dark:text-dark-on-surface"
                    >
                      <strong>Metadata provider unavailable:</strong>{" "}
                      {providerError ||
                        "External book metadata lookup is temporarily unavailable. Your imported books are saved and you can edit covers or details anytime."}
                    </div>
                  )}

                  {enrichError && (
                    <div
                      role="alert"
                      className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container"
                    >
                      {enrichError}
                    </div>
                  )}

                  {(importResult.skipped_quota_count > 0 || importResult.invalid_count > 0) && (
                    <div
                      role="note"
                      className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant flex flex-col gap-1"
                    >
                      {importResult.skipped_quota_count > 0 && (
                        <span>
                          Skipped {importResult.skipped_quota_count}{" "}
                          {importResult.skipped_quota_count === 1 ? "book" : "books"} due to cloud
                          storage quota.
                        </span>
                      )}
                      {importResult.invalid_count > 0 && (
                        <span>
                          Skipped {importResult.invalid_count} invalid{" "}
                          {importResult.invalid_count === 1 ? "row" : "rows"}.
                        </span>
                      )}
                    </div>
                  )}

                  {importResult.warnings.length > 0 && (
                    <div className="flex flex-col gap-gutter-xs">
                      <h4 className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                        Warnings ({importResult.warnings.length})
                      </h4>
                      <ul className="list-disc pl-5 rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant py-gutter-sm pr-gutter-md font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant flex flex-col gap-0.5 max-h-40 overflow-y-auto">
                        {importResult.warnings.map((warning, idx) => (
                          <li key={`import-warning-${idx}`}>{warning}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center justify-end gap-gutter-sm pt-gutter-xs border-t border-light-outline-variant dark:border-dark-outline-variant">
                    <button
                      type="button"
                      onClick={resetImportState}
                      className="px-gutter-md py-gutter-sm rounded-full border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-label text-label-md hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
                    >
                      Import another file
                    </button>
                    <button
                      type="button"
                      onClick={onClose}
                      className="px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-md hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container transition-colors duration-state-change"
                    >
                      Done
                    </button>
                  </div>
                </div>
              )}
            </div>
          ) : tab === "restore" ? (
            <div
              id="import-export-panel-restore"
              role="tabpanel"
              aria-labelledby="import-export-tab-restore"
              className="flex flex-col gap-gutter-md"
            >
              {restoreError && (
                <div
                  role="alert"
                  className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container"
                >
                  {restoreError}
                </div>
              )}

              {restoreStep === "upload" && (
                <div
                  onDragEnter={(event) => {
                    event.preventDefault();
                    setRestoreDragActive(true);
                  }}
                  onDragOver={(event) => {
                    event.preventDefault();
                    setRestoreDragActive(true);
                  }}
                  onDragLeave={(event) => {
                    event.preventDefault();
                    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
                      setRestoreDragActive(false);
                    }
                  }}
                  onDrop={(event) => {
                    event.preventDefault();
                    setRestoreDragActive(false);
                    const file = event.dataTransfer.files?.[0];
                    void handleRestoreFileSelected(file);
                  }}
                  className={`rounded-lg border-2 border-dashed p-gutter-xl text-center flex flex-col items-center gap-gutter-sm transition-colors duration-state-change ${
                    restoreDragActive
                      ? "border-light-primary dark:border-dark-primary bg-light-surface-variant/60 dark:bg-dark-surface-variant/60"
                      : "border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-lowest dark:bg-dark-surface-container-low"
                  }`}
                >
                  <span
                    aria-hidden="true"
                    className="material-symbols-outlined text-[40px] text-light-primary dark:text-dark-primary"
                  >
                    restore
                  </span>
                  <h3 className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">
                    Drop a Leafline JSON backup here
                  </h3>
                  <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-md">
                    Restores books, reading logs, notes, ratings, custom shelves, lending history,
                    favorite quotes, reading sessions, goals, and edition overrides exported from
                    Leafline. Up to 10 MiB.
                  </p>
                  <input
                    ref={restoreFileInputRef}
                    id="json-backup-file-input"
                    type="file"
                    accept=".json,application/json"
                    aria-label="Choose JSON backup file"
                    className="sr-only"
                    onChange={(event) => {
                      const file = event.target.files?.[0];
                      event.target.value = "";
                      void handleRestoreFileSelected(file);
                    }}
                  />
                  <button
                    type="button"
                    onClick={() => restoreFileInputRef.current?.click()}
                    className="inline-flex items-center gap-1.5 px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container font-label text-label-md transition-colors duration-state-change"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                      folder_open
                    </span>
                    <span>Choose JSON file</span>
                  </button>
                </div>
              )}

              {restoreStep === "previewing" && (
                <div
                  role="status"
                  className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col items-center gap-gutter-sm"
                >
                  <span
                    aria-hidden="true"
                    className="material-symbols-outlined text-[28px] text-light-primary dark:text-dark-primary animate-spin"
                  >
                    progress_activity
                  </span>
                  <span className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                    Analyzing {restoreFileName ?? "JSON backup"}...
                  </span>
                </div>
              )}

              {restoreStep === "preview" && restorePreview && (
                <div className="flex flex-col gap-gutter-md">
                  <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                    <div className="flex flex-wrap items-center gap-gutter-xs">
                      <span className="inline-flex items-center gap-1 px-gutter-sm py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary font-label text-label-sm">
                        <span aria-hidden="true" className="material-symbols-outlined text-[14px]">
                          verified
                        </span>
                        <span>Schema v{restorePreview.schema_version}</span>
                      </span>
                      {restorePreview.exported_at && (
                        <span className="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          Exported {restorePreview.exported_at.slice(0, 10)}
                        </span>
                      )}
                      {restoreFileName && (
                        <span className="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant truncate max-w-[200px]">
                          {restoreFileName}
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={resetRestoreState}
                      className="font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline"
                    >
                      Choose another file
                    </button>
                  </div>

                  {/* KPI Summary Tiles */}
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-gutter-sm">
                    <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-sm flex flex-col">
                      <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Ready to import
                      </span>
                      <span className="font-headline text-headline-md text-light-primary dark:text-dark-primary tabular-nums">
                        {restorePreview.ready_to_import}
                      </span>
                    </div>
                    <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-sm flex flex-col">
                      <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Duplicates
                      </span>
                      <span className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {restorePreview.duplicate_count}
                      </span>
                    </div>
                    <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-sm flex flex-col">
                      <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Reading sessions
                      </span>
                      <span className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {restorePreview.total_sessions}
                      </span>
                    </div>
                    <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-sm flex flex-col">
                      <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Edition overrides
                      </span>
                      <span className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {restorePreview.overrides_count}
                      </span>
                    </div>
                  </div>

                  {(restorePreview.total_goals ?? 0) > 0 && (
                    <div
                      role="note"
                      className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface dark:text-dark-on-surface flex items-center gap-gutter-xs"
                    >
                      <span
                        aria-hidden="true"
                        className="material-symbols-outlined text-[18px] text-light-primary dark:text-dark-primary"
                      >
                        flag
                      </span>
                      <span>
                        Includes <strong>{restorePreview.total_goals}</strong> annual reading{" "}
                        {restorePreview.total_goals === 1 ? "goal" : "goals"}
                        {(restorePreview.existing_goals_count ?? 0) > 0
                          ? ` (${restorePreview.existing_goals_count} already set — check "Update existing" to overwrite)`
                          : "."}
                      </span>
                    </div>
                  )}

                  {((restorePreview.total_shelves ?? 0) > 0 ||
                    (restorePreview.total_quotes ?? 0) > 0) && (
                    <div
                      role="note"
                      className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface dark:text-dark-on-surface flex items-center gap-gutter-xs"
                    >
                      <span
                        aria-hidden="true"
                        className="material-symbols-outlined text-[18px] text-light-primary dark:text-dark-primary"
                      >
                        sell
                      </span>
                      <span>
                        Includes{" "}
                        {(restorePreview.total_shelves ?? 0) > 0 && (
                          <>
                            <strong>{restorePreview.total_shelves}</strong> custom{" "}
                            {restorePreview.total_shelves === 1 ? "shelf" : "shelves"}
                          </>
                        )}
                        {(restorePreview.total_shelves ?? 0) > 0 &&
                          (restorePreview.total_quotes ?? 0) > 0 &&
                          " and "}
                        {(restorePreview.total_quotes ?? 0) > 0 && (
                          <>
                            <strong>{restorePreview.total_quotes}</strong> favorite{" "}
                            {restorePreview.total_quotes === 1 ? "quote" : "quotes"}
                          </>
                        )}
                        .
                      </span>
                    </div>
                  )}

                  {restorePreview.cloud_remaining_slots !== null &&
                    restorePreview.cloud_max_books !== null && (
                      <div
                        role="note"
                        className="rounded-md bg-light-surface-variant/60 dark:bg-dark-surface-variant/60 border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface dark:text-dark-on-surface"
                      >
                        Cloud library quota: {restorePreview.cloud_remaining_slots} of{" "}
                        {restorePreview.cloud_max_books} slots remaining.
                        {restorePreview.ready_to_import > restorePreview.cloud_remaining_slots
                          ? ` Up to ${restorePreview.ready_to_import - restorePreview.cloud_remaining_slots} new book(s) will be skipped.`
                          : ""}
                      </div>
                    )}

                  {restorePreview.sample_entries.length > 0 && (
                    <div className="rounded-md border border-light-outline-variant dark:border-dark-outline-variant overflow-x-auto">
                      <table className="w-full text-left border-collapse">
                        <thead className="bg-light-surface-container-low dark:bg-dark-surface-container border-b border-light-outline-variant dark:border-dark-outline-variant">
                          <tr>
                            <th className="px-gutter-sm py-2 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                              Title
                            </th>
                            <th className="px-gutter-sm py-2 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                              Author
                            </th>
                            <th className="px-gutter-sm py-2 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                              Status
                            </th>
                            <th className="px-gutter-sm py-2 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                              Rating
                            </th>
                            <th className="px-gutter-sm py-2 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                              Sessions
                            </th>
                            <th className="px-gutter-sm py-2 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                              Flags
                            </th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-light-outline-variant/60 dark:divide-dark-outline-variant/60">
                          {restorePreview.sample_entries.slice(0, 8).map((entry) => (
                            <tr
                              key={`restore-row-${entry.entry_index}`}
                              className="bg-light-surface-container-lowest dark:bg-dark-surface-container-low"
                            >
                              <td className="px-gutter-sm py-2 font-body text-body-sm text-light-on-surface dark:text-dark-on-surface max-w-[200px] truncate">
                                {entry.title}
                              </td>
                              <td className="px-gutter-sm py-2 font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-[140px] truncate">
                                {formatAuthors(entry.authors)}
                              </td>
                              <td className="px-gutter-sm py-2 font-label text-label-sm text-light-on-surface dark:text-dark-on-surface whitespace-nowrap">
                                {STATUS_LABELS[entry.status]}
                              </td>
                              <td className="px-gutter-sm py-2 font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface whitespace-nowrap">
                                {entry.rating !== null ? formatRatingOutOfFive(entry.rating) : "—"}
                              </td>
                              <td className="px-gutter-sm py-2 font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface tabular-nums">
                                {entry.session_count}
                              </td>
                              <td className="px-gutter-sm py-2 whitespace-nowrap">
                                <div className="flex items-center gap-1">
                                  {entry.is_duplicate && (
                                    <span className="px-1.5 py-0.5 rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high font-label text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                                      Duplicate
                                    </span>
                                  )}
                                  {entry.has_user_override && (
                                    <span className="px-1.5 py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant font-label text-[11px] text-light-primary dark:text-dark-primary">
                                      Override
                                    </span>
                                  )}
                                  {!entry.is_duplicate && !entry.has_user_override && (
                                    <span className="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                                      —
                                    </span>
                                  )}
                                </div>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {restorePreview.invalid_entries.length > 0 && (
                    <div className="flex flex-col gap-gutter-xs">
                      <h4 className="font-label text-label-md text-light-error dark:text-dark-error">
                        Invalid entries ({restorePreview.invalid_entries.length} of{" "}
                        {restorePreview.invalid_count} shown)
                      </h4>
                      <ul className="list-disc pl-5 rounded-md bg-light-error-container/40 dark:bg-dark-error-container/40 border border-light-error/50 dark:border-dark-error/50 py-gutter-sm pr-gutter-md font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container max-h-32 overflow-y-auto">
                        {restorePreview.invalid_entries.map((issue) => (
                          <li key={`restore-invalid-${issue.entry_index}`}>
                            #{issue.entry_index}
                            {issue.title ? ` (${issue.title})` : ""}: {issue.reason}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <label className="flex items-start gap-gutter-sm rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-sm cursor-pointer">
                    <input
                      type="checkbox"
                      checked={restoreUpdateExisting}
                      onChange={(event) => setRestoreUpdateExisting(event.target.checked)}
                      className="mt-0.5 rounded border-light-outline dark:border-dark-outline text-light-primary dark:text-dark-primary focus:ring-light-primary dark:focus:ring-dark-primary"
                    />
                    <span className="flex flex-col">
                      <span className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                        Update existing duplicates
                      </span>
                      <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Fills missing rating, notes, read date, and edition overrides without
                        overwriting existing notes. Missing reading sessions are always merged
                        safely.
                      </span>
                    </span>
                  </label>

                  <div className="flex flex-wrap items-center justify-end gap-gutter-sm pt-gutter-xs border-t border-light-outline-variant dark:border-dark-outline-variant">
                    <button
                      type="button"
                      onClick={resetRestoreState}
                      className="px-gutter-md py-gutter-sm rounded-full border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-label text-label-md hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
                    >
                      Choose another file
                    </button>
                    <button
                      type="button"
                      disabled={
                        restorePreview.total_books - restorePreview.invalid_count <= 0 &&
                        (restorePreview.total_goals ?? 0) <= 0 &&
                        (restorePreview.total_shelves ?? 0) <= 0
                      }
                      onClick={() => void handleStartRestore()}
                      className="inline-flex items-center gap-1.5 px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container disabled:opacity-40 font-label text-label-md transition-colors duration-state-change"
                    >
                      <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                        restore
                      </span>
                      <span>Restore backup</span>
                    </button>
                  </div>
                </div>
              )}

              {restoreStep === "restoring" && (
                <div
                  role="status"
                  className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col items-center gap-gutter-sm"
                >
                  <span
                    aria-hidden="true"
                    className="material-symbols-outlined text-[28px] text-light-primary dark:text-dark-primary animate-spin"
                  >
                    progress_activity
                  </span>
                  <span className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                    Restoring books, sessions, and overrides...
                  </span>
                </div>
              )}

              {restoreStep === "done" && restoreResult && (
                <div className="flex flex-col gap-gutter-md">
                  <div className="rounded-md bg-light-surface-variant/60 dark:bg-dark-surface-variant/60 border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex items-center gap-gutter-sm">
                    <span
                      aria-hidden="true"
                      className="material-symbols-outlined text-[24px] text-light-primary dark:text-dark-primary"
                    >
                      check_circle
                    </span>
                    <span className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">
                      Backup restore complete
                    </span>
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-gutter-sm">
                    <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-sm flex flex-col">
                      <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Imported books
                      </span>
                      <span className="font-headline text-headline-md text-light-primary dark:text-dark-primary tabular-nums">
                        {restoreResult.imported_books_count}
                      </span>
                    </div>
                    <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-sm flex flex-col">
                      <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Updated books
                      </span>
                      <span className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {restoreResult.updated_books_count}
                      </span>
                    </div>
                    <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-sm flex flex-col">
                      <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Sessions restored
                      </span>
                      <span className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {restoreResult.sessions_restored_count}
                      </span>
                    </div>
                    <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-sm flex flex-col">
                      <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Overrides restored
                      </span>
                      <span className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {restoreResult.overrides_restored_count}
                      </span>
                    </div>
                  </div>

                  {(restoreResult.skipped_duplicates_count > 0 ||
                    restoreResult.sessions_skipped_count > 0 ||
                    restoreResult.skipped_quota_count > 0 ||
                    restoreResult.invalid_count > 0 ||
                    (restoreResult.goals_restored_count ?? 0) > 0 ||
                    (restoreResult.goals_skipped_count ?? 0) > 0 ||
                    (restoreResult.shelves_restored_count ?? 0) > 0 ||
                    (restoreResult.quotes_restored_count ?? 0) > 0 ||
                    (restoreResult.quotes_skipped_count ?? 0) > 0) && (
                    <div
                      role="note"
                      className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant flex flex-col gap-1"
                    >
                      {(restoreResult.shelves_restored_count ?? 0) > 0 && (
                        <span>
                          Restored {restoreResult.shelves_restored_count} custom{" "}
                          {restoreResult.shelves_restored_count === 1 ? "shelf" : "shelves"}.
                        </span>
                      )}
                      {(restoreResult.quotes_restored_count ?? 0) > 0 && (
                        <span>
                          Restored {restoreResult.quotes_restored_count} favorite{" "}
                          {restoreResult.quotes_restored_count === 1 ? "quote" : "quotes"}.
                        </span>
                      )}
                      {(restoreResult.quotes_skipped_count ?? 0) > 0 && (
                        <span>
                          Skipped {restoreResult.quotes_skipped_count} already-present{" "}
                          {restoreResult.quotes_skipped_count === 1 ? "quote" : "quotes"}.
                        </span>
                      )}
                      {(restoreResult.goals_restored_count ?? 0) > 0 && (
                        <span>
                          Restored {restoreResult.goals_restored_count} annual reading{" "}
                          {restoreResult.goals_restored_count === 1 ? "goal" : "goals"}.
                        </span>
                      )}
                      {(restoreResult.goals_skipped_count ?? 0) > 0 && (
                        <span>
                          Skipped {restoreResult.goals_skipped_count} existing reading{" "}
                          {restoreResult.goals_skipped_count === 1 ? "goal" : "goals"}.
                        </span>
                      )}
                      {restoreResult.skipped_duplicates_count > 0 && (
                        <span>
                          Skipped {restoreResult.skipped_duplicates_count} duplicate{" "}
                          {restoreResult.skipped_duplicates_count === 1 ? "book" : "books"}.
                        </span>
                      )}
                      {restoreResult.sessions_skipped_count > 0 && (
                        <span>
                          Skipped {restoreResult.sessions_skipped_count} already-present{" "}
                          {restoreResult.sessions_skipped_count === 1 ? "session" : "sessions"}.
                        </span>
                      )}
                      {restoreResult.skipped_quota_count > 0 && (
                        <span>
                          Skipped {restoreResult.skipped_quota_count}{" "}
                          {restoreResult.skipped_quota_count === 1 ? "book" : "books"} due to cloud
                          storage quota.
                        </span>
                      )}
                      {restoreResult.invalid_count > 0 && (
                        <span>
                          Skipped {restoreResult.invalid_count} invalid{" "}
                          {restoreResult.invalid_count === 1 ? "entry" : "entries"}.
                        </span>
                      )}
                    </div>
                  )}

                  {restoreResult.warnings.length > 0 && (
                    <div className="flex flex-col gap-gutter-xs">
                      <h4 className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                        Warnings ({restoreResult.warnings.length})
                      </h4>
                      <ul className="list-disc pl-5 rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant py-gutter-sm pr-gutter-md font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant flex flex-col gap-0.5 max-h-40 overflow-y-auto">
                        {restoreResult.warnings.map((warning, idx) => (
                          <li key={`restore-warning-${idx}`}>{warning}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center justify-end gap-gutter-sm pt-gutter-xs border-t border-light-outline-variant dark:border-dark-outline-variant">
                    <button
                      type="button"
                      onClick={resetRestoreState}
                      className="px-gutter-md py-gutter-sm rounded-full border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-label text-label-md hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
                    >
                      Restore another backup
                    </button>
                    <button
                      type="button"
                      onClick={onClose}
                      className="px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container font-label text-label-md transition-colors duration-state-change"
                    >
                      Done
                    </button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div
              id="import-export-panel-export"
              role="tabpanel"
              aria-labelledby="import-export-tab-export"
              className="flex flex-col gap-gutter-md"
            >
              <section className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
                <h3 className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">
                  Goodreads-superset CSV export
                </h3>
                <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Downloads a portable UTF-8 CSV containing standard Goodreads columns (Title,
                  Author, ISBN/ISBN13, Rating, Date Read, Exclusive Shelf, My Review, Read Count)
                  plus lossless Leafline columns for format, language, genres, literary form, audio
                  duration, 0–10 half-star rating, rereads, and cover URL. Cells are escaped against
                  spreadsheet formula injection.
                </p>
              </section>

              {exportError && (
                <div
                  role="alert"
                  className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container"
                >
                  {exportError}
                </div>
              )}

              {exportStatus && (
                <div
                  role="status"
                  className="rounded-md bg-light-surface-variant/60 dark:bg-dark-surface-variant/60 border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface dark:text-dark-on-surface"
                >
                  {exportStatus}
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-gutter-sm pt-gutter-xs border-t border-light-outline-variant dark:border-dark-outline-variant">
                <div className="flex flex-wrap items-center gap-gutter-sm">
                  <button
                    type="button"
                    disabled={exportingCsv || exportingJson}
                    onClick={() => void handleDownloadCsv()}
                    className="inline-flex items-center gap-1.5 px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container disabled:opacity-50 font-label text-label-md transition-colors duration-state-change"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                      download
                    </span>
                    <span>{exportingCsv ? "Exporting CSV..." : "Download Library CSV"}</span>
                  </button>

                  {onExportJson && (
                    <button
                      type="button"
                      disabled={exportingCsv || exportingJson}
                      onClick={() => void handleDownloadJson()}
                      className="inline-flex items-center gap-1.5 px-gutter-md py-gutter-sm rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary disabled:opacity-50 font-label text-label-md transition-colors duration-state-change"
                    >
                      <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                        data_object
                      </span>
                      <span>
                        {exportingJson ? "Exporting JSON..." : "Download full JSON backup"}
                      </span>
                    </button>
                  )}

                  <button
                    type="button"
                    disabled={exportingCsv || exportingJson}
                    onClick={() => setTab("restore")}
                    className="font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline disabled:opacity-50 px-gutter-xs"
                  >
                    Restore from a JSON backup
                  </button>
                </div>

                <button
                  type="button"
                  disabled={exportingCsv || exportingJson}
                  onClick={onClose}
                  className="px-gutter-md py-gutter-sm rounded-full border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-label text-label-md disabled:opacity-40 hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
                >
                  Close
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
