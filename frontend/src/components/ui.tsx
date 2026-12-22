import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Info,
  MinusCircle,
  XCircle,
} from "lucide-react";
import type { ReactNode } from "react";

export function StatusBadge({ status }: { status: string }) {
  const upper = status.toUpperCase();
  let bg = "var(--pt-info-bg)";
  let fg = "var(--pt-info)";
  let border = "var(--pt-info-border)";
  let Icon = Info;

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
      "ACTIVE_HEALTHY",
      "HEALTHY",
      "LOW",
    ].includes(upper)
  ) {
    bg = "var(--pt-ok-bg)";
    fg = "var(--pt-ok)";
    border = "var(--pt-ok-border)";
    Icon = CheckCircle2;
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
      "ACTIVE",
      "RUNNING",
    ].includes(upper)
  ) {
    bg = "var(--pt-warn-bg)";
    fg = "var(--pt-warn)";
    border = "var(--pt-warn-border)";
    Icon = upper === "RUNNING" || upper.startsWith("PENDING") ? Clock : AlertTriangle;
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
      "FAULT_ACTIVE",
    ].includes(upper)
  ) {
    bg = "var(--pt-err-bg)";
    fg = "var(--pt-err)";
    border = "var(--pt-err-border)";
    Icon = XCircle;
  } else if (
    ["PLANNED", "DEACTIVATED", "EXPIRED", "DOCUMENTED_ONLY", "OPTIONAL", "INACTIVE", "DOCUMENTED"].includes(
      upper
    )
  ) {
    bg = "var(--pt-neutral-bg)";
    fg = "var(--pt-neutral)";
    border = "var(--pt-neutral-border)";
    Icon = MinusCircle;
  } else if (upper === "COMPOUND") {
    bg = "var(--pt-compound-bg)";
    fg = "var(--pt-compound)";
    border = "var(--pt-compound-border)";
    Icon = AlertTriangle;
  }

  return (
    <span
      className="inline-flex shrink-0 items-center gap-1 rounded border px-2 py-0.5 text-[11.5px] font-semibold tracking-wide uppercase whitespace-nowrap"
      style={{ backgroundColor: bg, color: fg, borderColor: border }}
    >
      <Icon size={12} strokeWidth={2.3} aria-hidden="true" />
      <span>{status}</span>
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
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h1 className="pt-h1">{title}</h1>
        {subtitle ? <p className="pt-subtitle mt-1">{subtitle}</p> : null}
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
        className="flex flex-wrap items-center justify-between gap-2.5 border-b px-4 py-3"
        style={{ borderColor: "var(--pt-border)" }}
      >
        <div className="min-w-0">
          <h2 className="pt-h2">{title}</h2>
          {subtitle ? (
            <p className="mt-0.5 text-[12.5px] leading-snug" style={{ color: "var(--pt-text-muted)" }}>
              {subtitle}
            </p>
          ) : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      <div className={noPadding ? "min-w-0" : "min-w-0 p-4"}>{children}</div>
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
    <div className="pt-card min-w-0 px-3.5 py-3">
      <div
        className="truncate text-[11.5px] font-semibold tracking-wider uppercase"
        style={{ color: "var(--pt-text-muted)" }}
      >
        {label}
      </div>
      <div
        className="mt-1 truncate font-mono text-[22px] font-bold leading-tight tabular-nums"
        style={{ color: valueColor }}
      >
        {value}
      </div>
      {hint ? (
        <div className="mt-1 truncate text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {hint}
        </div>
      ) : null}
    </div>
  );
}

export function ErrorBanner({ message }: { message: string }) {
  return (
    <div
      role="alert"
      className="flex items-start gap-2.5 rounded border px-3.5 py-2.5 text-[13.5px]"
      style={{
        backgroundColor: "var(--pt-err-bg)",
        borderColor: "var(--pt-err-border)",
        color: "var(--pt-err)",
      }}
    >
      <XCircle size={17} className="mt-0.5 shrink-0" aria-hidden="true" />
      <div className="min-w-0">
        <strong>Error:</strong> {message}
      </div>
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
      className="flex flex-col items-center justify-center gap-1.5 rounded border border-dashed px-4 py-8 text-center"
      style={{ borderColor: "var(--pt-border-strong)", color: "var(--pt-text-muted)" }}
    >
      <div className="text-[14px] font-semibold" style={{ color: "var(--pt-text-secondary)" }}>
        {title}
      </div>
      {description ? <p className="max-w-md text-[13px]">{description}</p> : null}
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
