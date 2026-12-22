import { AlertTriangle, X } from "lucide-react";
import { useEffect, useRef } from "react";

export function ConfirmDialog({
  open,
  title,
  description,
  scopeNote,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  variant = "danger",
  busy = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  description: string;
  scopeNote?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  variant?: "danger" | "warn" | "primary";
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    cancelRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onCancel]);

  if (!open) return null;

  const btnClass =
    variant === "danger"
      ? "pt-btn pt-btn-danger"
      : variant === "warn"
        ? "pt-btn pt-btn-warn"
        : "pt-btn pt-btn-primary";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/65 p-4 backdrop-blur-[2px]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget && !busy) onCancel();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="pt-confirm-title"
        className="w-full max-w-md rounded-md border p-5"
        style={{
          backgroundColor: "var(--pt-surface-elevated)",
          borderColor: "var(--pt-border-strong)",
          boxShadow: "var(--pt-shadow-md)",
        }}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-2.5">
            <AlertTriangle
              size={20}
              className="mt-0.5 shrink-0"
              style={{ color: variant === "danger" ? "var(--pt-err)" : "var(--pt-warn)" }}
              aria-hidden="true"
            />
            <div>
              <h3 id="pt-confirm-title" className="text-[16px] font-bold">
                {title}
              </h3>
              <p className="mt-1 text-[13.5px]" style={{ color: "var(--pt-text-secondary)" }}>
                {description}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            aria-label="Close confirmation dialog"
            className="rounded p-1 hover:bg-slate-500/15"
          >
            <X size={16} />
          </button>
        </div>

        {scopeNote ? (
          <div
            className="mt-3 rounded border px-3 py-2 font-mono text-[12px]"
            style={{
              backgroundColor: "var(--pt-surface-muted)",
              borderColor: "var(--pt-border)",
              color: "var(--pt-text-muted)",
            }}
          >
            Scope: {scopeNote}
          </div>
        ) : null}

        <div className="mt-4 flex flex-wrap justify-end gap-2">
          <button
            ref={cancelRef}
            type="button"
            onClick={onCancel}
            disabled={busy}
            className="pt-btn pt-btn-secondary"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className={btnClass}
          >
            {busy ? "Processing..." : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
