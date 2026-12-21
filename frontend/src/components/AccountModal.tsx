import { useEffect, useState } from "react";

import { safeHttpUrl } from "../config";
import { useAnimatedPresence, usePreservedValue } from "../hooks/useAnimatedPresence";
import type {
  AuthUserResponse,
  ChangePasswordRequest,
  CloudStatusResponse,
  OAuthProvider,
} from "../types/api";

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
  cloudStatus?: CloudStatusResponse;
  localAuthEnabled?: boolean;
  availableProviders: OAuthProvider[];
  onLinkProvider: (provider: OAuthProvider) => Promise<void>;
  onUnlinkProvider: (provider: OAuthProvider) => Promise<void>;
  onChangePassword?: (payload: ChangePasswordRequest) => Promise<void>;
  onUpdateDisplayName?: (displayName: string | null) => Promise<void>;
  onOpenImportExport?: () => void;
  onExportData?: () => Promise<void>;
  onDeleteAccount?: () => Promise<void>;
  onOpenPrivacy?: () => void;
  onLogout: () => Promise<void>;
  onLogoutAll?: () => Promise<void>;
  onClose: () => void;
}

export function AccountModal({
  open,
  user: userProp,
  cloudStatus,
  localAuthEnabled = false,
  availableProviders,
  onLinkProvider,
  onUnlinkProvider,
  onChangePassword,
  onUpdateDisplayName,
  onOpenImportExport,
  onExportData,
  onDeleteAccount,
  onOpenPrivacy,
  onLogout,
  onLogoutAll,
  onClose,
}: AccountModalProps) {
  const [busyProvider, setBusyProvider] = useState<OAuthProvider | null>(null);
  const [linkingProvider, setLinkingProvider] = useState<OAuthProvider | null>(null);
  const [signingOut, setSigningOut] = useState(false);
  const [signingOutAll, setSigningOutAll] = useState(false);
  const [editingName, setEditingName] = useState(false);
  const [nameInput, setNameInput] = useState("");
  const [savingName, setSavingName] = useState(false);
  const [editingPassword, setEditingPassword] = useState(false);
  const [currentPasswordInput, setCurrentPasswordInput] = useState("");
  const [newPasswordInput, setNewPasswordInput] = useState("");
  const [confirmPasswordInput, setConfirmPasswordInput] = useState("");
  const [savingPassword, setSavingPassword] = useState(false);
  const [exportingData, setExportingData] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [deleteConfirmText, setDeleteConfirmText] = useState("");
  const [deletingAccount, setDeletingAccount] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const isBusy =
    busyProvider !== null ||
    linkingProvider !== null ||
    signingOut ||
    signingOutAll ||
    savingName ||
    savingPassword ||
    exportingData ||
    deletingAccount;

  const isOpen = open && Boolean(userProp);
  const { rendered, closing } = useAnimatedPresence(isOpen, 115);
  const activeUser = usePreservedValue(userProp, rendered);

  useEffect(() => {
    if (!open) {
      setActionError(null);
      setEditingName(false);
      setEditingPassword(false);
      setCurrentPasswordInput("");
      setNewPasswordInput("");
      setConfirmPasswordInput("");
      setConfirmingDelete(false);
      setDeleteConfirmText("");
      return;
    }
    setNameInput(userProp?.display_name ?? "");
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isBusy) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, isBusy, onClose, userProp?.display_name]);

  if (!rendered || !activeUser) {
    return null;
  }

  const user = activeUser;

  const safeSupporterUrl = safeHttpUrl(cloudStatus?.supporter_url);

  const linkedByProvider = new Map(user.oauth_accounts.map((acc) => [acc.provider, acc]));
  const totalAuthMethods = user.oauth_accounts.length + (user.has_password ? 1 : 0);

  const displayProviders: OAuthProvider[] = Array.from(
    new Set<OAuthProvider>([
      ...availableProviders,
      ...user.oauth_accounts.map((acc) => acc.provider),
    ]),
  );

  const handleLink = async (provider: OAuthProvider) => {
    setActionError(null);
    setLinkingProvider(provider);
    try {
      await onLinkProvider(provider);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not start provider linking.");
      setLinkingProvider(null);
    }
  };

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

  const handleLogoutAllClick = async () => {
    if (!onLogoutAll) {
      return;
    }
    setActionError(null);
    setSigningOutAll(true);
    try {
      await onLogoutAll();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not sign out all devices.");
      setSigningOutAll(false);
    }
  };

  const handleSaveName = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!onUpdateDisplayName) {
      return;
    }
    setActionError(null);
    setSavingName(true);
    try {
      const trimmed = nameInput.trim();
      await onUpdateDisplayName(trimmed || null);
      setEditingName(false);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not update display name.");
    } finally {
      setSavingName(false);
    }
  };

  const handleSavePassword = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!onChangePassword) {
      return;
    }
    if (newPasswordInput.length < 8) {
      setActionError("New password must be at least 8 characters.");
      return;
    }
    if (newPasswordInput !== confirmPasswordInput) {
      setActionError("New passwords do not match.");
      return;
    }
    if (user.has_password && !currentPasswordInput) {
      setActionError("Please enter your current password.");
      return;
    }
    setActionError(null);
    setSavingPassword(true);
    try {
      await onChangePassword({
        current_password: user.has_password ? currentPasswordInput : null,
        new_password: newPasswordInput,
      });
      setEditingPassword(false);
      setCurrentPasswordInput("");
      setNewPasswordInput("");
      setConfirmPasswordInput("");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not update password.");
    } finally {
      setSavingPassword(false);
    }
  };

  const handleExportClick = async () => {
    if (!onExportData) {
      return;
    }
    setActionError(null);
    setExportingData(true);
    try {
      await onExportData();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not export your data.");
    } finally {
      setExportingData(false);
    }
  };

  const handleDeleteAccount = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!onDeleteAccount || deleteConfirmText.trim() !== "DELETE") {
      return;
    }
    setActionError(null);
    setDeletingAccount(true);
    try {
      await onDeleteAccount();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not delete account.");
      setDeletingAccount(false);
    }
  };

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
        aria-labelledby="account-modal-title"
        className={`w-full max-w-lg max-h-[90vh] overflow-y-auto rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-lg shadow-xl ${
          closing ? "animate-modal-out" : "animate-modal-in"
        }`}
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
              Manage your sign-in methods, profile, and active sessions.
            </p>
          </div>
          <button
            type="button"
            disabled={isBusy}
            onClick={onClose}
            aria-label="Close account settings"
            className="w-8 h-8 rounded-full inline-flex items-center justify-center text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high disabled:opacity-40 transition-colors duration-state-change"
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
              {user.display_name || (user.username ? `@${user.username}` : null) || user.email || "Signed-in reader"}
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
          {(user.username || user.email) && (
            <div className="flex flex-wrap items-center gap-gutter-sm font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              {user.username && <span>@{user.username}</span>}
              {user.username && user.email && <span aria-hidden="true">·</span>}
              {user.email && <span>{user.email}</span>}
            </div>
          )}
          {onUpdateDisplayName && !editingName && (
            <div className="pt-gutter-xs">
              <button
                type="button"
                disabled={isBusy}
                onClick={() => {
                  setNameInput(user.display_name ?? "");
                  setEditingName(true);
                }}
                className="font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline disabled:opacity-40"
              >
                Edit display name
              </button>
            </div>
          )}
          {onUpdateDisplayName && editingName && (
            <form
              onSubmit={(event) => void handleSaveName(event)}
              className="flex flex-wrap items-center gap-gutter-xs pt-gutter-xs"
            >
              <label htmlFor="account-display-name" className="sr-only">
                Display name
              </label>
              <input
                id="account-display-name"
                type="text"
                maxLength={120}
                value={nameInput}
                disabled={savingName}
                onChange={(event) => setNameInput(event.target.value)}
                placeholder="Your display name"
                className="flex-1 min-w-[160px] rounded-md bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-1 font-body text-body-sm text-light-on-surface dark:text-dark-on-surface"
              />
              <button
                type="submit"
                disabled={savingName}
                className="px-gutter-sm py-1 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-sm disabled:opacity-50"
              >
                {savingName ? "Saving..." : "Save"}
              </button>
              <button
                type="button"
                disabled={savingName}
                onClick={() => setEditingName(false)}
                className="px-gutter-sm py-1 rounded-full border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
              >
                Cancel
              </button>
            </form>
          )}
        </div>

        {/* Optional Cloud Plan & Storage Summary (Cloud Mode Only) */}
        {cloudStatus?.official_cloud_mode && (
          <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
            <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
              <span className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
                Cloud storage &amp; perks
              </span>
              {cloudStatus.max_tracked_books !== null ? (
                <span className="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  {cloudStatus.tracked_books_count ?? 0} / {cloudStatus.max_tracked_books} books
                </span>
              ) : (
                <span className="font-label text-label-sm text-light-primary dark:text-dark-primary">
                  Unlimited books · Advanced Insights enabled
                </span>
              )}
            </div>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              {cloudStatus.advanced_analytics_enabled
                ? "Thank you for supporting Leafline! Unlimited cloud storage and Advanced Reading Insights are active on your account."
                : "Library tracking, reading sessions, and Core Analytics are always free. Voluntary supporters unlock unlimited cloud storage and Advanced Reading Insights."}
            </p>
            {!cloudStatus.advanced_analytics_enabled && safeSupporterUrl && (
              <div className="pt-gutter-xs">
                <a
                  href={safeSupporterUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-light-primary dark:text-dark-primary hover:underline font-label text-label-md"
                >
                  <span>Become a voluntary supporter</span>
                  <span aria-hidden="true" className="material-symbols-outlined text-[15px]">
                    open_in_new
                  </span>
                </a>
              </div>
            )}
          </div>
        )}

        {actionError && (
          <div
            role="alert"
            className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container"
          >
            {actionError}
          </div>
        )}

        {/* Local Password Management */}
        {localAuthEnabled && onChangePassword && (
          <div className="flex flex-col gap-gutter-sm">
            <div className="flex items-center justify-between gap-gutter-sm">
              <h3 className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
                Local password
              </h3>
              {!editingPassword && (
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => {
                    setActionError(null);
                    setEditingPassword(true);
                  }}
                  className="font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline disabled:opacity-40"
                >
                  {user.has_password ? "Change password" : "Set local password"}
                </button>
              )}
            </div>
            {!editingPassword ? (
              <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {user.has_password
                  ? "A local password is set on this account. Changing it will sign out all other devices."
                  : "Set a local password so you can also sign in offline on your LAN without OAuth."}
              </p>
            ) : (
              <form
                onSubmit={(event) => void handleSavePassword(event)}
                className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-sm"
              >
                {user.has_password && (
                  <div className="flex flex-col gap-gutter-xs">
                    <label
                      htmlFor="account-current-password"
                      className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Current password
                    </label>
                    <input
                      id="account-current-password"
                      type="password"
                      autoComplete="current-password"
                      required
                      disabled={savingPassword}
                      value={currentPasswordInput}
                      onChange={(event) => setCurrentPasswordInput(event.target.value)}
                      className="rounded-md bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-1.5 font-body text-body-sm text-light-on-surface dark:text-dark-on-surface"
                    />
                  </div>
                )}
                <div className="flex flex-col gap-gutter-xs">
                  <label
                    htmlFor="account-new-password"
                    className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  >
                    New password (min 8 characters)
                  </label>
                  <input
                    id="account-new-password"
                    type="password"
                    autoComplete="new-password"
                    required
                    minLength={8}
                    maxLength={128}
                    disabled={savingPassword}
                    value={newPasswordInput}
                    onChange={(event) => setNewPasswordInput(event.target.value)}
                    className="rounded-md bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-1.5 font-body text-body-sm text-light-on-surface dark:text-dark-on-surface"
                  />
                </div>
                <div className="flex flex-col gap-gutter-xs">
                  <label
                    htmlFor="account-confirm-password"
                    className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  >
                    Confirm new password
                  </label>
                  <input
                    id="account-confirm-password"
                    type="password"
                    autoComplete="new-password"
                    required
                    minLength={8}
                    maxLength={128}
                    disabled={savingPassword}
                    value={confirmPasswordInput}
                    onChange={(event) => setConfirmPasswordInput(event.target.value)}
                    className="rounded-md bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-1.5 font-body text-body-sm text-light-on-surface dark:text-dark-on-surface"
                  />
                </div>
                <div className="flex items-center gap-gutter-xs pt-gutter-xs">
                  <button
                    type="submit"
                    disabled={savingPassword}
                    className="px-gutter-md py-1 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-sm disabled:opacity-50"
                  >
                    {savingPassword ? "Updating..." : "Save password"}
                  </button>
                  <button
                    type="button"
                    disabled={savingPassword}
                    onClick={() => {
                      setEditingPassword(false);
                      setCurrentPasswordInput("");
                      setNewPasswordInput("");
                      setConfirmPasswordInput("");
                    }}
                    className="px-gutter-sm py-1 rounded-full border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            )}
          </div>
        )}

        {/* Linked Providers */}
        {displayProviders.length > 0 && (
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
                        {linked ? linked.provider_email || "Connected" : "Not connected"}
                      </div>
                    </div>

                    {linked ? (
                      <button
                        type="button"
                        disabled={isOnlyMethod || isBusy}
                        title={
                          isOnlyMethod
                            ? "Link another provider or set a local password before unlinking your only sign-in method."
                            : `Unlink ${label}`
                        }
                        onClick={() => void handleUnlink(provider)}
                        className="shrink-0 px-gutter-md py-gutter-xs rounded-full border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:border-light-error dark:hover:border-dark-error hover:text-light-error dark:hover:text-dark-error font-label text-label-md disabled:opacity-40 disabled:cursor-not-allowed transition-colors duration-state-change"
                      >
                        {busyProvider === provider ? "Unlinking..." : "Unlink"}
                      </button>
                    ) : isConfigured ? (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleLink(provider)}
                        className="shrink-0 px-gutter-md py-gutter-xs rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary font-label text-label-md disabled:opacity-40 transition-colors duration-state-change"
                      >
                        {linkingProvider === provider ? `Connecting ${label}...` : `Link ${label}`}
                      </button>
                    ) : null}
                  </div>
                );
              })}
            </div>
            {totalAuthMethods <= 1 && (
              <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {localAuthEnabled
                  ? "Link a second provider or set a local password before removing your current sign-in method so you never lose access to your library."
                  : "Link a second provider before removing your current sign-in method so you never lose access to your library."}
              </p>
            )}
          </div>
        )}

        {/* GDPR Data Portability & Account Erasure */}
        {(onOpenImportExport || onExportData || onDeleteAccount || onOpenPrivacy) && (
          <div className="flex flex-col gap-gutter-sm pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
            <div className="flex items-center justify-between gap-gutter-sm">
              <h3 className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
                Data &amp; privacy (GDPR)
              </h3>
              {onOpenPrivacy && (
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={onOpenPrivacy}
                  className="font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline disabled:opacity-40"
                >
                  Privacy &amp; cookies policy
                </button>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-gutter-sm">
              {onOpenImportExport && (
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={onOpenImportExport}
                  className="inline-flex items-center gap-1.5 px-gutter-md py-gutter-xs rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary font-label text-label-md disabled:opacity-50 transition-colors duration-state-change"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                    swap_vert
                  </span>
                  <span>Import / Export CSV</span>
                </button>
              )}

              {onExportData && (
                <button
                  type="button"
                  disabled={exportingData || deletingAccount}
                  onClick={() => void handleExportClick()}
                  className="inline-flex items-center gap-1.5 px-gutter-md py-gutter-xs rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary font-label text-label-md disabled:opacity-50 transition-colors duration-state-change"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                    download
                  </span>
                  <span>{exportingData ? "Exporting..." : "Download my data (JSON)"}</span>
                </button>
              )}

              {onDeleteAccount && !confirmingDelete && (
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => setConfirmingDelete(true)}
                  className="inline-flex items-center gap-1.5 px-gutter-md py-gutter-xs rounded-full border border-light-error/70 dark:border-dark-error/70 text-light-error dark:text-dark-error hover:bg-light-error-container dark:hover:bg-dark-error-container font-label text-label-md disabled:opacity-50 transition-colors duration-state-change"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                    delete_forever
                  </span>
                  <span>Delete account</span>
                </button>
              )}
            </div>

            {onDeleteAccount && confirmingDelete && (
              <form
                onSubmit={(event) => void handleDeleteAccount(event)}
                className="rounded-md bg-light-error-container/50 dark:bg-dark-error-container/50 border border-light-error dark:border-dark-error p-gutter-md flex flex-col gap-gutter-sm"
              >
                <p className="font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container">
                  This permanently erases your account, linked OAuth logins, tracked library,
                  reading sessions, personal overrides, and private manual books. Type{" "}
                  <strong>DELETE</strong> to confirm.
                </p>
                <div className="flex flex-wrap items-center gap-gutter-xs">
                  <label htmlFor="delete-account-confirm" className="sr-only">
                    Type DELETE to confirm account deletion
                  </label>
                  <input
                    id="delete-account-confirm"
                    type="text"
                    value={deleteConfirmText}
                    disabled={deletingAccount}
                    onChange={(event) => setDeleteConfirmText(event.target.value)}
                    placeholder="Type DELETE"
                    className="flex-1 min-w-[140px] rounded-md bg-light-surface dark:bg-dark-surface border border-light-error dark:border-dark-error px-gutter-sm py-1 font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface"
                  />
                  <button
                    type="submit"
                    disabled={deletingAccount || deleteConfirmText.trim() !== "DELETE"}
                    className="px-gutter-md py-1 rounded-full bg-light-error dark:bg-dark-error text-light-on-error dark:text-dark-on-error font-label text-label-sm disabled:opacity-40"
                  >
                    {deletingAccount ? "Deleting..." : "Confirm permanent deletion"}
                  </button>
                  <button
                    type="button"
                    disabled={deletingAccount}
                    onClick={() => {
                      setConfirmingDelete(false);
                      setDeleteConfirmText("");
                    }}
                    className="px-gutter-sm py-1 rounded-full border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface dark:text-dark-on-surface"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            )}
          </div>
        )}

        {/* Footer Actions */}
        <div className="flex flex-wrap items-center justify-between gap-gutter-sm pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
          <div className="flex flex-wrap items-center gap-gutter-xs">
            <button
              type="button"
              disabled={isBusy}
              onClick={() => void handleLogoutClick()}
              className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full border border-light-error dark:border-dark-error text-light-error dark:text-dark-error hover:bg-light-error-container dark:hover:bg-dark-error-container font-label text-label-md disabled:opacity-50 transition-colors duration-state-change"
            >
              <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                logout
              </span>
              <span>{signingOut ? "Signing out..." : "Sign out"}</span>
            </button>
            {onLogoutAll && (
              <button
                type="button"
                disabled={isBusy}
                onClick={() => void handleLogoutAllClick()}
                className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant hover:border-light-error dark:hover:border-dark-error hover:text-light-error dark:hover:text-dark-error font-label text-label-md disabled:opacity-50 transition-colors duration-state-change"
              >
                <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                  devices_off
                </span>
                <span>{signingOutAll ? "Signing out all..." : "Sign out all devices"}</span>
              </button>
            )}
          </div>

          <button
            type="button"
            disabled={isBusy}
            onClick={onClose}
            className="px-gutter-lg py-gutter-sm rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-on-surface dark:text-dark-on-surface font-label text-label-md hover:opacity-90 disabled:opacity-40 transition-opacity duration-state-change"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
