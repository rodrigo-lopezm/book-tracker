import { useEffect, useRef, useState } from "react";

import {
  type BarcodeEngine,
  decodeIsbnFromImageFile,
  isLiveCameraSupported,
  startLiveIsbnScanner,
} from "../utils/barcode";
import { type EnqueueScanReason, MAX_SCAN_QUEUE_SIZE } from "../utils/scanQueue";

export type ScannerMode = "single" | "bulk";

export interface BulkScanOutcome {
  added: boolean;
  queueCount: number;
  reason?: EnqueueScanReason;
}

export interface IsbnScannerPanelProps {
  open: boolean;
  queueCount: number;
  queuedIsbns: ReadonlySet<string>;
  onSingleScan: (isbn: string) => void;
  onBulkScan: (isbn: string) => BulkScanOutcome;
  onClose: () => void;
  scannerImpl?: typeof startLiveIsbnScanner;
  imageDecoderImpl?: typeof decodeIsbnFromImageFile;
  cameraSupportCheck?: typeof isLiveCameraSupported;
}

const BULK_COOLDOWN_MS = 1500;

export function IsbnScannerPanel({
  open,
  queueCount,
  queuedIsbns,
  onSingleScan,
  onBulkScan,
  onClose,
  scannerImpl = startLiveIsbnScanner,
  imageDecoderImpl = decodeIsbnFromImageFile,
  cameraSupportCheck = isLiveCameraSupported,
}: IsbnScannerPanelProps) {
  const [scanMode, setScanMode] = useState<ScannerMode>("single");
  const [engine, setEngine] = useState<BarcodeEngine | null>(null);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [photoError, setPhotoError] = useState<string | null>(null);
  const [decodingPhoto, setDecodingPhoto] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [retryToken, setRetryToken] = useState(0);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const photoInputRef = useRef<HTMLInputElement | null>(null);
  const modeRef = useRef<ScannerMode>(scanMode);
  const onSingleScanRef = useRef(onSingleScan);
  const onBulkScanRef = useRef(onBulkScan);
  const lastDetectedRef = useRef<{ isbn: string; at: number } | null>(null);
  const handledSingleRef = useRef(false);
  const openRef = useRef(open);
  const photoDecodeGenRef = useRef(0);

  openRef.current = open;
  modeRef.current = scanMode;
  onSingleScanRef.current = onSingleScan;
  onBulkScanRef.current = onBulkScan;

  const support = cameraSupportCheck();

  const formatBulkFeedback = (isbn: string, outcome: BulkScanOutcome): string => {
    if (outcome.added) {
      return `Added ${isbn} (${outcome.queueCount} in queue)`;
    }
    if (outcome.reason === "full") {
      return `Scan queue is full (${MAX_SCAN_QUEUE_SIZE} books max).`;
    }
    return `Already in queue: ${isbn}`;
  };

  const handleDetectedIsbn = (isbn: string) => {
    setPhotoError(null);
    if (modeRef.current === "single") {
      if (handledSingleRef.current) {
        return;
      }
      handledSingleRef.current = true;
      onSingleScanRef.current(isbn);
      return;
    }

    const now = Date.now();
    const last = lastDetectedRef.current;
    if (last && last.isbn === isbn && now - last.at < BULK_COOLDOWN_MS) {
      return;
    }
    lastDetectedRef.current = { isbn, at: now };

    const outcome = onBulkScanRef.current(isbn);
    setStatusMessage(formatBulkFeedback(isbn, outcome));
  };

  useEffect(() => {
    openRef.current = open;
    if (!open) {
      photoDecodeGenRef.current += 1;
      return;
    }
    handledSingleRef.current = false;
    lastDetectedRef.current = null;
    setCameraError(null);
    setPhotoError(null);
    setStatusMessage(null);
    setEngine(null);

    if (!support.supported || !videoRef.current) {
      return;
    }

    let cancelled = false;
    let stopScanner: (() => void) | null = null;

    void scannerImpl(videoRef.current, {
      onDetected: (isbn) => {
        if (!cancelled) {
          handleDetectedIsbn(isbn);
        }
      },
      onError: (message) => {
        if (!cancelled) {
          setCameraError(message);
        }
      },
      onEngineReady: (activeEngine) => {
        if (!cancelled) {
          setEngine(activeEngine);
        }
      },
    })
      .then((cleanup) => {
        if (cancelled) {
          cleanup();
        } else {
          stopScanner = cleanup;
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setCameraError(
            err instanceof Error && err.message.trim()
              ? err.message
              : "Could not start the barcode scanner.",
          );
        }
      });

    return () => {
      cancelled = true;
      openRef.current = false;
      photoDecodeGenRef.current += 1;
      if (stopScanner) {
        stopScanner();
        stopScanner = null;
      }
    };
  }, [open, retryToken, scannerImpl, support.supported]);

  if (!open) {
    return null;
  }

  const handlePhotoSelected = async (file: File | null | undefined) => {
    if (!file) {
      return;
    }
    const generation = ++photoDecodeGenRef.current;
    setPhotoError(null);
    setStatusMessage(null);
    setDecodingPhoto(true);
    try {
      const isbn = await imageDecoderImpl(file);
      if (!openRef.current || photoDecodeGenRef.current !== generation) {
        return;
      }
      if (!isbn) {
        setPhotoError(
          "No valid ISBN-13 barcode (starting with 978 or 979) was detected in that photo. Try sharper lighting and hold the camera steady.",
        );
        return;
      }
      if (modeRef.current === "single") {
        handledSingleRef.current = true;
        onSingleScanRef.current(isbn);
      } else {
        const outcome = onBulkScanRef.current(isbn);
        setStatusMessage(formatBulkFeedback(isbn, outcome));
      }
    } catch (err) {
      if (!openRef.current || photoDecodeGenRef.current !== generation) {
        return;
      }
      setPhotoError(
        err instanceof Error && err.message.trim()
          ? err.message
          : "Could not decode a barcode from that image.",
      );
    } finally {
      if (openRef.current && photoDecodeGenRef.current === generation) {
        setDecodingPhoto(false);
      }
      if (photoInputRef.current) {
        photoInputRef.current.value = "";
      }
    }
  };

  return (
    <section
      aria-label="ISBN barcode scanner"
      className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-sm"
    >
      {/* Header & Mode Switch */}
      <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
        <div
          role="group"
          aria-label="Barcode scan mode"
          className="inline-flex rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-0.5"
        >
          <button
            type="button"
            aria-pressed={scanMode === "single"}
            onClick={() => {
              setScanMode("single");
              handledSingleRef.current = false;
              setStatusMessage(null);
            }}
            className={`px-gutter-sm py-1 rounded-full font-label text-label-sm transition-colors duration-state-change ${
              scanMode === "single"
                ? "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary"
                : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
            }`}
          >
            Single scan
          </button>
          <button
            type="button"
            aria-pressed={scanMode === "bulk"}
            onClick={() => {
              setScanMode("bulk");
              setStatusMessage(null);
            }}
            className={`px-gutter-sm py-1 rounded-full font-label text-label-sm transition-colors duration-state-change ${
              scanMode === "bulk"
                ? "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary"
                : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
            }`}
          >
            Bulk scan queue{queueCount > 0 ? ` (${queueCount})` : ""}
          </button>
        </div>

        <button
          type="button"
          onClick={onClose}
          className="inline-flex items-center gap-1 px-gutter-sm py-1 rounded-full border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
        >
          <span aria-hidden="true" className="material-symbols-outlined text-[15px]">
            close
          </span>
          <span>Close scanner</span>
        </button>
      </div>

      {/* Plain-HTTP LAN or Missing Camera Guidance */}
      {!support.supported && (
        <div
          role="note"
          className="rounded-md bg-light-secondary-container/40 dark:bg-dark-secondary-container/40 border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface dark:text-dark-on-surface flex flex-col gap-1"
        >
          <div className="flex items-center gap-1.5 font-label text-label-md">
            <span
              aria-hidden="true"
              className="material-symbols-outlined text-[16px] text-light-primary dark:text-dark-primary"
            >
              lock
            </span>
            <span>
              {support.reason === "insecure_context"
                ? "Live camera requires HTTPS or localhost"
                : "Live camera is unavailable in this browser"}
            </span>
          </div>
          <p className="text-light-on-surface-variant dark:text-dark-on-surface-variant">
            {support.reason === "insecure_context"
              ? "Browsers block live camera streams on plain HTTP LAN addresses. Serve Leafline behind HTTPS (e.g., reverse proxy or Tailscale HTTPS) for live scanning — or snap/upload a barcode photo below, which works on HTTP too."
              : "Use the button below to snap or upload a photo of the book's ISBN barcode instead."}
          </p>
        </div>
      )}

      {/* Live Viewfinder */}
      {support.supported && (
        <div className="relative overflow-hidden rounded-md bg-black aspect-[16/9] max-h-60 flex items-center justify-center">
          <video
            ref={videoRef}
            playsInline
            muted
            autoPlay
            className="w-full h-full object-cover"
          />
          {!cameraError && (
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-x-[15%] inset-y-[22%] rounded-md border-2 border-light-primary/85 dark:border-dark-primary/85 shadow-[0_0_0_9999px_rgba(0,0,0,0.35)]"
            />
          )}
          {engine && !cameraError && (
            <span className="absolute top-2 left-2 px-2 py-0.5 rounded-full bg-black/65 text-white font-mono text-[11px]">
              {engine === "native" ? "Native scanner" : "ZXing fallback"}
            </span>
          )}
          {cameraError && (
            <div
              role="alert"
              className="absolute inset-0 bg-black/85 p-gutter-md flex flex-col items-center justify-center text-center gap-gutter-sm text-white"
            >
              <span aria-hidden="true" className="material-symbols-outlined text-[28px]">
                videocam_off
              </span>
              <p className="font-body text-body-sm max-w-sm">{cameraError}</p>
              <button
                type="button"
                onClick={() => setRetryToken((prev) => prev + 1)}
                className="px-gutter-md py-1 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-sm"
              >
                Retry camera
              </button>
            </div>
          )}
        </div>
      )}

      {/* Live Scan Status Feedback */}
      {statusMessage && (
        <div
          role="status"
          className="rounded-md bg-light-surface-variant dark:bg-dark-surface-variant border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-1.5 font-label text-label-md text-light-primary dark:text-dark-primary flex items-center gap-1.5"
        >
          <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
            check_circle
          </span>
          <span>{statusMessage}</span>
        </div>
      )}

      {photoError && (
        <div
          role="alert"
          className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-1.5 font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container"
        >
          {photoError}
        </div>
      )}

      {/* Photo Capture / Upload Fallback */}
      <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
        <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
          {scanMode === "single"
            ? "Point at the back-cover ISBN-13 barcode to look it up immediately."
            : `Scan multiple books back-to-back to queue them for later (${queuedIsbns.size} queued).`}
        </p>

        <div>
          <input
            ref={photoInputRef}
            id="isbn-barcode-photo-input"
            type="file"
            accept="image/*"
            capture="environment"
            aria-label="Scan barcode from photo"
            className="sr-only"
            onChange={(event) => {
              const file = event.target.files?.[0];
              void handlePhotoSelected(file);
            }}
          />
          <button
            type="button"
            disabled={decodingPhoto}
            onClick={() => photoInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 px-gutter-md py-1.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary disabled:opacity-50 font-label text-label-sm transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
              photo_camera
            </span>
            <span>{decodingPhoto ? "Scanning photo..." : "Snap or upload barcode photo"}</span>
          </button>
        </div>
      </div>
    </section>
  );
}
