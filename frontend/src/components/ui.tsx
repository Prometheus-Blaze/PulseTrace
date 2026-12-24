import { Eye, EyeOff } from "lucide-react";
import { useState, type InputHTMLAttributes, type ReactNode } from "react";

/**
 * Clean flat semantic status badge matching the preferred 2b0716f visual style.
 * Operational state is always conveyed through explicit text + color contrast (never color alone).
 */
export function StatusBadge({ status }: { status: string }) {
  const upper = status.toUpperCase();
  let style = { backgroundColor: "var(--pt-accent-soft)", color: "var(--pt-accent)" };

  if (
    [
      "OK",
      "OPERATIONAL",
      "COMPLETED",
      "SUCCEEDED",
      "LIVE",
      "RECONCILED",
      "DELIVERED",
      "RECOVERED_DELIVERED",
      "RESOLVED",
      "CLOSED",
      "PASS",
      "DEPLOYED",
      "EXECUTED",
      "APPROVED",
      "HEALTHY",
      "LOW",
    ].includes(upper)
  ) {
    style = { backgroundColor: "var(--pt-ok-bg)", color: "var(--pt-ok)" };
  } else if (
    [
      "IN_PROGRESS",
      "COMPENSATED",
      "HIGH",
      "MEDIUM",
      "WARNING",
      "WARN",
      "DEGRADED",
      "PARTIAL",
      "PENDING",
      "PENDING_APPROVAL",
      "PENDINGAPPROVAL",
      "PAUSED",
      "REQUESTED",
      "ACKNOWLEDGED",
      "TRIAGED",
      "ASSIGNED",
      "INVESTIGATING",
      "MITIGATING",
      "MONITORING",
      "KNOWNERROR",
      "KNOWN_ERROR",
      "RUNNING",
      "EXPIRED",
    ].includes(upper)
  ) {
    style = { backgroundColor: "var(--pt-warn-bg)", color: "var(--pt-warn)" };
  } else if (
    [
      "FAILED",
      "ERROR",
      "CRITICAL",
      "DECLINED",
      "DEAD_LETTERED",
      "BLOCKED",
      "BLOCKED_VARIANCE",
      "MATERIAL_SHORTAGE",
      "OPEN",
      "NEW",
      "STOPPED",
      "ROLLEDBACK",
      "ROLLED_BACK",
      "REJECTED",
      "ACTIVE",
      "FAULT_ACTIVE",
    ].includes(upper)
  ) {
    style = { backgroundColor: "var(--pt-err-bg)", color: "var(--pt-err)" };
  } else if (
    ["PLANNED", "DEACTIVATED", "DOCUMENTED_ONLY", "OPTIONAL", "INACTIVE", "DOCUMENTED"].includes(
      upper
    )
  ) {
    style = { backgroundColor: "var(--pt-neutral-bg)", color: "var(--pt-neutral)" };
  } else if (upper === "COMPOUND") {
    style = { backgroundColor: "var(--pt-compound-bg)", color: "var(--pt-compound)" };
  }

  return (
    <span
      className="inline-flex shrink-0 items-center rounded px-2.5 py-1 text-[0.7rem] font-semibold tracking-wide uppercase whitespace-nowrap"
      style={style}
    >
      {status}
    </span>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-3">
      <div className="min-w-0">
        <h1 className="pt-h1">{title}</h1>
        {subtitle ? <p className="pt-subtitle mt-0.5">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export function Panel({
  title,
  subtitle,
  actions,
  children,
  className = "",
  noPadding = false,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  noPadding?: boolean;
}) {
  return (
    <section className={`pt-card flex min-w-0 flex-col ${className}`}>
      <div
        className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3"
        style={{ borderColor: "var(--pt-border)" }}
      >
        <div className="min-w-0">
          <h2 className="pt-h2">{title}</h2>
          {subtitle ? (
            <p className="mt-0.5 text-[0.78rem] leading-snug" style={{ color: "var(--pt-text-muted)" }}>
              {subtitle}
            </p>
          ) : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      <div className={noPadding ? "min-w-0" : "min-w-0 p-5"}>{children}</div>
    </section>
  );
}

export function KpiCard({
  label,
  value,
  hint,
  tone = "neutral",
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  tone?: "neutral" | "ok" | "warn" | "err" | "accent";
}) {
  const valueColor =
    tone === "err"
      ? "var(--pt-err)"
      : tone === "ok"
        ? "var(--pt-ok)"
        : tone === "warn"
          ? "var(--pt-warn)"
          : tone === "accent"
            ? "var(--pt-accent)"
            : "var(--pt-text)";
  return (
    <div className="pt-card min-w-0 px-4 py-3">
      <div
        className="truncate text-[0.72rem] font-medium tracking-wide uppercase"
        style={{ color: "var(--pt-text-muted)" }}
      >
        {label}
      </div>
      <div
        className="mt-1 truncate font-mono text-[1.2rem] font-semibold leading-tight tabular-nums"
        style={{ color: valueColor }}
      >
        {value}
      </div>
      {hint ? (
        <div className="mt-0.5 truncate text-[0.72rem]" style={{ color: "var(--pt-text-muted)" }}>
          {hint}
        </div>
      ) : null}
    </div>
  );
}

export function ErrorBanner({
  message,
  title = "Backend unavailable or returned an error:",
}: {
  message: string;
  title?: string;
}) {
  return (
    <div
      role="alert"
      className="rounded-md border px-4 py-3 text-[0.875rem]"
      style={{
        backgroundColor: "var(--pt-err-bg)",
        borderColor: "var(--pt-err)",
        color: "var(--pt-err)",
      }}
    >
      <strong>{title}</strong> {message}
    </div>
  );
}

export function PasswordInput({
  className = "",
  ...props
}: Omit<InputHTMLAttributes<HTMLInputElement>, "type">) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="relative w-full">
      <input
        {...props}
        type={visible ? "text" : "password"}
        className={`pt-input pr-10 ${className}`.trim()}
      />
      <button
        type="button"
        onClick={() => setVisible((prev) => !prev)}
        aria-label={visible ? "Hide password" : "Show password"}
        aria-pressed={visible}
        title={visible ? "Hide password" : "Show password"}
        className="absolute inset-y-0 right-0 flex w-9 cursor-pointer items-center justify-center rounded-r transition-colors focus:outline-none focus-visible:ring-2"
        style={{ color: "var(--pt-text-muted)" }}
      >
        {visible ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
      </button>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div
      role="status"
      className="flex flex-col items-center justify-center gap-1.5 rounded border border-dashed px-4 py-7 text-center"
      style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}
    >
      <div className="text-[0.9rem] font-semibold" style={{ color: "var(--pt-text-secondary)" }}>
        {title}
      </div>
      {description ? <p className="max-w-md text-[0.8rem]">{description}</p> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  );
}

export function LoadingRows({ rows = 4 }: { rows?: number }) {
  return (
    <div role="status" aria-busy="true" aria-label="Loading records" className="space-y-2 py-2">
      {Array.from({ length: rows }).map((_, idx) => (
        <div
          key={idx}
          className="h-9 animate-pulse rounded"
          style={{ backgroundColor: "var(--pt-surface-muted)" }}
        />
      ))}
    </div>
  );
}

export function formatMoney(cents: number, currency = "USD"): string {
  return new Intl.NumberFormat("en-US", { style: "currency", currency }).format(cents / 100);
}

export function formatTime(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString();
}
