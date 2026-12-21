import { useEffect } from "react";

import { useAnimatedPresence, usePreservedValue } from "../hooks/useAnimatedPresence";

export interface ToastMessage {
  id: number;
  tone: "info" | "error";
  text: string;
}

export interface ToastProps {
  toast: ToastMessage | null;
  onDismiss: () => void;
}

export function Toast({ toast: toastProp, onDismiss }: ToastProps) {
  const { rendered, closing } = useAnimatedPresence(Boolean(toastProp), 115);
  const activeToast = usePreservedValue(toastProp, rendered);

  useEffect(() => {
    if (!toastProp) {
      return;
    }
    const timer = window.setTimeout(onDismiss, toastProp.tone === "error" ? 6000 : 3500);
    return () => window.clearTimeout(timer);
  }, [toastProp, onDismiss]);

  if (!rendered || !activeToast) {
    return null;
  }

  const toast = activeToast;
  const isError = toast.tone === "error";

  return (
    <div
      key={toast.id}
      role={isError ? "alert" : "status"}
      aria-live={isError ? "assertive" : "polite"}
      className={`fixed bottom-20 md:bottom-gutter-lg right-gutter-md md:right-gutter-lg z-50 max-w-md rounded-md px-gutter-md py-gutter-sm border shadow-lg flex items-center gap-gutter-sm ${
        closing ? "animate-toast-out pointer-events-none" : "animate-toast-in"
      } ${
        isError
          ? "bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container border-light-error dark:border-dark-error"
          : "bg-light-inverse-surface dark:bg-dark-inverse-surface text-light-inverse-on-surface dark:text-dark-inverse-on-surface border-light-outline-variant dark:border-dark-outline-variant"
      }`}
    >
      <span aria-hidden="true" className="material-symbols-outlined text-[18px] shrink-0">
        {isError ? "error" : "check_circle"}
      </span>
      <span className="font-body text-body-md flex-1">{toast.text}</span>
      <button
        type="button"
        onClick={onDismiss}
        aria-label="Dismiss notification"
        className="inline-flex items-center justify-center rounded-full p-1 hover:opacity-80 transition-opacity"
      >
        <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
          close
        </span>
      </button>
    </div>
  );
}
