import { APP_NAME } from "../config";
import type { OAuthProvider } from "../types/api";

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
      return "Your sign-in session expired or could not be verified. Please try again.";
    case "oauth_failed":
      return "We could not complete sign-in with the identity provider. Please try again.";
    default:
      return "Authentication failed. Please try again.";
  }
}

export interface AuthSignInViewProps {
  providers: OAuthProvider[];
  getLoginUrl: (provider: OAuthProvider) => string;
  authError: string | null;
  onDismissError: () => void;
  onOpenPrivacy?: () => void;
  isDark: boolean;
  onToggleTheme: () => void;
}

export function AuthSignInView({
  providers,
  getLoginUrl,
  authError,
  onDismissError,
  onOpenPrivacy,
  isDark,
  onToggleTheme,
}: AuthSignInViewProps) {
  const errorMessage = describeAuthError(authError);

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
        <section className="w-full max-w-md rounded-lg bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl flex flex-col gap-gutter-lg">
          <div className="flex flex-col gap-gutter-xs text-center">
            <span className="font-label text-label-sm uppercase tracking-wider text-light-primary dark:text-dark-primary">
              Personal Reading Archive
            </span>
            <h1 className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface">
              Sign in to {APP_NAME}
            </h1>
            <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Continue with a trusted OAuth provider. No passwords are stored by this app, and you
              can link multiple providers later in Account Settings.
            </p>
          </div>

          {errorMessage && (
            <div
              role="alert"
              className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-gutter-sm flex items-start justify-between gap-gutter-sm"
            >
              <p className="font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container">
                {errorMessage}
              </p>
              <button
                type="button"
                onClick={onDismissError}
                aria-label="Dismiss sign-in error"
                className="shrink-0 text-light-on-error-container dark:text-dark-on-error-container hover:opacity-75"
              >
                <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                  close
                </span>
              </button>
            </div>
          )}

          {providers.length > 0 ? (
            <div className="flex flex-col gap-gutter-sm">
              {providers.map((provider) => {
                const meta = PROVIDER_META[provider];
                return (
                  <a
                    key={provider}
                    href={getLoginUrl(provider)}
                    className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-md rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container font-label text-label-lg transition-colors duration-state-change"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[20px]">
                      login
                    </span>
                    <span>{meta.label}</span>
                  </a>
                );
              })}
            </div>
          ) : (
            <p className="font-body text-body-sm text-center text-light-on-surface-variant dark:text-dark-on-surface-variant">
              No OAuth providers are currently configured on this server.
            </p>
          )}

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
