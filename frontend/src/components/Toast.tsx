import { CheckCircle2, Info, X, XCircle } from "lucide-react";
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

interface ToastItem {
  id: number;
  tone: "ok" | "err" | "info";
  message: string;
}

interface ToastContextValue {
  notify: (message: string, tone?: "ok" | "err" | "info") => void;
}

const ToastContext = createContext<ToastContextValue>({
  notify: () => undefined,
});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);

  const dismiss = useCallback((id: number) => {
    setItems((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const notify = useCallback(
    (message: string, tone: "ok" | "err" | "info" = "ok") => {
      const id = Date.now() + Math.floor(Math.random() * 1000);
      setItems((prev) => [...prev.slice(-3), { id, tone, message }]);
      window.setTimeout(() => dismiss(id), 4500);
    },
    [dismiss]
  );

  return (
    <ToastContext.Provider value={{ notify }}>
      {children}
      <div
        aria-live="polite"
        aria-atomic="false"
        className="pointer-events-none fixed right-4 bottom-4 z-50 flex w-full max-w-sm flex-col gap-2"
      >
        {items.map((item) => {
          const styles =
            item.tone === "ok"
              ? {
                  bg: "var(--pt-ok-bg)",
                  fg: "var(--pt-ok)",
                  border: "var(--pt-ok-border)",
                  Icon: CheckCircle2,
                }
              : item.tone === "err"
                ? {
                    bg: "var(--pt-err-bg)",
                    fg: "var(--pt-err)",
                    border: "var(--pt-err-border)",
                    Icon: XCircle,
                  }
                : {
                    bg: "var(--pt-info-bg)",
                    fg: "var(--pt-info)",
                    border: "var(--pt-info-border)",
                    Icon: Info,
                  };
          const Icon = styles.Icon;
          return (
            <div
              key={item.id}
              className="pointer-events-auto flex items-start gap-2 rounded border px-3 py-2.5 text-[13px]"
              style={{
                backgroundColor: styles.bg,
                color: styles.fg,
                borderColor: styles.border,
                boxShadow: "var(--pt-shadow-md)",
              }}
            >
              <Icon size={16} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span className="min-w-0 flex-1 font-medium">{item.message}</span>
              <button
                type="button"
                onClick={() => dismiss(item.id)}
                aria-label="Dismiss notification"
                className="shrink-0 opacity-80 hover:opacity-100"
              >
                <X size={14} />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}
