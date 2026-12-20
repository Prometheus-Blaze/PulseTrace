import {
  Activity,
  Boxes,
  Clock,
  FlaskConical,
  LayoutDashboard,
  Map,
  Moon,
  Network,
  ShieldAlert,
  ShieldCheck,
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
      { label: "Simulation Lab", to: "/simulation-lab", icon: FlaskConical },
      { label: "Observability", to: "/observability", icon: Activity },
      { label: "Live Topology", to: "/cmdb", icon: Boxes },
      { label: "Business Processes", to: "/processes", icon: Workflow },
    ],
  },
  {
    heading: "Incident Lifecycle",
    items: [{ label: "Incidents & Alerts", to: "/incidents", icon: ShieldAlert }],
  },
  {
    heading: "Platform & Governance",
    items: [
      { label: "Jobs & Automation", to: "/jobs", icon: Clock },
      { label: "Integrations", to: "/integrations", icon: Webhook },
      { label: "Audit Log", to: "/audit", icon: ShieldCheck },
      { label: "Roadmap", to: "/roadmap", icon: Map },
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
        className="flex w-64 shrink-0 flex-col border-r"
        style={{
          backgroundColor: "var(--pt-sidebar)",
          borderColor: "var(--pt-border)",
          color: "var(--pt-sidebar-text)",
        }}
      >
        <div className="flex items-center gap-3 border-b border-slate-800 px-4 py-4">
          <div className="flex h-9 w-9 items-center justify-center rounded bg-sky-600 text-white">
            <Network size={22} />
          </div>
          <div>
            <div className="text-lg font-bold tracking-tight text-white">PulseTrace</div>
            <div className="text-xs font-medium tracking-wider text-slate-300 uppercase">Enterprise Ops</div>
          </div>
        </div>

        <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4">
          {NAV_GROUPS.map((group) => (
            <div key={group.heading}>
              <div className="mb-2 px-2.5 text-xs font-semibold tracking-wider text-slate-400 uppercase">
                {group.heading}
              </div>
              <div className="space-y-1">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      end={item.to === "/"}
                      className="flex items-center justify-between rounded px-3 py-2 text-base font-medium transition-colors"
                      style={({ isActive }) => ({
                        backgroundColor: isActive ? "var(--pt-sidebar-active)" : "transparent",
                        color: isActive ? "#ffffff" : "var(--pt-sidebar-text)",
                      })}
                    >
                      <span className="flex items-center gap-2.5">
                        <Icon size={20} />
                        {item.label}
                      </span>
                      {item.phase ? (
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-xs font-semibold text-slate-300">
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

        <div className="border-t border-slate-800 px-4 py-3 text-sm text-slate-300">
          <div className="font-semibold text-slate-100">Northstar Industrial Group</div>
          <div className="mt-0.5 text-xs text-slate-400">Synthetic Sandbox · v0.1.0</div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header
          className="flex h-16 items-center justify-between border-b px-6"
          style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
        >
          <div className="flex items-center gap-2 text-base" style={{ color: "var(--pt-text-muted)" }}>
            <span className="font-semibold" style={{ color: "var(--pt-text)" }}>
              Northstar Industrial Group
            </span>
            <span>/</span>
            <span>Environment: local-sandbox</span>
          </div>
          <button
            type="button"
            onClick={() => setDark((prev) => !prev)}
            className="inline-flex cursor-pointer items-center gap-2 rounded border px-3.5 py-1.5 text-sm font-semibold"
            style={{ borderColor: "var(--pt-border)", color: "var(--pt-text)" }}
            aria-label="Toggle color theme"
          >
            {dark ? <Sun size={18} /> : <Moon size={18} />}
            {dark ? "Light" : "Dark"}
          </button>
        </header>

        <main className="w-full flex-1 space-y-6 p-6">{children}</main>
      </div>
    </div>
  );
}
