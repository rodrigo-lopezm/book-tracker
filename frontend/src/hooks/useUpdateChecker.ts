import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, type BookTrackerApiClient } from "../api/client";
import type { UpdateStatusResponse } from "../types/api";

export const UPDATE_NOTIFICATIONS_STORAGE_KEY = "leafline-update-notifications";
export const DISMISSED_UPDATE_VERSION_STORAGE_KEY = "leafline-dismissed-update-version";

export function readUpdateNotificationsEnabled(): boolean {
  if (typeof window === "undefined") {
    return true;
  }
  try {
    const stored = window.localStorage.getItem(UPDATE_NOTIFICATIONS_STORAGE_KEY);
    if (stored === "false") {
      return false;
    }
    if (stored === "true") {
      return true;
    }
  } catch {
    return true;
  }
  return true;
}

export function writeUpdateNotificationsEnabled(enabled: boolean): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    window.localStorage.setItem(UPDATE_NOTIFICATIONS_STORAGE_KEY, enabled ? "true" : "false");
  } catch {
    // Ignore storage quota or private-mode restrictions.
  }
}

export function readDismissedUpdateVersion(): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    const stored = window.localStorage.getItem(DISMISSED_UPDATE_VERSION_STORAGE_KEY);
    return stored && stored.trim() ? stored.trim() : null;
  } catch {
    return null;
  }
}

export function writeDismissedUpdateVersion(version: string | null): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    if (!version) {
      window.localStorage.removeItem(DISMISSED_UPDATE_VERSION_STORAGE_KEY);
    } else {
      window.localStorage.setItem(DISMISSED_UPDATE_VERSION_STORAGE_KEY, version);
    }
  } catch {
    // Ignore storage quota or private-mode restrictions.
  }
}

export interface UseUpdateCheckerOptions {
  client: BookTrackerApiClient;
  enabled: boolean;
  reloadPage?: () => void;
}

export interface UseUpdateCheckerResult {
  notificationsEnabled: boolean;
  setNotificationsEnabled: (enabled: boolean) => void;
  updateStatus: UpdateStatusResponse | null;
  checking: boolean;
  applying: boolean;
  applyMessage: string | null;
  errorMessage: string | null;
  swUpdateReady: boolean;
  hasBannerNotification: boolean;
  hasIndicatorDot: boolean;
  checkNow: () => Promise<void>;
  applySwUpdate: () => void;
  applyServerUpdate: () => Promise<boolean>;
  dismissBanner: () => void;
}

