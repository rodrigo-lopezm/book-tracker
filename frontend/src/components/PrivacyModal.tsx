import { useEffect, useState } from "react";

import { APP_NAME, SOURCE_REPOSITORY_URL } from "../config";
import { useAnimatedPresence } from "../hooks/useAnimatedPresence";

export interface PrivacyModalProps {
  open: boolean;
  authEnabled: boolean;
  localAuthEnabled?: boolean;
  cloudMode?: boolean;
  onExportData?: () => Promise<void>;
  onClose: () => void;
}

export function PrivacyModal({
  open,
  authEnabled,
  localAuthEnabled = false,
  cloudMode = false,
  onExportData,
  onClose,
}: PrivacyModalProps) {
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  useEffect(() => {
    setExportError(null);
    if (!open) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !exporting) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, exporting, onClose]);

  const { rendered, closing } = useAnimatedPresence(open, 115);

  if (!rendered) {
    return null;
  }

  const handleExportClick = async () => {
    if (!onExportData) {
      return;
    }
    setExportError(null);
    setExporting(true);
    try {
      await onExportData();
    } catch (err) {
      setExportError(err instanceof Error ? err.message : "Could not export your data.");
    } finally {
      setExporting(false);
    }
  };

  return (
    <div
      className={`fixed inset-0 z-50 flex items-center justify-center p-gutter-md bg-black/50 backdrop-blur-[2px] ${
        closing ? "animate-backdrop-out pointer-events-none" : "animate-backdrop-in"
      }`}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !exporting && !closing) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="privacy-modal-title"
        className={`w-full max-w-2xl max-h-[85vh] overflow-y-auto rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md shadow-xl ${
          closing ? "animate-modal-out" : "animate-modal-in"
        }`}
      >
        <div className="flex items-start justify-between gap-gutter-md">
          <div>
            <h2
              id="privacy-modal-title"
              className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface"
            >
              Privacy, Cookies &amp; Your Data
            </h2>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              {authEnabled
                ? `Transparent GDPR & ePrivacy summary for ${APP_NAME}.`
                : `Local-first data, storage, and open-source summary for ${APP_NAME}.`}
            </p>
          </div>
          <button
            type="button"
            disabled={exporting}
            onClick={onClose}
            aria-label="Close privacy and data notice"
            className="w-8 h-8 rounded-full inline-flex items-center justify-center text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high disabled:opacity-40 transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[20px]">
              close
            </span>
          </button>
        </div>

        {/* Strictly Necessary Cookies Summary */}
        <section className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
          <h3 className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
            Strictly necessary storage only (zero trackers)
          </h3>
          <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
            {APP_NAME} uses zero advertising cookies, zero third-party analytics, and bundles all
            fonts locally (no Google Fonts CDN requests).{" "}
            {authEnabled
              ? "When sign-in is enabled, only strictly necessary HttpOnly authentication cookies (bt_session and temporary bt_oauth_state), local UI preferences/scan queue (localStorage), and a static-shell-only PWA cache (never caching /api/ or /health) are used."
              : "In self-hosted mode, your library stays on your own server and only local UI preferences, your optional barcode scan queue (localStorage), and a static-shell-only PWA cache (never caching /api/ or /health) are stored in your browser."}
          </p>
        </section>

        {/* Data Stored & Portability / GDPR Rights */}
        <section className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
          <h3 className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
            {authEnabled ? "Your GDPR & ARCO rights" : "Your local data & portability"}
          </h3>
          <ul className="list-disc pl-5 font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant flex flex-col gap-1">
            <li>
              <strong>
                {authEnabled ? "Access & Portability (Art. 15 & 20):" : "Portable CSV & JSON backup:"}
              </strong>{" "}
              Export your complete tracked library, reading sessions, and edition overrides anytime
              as portable JSON or Goodreads-superset CSV, and restore backups cleanly whenever you
              migrate servers.
            </li>
            <li>
              <strong>{authEnabled ? "Rectification (Art. 16):" : "Full edit control:"}</strong>{" "}
              {authEnabled
                ? "Update your display name in Account Settings or edit any reading record or session directly."
                : "Edit any tracked book, edition metadata, or reading session directly in your library."}
            </li>
            <li>
              <strong>{authEnabled ? "Erasure (Art. 17):" : "Complete data ownership:"}</strong>{" "}
              {authEnabled
                ? "Permanently delete your account and cascade-erase all linked OAuth identities, reading records, reading sessions, overrides, and private manual books in Account Settings."
                : "Remove individual books or sessions anytime in the app, or back up/delete your local database file directly on your own host."}
            </li>
            <li>
              {authEnabled ? (
                localAuthEnabled ? (
                  <>
                    <strong>Strong local &amp; OAuth authentication:</strong> Local passwords are
                    hashed with Argon2id (or OWASP memory-hard scrypt fallback), OAuth uses PKCE
                    (S256), and ISBN lookups never transmit your personal identity.
                  </>
                ) : (
                  <>
                    <strong>No passwords stored:</strong> Authentication uses OAuth 2.0 + PKCE
                    (S256), and ISBN lookups to Open Library or Google Books never transmit your
                    personal identity.
                  </>
                )
              ) : (
                <>
                  <strong>Private ISBN lookups:</strong> Metadata lookups to Open Library or Google
                  Books send only the ISBN and your configured USER_AGENT—never your reading notes
                  or personal library.
                </>
              )}
            </li>
            <li>
              <strong>On-device barcode scanning:</strong> Optional camera and barcode photo
              decoding run 100% locally in your browser; zero camera frames or photos are ever
              uploaded to any server.
            </li>
          </ul>
        </section>

        {/* Indie & Self-Hosting Terms */}
        <section className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
          <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
            <h3 className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
              Open-source license &amp; self-hosting
            </h3>
            <a
              href={SOURCE_REPOSITORY_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline"
            >
              <span>Source code (AGPLv3)</span>
              <span aria-hidden="true" className="material-symbols-outlined text-[15px]">
                open_in_new
              </span>
            </a>
          </div>
          <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
            {cloudMode
              ? "This hosted instance is provided on a best-effort indie basis without commercial uptime SLAs. Full library tracking, reading sessions, works, filters, Core Analytics, and JSON exports remain free for every reader; supporter contributions are strictly voluntary, and self-hosting stays 100% unrestricted."
              : "This is a self-hosted instance under your own control, licensed under GNU AGPLv3. Full library tracking, reading sessions, works, analytics, and JSON data exports run locally with zero external account tracking."}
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

        <div className="flex flex-wrap items-center justify-between gap-gutter-sm pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
          {onExportData ? (
            <button
              type="button"
              disabled={exporting}
              onClick={() => void handleExportClick()}
              className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary font-label text-label-md disabled:opacity-50 transition-colors duration-state-change"
            >
              <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                download
              </span>
              <span>{exporting ? "Exporting..." : "Download my data (JSON)"}</span>
            </button>
          ) : (
            <span />
          )}

          <button
            type="button"
            disabled={exporting}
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
