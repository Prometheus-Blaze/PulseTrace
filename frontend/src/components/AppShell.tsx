import {
  Activity,
  BarChart3,
  BookOpen,
  Boxes,
  Clock,
  Cpu,
  FlaskConical,
  GitPullRequest,
  LayoutDashboard,
  LogOut,
  Map,
  Moon,
  Network,
  ShieldAlert,
  ShieldCheck,
  Sun,
  Users,
  Webhook,
  Workflow,
  Wrench,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { useAuth } from "../lib/auth";

interface NavItem {
  label: string;
  to: string;
  icon: typeof LayoutDashboard;
  requiresPerm?: string;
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
    heading: "Incident & ITSM",
    items: [
      { label: "Incidents & Alerts", to: "/incidents", icon: ShieldAlert },
      { label: "Problem Records", to: "/problems", icon: Wrench },
      { label: "Change Management", to: "/changes", icon: GitPullRequest },
      { label: "Runbooks & SOPs", to: "/runbooks", icon: BookOpen },
    ],
  },
  {
    heading: "Intelligence & Analytics",
    items: [
      { label: "PulseQL AI", to: "/pulseql", icon: Cpu },
      { label: "Analytics & SLOs", to: "/analytics", icon: BarChart3 },
    ],
  },
  {
    heading: "Platform & Governance",
    items: [
      { label: "Jobs & Automation", to: "/jobs", icon: Clock },
      { label: "Integrations", to: "/integrations", icon: Webhook },
      { label: "Audit Log", to: "/audit", icon: ShieldCheck },
      { label: "Users & RBAC", to: "/users", icon: Users, requiresPerm: "users:manage" },
      { label: "Env & Roadmap", to: "/roadmap", icon: Map },
    ],
  },
];

export function AppShell({ children }: { children: ReactNode }) {
  const { user, signOut, hasPermission } = useAuth();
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
          {NAV_GROUPS.map((group) => {
            const visibleItems = group.items.filter(
              (item) => !item.requiresPerm || hasPermission(item.requiresPerm)
            );
            if (visibleItems.length === 0) return null;
            return (
              <div key={group.heading}>
                <div className="mb-2 px-2.5 text-xs font-semibold tracking-wider text-slate-400 uppercase">
                  {group.heading}
                </div>
                <div className="space-y-1">
                  {visibleItems.map((item) => {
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
                          <Icon size={18} />
                          {item.label}
                        </span>
                      </NavLink>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </nav>

        <div className="border-t border-slate-800 px-4 py-3 text-sm text-slate-300">
          <div className="font-semibold text-slate-100">Northstar Industrial Group</div>
          <div className="mt-0.5 text-xs text-slate-400">Synthetic Sandbox · Phase 3</div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header
          className="flex h-16 items-center justify-between gap-4 border-b px-6"
          style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
        >
          <div
            className="flex items-center gap-2 whitespace-nowrap text-base"
            style={{ color: "var(--pt-text-muted)" }}
          >
            <span className="font-semibold" style={{ color: "var(--pt-text)" }}>
              Northstar Industrial Group
            </span>
            <span>/</span>
            <span>Environment: local-sandbox</span>
          </div>

          <div className="flex shrink-0 items-center gap-3 whitespace-nowrap">
            {user ? (
              <NavLink
                to="/users"
                className="flex items-center gap-2 rounded border px-3 py-1 text-sm hover:border-sky-500"
                style={{ borderColor: "var(--pt-border)" }}
                title="Manage session, password rotation & RBAC"
              >
                <span className="font-mono font-semibold">{user.email_synthetic}</span>
                <span className="rounded bg-sky-500/15 px-2 py-0.5 text-xs font-semibold text-sky-400">
                  {user.role}
                </span>
              </NavLink>
            ) : null}

            <button
              type="button"
              onClick={() => setDark((prev) => !prev)}
              className="inline-flex cursor-pointer items-center gap-2 rounded border px-3 py-1.5 text-sm font-semibold whitespace-nowrap"
              style={{ borderColor: "var(--pt-border)", color: "var(--pt-text)" }}
              aria-label="Toggle color theme"
            >
              {dark ? <Sun size={16} /> : <Moon size={16} />}
              {dark ? "Light" : "Dark"}
            </button>

            {user ? (
              <button
                type="button"
                onClick={() => void signOut()}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded border px-3 py-1.5 text-sm font-semibold whitespace-nowrap hover:bg-rose-500/10"
                style={{ borderColor: "var(--pt-border)", color: "var(--pt-text)" }}
                aria-label="Sign out"
              >
                <LogOut size={16} />
                Sign Out
              </button>
            ) : null}
          </div>
        </header>

        <main className="w-full flex-1 space-y-6 p-6">{children}</main>
      </div>
    </div>
  );
}
