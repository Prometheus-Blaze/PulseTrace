import type { ReactNode } from "react";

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
    ].includes(upper)
  ) {
    style = { backgroundColor: "var(--pt-ok-bg)", color: "var(--pt-ok)" };
  } else if (
    ["IN_PROGRESS", "COMPENSATED", "HIGH", "WARNING", "DEGRADED", "PARTIAL", "PENDING"].includes(
      upper
    )
  ) {
    style = { backgroundColor: "var(--pt-warn-bg)", color: "var(--pt-warn)" };
  } else if (
    [
      "FAILED",
      "ERROR",
      "CRITICAL",
      "DECLINED",
      "DEAD_LETTERED",
      "BLOCKED_VARIANCE",
      "MATERIAL_SHORTAGE",
    ].includes(upper)
  ) {
    style = { backgroundColor: "var(--pt-err-bg)", color: "var(--pt-err)" };
  }
  return (
    <span
      className="inline-flex items-center rounded px-2 py-0.5 text-[11px] font-semibold tracking-wide uppercase"
      style={style}
    >
      {status}
    </span>
  );
}

export function Panel({
  title,
  subtitle,
  actions,
  children,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section
      className="rounded-md border"
      style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
    >
      <div
        className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3"
        style={{ borderColor: "var(--pt-border)" }}
      >
        <div>
          <h2 className="text-sm font-semibold tracking-tight">{title}</h2>
          {subtitle ? (
            <p className="text-xs" style={{ color: "var(--pt-text-muted)" }}>
              {subtitle}
            </p>
          ) : null}
        </div>
        {actions}
      </div>
      <div className="p-4">{children}</div>
    </section>
  );
}

export function ErrorBanner({ message }: { message: string }) {
  return (
    <div
      className="rounded-md border px-4 py-3 text-xs"
      style={{
        backgroundColor: "var(--pt-err-bg)",
        borderColor: "var(--pt-err)",
        color: "var(--pt-err)",
      }}
    >
      <strong>Backend unavailable or returned an error:</strong> {message}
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
