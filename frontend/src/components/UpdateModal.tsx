import { useEffect, useState } from "react";

import { APP_NAME, SOURCE_REPOSITORY_URL, safeHttpUrl } from "../config";
import { useAnimatedPresence } from "../hooks/useAnimatedPresence";
import type { UpdateStatusResponse } from "../types/api";

const DOCKER_UPDATE_COMMAND =
  "docker compose -f docker-compose.yml -f docker-compose.ghcr.yml pull && docker compose -f docker-compose.yml -f docker-compose.ghcr.yml up -d --no-build";

export interface UpdateModalProps {
  open: boolean;
  notificationsEnabled: boolean;
  onToggleNotifications: (enabled: boolean) => void;
  updateStatus: UpdateStatusResponse | null;
  checking: boolean;
  applying: boolean;
  applyMessage: string | null;
  errorMessage: string | null;
  swUpdateReady: boolean;
  onCheckNow: () => Promise<void>;
  onApplySwUpdate: () => void;
  onApplyServerUpdate: () => Promise<boolean>;
  onClose: () => void;
}

export function UpdateModal({
  open,
  notificationsEnabled,
  onToggleNotifications,
  updateStatus,
  checking,
  applying,
  applyMessage,
  errorMessage,
  swUpdateReady,
  onCheckNow,
  onApplySwUpdate,
  onApplyServerUpdate,
  onClose,
}: UpdateModalProps) {
  const [copiedCommand, setCopiedCommand] = useState(false);

  useEffect(() => {
    if (!open) {
      setCopiedCommand(false);
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !applying) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, applying, onClose]);

  const { rendered, closing } = useAnimatedPresence(open, 115);

  if (!rendered) {
    return null;
  }

  const currentVersion = updateStatus?.current_version ?? "1.1.0";
  const latestVersion = updateStatus?.latest_version ?? null;
  const releaseUrl =
    safeHttpUrl(updateStatus?.release_url) ?? `${SOURCE_REPOSITORY_URL}/releases`;
  const serverUpdateAvailable = Boolean(updateStatus?.update_available);

  const handleCopyCommand = async () => {
    try {
      await navigator.clipboard.writeText(DOCKER_UPDATE_COMMAND);
      setCopiedCommand(true);
      window.setTimeout(() => setCopiedCommand(false), 2500);
    } catch {
      setCopiedCommand(false);
    }
  };

  let statusLabel = "Not checked yet";
  let statusTone =
    "bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-on-surface-variant dark:text-dark-on-surface-variant";
  if (swUpdateReady) {
    statusLabel = "App update ready";
    statusTone =
      "bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary";
  } else if (serverUpdateAvailable && latestVersion) {
    statusLabel = `v${latestVersion} available`;
    statusTone =
      "bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary";
  } else if (updateStatus?.status === "up_to_date") {
    statusLabel = "Up to date";
    statusTone =
      "bg-light-surface-variant/70 dark:bg-dark-surface-variant/70 text-light-primary dark:text-dark-primary";
  } else if (updateStatus?.status === "disabled") {
    statusLabel = "Checks disabled on server";
  } else if (updateStatus?.status === "unavailable") {
    statusLabel = "Offline / unavailable";
  }

  return (
    <div
      className={`fixed inset-0 z-50 flex items-center justify-center p-gutter-md bg-black/50 backdrop-blur-[2px] ${
        closing ? "animate-backdrop-out pointer-events-none" : "animate-backdrop-in"
      }`}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !applying && !closing) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="update-modal-title"
        className={`w-full max-w-lg max-h-[88vh] overflow-y-auto rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md shadow-xl ${
          closing ? "animate-modal-out" : "animate-modal-in"
        }`}
      >
        <div className="flex items-start justify-between gap-gutter-md">
          <div>
            <h2
              id="update-modal-title"
              className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface"
            >
              App &amp; Server Updates
            </h2>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Check for newer {APP_NAME} releases and manage update notifications.
            </p>
          </div>
          <button
            type="button"
            disabled={applying}
            onClick={onClose}
            aria-label="Close updates dialog"
            className="w-8 h-8 rounded-full inline-flex items-center justify-center text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high disabled:opacity-40 transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[20px]">
              close
            </span>
          </button>
        </div>

        {/* Notification Toggle */}
        <section className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex items-center justify-between gap-gutter-md">
          <div className="min-w-0">
            <span className="block font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
              Update notifications
            </span>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Show a banner and sidebar badge when a newer release or app update is available.
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={notificationsEnabled}
            aria-label="Toggle update notifications"
            onClick={() => onToggleNotifications(!notificationsEnabled)}
            className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors duration-state-change focus:outline-none focus-visible:ring-2 focus-visible:ring-light-primary dark:focus-visible:ring-dark-primary ${
              notificationsEnabled
                ? "bg-light-primary dark:bg-dark-primary border-light-primary dark:border-dark-primary"
                : "bg-light-surface-container-high dark:bg-dark-surface-container-high border-light-outline-variant dark:border-dark-outline-variant"
            }`}
          >
            <span
              aria-hidden="true"
              className={`inline-block h-4 w-4 rounded-full bg-light-surface dark:bg-dark-surface shadow-sm transition-transform duration-state-change ${
                notificationsEnabled ? "translate-x-5" : "translate-x-1"
              }`}
            />
          </button>
        </section>

        {/* Version Status */}
        <section className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-sm">
          <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
            <div className="flex items-center gap-gutter-sm">
              <span className="font-mono text-mono-md text-light-on-surface dark:text-dark-on-surface">
                v{currentVersion}
              </span>
              <span className={`px-2.5 py-0.5 rounded-full font-label text-label-sm ${statusTone}`}>
                {statusLabel}
              </span>
            </div>
            <button
              type="button"
              disabled={checking || applying}
              onClick={() => void onCheckNow()}
              className="inline-flex items-center gap-1.5 px-gutter-md py-1 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant hover:border-light-primary dark:hover:border-dark-primary text-light-on-surface dark:text-dark-on-surface font-label text-label-sm disabled:opacity-50 transition-colors duration-state-change"
            >
              <span
                aria-hidden="true"
                className={`material-symbols-outlined text-[15px] ${checking ? "animate-spin" : ""}`}
              >
                refresh
              </span>
              <span>{checking ? "Checking..." : "Check now"}</span>
            </button>
          </div>

          {updateStatus?.status === "disabled" && (
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Automatic GitHub release checks are disabled on this server (
              <code className="font-mono text-mono-sm">UPDATE_CHECK_ENABLED=false</code>).
            </p>
          )}

          {updateStatus?.status === "unavailable" && updateStatus.error_message && (
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              {updateStatus.error_message}
            </p>
          )}
        </section>

        {/* One-Click PWA / Frontend Update Ready */}
        {swUpdateReady && (
          <section className="rounded-md bg-light-surface-variant/70 dark:bg-dark-surface-variant/70 border border-light-primary/40 dark:border-dark-primary/40 p-gutter-md flex flex-col gap-gutter-sm">
            <h3 className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
              New web app version ready
            </h3>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              A refreshed {APP_NAME} interface has been downloaded by your browser. Reload to
              switch to it immediately.
            </p>
            <div>
              <button
                type="button"
                onClick={onApplySwUpdate}
                className="inline-flex items-center gap-1.5 px-gutter-md py-gutter-xs rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-md hover:opacity-90 transition-opacity"
              >
                <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                  system_update_alt
                </span>
                <span>Reload &amp; apply update</span>
              </button>
            </div>
          </section>
        )}

        {/* Newer Server Release Instructions + Optional One-Click Webhook */}
        {serverUpdateAvailable && latestVersion && (
          <section className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-primary/40 dark:border-dark-primary/40 p-gutter-md flex flex-col gap-gutter-sm">
            <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
              <h3 className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
                Release v{latestVersion} is available
              </h3>
              <a
                href={releaseUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline"
              >
                <span>View release notes</span>
                <span aria-hidden="true" className="material-symbols-outlined text-[15px]">
                  open_in_new
                </span>
              </a>
            </div>

            {updateStatus?.can_trigger_update ? (
              <div className="flex flex-col gap-gutter-xs">
                <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Your server has an update webhook configured. Click below to trigger a remote
                  container pull and restart.
                </p>
                <div>
                  <button
                    type="button"
                    disabled={applying}
                    onClick={() => void onApplyServerUpdate()}
                    className="inline-flex items-center gap-1.5 px-gutter-md py-gutter-xs rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-md hover:opacity-90 disabled:opacity-50 transition-opacity"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                      upgrade
                    </span>
                    <span>{applying ? "Triggering update..." : "Update server now"}</span>
                  </button>
                </div>
              </div>
            ) : (
              <div className="flex flex-col gap-gutter-xs">
                <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  For security, non-root containers cannot replace themselves automatically. Run
                  this on your host (or configure{" "}
                  <code className="font-mono text-mono-sm">UPDATE_WEBHOOK_URL</code> with Watchtower
                  or Portainer for one-click updates):
                </p>
                <div className="rounded bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-sm flex items-center justify-between gap-gutter-sm">
                  <code className="font-mono text-[11px] text-light-on-surface dark:text-dark-on-surface break-all">
                    {DOCKER_UPDATE_COMMAND}
                  </code>
                  <button
                    type="button"
                    onClick={() => void handleCopyCommand()}
                    className="shrink-0 inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary font-label text-label-sm hover:opacity-90 transition-opacity"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[15px]">
                      {copiedCommand ? "check" : "content_copy"}
                    </span>
                    <span>{copiedCommand ? "Copied" : "Copy"}</span>
                  </button>
                </div>
              </div>
            )}
          </section>
        )}

        {applyMessage && (
          <div
            role="status"
            className="rounded-md bg-light-surface-variant/80 dark:bg-dark-surface-variant/80 border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface dark:text-dark-on-surface"
          >
            {applyMessage}
          </div>
        )}

        {errorMessage && (
          <div
            role="alert"
            className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container"
          >
            {errorMessage}
          </div>
        )}

        <div className="flex items-center justify-end pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
          <button
            type="button"
            disabled={applying}
            onClick={onClose}
            className="px-gutter-lg py-gutter-sm rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-on-surface dark:text-dark-on-surface font-label text-label-md hover:opacity-90 disabled:opacity-40 transition-opacity duration-state-change"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
