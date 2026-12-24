import {
  Activity,
  BarChart3,
  BookOpen,
  Boxes,
  Clock,
  Compass,
  Cpu,
  FlaskConical,
  GitPullRequest,
  HeartPulse,
  LayoutDashboard,
  LogOut,
  Map,
  Menu,
  Moon,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  ShieldAlert,
  ShieldCheck,
  Sun,
  Users,
  Webhook,
  Workflow,
  Wrench,
  X,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useAuth } from "../lib/auth";

interface NavItem {
  label: string;
  to: string;
  icon: typeof LayoutDashboard;
  requiresPerm?: string;
}

const NAV_GROUPS: Array<{ heading: string; items: NavItem[] }> = [
  {
    heading: "Start Here",
    items: [{ label: "Tour & Guide", to: "/guide", icon: Compass }],
  },
  {
    heading: "Main Workspace",
    items: [
      { label: "Command Centre", to: "/", icon: LayoutDashboard },
      { label: "Simulation Lab", to: "/simulation-lab", icon: FlaskConical },
      { label: "Observability", to: "/observability", icon: Activity },
      { label: "Live Topology", to: "/cmdb", icon: Boxes },
      { label: "Business Processes", to: "/processes", icon: Workflow },
    ],
  },
  {
    heading: "Fixing Things",
    items: [
      { label: "Incidents & Alerts", to: "/incidents", icon: ShieldAlert },
      { label: "Problem Records", to: "/problems", icon: Wrench },
      { label: "Change Management", to: "/changes", icon: GitPullRequest },
      { label: "Runbooks & SOPs", to: "/runbooks", icon: BookOpen },
    ],
  },
  {
    heading: "Ask & Measure",
    items: [
      { label: "PulseQL AI", to: "/pulseql", icon: Cpu },
      { label: "Analytics & SLOs", to: "/analytics", icon: BarChart3 },
    ],
  },
  {
    heading: "Under the Hood",
    items: [
      { label: "Platform Health", to: "/platform-health", icon: HeartPulse },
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
  const location = useLocation();
  const [dark, setDark] = useState<boolean>(() => {
    if (typeof window === "undefined") return true;
    const saved = window.localStorage.getItem("pt-theme");
    return saved ? saved === "dark" : true;
  });
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    return window.localStorage.getItem("pt-sidebar-collapsed") === "true";
  });
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    window.localStorage.setItem("pt-theme", dark ? "dark" : "light");
  }, [dark]);

  useEffect(() => {
    window.localStorage.setItem("pt-sidebar-collapsed", String(collapsed));
  }, [collapsed]);

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mobileOpen]);

  const renderSidebarContent = (isCompact: boolean, isMobileDrawer: boolean) => (
    <div className="flex h-full flex-col">
      <div
        className={`flex items-center border-b px-4 py-4 ${
          isCompact ? "justify-center" : "justify-between gap-2.5"
        }`}
        style={{ borderColor: "var(--pt-sidebar-border)" }}
      >
        <NavLink to="/" className="flex min-w-0 items-center gap-3" title="PulseTrace Command Centre">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded bg-sky-600 text-white">
            <Network size={20} aria-hidden="true" />
          </div>
          {!isCompact ? (
            <div className="min-w-0">
              <div className="truncate text-[1rem] font-bold tracking-tight text-white">
                PulseTrace
              </div>
              <div className="truncate text-[0.65rem] font-medium tracking-wider text-slate-300 uppercase">
                Enterprise Ops
              </div>
            </div>
          ) : null}
        </NavLink>

        {isMobileDrawer ? (
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation menu"
            className="rounded p-1 text-slate-300 hover:bg-slate-800 hover:text-white"
          >
            <X size={18} />
          </button>
        ) : !isCompact ? (
          <button
            type="button"
            onClick={() => setCollapsed(true)}
            aria-label="Collapse navigation sidebar"
            title="Collapse sidebar"
            className="hidden rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white lg:inline-flex"
          >
            <PanelLeftClose size={16} />
          </button>
        ) : null}
      </div>

      {isCompact && !isMobileDrawer ? (
        <div
          className="hidden justify-center border-b py-2 lg:flex"
          style={{ borderColor: "var(--pt-sidebar-border)" }}
        >
          <button
            type="button"
            onClick={() => setCollapsed(false)}
            aria-label="Expand navigation sidebar"
            title="Expand sidebar"
            className="rounded p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <PanelLeftOpen size={16} />
          </button>
        </div>
      ) : null}

      <nav aria-label="Primary navigation" className="pt-scroll-y flex-1 space-y-5 px-3 py-4">
        {NAV_GROUPS.map((group) => {
          const visibleItems = group.items.filter(
            (item) => !item.requiresPerm || hasPermission(item.requiresPerm)
          );
          if (visibleItems.length === 0) return null;
          return (
            <div key={group.heading}>
              {!isCompact ? (
                <div className="mb-2 px-2.5 text-[0.65rem] font-semibold tracking-wider text-slate-400 uppercase">
                  {group.heading}
                </div>
              ) : (
                <div
                  className="mx-2 mb-2 border-t"
                  style={{ borderColor: "var(--pt-sidebar-border)" }}
                />
              )}
              <div className="space-y-1">
                {visibleItems.map((item) => {
                  const Icon = item.icon;
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      end={item.to === "/"}
                      title={isCompact ? item.label : undefined}
                      className={`flex items-center rounded px-3 py-2 text-[0.875rem] font-medium transition-colors ${
                        isCompact ? "justify-center" : "gap-2.5"
                      }`}
                      style={({ isActive }) => ({
                        backgroundColor: isActive ? "var(--pt-sidebar-active)" : "transparent",
                        color: isActive ? "#ffffff" : "var(--pt-sidebar-text)",
                      })}
                    >
                      <Icon size={17} className="shrink-0" aria-hidden="true" />
                      {!isCompact ? <span className="truncate">{item.label}</span> : null}
                    </NavLink>
                  );
                })}
              </div>
            </div>
          );
        })}
      </nav>

      <div
        className={`shrink-0 border-t px-4 py-3 text-[0.75rem] text-slate-300 ${
          isCompact ? "text-center" : ""
        }`}
        style={{ borderColor: "var(--pt-sidebar-border)" }}
      >
        {!isCompact ? (
          <>
            <div className="truncate font-semibold text-slate-100">Northstar Industrial Group</div>
            <div className="mt-0.5 truncate text-[0.68rem] text-slate-400">
              Synthetic Sandbox · v1.0.0
            </div>
          </>
        ) : (
          <div className="font-mono text-[0.68rem] font-bold text-slate-300">NS</div>
        )}
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen w-full overflow-x-clip">
      <aside
        className={`sticky top-0 hidden h-screen shrink-0 border-r transition-[width] duration-150 lg:flex lg:flex-col ${
          collapsed ? "w-[4rem]" : "w-[14.5rem]"
        }`}
        style={{
          backgroundColor: "var(--pt-sidebar)",
          borderColor: "var(--pt-border)",
          color: "var(--pt-sidebar-text)",
        }}
      >
        {renderSidebarContent(collapsed, false)}
      </aside>

      {mobileOpen ? (
        <div
          className="fixed inset-0 z-40 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Mobile navigation menu"
        >
          <div
            className="fixed inset-0 bg-slate-950/65 backdrop-blur-[1px]"
            onClick={() => setMobileOpen(false)}
          />
          <aside
            className="relative z-10 flex h-full w-64 max-w-[85vw] flex-col border-r"
            style={{
              backgroundColor: "var(--pt-sidebar)",
              borderColor: "var(--pt-border)",
              color: "var(--pt-sidebar-text)",
              boxShadow: "var(--pt-shadow-md)",
            }}
          >
            {renderSidebarContent(false, true)}
          </aside>
        </div>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col">
        <header
          className="sticky top-0 z-30 flex min-h-[3.5rem] flex-wrap items-center justify-between gap-3 border-b px-6 py-2"
          style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
        >
          <div className="flex min-w-0 items-center gap-2.5 text-[0.875rem]">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="pt-btn pt-btn-secondary pt-btn-sm lg:hidden"
            >
              <Menu size={16} />
            </button>
            <div className="flex min-w-0 items-center gap-2 truncate" style={{ color: "var(--pt-text-muted)" }}>
              <span className="truncate font-semibold" style={{ color: "var(--pt-text)" }}>
                Northstar Industrial Group
              </span>
              <span className="hidden sm:inline">/</span>
              <span className="hidden truncate sm:inline">Environment: local-sandbox</span>
            </div>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-2.5">
            {user ? (
              <NavLink
                to="/users"
                className="inline-flex max-w-[20rem] items-center gap-2 rounded border px-3 py-1 text-[0.78rem] hover:border-sky-500"
                style={{ borderColor: "var(--pt-border)" }}
                title="Manage session, password rotation & RBAC"
              >
                <span className="truncate font-mono font-semibold">{user.email_synthetic}</span>
                <span className="hidden shrink-0 rounded bg-sky-500/15 px-2 py-0.5 text-[0.68rem] font-semibold text-sky-400 sm:inline">
                  {user.role}
                </span>
              </NavLink>
            ) : null}

            <button
              type="button"
              onClick={() => setDark((prev) => !prev)}
              className="pt-btn pt-btn-secondary pt-btn-sm"
              aria-label="Toggle color theme"
            >
              {dark ? <Sun size={15} /> : <Moon size={15} />}
              <span className="hidden sm:inline">{dark ? "Light" : "Dark"}</span>
            </button>

            {user ? (
              <button
                type="button"
                onClick={() => void signOut()}
                className="pt-btn pt-btn-secondary pt-btn-sm"
                aria-label="Sign out"
              >
                <LogOut size={15} />
                <span className="hidden sm:inline">Sign Out</span>
              </button>
            ) : null}
          </div>
        </header>

        <main className="w-full min-w-0 flex-1 space-y-6 p-6">{children}</main>
      </div>
    </div>
  );
}
