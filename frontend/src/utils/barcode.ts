import { cleanIsbn, toIsbn13, validateIsbn } from "./isbn";

export type CameraUnsupportedReason = "insecure_context" | "no_media_devices";
export type BarcodeEngine = "native" | "zxing";

export interface CameraSupportStatus {
  supported: boolean;
  reason: CameraUnsupportedReason | null;
}

export interface LiveScannerCallbacks {
  onDetected: (isbn: string) => void;
  onError: (message: string) => void;
  onEngineReady?: (engine: BarcodeEngine) => void;
}

interface NativeDetectedBarcode {
  rawValue?: string;
}

interface NativeBarcodeDetectorInstance {
  detect(source: HTMLVideoElement | HTMLImageElement): Promise<NativeDetectedBarcode[]>;
}

interface NativeBarcodeDetectorConstructor {
  new (options?: { formats?: string[] }): NativeBarcodeDetectorInstance;
  getSupportedFormats?: () => Promise<string[]>;
}

function getNativeBarcodeDetectorCtor(): NativeBarcodeDetectorConstructor | null {
  if (typeof window === "undefined") {
    return null;
  }
  const ctor = (window as unknown as { BarcodeDetector?: unknown }).BarcodeDetector;
  return typeof ctor === "function" ? (ctor as NativeBarcodeDetectorConstructor) : null;
}

/**
 * Filter a raw scanned barcode strictly to a valid 13-digit book ISBN (978/979 prefix).
 * Handles EAN-13 + 5-digit price add-ons (18 digits) by slicing the primary 13 digits.
 */
export function extractValidBookIsbn(raw: string): string | null {
  const cleaned = cleanIsbn(raw);
  const candidate =
    cleaned.length === 18 && (cleaned.startsWith("978") || cleaned.startsWith("979"))
      ? cleaned.slice(0, 13)
      : cleaned;

  if (!/^(978|979)\d{10}$/.test(candidate)) {
    return null;
  }
  if (!validateIsbn(candidate)) {
    return null;
  }
  return toIsbn13(candidate);
}

/** Check whether the current browser context allows live getUserMedia camera access. */
export function isLiveCameraSupported(): CameraSupportStatus {
  if (typeof window !== "undefined" && window.isSecureContext === false) {
    return { supported: false, reason: "insecure_context" };
  }
  if (
    typeof navigator === "undefined" ||
    !navigator.mediaDevices ||
    typeof navigator.mediaDevices.getUserMedia !== "function"
  ) {
    return { supported: false, reason: "no_media_devices" };
  }
  return { supported: true, reason: null };
}

export function hasNativeBarcodeDetector(): boolean {
  return getNativeBarcodeDetectorCtor() !== null;
}

export function describeCameraError(err: unknown): string {
  const name = err instanceof Error ? err.name : "";
  switch (name) {
    case "NotAllowedError":
    case "PermissionDeniedError":
      return "Camera permission was denied. Allow camera access in your browser settings or upload a barcode photo instead.";
    case "NotFoundError":
    case "DevicesNotFoundError":
      return "No camera was found on this device. You can still upload a barcode photo below.";
    case "NotReadableError":
    case "TrackStartError":
      return "Your camera is currently busy in another app or tab. Close it and retry, or upload a photo.";
    case "OverconstrainedError":
      return "Could not start the rear camera with the requested settings. Try uploading a barcode photo.";
    case "SecurityError":
      return "Camera access was blocked by browser security rules (HTTPS or localhost required).";
    default:
      if (err instanceof Error && err.message.trim()) {
        return `Could not start camera: ${err.message.trim()}`;
      }
      return "Could not start the camera. You can try again or upload a barcode photo below.";
  }
}

function stopVideoStream(videoElement: HTMLVideoElement): void {
  const stream = videoElement.srcObject;
  if (stream && typeof (stream as MediaStream).getTracks === "function") {
    for (const track of (stream as MediaStream).getTracks()) {
      track.stop();
    }
  }
  videoElement.srcObject = null;
}

async function createNativeDetectorIfSupported(): Promise<NativeBarcodeDetectorInstance | null> {
  const DetectorCtor = getNativeBarcodeDetectorCtor();
  if (!DetectorCtor) {
    return null;
  }
  try {
    if (typeof DetectorCtor.getSupportedFormats === "function") {
      const supported = await DetectorCtor.getSupportedFormats();
      if (Array.isArray(supported) && !supported.includes("ean_13")) {
        return null;
      }
    }
    return new DetectorCtor({ formats: ["ean_13"] });
  } catch {
    return null;
  }
}

/**
 * Start live rear-camera ISBN barcode scanning on the given video element.
 * Uses native BarcodeDetector when available and lazily imports @zxing/browser otherwise.
 * Returns a synchronous cleanup function that stops detection and releases all camera tracks.
 */
