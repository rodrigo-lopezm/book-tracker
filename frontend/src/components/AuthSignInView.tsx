import { useState } from "react";

import { APP_NAME } from "../config";
import type { LocalLoginRequest, LocalRegisterRequest, OAuthProvider } from "../types/api";

const PROVIDER_META: Record<OAuthProvider, { label: string; description: string }> = {
  github: {
    label: "Continue with GitHub",
    description: "Use your GitHub identity",
  },
  google: {
    label: "Continue with Google",
    description: "Use your Google account",
  },
};

export function describeAuthError(code: string | null): string | null {
  if (!code) {
    return null;
  }
  switch (code) {
    case "email_exists":
      return "An account with that verified email already exists. Sign in with your original provider first, then link additional providers in Account Settings.";
    case "provider_already_linked":
      return "That sign-in provider is already linked to another account.";
    case "oauth_denied":
      return "Sign-in was canceled before authorization completed.";
    case "invalid_state":
      return 'Your sign-in session expired or its cookie was blocked. If self-hosting over plain HTTP (not HTTPS), set COOKIE_SECURE="false" in .env, then try again.';
    case "oauth_failed":
      return "We could not complete sign-in with the identity provider. Please try again.";
    default:
      return "Authentication failed. Please try again.";
  }
}

export interface AuthSignInViewProps {
  providers: OAuthProvider[];
  localAuthEnabled?: boolean;
  allowRegistration?: boolean;
  getLoginUrl: (provider: OAuthProvider) => string;
  onLocalLogin?: (payload: LocalLoginRequest) => Promise<void>;
  onLocalRegister?: (payload: LocalRegisterRequest) => Promise<void>;
  authError: string | null;
  onDismissError: () => void;
  onOpenPrivacy?: () => void;
  isDark: boolean;
  onToggleTheme: () => void;
}

const INPUT_CLASSES =
  "w-full rounded-md bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface dark:text-dark-on-surface placeholder:text-light-on-surface-variant dark:placeholder:text-dark-on-surface-variant focus:border-light-primary dark:focus:border-dark-primary focus:ring-0 disabled:opacity-50";

