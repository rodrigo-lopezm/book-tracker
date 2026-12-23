import { type FormEvent, useEffect, useState } from "react";
import { createPortal } from "react-dom";

import { useAnimatedPresence } from "../hooks/useAnimatedPresence";
import type { ReadingGoalResponse, UpsertReadingGoalRequest } from "../types/api";
import { formatDuration } from "../utils/formatters";

const MIN_GOAL_YEAR = 1900;
const MAX_GOAL_YEAR = 2999;
const MAX_GOAL_BOOKS = 10_000;
const MAX_GOAL_PAGES = 10_000_000;
const MAX_GOAL_LISTENING_HOURS = 8_760;

export interface GoalEditorModalProps {
  open: boolean;
  year: number;
  initialGoal: ReadingGoalResponse | null;
  saving: boolean;
  error: string | null;
  onSave: (year: number, payload: UpsertReadingGoalRequest) => Promise<void>;
  onDelete: (year: number) => Promise<void>;
  onClose: () => void;
}

function formatHoursInput(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined || minutes <= 0) {
    return "";
  }
  const hours = minutes / 60;
  return Number.isInteger(hours) ? String(hours) : String(Number(hours.toFixed(2)));
}

export function GoalEditorModal({
  open,
  year,
  initialGoal,
  saving,
  error,
  onSave,
  onDelete,
  onClose,
}: GoalEditorModalProps) {
  const [goalYear, setGoalYear] = useState(String(year));
  const [booksInput, setBooksInput] = useState("");
  const [pagesInput, setPagesInput] = useState("");
  const [hoursInput, setHoursInput] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    setGoalYear(String(initialGoal?.year ?? year));
    setBooksInput(
      initialGoal?.target_books !== null && initialGoal?.target_books !== undefined
        ? String(initialGoal.target_books)
        : "",
    );
    setPagesInput(
      initialGoal?.target_pages !== null && initialGoal?.target_pages !== undefined
        ? String(initialGoal.target_pages)
        : "",
    );
    setHoursInput(formatHoursInput(initialGoal?.target_listening_minutes));
    setLocalError(null);
  }, [initialGoal, open, year]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !saving) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, saving, onClose]);

  const { rendered, closing } = useAnimatedPresence(open, 115);

  if (!rendered) {
    return null;
  }

  const parsedHours = hoursInput.trim() === "" ? null : Number(hoursInput);
  const previewMinutes =
    parsedHours !== null && Number.isFinite(parsedHours) && parsedHours > 0
      ? Math.round(parsedHours * 60)
      : null;

  const isEditingExisting = initialGoal !== null;

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setLocalError(null);

    const parsedYear = Number(goalYear);
    if (
      !Number.isInteger(parsedYear) ||
      parsedYear < MIN_GOAL_YEAR ||
      parsedYear > MAX_GOAL_YEAR
    ) {
      setLocalError(`Enter a valid year between ${MIN_GOAL_YEAR} and ${MAX_GOAL_YEAR}.`);
      return;
    }

    let targetBooks: number | null = null;
    if (booksInput.trim() !== "") {
      const value = Number(booksInput);
      if (!Number.isInteger(value) || value < 1 || value > MAX_GOAL_BOOKS) {
        setLocalError(`Books goal must be a whole number between 1 and ${MAX_GOAL_BOOKS.toLocaleString()}.`);
        return;
      }
      targetBooks = value;
    }

    let targetPages: number | null = null;
    if (pagesInput.trim() !== "") {
      const value = Number(pagesInput);
      if (!Number.isInteger(value) || value < 1 || value > MAX_GOAL_PAGES) {
        setLocalError(`Pages goal must be a whole number between 1 and ${MAX_GOAL_PAGES.toLocaleString()}.`);
        return;
      }
      targetPages = value;
    }

    let targetListeningMinutes: number | null = null;
    if (hoursInput.trim() !== "") {
      const value = Number(hoursInput);
      if (!Number.isFinite(value) || value <= 0 || value > MAX_GOAL_LISTENING_HOURS) {
        setLocalError(
          `Listening goal must be between 0.1 and ${MAX_GOAL_LISTENING_HOURS.toLocaleString()} hours.`,
        );
        return;
      }
      targetListeningMinutes = Math.max(1, Math.min(525_600, Math.round(value * 60)));
    }

    if (targetBooks === null && targetPages === null && targetListeningMinutes === null) {
      setLocalError(
        isEditingExisting
          ? "Set at least one goal target, or use Remove goal to clear it."
          : "Enter at least one target (books, pages, or listening hours).",
      );
      return;
    }

    void onSave(parsedYear, {
      target_books: targetBooks,
      target_pages: targetPages,
      target_listening_minutes: targetListeningMinutes,
    });
  };

  const displayError = localError ?? error;

  const modalNode = (
    <div
      className={`fixed inset-0 z-50 flex items-center justify-center p-gutter-md ${
        closing ? "pointer-events-none" : ""
      }`}
    >
      {/* Full-viewport blurred backdrop matching AddBookModal / LogSessionModal */}
      <div
        aria-hidden="true"
        onClick={() => {
          if (!saving && !closing) {
            onClose();
          }
        }}
        className={`fixed inset-0 bg-light-inverse-surface/50 dark:bg-black/70 backdrop-blur-[2px] ${
          closing ? "animate-backdrop-out" : "animate-backdrop-in"
        }`}
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="goal-editor-modal-title"
        className={`relative z-10 w-full max-w-md max-h-[88vh] overflow-y-auto rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md shadow-xl ${
          closing ? "animate-modal-out" : "animate-modal-in"
        }`}
      >
        <div className="flex items-start justify-between gap-gutter-md">
          <div>
            <h2
              id="goal-editor-modal-title"
              className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface"
            >
              {isEditingExisting ? `Edit ${year} reading goals` : "Set annual reading goals"}
            </h2>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Leave any metric blank to track only the targets you care about.
            </p>
          </div>
          <button
            type="button"
            disabled={saving}
            onClick={onClose}
            aria-label="Close goal editor"
            className="inline-flex items-center justify-center w-8 h-8 rounded-full text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high disabled:opacity-40 transition-colors"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[20px]">
              close
            </span>
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex flex-col gap-gutter-md">
          <div className="flex flex-col gap-1">
            <label
              htmlFor="goal-year-input"
              className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface"
            >
              Year
            </label>
            <input
              id="goal-year-input"
              type="number"
              inputMode="numeric"
              min={MIN_GOAL_YEAR}
              max={MAX_GOAL_YEAR}
              step={1}
              value={goalYear}
              onChange={(event) => setGoalYear(event.target.value)}
              disabled={saving}
              className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-2 font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0"
            />
          </div>

          <div className="flex flex-col gap-1">
            <label
              htmlFor="goal-books-input"
              className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface"
            >
              Books target (distinct works completed)
            </label>
            <input
              id="goal-books-input"
              type="number"
              inputMode="numeric"
              min={1}
              max={MAX_GOAL_BOOKS}
              step={1}
              placeholder="e.g. 24"
              value={booksInput}
              onChange={(event) => setBooksInput(event.target.value)}
              disabled={saving}
              className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-2 font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0"
            />
          </div>

          <div className="flex flex-col gap-1">
            <label
              htmlFor="goal-pages-input"
              className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface"
            >
              Pages target
            </label>
            <input
              id="goal-pages-input"
              type="number"
              inputMode="numeric"
              min={1}
              max={MAX_GOAL_PAGES}
              step={1}
              placeholder="e.g. 8000"
              value={pagesInput}
              onChange={(event) => setPagesInput(event.target.value)}
              disabled={saving}
              className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-2 font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0"
            />
          </div>

          <div className="flex flex-col gap-1">
            <label
              htmlFor="goal-listening-hours-input"
              className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface"
            >
              Listening target (hours)
            </label>
            <input
              id="goal-listening-hours-input"
              type="number"
              inputMode="decimal"
              min={0.1}
              max={MAX_GOAL_LISTENING_HOURS}
              step="any"
              placeholder="e.g. 25"
              value={hoursInput}
              onChange={(event) => setHoursInput(event.target.value)}
              disabled={saving}
              className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-2 font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0"
            />
            {previewMinutes !== null && (
              <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                = {previewMinutes.toLocaleString()} min ({formatDuration(previewMinutes)})
              </span>
            )}
          </div>

          {displayError && (
            <div
              role="alert"
              className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-sm py-2 font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container"
            >
              {displayError}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-gutter-sm pt-gutter-xs border-t border-light-outline-variant dark:border-dark-outline-variant">
            {isEditingExisting ? (
              <button
                type="button"
                disabled={saving}
                onClick={() => void onDelete(year)}
                className="inline-flex items-center gap-1 px-gutter-sm py-1.5 rounded-full text-light-error dark:text-dark-error hover:bg-light-error-container/60 dark:hover:bg-dark-error-container/60 disabled:opacity-40 font-label text-label-md transition-colors"
              >
                <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                  delete
                </span>
                <span>Remove goal</span>
              </button>
            ) : (
              <span />
            )}

            <div className="flex items-center gap-gutter-xs">
              <button
                type="button"
                disabled={saving}
                onClick={onClose}
                className="px-gutter-md py-1.5 rounded-full border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high disabled:opacity-40 font-label text-label-md transition-colors"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 px-gutter-lg py-1.5 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container disabled:opacity-50 font-label text-label-md transition-colors"
              >
                <span>{saving ? "Saving..." : "Save goals"}</span>
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );

  return typeof document === "undefined" ? modalNode : createPortal(modalNode, document.body);
}
