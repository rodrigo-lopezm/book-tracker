import {
  APP_NAME,
  BUY_ME_A_COFFEE_URL,
  GITHUB_SPONSORS_URL,
  SOURCE_REPOSITORY_URL,
} from "../config";

export function SupportView() {
  return (
    <section className="flex flex-col gap-gutter-lg max-w-4xl">
      {/* Header */}
      <header className="flex flex-col gap-gutter-xs">
        <span className="font-label text-label-sm uppercase tracking-wider text-light-primary dark:text-dark-primary">
          Independent Open Source · GNU AGPLv3
        </span>
        <h1 className="font-headline text-display-lg-mobile md:text-display-lg text-light-on-surface dark:text-dark-on-surface">
          Support the Creator
        </h1>
        <p className="font-body text-body-lg text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-2xl">
          {APP_NAME} is built in the open so every reader can own their library privately with zero
          trackers, zero ads, and full self-hosting freedom. Contributions are completely voluntary
          and help fund ongoing development and maintenance.
        </p>
      </header>

      {/* Voluntary Donation Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-md">
        <div className="rounded-lg bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant hover:border-light-primary dark:hover:border-dark-primary hover:-translate-y-0.5 hover:shadow-md p-gutter-lg flex flex-col justify-between gap-gutter-md transition-all duration-state-change">
          <div className="flex flex-col gap-gutter-sm">
            <div className="w-10 h-10 rounded-md bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary flex items-center justify-center">
              <span aria-hidden="true" className="material-symbols-outlined icon-filled text-[22px]">
                volunteer_activism
              </span>
            </div>
            <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
              GitHub Sponsors
            </h2>
            <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Support monthly or with a one-time sponsorship directly on GitHub—zero platform fees
              taken from indie maintainers.
            </p>
          </div>
          <div>
            <a
              href={GITHUB_SPONSORS_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-gutter-xs px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container active:scale-[0.98] font-label text-label-lg transition-all duration-state-change"
            >
              <span>Sponsor on GitHub</span>
              <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                open_in_new
              </span>
            </a>
          </div>
        </div>

        <div className="rounded-lg bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant hover:border-light-primary dark:hover:border-dark-primary hover:-translate-y-0.5 hover:shadow-md p-gutter-lg flex flex-col justify-between gap-gutter-md transition-all duration-state-change">
          <div className="flex flex-col gap-gutter-sm">
            <div className="w-10 h-10 rounded-md bg-light-secondary-container/40 dark:bg-dark-secondary-container/40 text-light-secondary dark:text-dark-secondary flex items-center justify-center">
              <span aria-hidden="true" className="material-symbols-outlined icon-filled text-[22px]">
                local_cafe
              </span>
            </div>
            <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
              Buy Me a Coffee
            </h2>
            <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Prefer a quick one-off thank-you without needing a GitHub account? Treat the author to
              a cup of coffee while they build the next release.
            </p>
          </div>
          <div>
            <a
              href={BUY_ME_A_COFFEE_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-gutter-xs px-gutter-lg py-gutter-sm rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary active:scale-[0.98] font-label text-label-lg transition-all duration-state-change"
            >
              <span>Buy Me a Coffee</span>
              <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                open_in_new
              </span>
            </a>
          </div>
        </div>
      </div>

      {/* Non-Financial Ways to Help */}
      <div className="rounded-lg bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
        <div className="flex flex-col gap-gutter-xs">
          <h2 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
            Free ways to help
          </h2>
          <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
            Every feature in self-hosted {APP_NAME} is free forever—no money required to support the
            project:
          </p>
        </div>

        <ul className="list-disc pl-5 font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant flex flex-col gap-gutter-xs">
          <li>Star the repository on GitHub so other self-hosters and readers can discover it.</li>
          <li>Report bugs, share ideas, or submit pull requests to improve metadata and charts.</li>
          <li>Share {APP_NAME} with friends, book clubs, or self-hosting communities.</li>
        </ul>

        <div className="pt-gutter-xs">
          <a
            href={SOURCE_REPOSITORY_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:border-light-primary dark:hover:border-dark-primary hover:text-light-primary dark:hover:text-dark-primary font-label text-label-md transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
              code
            </span>
            <span>View source &amp; contribute on GitHub (AGPLv3)</span>
            <span aria-hidden="true" className="material-symbols-outlined text-[15px]">
              open_in_new
            </span>
          </a>
        </div>
      </div>
    </section>
  );
}
