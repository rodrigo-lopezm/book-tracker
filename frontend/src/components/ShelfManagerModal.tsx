import { type FormEvent, useEffect, useState } from "react";
import { createPortal } from "react-dom";

import { ApiError, BookTrackerApiClient } from "../api/client";
import { useAnimatedPresence } from "../hooks/useAnimatedPresence";
import type { ShelfColor, ShelfResponse } from "../types/api";
import {
  SHELF_COLOR_LABELS,
  SHELF_COLOR_OPTIONS,
  getShelfBadgeClasses,
  getShelfDotClasses,
} from "../utils/shelves";

export interface ShelfManagerModalProps {
  open: boolean;
  client: BookTrackerApiClient;
  shelves: ShelfResponse[];
  onShelvesUpdated: (shelves: ShelfResponse[]) => void;
  onClose: () => void;
}

function formatError(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    return err.detail;
  }
  if (err instanceof Error) {
    return err.message;
  }
  return fallback;
}

export function ShelfManagerModal({
  open,
  client,
  shelves,
  onShelvesUpdated,
  onClose,
}: ShelfManagerModalProps) {
  const [newName, setNewName] = useState("");
  const [newColor, setNewColor] = useState<ShelfColor>("sage");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editName, setEditName] = useState("");
  const [editColor, setEditColor] = useState<ShelfColor>("sage");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) {
      setNewName("");
      setNewColor("sage");
      setEditingId(null);
      setError(null);
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, busy, onClose]);

  const { rendered, closing } = useAnimatedPresence(open, 115);

  if (!rendered) {
    return null;
  }

  const refreshShelves = async () => {
    const res = await client.listShelves();
    onShelvesUpdated(res.items);
  };

  const handleCreate = async (event: FormEvent) => {
    event.preventDefault();
    const trimmed = newName.trim();
    if (!trimmed) {
      setError("Enter a shelf name (e.g. Owned, Wishlist, Book Club).");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await client.createShelf({ name: trimmed, color: newColor });
      setNewName("");
      await refreshShelves();
    } catch (err) {
      setError(formatError(err, "Could not create shelf."));
    } finally {
      setBusy(false);
    }
  };

  const handleStartEdit = (shelf: ShelfResponse) => {
    setEditingId(shelf.id);
    setEditName(shelf.name);
    setEditColor(shelf.color ?? "sage");
    setError(null);
  };

  const handleSaveEdit = async (shelfId: number) => {
    const trimmed = editName.trim();
    if (!trimmed) {
      setError("Shelf name cannot be empty.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await client.updateShelf(shelfId, { name: trimmed, color: editColor });
      setEditingId(null);
      await refreshShelves();
    } catch (err) {
      setError(formatError(err, "Could not update shelf."));
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (shelfId: number) => {
    setBusy(true);
    setError(null);
    try {
      await client.deleteShelf(shelfId);
      if (editingId === shelfId) {
        setEditingId(null);
      }
      await refreshShelves();
    } catch (err) {
      setError(formatError(err, "Could not delete shelf."));
    } finally {
      setBusy(false);
    }
  };

  const modalNode = (
    <div
      className={`fixed inset-0 z-50 flex items-center justify-center p-gutter-md ${
        closing ? "pointer-events-none" : ""
      }`}
    >
      <div
        aria-hidden="true"
        onClick={() => {
          if (!busy && !closing) {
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
        aria-labelledby="shelf-manager-title"
        className={`relative z-10 w-full max-w-lg max-h-[88vh] overflow-y-auto rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md shadow-xl ${
          closing ? "animate-modal-out" : "animate-modal-in"
        }`}
      >
        <div className="flex items-start justify-between gap-gutter-md">
          <div>
            <h2
              id="shelf-manager-title"
              className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface"
            >
              Custom Shelves &amp; Tags
            </h2>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Organize your library with personal shelves like Owned, Wishlist, or Book Club.
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={onClose}
            aria-label="Close shelf manager"
            className="inline-flex items-center justify-center w-8 h-8 rounded-full text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high disabled:opacity-40 transition-colors"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[20px]">
              close
            </span>
          </button>
        </div>

        {error && (
          <div
            role="alert"
            className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-sm py-2 font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container"
          >
            {error}
          </div>
        )}

        <form
          onSubmit={(event) => void handleCreate(event)}
          className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-sm"
        >
          <label
            htmlFor="new-shelf-name"
            className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface"
          >
            Create a shelf
          </label>
          <div className="flex flex-wrap items-center gap-gutter-xs">
            <input
              id="new-shelf-name"
              type="text"
              maxLength={60}
              placeholder="e.g. Owned, Wishlist, Book Club"
              value={newName}
              disabled={busy}
              onChange={(event) => setNewName(event.target.value)}
              className="flex-1 min-w-[180px] rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-1.5 font-body text-body-md text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0"
            />
            <button
              type="submit"
              disabled={busy}
              className="inline-flex items-center gap-1 px-gutter-md py-1.5 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container disabled:opacity-50 font-label text-label-md transition-colors"
            >
              <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                add
              </span>
              <span>Add</span>
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-1.5" role="radiogroup" aria-label="Shelf color">
            {SHELF_COLOR_OPTIONS.map((color) => {
              const selected = newColor === color;
              return (
                <button
                  key={color}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  disabled={busy}
                  onClick={() => setNewColor(color)}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border font-label text-label-sm transition-colors ${
                    selected
                      ? getShelfBadgeClasses(color)
                      : "bg-light-surface-container-lowest dark:bg-dark-surface-container-low border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  }`}
                >
                  <span
                    aria-hidden="true"
                    className={`w-2.5 h-2.5 rounded-full ${getShelfDotClasses(color)}`}
                  />
                  <span>{SHELF_COLOR_LABELS[color]}</span>
                </button>
              );
            })}
          </div>
        </form>

        <div className="flex flex-col gap-gutter-xs">
          <h3 className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
            Your shelves ({shelves.length})
          </h3>
          {shelves.length === 0 ? (
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant py-gutter-sm">
              No custom shelves yet. Add one above to start tagging books.
            </p>
          ) : (
            <ul className="divide-y divide-light-outline-variant/60 dark:divide-dark-outline-variant/60 rounded-md border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden">
              {shelves.map((shelf) => {
                const isEditing = editingId === shelf.id;
                return (
                  <li
                    key={shelf.id}
                    className="bg-light-surface-container-lowest dark:bg-dark-surface-container-low px-gutter-md py-gutter-sm flex flex-col gap-2"
                  >
                    {isEditing ? (
                      <div className="flex flex-col gap-2">
                        <div className="flex items-center gap-gutter-xs">
                          <input
                            type="text"
                            aria-label={`Rename shelf ${shelf.name}`}
                            maxLength={60}
                            value={editName}
                            disabled={busy}
                            onChange={(event) => setEditName(event.target.value)}
                            className="flex-1 rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-1 font-body text-body-md text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0"
                          />
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleSaveEdit(shelf.id)}
                            className="px-gutter-sm py-1 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-sm"
                          >
                            Save
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => setEditingId(null)}
                            className="px-gutter-sm py-1 rounded-full border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm"
                          >
                            Cancel
                          </button>
                        </div>
                        <div className="flex flex-wrap items-center gap-1">
                          {SHELF_COLOR_OPTIONS.map((color) => (
                            <button
                              key={color}
                              type="button"
                              disabled={busy}
                              onClick={() => setEditColor(color)}
                              aria-label={`Set color ${SHELF_COLOR_LABELS[color]}`}
                              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border font-label text-[11px] ${
                                editColor === color
                                  ? getShelfBadgeClasses(color)
                                  : "border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant"
                              }`}
                            >
                              <span
                                aria-hidden="true"
                                className={`w-2 h-2 rounded-full ${getShelfDotClasses(color)}`}
                              />
                              <span>{SHELF_COLOR_LABELS[color]}</span>
                            </button>
                          ))}
                        </div>
                      </div>
                    ) : (
                      <div className="flex items-center justify-between gap-gutter-sm">
                        <div className="flex items-center gap-gutter-sm min-w-0">
                          <span
                            className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border font-label text-label-sm truncate ${getShelfBadgeClasses(shelf.color)}`}
                          >
                            <span
                              aria-hidden="true"
                              className={`w-2 h-2 rounded-full shrink-0 ${getShelfDotClasses(shelf.color)}`}
                            />
                            <span className="truncate">{shelf.name}</span>
                          </span>
                          <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums shrink-0">
                            {shelf.book_count} {shelf.book_count === 1 ? "book" : "books"}
                          </span>
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => handleStartEdit(shelf)}
                            aria-label={`Edit shelf ${shelf.name}`}
                            className="inline-flex items-center justify-center w-7 h-7 rounded-full text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-primary dark:hover:text-dark-primary hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors"
                          >
                            <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                              edit
                            </span>
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleDelete(shelf.id)}
                            aria-label={`Delete shelf ${shelf.name}`}
                            className="inline-flex items-center justify-center w-7 h-7 rounded-full text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-error dark:hover:text-dark-error hover:bg-light-error-container/50 dark:hover:bg-dark-error-container/50 transition-colors"
                          >
                            <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                              delete
                            </span>
                          </button>
                        </div>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <div className="flex justify-end pt-gutter-xs border-t border-light-outline-variant dark:border-dark-outline-variant">
          <button
            type="button"
            disabled={busy}
            onClick={onClose}
            className="px-gutter-md py-1.5 rounded-full border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface font-label text-label-md hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );

  return typeof document === "undefined" ? modalNode : createPortal(modalNode, document.body);
}
