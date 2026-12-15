import { useEffect, useState } from "react";

import type { AuthUserResponse, OAuthProvider } from "../types/api";

const PROVIDER_LABELS: Record<OAuthProvider, string> = {
  github: "GitHub",
  google: "Google",
};

const TIER_LABELS: Record<AuthUserResponse["tier"], string> = {
  free: "Free",
  pro: "Supporter",
  self_hosted: "Self-Hosted",
};

export interface AccountModalProps {
  open: boolean;
  user: AuthUserResponse | null;
  availableProviders: OAuthProvider[];
  getLinkUrl: (provider: OAuthProvider) => string;
  onUnlinkProvider: (provider: OAuthProvider) => Promise<void>;
  onLogout: () => Promise<void>;
  onClose: () => void;
}

export function AccountModal({
  open,
  user,
  availableProviders,
  getLinkUrl,
  onUnlinkProvider,
  onLogout,
  onClose,
}: AccountModalProps) {
  const [busyProvider, setBusyProvider] = useState<OAuthProvider | null>(null);
  const [signingOut, setSigningOut] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) {
      setActionError(null);
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, onClose]);

  if (!open || !user) {
    return null;
  }

  const linkedByProvider = new Map(user.oauth_accounts.map((acc) => [acc.provider, acc]));
  const totalAuthMethods = user.oauth_accounts.length + (user.has_password ? 1 : 0);

  const displayProviders: OAuthProvider[] = Array.from(
    new Set<OAuthProvider>([
      ...availableProviders,
      ...user.oauth_accounts.map((acc) => acc.provider),
    ]),
  );

  const handleUnlink = async (provider: OAuthProvider) => {
    setActionError(null);
    setBusyProvider(provider);
    try {
      await onUnlinkProvider(provider);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not unlink provider.");
    } finally {
      setBusyProvider(null);
    }
  };

  const handleLogoutClick = async () => {
    setActionError(null);
    setSigningOut(true);
    try {
      await onLogout();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not sign out.");
      setSigningOut(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-gutter-md bg-black/50 backdrop-blur-[2px]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="account-modal-title"
        className="w-full max-w-lg rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-lg shadow-xl"
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-gutter-md">
          <div>
            <h2
              id="account-modal-title"
              className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface"
            >
              Account & Sign-In
            </h2>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Manage your linked OAuth sign-in methods and active session.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close account settings"
            className="w-8 h-8 rounded-full inline-flex items-center justify-center text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[20px]">
              close
            </span>
          </button>
        </div>

        {/* Profile Summary */}
        <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
          <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
            <span className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">
              {user.display_name || user.email || "Signed-in reader"}
            </span>
            <div className="flex items-center gap-gutter-xs">
              <span className="px-2 py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary font-label text-label-sm">
                {user.role === "admin" ? "Admin" : "Member"}
              </span>
              <span className="px-2 py-0.5 rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-label-sm">
                {TIER_LABELS[user.tier]}
              </span>
            </div>
          </div>
          {user.email && (
            <span className="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              {user.email}
            </span>
          )}
        </div>

        {actionError && (
          <div
            role="alert"
            className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container"
          >
            {actionError}
          </div>
        )}

        {/* Linked Providers */}
        <div className="flex flex-col gap-gutter-sm">
          <h3 className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
            Connected sign-in providers
          </h3>
          <div className="flex flex-col gap-gutter-xs">
            {displayProviders.map((provider) => {
              const linked = linkedByProvider.get(provider);
              const label = PROVIDER_LABELS[provider];
              const isOnlyMethod = Boolean(linked) && totalAuthMethods <= 1;
              const isConfigured = availableProviders.includes(provider);

              return (
                <div
                  key={provider}
                  className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm flex items-center justify-between gap-gutter-md"
                >
                  <div className="min-w-0">
                    <div className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
                      {label}
                    </div>
                    <div className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                      {linked
                        ? linked.provider_email || "Connected"
                        : "Not connected"}
                    </div>
                  </div>

                  {linked ? (
                    <button
                      type="button"
                      disabled={isOnlyMethod || busyProvider !== null}
                      title={
                        isOnlyMethod
                          ? "Link another provider before unlinking your only sign-in method."
                          : `Unlink ${label}`
                      }
                      onClick={() => void handleUnlink(provider)}
                      className="shrink-0 px-gutter-md py-gutter-xs rounded-full border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:border-light-error dark:hover:border-dark-error hover:text-light-error dark:hover:text-dark-error font-label text-label-md disabled:opacity-40 disabled:cursor-not-allowed transition-colors duration-state-change"
                    >
                      {busyProvider === provider ? "Unlinking..." : "Unlink"}
                    </button>
                  ) : isConfigured ? (
                    <a
                      href={getLinkUrl(provider)}
                      className="shrink-0 px-gutter-md py-gutter-xs rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary font-label text-label-md transition-colors duration-state-change"
                    >
                      Link {label}
                    </a>
                  ) : null}
                </div>
              );
            })}
          </div>
          {totalAuthMethods <= 1 && (
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Link a second provider before removing your current sign-in method so you never lose
              access to your library.
            </p>
          )}
        </div>

        {/* Footer Actions */}
        <div className="flex items-center justify-between pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
          <button
            type="button"
            disabled={signingOut}
            onClick={() => void handleLogoutClick()}
            className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full border border-light-error dark:border-dark-error text-light-error dark:text-dark-error hover:bg-light-error-container dark:hover:bg-dark-error-container font-label text-label-md disabled:opacity-50 transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
              logout
            </span>
            <span>{signingOut ? "Signing out..." : "Sign out"}</span>
          </button>

          <button
            type="button"
            onClick={onClose}
            className="px-gutter-lg py-gutter-sm rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-on-surface dark:text-dark-on-surface font-label text-label-md hover:opacity-90 transition-opacity duration-state-change"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
