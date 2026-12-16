import { useEffect, useState } from "react";

import { APP_NAME } from "../config";

export interface PrivacyModalProps {
  open: boolean;
  authEnabled: boolean;
  cloudMode?: boolean;
  onExportData?: () => Promise<void>;
  onClose: () => void;
}

export function PrivacyModal({
  open,
  authEnabled,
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

  if (!open) {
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
      className="fixed inset-0 z-50 flex items-center justify-center p-gutter-md bg-black/50 backdrop-blur-[2px]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !exporting) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="privacy-modal-title"
        className="w-full max-w-2xl max-h-[85vh] overflow-y-auto rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md shadow-xl"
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
              Transparent GDPR &amp; ePrivacy summary for {APP_NAME}.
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
              ? "When sign-in is enabled, only strictly necessary HttpOnly authentication cookies (bt_session and temporary bt_oauth_state) plus local theme/view preferences are used."
              : "In self-hosted mode, your library stays on your own server and only local theme/view preferences are stored in your browser."}
          </p>
        </section>

        {/* Data Stored & ARCO/GDPR Rights */}
        <section className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
          <h3 className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
            Your GDPR &amp; ARCO rights
          </h3>
          <ul className="list-disc pl-5 font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant flex flex-col gap-1">
            <li>
              <strong>Access &amp; Portability (Art. 15 &amp; 20):</strong> Export your complete
              profile, tracked library, reading sessions, and edition overrides anytime as portable
              JSON.
            </li>
            <li>
              <strong>Rectification (Art. 16):</strong>{" "}
              {authEnabled
                ? "Update your display name in Account Settings or edit any reading record or session directly."
                : "Edit any tracked book, edition metadata, or reading session directly in your library."}
            </li>
            <li>
              <strong>Erasure (Art. 17):</strong>{" "}
              {authEnabled
                ? "Permanently delete your account and cascade-erase all linked OAuth identities, reading records, reading sessions, overrides, and private manual books in Account Settings."
                : "Remove individual books or sessions anytime in the app, or delete your local database file directly on your own host."}
            </li>
            <li>
              <strong>No passwords stored:</strong> Authentication uses OAuth 2.0 + PKCE (S256), and
              ISBN lookups to Open Library or Google Books never transmit your personal identity.
            </li>
          </ul>
        </section>

        {/* Indie & Self-Hosting Terms */}
        <section className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
          <h3 className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
            Terms &amp; self-hosting guarantee
          </h3>
          <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
            {cloudMode
              ? "This hosted instance is provided on a best-effort indie basis without commercial uptime SLAs. Full library tracking, reading sessions, works, filters, Core Analytics, and JSON exports remain free for every reader; supporter contributions are strictly voluntary, and self-hosting stays 100% unrestricted."
              : "This is a self-hosted instance under your own control. Full library tracking, reading sessions, works, analytics, and JSON data exports run locally with zero external account tracking."}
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