export function useUpdateChecker({
  client,
  enabled,
  reloadPage = () => window.location.reload(),
}: UseUpdateCheckerOptions): UseUpdateCheckerResult {
  const [notificationsEnabled, setNotificationsEnabledState] = useState<boolean>(() =>
    readUpdateNotificationsEnabled(),
  );
  const [dismissedVersion, setDismissedVersion] = useState<string | null>(() =>
    readDismissedUpdateVersion(),
  );
  const [updateStatus, setUpdateStatus] = useState<UpdateStatusResponse | null>(null);
  const [checking, setChecking] = useState(false);
  const [applying, setApplying] = useState(false);
  const [applyMessage, setApplyMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [swUpdateReady, setSwUpdateReady] = useState(false);
  const [swBannerDismissed, setSwBannerDismissed] = useState(false);

  const waitingWorkerRef = useRef<ServiceWorker | null>(null);
  const reloadingRef = useRef(false);
  const reloadPageRef = useRef(reloadPage);
  reloadPageRef.current = reloadPage;

  // Detect waiting Service Worker updates (for one-click PWA/web app reload).
  useEffect(() => {
    if (typeof navigator === "undefined" || !("serviceWorker" in navigator) || !navigator.serviceWorker) {
      return;
    }
    const swContainer = navigator.serviceWorker;
    let cancelled = false;
    let registrationRef: ServiceWorkerRegistration | null = null;

    const markWaiting = (worker: ServiceWorker | null) => {
      if (cancelled || !worker) {
        return;
      }
      waitingWorkerRef.current = worker;
      setSwUpdateReady(true);
      setSwBannerDismissed(false);
    };

    const handleUpdateFound = () => {
      const installing = registrationRef?.installing;
      if (!installing) {
        return;
      }
      installing.addEventListener("statechange", () => {
        if (installing.state === "installed" && swContainer.controller) {
          markWaiting(installing);
        }
      });
    };

    const handleControllerChange = () => {
      if (reloadingRef.current) {
        return;
      }
      reloadingRef.current = true;
      reloadPageRef.current();
    };

    swContainer.addEventListener("controllerchange", handleControllerChange);

    void swContainer
      .getRegistration()
      .then((registration) => {
        if (cancelled || !registration) {
          return;
        }
        registrationRef = registration;
        if (registration.waiting && swContainer.controller) {
          markWaiting(registration.waiting);
        }
        registration.addEventListener("updatefound", handleUpdateFound);
      })
      .catch(() => {
        // Ignore Service Worker access errors on restricted origins.
      });

    return () => {
      cancelled = true;
      swContainer.removeEventListener("controllerchange", handleControllerChange);
      if (registrationRef) {
        registrationRef.removeEventListener("updatefound", handleUpdateFound);
      }
    };
  }, []);

  // Background release check on load (only when enabled + notifications turned ON).
  useEffect(() => {
    if (!enabled || !notificationsEnabled) {
      return;
    }
    const controller = new AbortController();
    void client
      .getUpdateStatus(controller.signal)
      .then((status) => {
        if (!controller.signal.aborted) {
          setUpdateStatus(status);
        }
      })
      .catch(() => {
        // Fail silently in the background (offline LAN, older server, or cancelled request).
      });
    return () => controller.abort();
  }, [client, enabled, notificationsEnabled]);

  const setNotificationsEnabled = useCallback((next: boolean) => {
    setNotificationsEnabledState(next);
    writeUpdateNotificationsEnabled(next);
    if (next) {
      setSwBannerDismissed(false);
    }
  }, []);

  const checkNow = useCallback(async () => {
    if (!enabled) {
      return;
    }
    setChecking(true);
    setErrorMessage(null);
    setApplyMessage(null);
    try {
      if (typeof navigator !== "undefined" && "serviceWorker" in navigator) {
        try {
          const registration = await navigator.serviceWorker.getRegistration();
          if (registration) {
            await registration.update();
            if (registration.waiting && navigator.serviceWorker.controller) {
              waitingWorkerRef.current = registration.waiting;
              setSwUpdateReady(true);
              setSwBannerDismissed(false);
            }
          }
        } catch {
          // Ignore SW refresh errors on plain HTTP or unsupported browsers.
        }
      }
      const result = await client.checkForUpdates();
      setUpdateStatus(result);
      if (result.update_available && result.latest_version) {
        setDismissedVersion(null);
        writeDismissedUpdateVersion(null);
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMessage(err.detail);
      } else if (err instanceof Error) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage("Could not check for updates right now.");
      }
    } finally {
      setChecking(false);
    }
  }, [client, enabled]);

  const applySwUpdate = useCallback(() => {
    const waiting = waitingWorkerRef.current;
    if (waiting) {
      waiting.postMessage({ type: "SKIP_WAITING" });
      return;
    }
    reloadPageRef.current();
  }, []);

  const applyServerUpdate = useCallback(async (): Promise<boolean> => {
    setApplying(true);
    setErrorMessage(null);
    setApplyMessage(null);
    try {
      const response = await client.triggerServerUpdate();
      setApplyMessage(response.message);
      return response.triggered;
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMessage(err.detail);
      } else if (err instanceof Error) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage("Could not trigger the update webhook.");
      }
      return false;
    } finally {
      setApplying(false);
    }
  }, [client]);

  const dismissBanner = useCallback(() => {
    if (swUpdateReady) {
      setSwBannerDismissed(true);
    }
    if (updateStatus?.update_available && updateStatus.latest_version) {
      setDismissedVersion(updateStatus.latest_version);
      writeDismissedUpdateVersion(updateStatus.latest_version);
    }
  }, [swUpdateReady, updateStatus]);

  const serverUpdateAvailable = Boolean(updateStatus?.update_available);
  const serverBannerVisible =
    serverUpdateAvailable &&
    (!updateStatus?.latest_version || updateStatus.latest_version !== dismissedVersion);
  const swBannerVisible = swUpdateReady && !swBannerDismissed;

  const hasBannerNotification =
    enabled && notificationsEnabled && (swBannerVisible || serverBannerVisible);
  const hasIndicatorDot = enabled && notificationsEnabled && (swUpdateReady || serverUpdateAvailable);

  return {
    notificationsEnabled,
    setNotificationsEnabled,
    updateStatus,
    checking,
    applying,
    applyMessage,
    errorMessage,
    swUpdateReady,
    hasBannerNotification,
    hasIndicatorDot,
    checkNow,
    applySwUpdate,
    applyServerUpdate,
    dismissBanner,
  };
}