export function AuthSignInView({
  providers,
  localAuthEnabled = false,
  allowRegistration = false,
  getLoginUrl,
  onLocalLogin,
  onLocalRegister,
  authError,
  onDismissError,
  onOpenPrivacy,
  isDark,
  onToggleTheme,
}: AuthSignInViewProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [regUsername, setRegUsername] = useState("");
  const [regDisplayName, setRegDisplayName] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [regConfirmPassword, setRegConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const activeMode = allowRegistration ? mode : "login";
  const oauthErrorMessage = describeAuthError(authError);
  const displayedError = localError || oauthErrorMessage;
  const hasOAuth = providers.length > 0;

  const subtitle =
    localAuthEnabled && hasOAuth
      ? "Sign in with your local account or a connected OAuth provider to access your personal reading shelf."
      : localAuthEnabled
        ? "Sign in with your local username and password so everyone on this server keeps their own private shelf."
        : "Continue with a trusted OAuth provider. No passwords are stored by this app, and you can link multiple providers later in Account Settings.";

  const handleLoginSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!onLocalLogin) {
      return;
    }
    const trimmedIdentifier = identifier.trim();
    if (!trimmedIdentifier || !password) {
      setLocalError("Please enter your username (or email) and password.");
      return;
    }
    setLocalError(null);
    onDismissError();
    setSubmitting(true);
    try {
      await onLocalLogin({ identifier: trimmedIdentifier, password });
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : "Could not sign in.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegisterSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!onLocalRegister) {
      return;
    }
    const trimmedUsername = regUsername.trim();
    if (trimmedUsername.length < 3) {
      setLocalError("Username must be at least 3 characters (letters, numbers, ., _, or -).");
      return;
    }
    if (regPassword.length < 8) {
      setLocalError("Password must be at least 8 characters.");
      return;
    }
    if (regPassword !== regConfirmPassword) {
      setLocalError("Passwords do not match.");
      return;
    }
    setLocalError(null);
    onDismissError();
    setSubmitting(true);
    try {
      await onLocalRegister({
        username: trimmedUsername,
        password: regPassword,
        display_name: regDisplayName.trim() || null,
        email: regEmail.trim() || null,
      });
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : "Could not create account.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-light-surface dark:bg-dark-surface text-light-on-surface dark:text-dark-on-surface">
      <header className="h-16 px-gutter-md md:px-gutter-lg border-b border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between">
        <div className="flex items-center gap-gutter-sm">
          <div
            aria-hidden="true"
            className="w-9 h-9 rounded-md bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary flex items-center justify-center"
          >
            <span className="material-symbols-outlined icon-filled text-[20px]">bookmark</span>
          </div>
          <span className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
            {APP_NAME}
          </span>
        </div>

        <button
          type="button"
          onClick={onToggleTheme}
          aria-pressed={isDark}
          aria-label="Toggle Nightstand dark mode"
          className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full bg-light-surface-container-low dark:bg-dark-surface-container-high text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-highest transition-colors duration-state-change"
        >
          <span
            aria-hidden="true"
            className="material-symbols-outlined icon-filled text-[16px] text-light-primary dark:text-accent"
          >
            {isDark ? "light_mode" : "bedtime"}
          </span>
          <span className="font-label text-label-md">{isDark ? "Daylight" : "Nightstand"}</span>
        </button>
      </header>

      <main className="flex-1 flex items-center justify-center p-gutter-md md:p-gutter-xl">
        <section className="w-full max-w-md rounded-lg bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-lg shadow-sm animate-modal-in">
          <div className="flex flex-col gap-gutter-xs text-center">
            <span className="font-label text-label-sm uppercase tracking-wider text-light-primary dark:text-dark-primary">
              Personal Reading Archive
            </span>
            <h1 className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface">
              {activeMode === "register" ? `Create your ${APP_NAME} account` : `Sign in to ${APP_NAME}`}
            </h1>
            <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
              {subtitle}
            </p>
          </div>

          {displayedError && (
            <div
              role="alert"
              className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-gutter-sm flex items-start justify-between gap-gutter-sm"
            >
              <p className="font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container">
                {displayedError}
              </p>
              <button
                type="button"
                onClick={() => {
                  setLocalError(null);
                  onDismissError();
                }}
                aria-label="Dismiss sign-in error"
                className="shrink-0 text-light-on-error-container dark:text-dark-on-error-container hover:opacity-75"
              >
                <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                  close
                </span>
              </button>
            </div>
          )}

          {localAuthEnabled && (
            <div className="flex flex-col gap-gutter-md">
              {allowRegistration && (
                <div
                  role="tablist"
                  aria-label="Account access mode"
                  className="grid grid-cols-2 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-0.5"
                >
                  <button
                    type="button"
                    role="tab"
                    aria-selected={activeMode === "login"}
                    disabled={submitting}
                    onClick={() => {
                      setMode("login");
                      setLocalError(null);
                    }}
                    className={`py-1.5 rounded-full font-label text-label-md transition-colors duration-state-change ${
                      activeMode === "login"
                        ? "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary"
                        : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    }`}
                  >
                    Sign in
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={activeMode === "register"}
                    disabled={submitting}
                    onClick={() => {
                      setMode("register");
                      setLocalError(null);
                    }}
                    className={`py-1.5 rounded-full font-label text-label-md transition-colors duration-state-change ${
                      activeMode === "register"
                        ? "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary"
                        : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    }`}
                  >
                    Create account
                  </button>
                </div>
              )}

              {activeMode === "login" ? (
                <form
                  onSubmit={(event) => void handleLoginSubmit(event)}
                  className="flex flex-col gap-gutter-sm"
                >
                  <div className="flex flex-col gap-gutter-xs">
                    <label
                      htmlFor="local-login-identifier"
                      className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Username or email
                    </label>
                    <input
                      id="local-login-identifier"
                      type="text"
                      autoComplete="username"
                      required
                      disabled={submitting}
                      value={identifier}
                      onChange={(event) => setIdentifier(event.target.value)}
                      placeholder="e.g. reader"
                      className={INPUT_CLASSES}
                    />
                  </div>
                  <div className="flex flex-col gap-gutter-xs">
                    <label
                      htmlFor="local-login-password"
                      className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Password
                    </label>
                    <input
                      id="local-login-password"
                      type="password"
                      autoComplete="current-password"
                      required
                      disabled={submitting}
                      value={password}
                      onChange={(event) => setPassword(event.target.value)}
                      placeholder="Enter your password"
                      className={INPUT_CLASSES}
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={submitting}
                    className="mt-gutter-xs w-full inline-flex items-center justify-center gap-gutter-xs px-gutter-lg py-gutter-md rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container active:scale-[0.98] font-label text-label-lg disabled:opacity-60 transition-all duration-state-change"
                  >
                    <span>{submitting ? "Signing in..." : "Sign in"}</span>
                  </button>
                </form>
              ) : (
                <form
                  onSubmit={(event) => void handleRegisterSubmit(event)}
                  className="flex flex-col gap-gutter-sm"
                >
                  <div className="flex flex-col gap-gutter-xs">
                    <label
                      htmlFor="local-register-username"
                      className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Username *
                    </label>
                    <input
                      id="local-register-username"
                      type="text"
                      autoComplete="username"
                      required
                      minLength={3}
                      maxLength={32}
                      disabled={submitting}
                      value={regUsername}
                      onChange={(event) => setRegUsername(event.target.value)}
                      placeholder="e.g. reader"
                      className={INPUT_CLASSES}
                    />
                  </div>
                  <div className="flex flex-col gap-gutter-xs">
                    <label
                      htmlFor="local-register-display-name"
                      className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Display name (optional)
                    </label>
                    <input
                      id="local-register-display-name"
                      type="text"
                      maxLength={120}
                      disabled={submitting}
                      value={regDisplayName}
                      onChange={(event) => setRegDisplayName(event.target.value)}
                      placeholder="How your name appears in the sidebar"
                      className={INPUT_CLASSES}
                    />
                  </div>
                  <div className="flex flex-col gap-gutter-xs">
                    <label
                      htmlFor="local-register-email"
                      className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Email (optional)
                    </label>
                    <input
                      id="local-register-email"
                      type="email"
                      autoComplete="email"
                      disabled={submitting}
                      value={regEmail}
                      onChange={(event) => setRegEmail(event.target.value)}
                      placeholder="Optional email address"
                      className={INPUT_CLASSES}
                    />
                  </div>
                  <div className="flex flex-col gap-gutter-xs">
                    <label
                      htmlFor="local-register-password"
                      className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Password * (min 8 characters)
                    </label>
                    <input
                      id="local-register-password"
                      type="password"
                      autoComplete="new-password"
                      required
                      minLength={8}
                      maxLength={128}
                      disabled={submitting}
                      value={regPassword}
                      onChange={(event) => setRegPassword(event.target.value)}
                      placeholder="At least 8 characters"
                      className={INPUT_CLASSES}
                    />
                  </div>
                  <div className="flex flex-col gap-gutter-xs">
                    <label
                      htmlFor="local-register-confirm-password"
                      className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Confirm password *
                    </label>
                    <input
                      id="local-register-confirm-password"
                      type="password"
                      autoComplete="new-password"
                      required
                      minLength={8}
                      maxLength={128}
                      disabled={submitting}
                      value={regConfirmPassword}
                      onChange={(event) => setRegConfirmPassword(event.target.value)}
                      placeholder="Re-enter password"
                      className={INPUT_CLASSES}
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={submitting}
                    className="mt-gutter-xs w-full inline-flex items-center justify-center gap-gutter-xs px-gutter-lg py-gutter-md rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container active:scale-[0.98] font-label text-label-lg disabled:opacity-60 transition-all duration-state-change"
                  >
                    <span>{submitting ? "Creating account..." : "Create account"}</span>
                  </button>
                </form>
              )}
            </div>
          )}

          {localAuthEnabled && hasOAuth && (
            <div className="flex items-center gap-gutter-sm">
              <div className="flex-1 h-px bg-light-outline-variant dark:bg-dark-outline-variant" />
              <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant uppercase tracking-wider">
                or continue with
              </span>
              <div className="flex-1 h-px bg-light-outline-variant dark:bg-dark-outline-variant" />
            </div>
          )}

          {hasOAuth ? (
            <div className="flex flex-col gap-gutter-sm">
              {providers.map((provider) => {
                const meta = PROVIDER_META[provider];
                return (
                  <a
                    key={provider}
                    href={getLoginUrl(provider)}
                    className={`w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-md rounded-full font-label text-label-lg active:scale-[0.98] transition-all duration-state-change ${
                      localAuthEnabled
                        ? "bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary"
                        : "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container"
                    }`}
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[20px]">
                      login
                    </span>
                    <span>{meta.label}</span>
                  </a>
                );
              })}
            </div>
          ) : !localAuthEnabled ? (
            <p className="font-body text-body-sm text-center text-light-on-surface-variant dark:text-dark-on-surface-variant">
              No sign-in methods are currently configured on this server.
            </p>
          ) : null}

          <div className="pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant text-center flex flex-col items-center gap-1">
            <p className="font-body text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Strictly necessary session cookies only — zero trackers or third-party ads.
            </p>
            {onOpenPrivacy && (
              <button
                type="button"
                onClick={onOpenPrivacy}
                className="font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline"
              >
                Privacy, Cookies &amp; GDPR Rights
              </button>
            )}
          </div>
        </section>
      </main>
    </div>
  );
}