export async function startLiveIsbnScanner(
  videoElement: HTMLVideoElement,
  callbacks: LiveScannerCallbacks,
): Promise<() => void> {
  const support = isLiveCameraSupported();
  if (!support.supported) {
    callbacks.onError(
      support.reason === "insecure_context"
        ? "Live camera scanning requires HTTPS or localhost."
        : "This browser does not support live camera access.",
    );
    return () => {};
  }

  let stopped = false;
  let pollTimer: number | null = null;
  let zxingControls: { stop: () => void } | null = null;

  const stop = () => {
    if (stopped) {
      return;
    }
    stopped = true;
    if (pollTimer !== null) {
      window.clearInterval(pollTimer);
      pollTimer = null;
    }
    if (zxingControls !== null) {
      const pendingControls = zxingControls;
      zxingControls = null;
      try {
        void Promise.resolve(pendingControls.stop()).catch(() => {
          // Ignore async torch/teardown errors from ZXing controls.
        });
      } catch {
        // Ignore synchronous stop errors during teardown.
      }
    }
    stopVideoStream(videoElement);
  };

  const nativeDetector = await createNativeDetectorIfSupported();
  if (stopped) {
    return stop;
  }

  if (nativeDetector) {
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
    } catch (err) {
      if (!stopped) {
        callbacks.onError(describeCameraError(err));
      }
      return stop;
    }

    if (stopped) {
      for (const track of stream.getTracks()) {
        track.stop();
      }
      return stop;
    }

    videoElement.srcObject = stream;
    videoElement.setAttribute("playsinline", "true");
    videoElement.muted = true;
    try {
      await videoElement.play();
    } catch {
      // Some browsers autoplay once metadata settles; polling still waits for readyState.
    }

    if (stopped) {
      stopVideoStream(videoElement);
      return stop;
    }

    callbacks.onEngineReady?.("native");
    let detecting = false;
    pollTimer = window.setInterval(() => {
      if (stopped || detecting || videoElement.readyState < 2) {
        return;
      }
      detecting = true;
      void nativeDetector
        .detect(videoElement)
        .then((barcodes) => {
          if (stopped) {
            return;
          }
          for (const barcode of barcodes) {
            const rawValue = typeof barcode.rawValue === "string" ? barcode.rawValue : "";
            const isbn = extractValidBookIsbn(rawValue);
            if (isbn) {
              callbacks.onDetected(isbn);
              break;
            }
          }
        })
        .catch(() => {
          // Transient frame detection errors are safe to ignore.
        })
        .finally(() => {
          detecting = false;
        });
    }, 200);

    return stop;
  }

  // Fallback for iOS Safari / Firefox: lazily load @zxing/browser only on demand.
  try {
    const [{ BrowserMultiFormatReader }, { BarcodeFormat, DecodeHintType }] = await Promise.all([
      import("@zxing/browser"),
      import("@zxing/library"),
    ]);
    if (stopped) {
      return stop;
    }

    const hints = new Map();
    hints.set(DecodeHintType.POSSIBLE_FORMATS, [BarcodeFormat.EAN_13]);
    const reader = new BrowserMultiFormatReader(hints);

    const controls = await reader.decodeFromConstraints(
      { video: { facingMode: { ideal: "environment" } }, audio: false },
      videoElement,
      (result) => {
        if (stopped || !result) {
          return;
        }
        const isbn = extractValidBookIsbn(result.getText());
        if (isbn) {
          callbacks.onDetected(isbn);
        }
      },
    );

    if (stopped) {
      void Promise.resolve(controls.stop()).catch(() => {});
      stopVideoStream(videoElement);
      return stop;
    }
    zxingControls = controls;
    callbacks.onEngineReady?.("zxing");
  } catch (err) {
    if (!stopped) {
      callbacks.onError(describeCameraError(err));
    }
  }

  return stop;
}

/**
 * Decode a valid ISBN-13 barcode from a captured or uploaded image file.
 * Works over plain HTTP LAN deployments where live getUserMedia streams are blocked.
 */
export async function decodeIsbnFromImageFile(file: File): Promise<string | null> {
  const objectUrl = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = objectUrl;
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error("Could not read the selected image."));
    });

    const nativeDetector = await createNativeDetectorIfSupported();
    if (nativeDetector) {
      try {
        const barcodes = await nativeDetector.detect(img);
        for (const barcode of barcodes) {
          const rawValue = typeof barcode.rawValue === "string" ? barcode.rawValue : "";
          const isbn = extractValidBookIsbn(rawValue);
          if (isbn) {
            return isbn;
          }
        }
      } catch {
        // Fall through to ZXing image decoder if native fails on this image.
      }
    }

    const [{ BrowserMultiFormatReader }, { BarcodeFormat, DecodeHintType }] = await Promise.all([
      import("@zxing/browser"),
      import("@zxing/library"),
    ]);
    const hints = new Map();
    hints.set(DecodeHintType.POSSIBLE_FORMATS, [BarcodeFormat.EAN_13]);
    const reader = new BrowserMultiFormatReader(hints);

    try {
      const result = await reader.decodeFromImageElement(img);
      return extractValidBookIsbn(result.getText());
    } catch {
      return null;
    }
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}
