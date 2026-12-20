import {
  Activity,
  AlertTriangle,
  BarChart3,
  BookOpen,
  Boxes,
  Clock,
  FlaskConical,
  GitBranch,
  LayoutDashboard,
  Moon,
  Network,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Sun,
  Webhook,
  Workflow,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";

interface NavItem {
  label: string;
  to: string;
  icon: typeof LayoutDashboard;
  phase?: string;
}

const NAV_GROUPS: Array<{ heading: string; items: NavItem[] }> = [
  {
    heading: "Operations",
    items: [
      { label: "Command Centre", to: "/", icon: LayoutDashboard },
      { label: "Business Processes", to: "/processes", icon: Workflow },
      { label: "Service CMDB", to: "/cmdb", icon: Boxes },
      { label: "Observability", to: "/planned/observability", icon: Activity, phase: "P2" },
    ],
  },
  {
    heading: "Incident Lifecycle",
    items: [
      { label: "Alerts", to: "/planned/alerts", icon: AlertTriangle, phase: "P4" },
      { label: "Incidents", to: "/planned/incidents", icon: ShieldAlert, phase: "P5" },
      { label: "Problems", to: "/planned/problems", icon: RefreshCw, phase: "P5" },
      { label: "Changes & Releases", to: "/planned/changes", icon: GitBranch, phase: "P5" },
    ],
  },
  {
    heading: "Platform & Governance",
    items: [
      { label: "Jobs & Automation", to: "/planned/jobs", icon: Clock, phase: "P5" },
      { label: "Integrations", to: "/planned/integrations", icon: Webhook, phase: "P5" },
      { label: "Runbooks & KB", to: "/planned/runbooks", icon: BookOpen, phase: "P5" },
      { label: "Scenario Lab", to: "/planned/scenario-lab", icon: FlaskConical, phase: "P3" },
      { label: "Analytics", to: "/planned/analytics", icon: BarChart3, phase: "P8" },
      { label: "PulseQL AI", to: "/planned/pulseql", icon: Sparkles, phase: "P7" },
      { label: "Audit Log", to: "/audit", icon: ShieldCheck },
    ],
  },
];

export function AppShell({ children }: { children: ReactNode }) {
  const [dark, setDark] = useState<boolean>(() => {
    if (typeof window === "undefined") return true;
    const saved = window.localStorage.getItem("pt-theme");
    return saved ? saved === "dark" : true;
  });

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    window.localStorage.setItem("pt-theme", dark ? "dark" : "light");
  }, [dark]);

  return (
    <div className="flex min-h-screen">
      <aside
        className="flex w-60 shrink-0 flex-col border-r"
        style={{
          backgroundColor: "var(--pt-sidebar)",
          borderColor: "var(--pt-border)",
          color: "var(--pt-sidebar-text)",
        }}
      >
        <div className="flex items-center gap-2.5 border-b border-slate-800 px-4 py-3.5">
          <div className="flex h-7 w-7 items-center justify-center rounded bg-sky-600 text-white">
            <Network size={16} />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight text-white">PulseTrace</div>
            <div className="text-[10px] tracking-wider text-slate-400 uppercase">Enterprise Ops</div>
          </div>
        </div>

        <nav className="flex-1 space-y-5 overflow-y-auto px-2.5 py-4">
          {NAV_GROUPS.map((group) => (
            <div key={group.heading}>
              <div className="mb-1.5 px-2.5 text-[10px] font-semibold tracking-wider text-slate-500 uppercase">
                {group.heading}
              </div>
              <div className="space-y-0.5">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      end={item.to === "/"}
                      className="flex items-center justify-between rounded px-2.5 py-1.5 text-xs font-medium transition-colors"
                      style={({ isActive }) => ({
                        backgroundColor: isActive ? "var(--pt-sidebar-active)" : "transparent",
                        color: isActive ? "#ffffff" : "var(--pt-sidebar-text)",
                      })}
                    >
                      <span className="flex items-center gap-2">
                        <Icon size={14} />
                        {item.label}
                      </span>
                      {item.phase ? (
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[9px] font-semibold text-slate-400">
                          {item.phase}
                        </span>
                      ) : null}
                    </NavLink>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        <div className="border-t border-slate-800 px-3 py-3 text-[11px] text-slate-400">
          <div className="font-medium text-slate-200">Northstar Industrial Group</div>
          <div className="mt-0.5">Synthetic Sandbox · v0.1.0</div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header
          className="flex h-12 items-center justify-between border-b px-5"
          style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
        >
          <div className="flex items-center gap-2 text-xs" style={{ color: "var(--pt-text-muted)" }}>
            <span className="font-semibold" style={{ color: "var(--pt-text)" }}>
              Northstar Industrial Group
            </span>
            <span>/</span>
            <span>Environment: local-sandbox</span>
          </div>
          <button
            type="button"
            onClick={() => setDark((prev) => !prev)}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded border px-2.5 py-1 text-xs font-medium"
            style={{ borderColor: "var(--pt-border)", color: "var(--pt-text)" }}
            aria-label="Toggle color theme"
          >
            {dark ? <Sun size={13} /> : <Moon size={13} />}
            {dark ? "Light" : "Dark"}
          </button>
        </header>

        <main className="mx-auto w-full max-w-[1400px] flex-1 space-y-5 p-5">{children}</main>
      </div>
    </div>
  );
}
