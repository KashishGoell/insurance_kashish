import { useCallback, useMemo, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { useTheme } from "../lib/theme";
import { CommandPalette, useHotkey, type Command } from "./CommandPalette";
import { Notifications } from "./Notifications";

export interface NavItem {
  to: string;
  label: string;
  icon: string;
  end?: boolean;
}

const LINES = [
  ["auto", "🚗"],
  ["home", "🏠"],
  ["health", "🩺"],
  ["life", "🛡"],
] as const;

function initials(name: string | undefined) {
  return (name ?? "?").split(/\s+/).filter(Boolean).slice(0, 2).map((s) => s[0]!.toUpperCase()).join("");
}

export function Layout({ nav, portal }: { nav: NavItem[]; portal: string }) {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [palette, setPalette] = useState(false);
  const [theme, toggleTheme] = useTheme();
  const navigate = useNavigate();
  const location = useLocation();
  const isMac = typeof navigator !== "undefined" && /Mac/i.test(navigator.platform);

  useHotkey(useCallback(() => setPalette((p) => !p), []));

  const commands = useMemo<Command[]>(() => {
    const go = nav.map<Command>((n) => ({ id: `nav-${n.to}`, label: n.label, icon: n.icon, group: "Navigate", run: () => navigate(n.to) }));
    const actions: Command[] =
      user?.role === "admin"
        ? [
            { id: "a-flagged", label: "Review flagged claims", icon: "⚑", group: "Actions", keywords: "fraud queue", run: () => navigate("/admin/claims") },
            { id: "a-product", label: "Manage products", icon: "◫", group: "Actions", keywords: "rates catalog", run: () => navigate("/admin/products") },
            { id: "a-copilot", label: "Ask the copilot", icon: "✦", group: "Actions", keywords: "ai agent chat", run: () => navigate("/admin/copilot") },
          ]
        : [
            ...LINES.map<Command>(([l, icon]) => ({
              id: `q-${l}`,
              label: `Quote ${l} insurance`,
              icon,
              group: "Actions",
              keywords: "price buy new policy",
              run: () => navigate(`/app/quote?line=${l}`),
            })),
            { id: "c-claim", label: "File a claim", icon: "✎", group: "Actions", keywords: "accident damage new", run: () => navigate("/app/claims/new") },
            { id: "c-pay", label: "Pay a bill", icon: "$", group: "Actions", keywords: "invoice billing", run: () => navigate("/app/billing") },
            { id: "c-ai", label: "Ask the assistant", icon: "✦", group: "Actions", keywords: "ai agent chat help", run: () => navigate("/app/assistant") },
          ];
    const prefs: Command[] = [
      { id: "theme", label: `Switch to ${theme === "dark" ? "light" : "dark"} mode`, icon: theme === "dark" ? "☀" : "☾", group: "Preferences", keywords: "theme appearance", run: toggleTheme },
      { id: "logout", label: "Sign out", icon: "⎋", group: "Preferences", keywords: "logout exit", run: logout },
    ];
    return [...go, ...actions, ...prefs];
  }, [nav, user?.role, navigate, theme, toggleTheme, logout]);

  return (
    <div className="shell">
      <header className="topbar">
        <button className="icon-btn menu-btn" aria-label="Toggle navigation" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          ☰
        </button>
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">◆</span>
          <span className="hide-sm">InsureCo</span> <span className="portal-tag">{portal}</span>
        </div>
        <button className="search-btn" onClick={() => setPalette(true)} aria-label="Open command palette">
          <span aria-hidden="true">⌕</span>
          <span className="label">Search or jump to…</span>
          <kbd>{isMac ? "⌘" : "Ctrl"} K</kbd>
        </button>
        <div className="topbar-user">
          <button className="icon-btn" onClick={toggleTheme} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`} title="Toggle theme">
            {theme === "dark" ? "☀" : "☾"}
          </button>
          {user && <Notifications role={user.role} />}
          <span className="avatar" title={user?.email} aria-hidden="true">{initials(user?.name)}</span>
          <span className="hide-sm" style={{ fontWeight: 600 }}>{user?.name}</span>
          <button className="btn btn-sm btn-ghost" onClick={logout}>
            Sign out
          </button>
        </div>
      </header>
      <nav className={`sidebar ${open ? "open" : ""}`} aria-label={`${portal} navigation`}>
        <div className="nav-section">Menu</div>
        {nav.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end} className="nav-link" onClick={() => setOpen(false)}>
            <span className="nav-icon" aria-hidden="true">{n.icon}</span>
            {n.label}
          </NavLink>
        ))}
        <div className="sidebar-foot">
          <strong style={{ color: "var(--text)" }}>Pro tip</strong>
          <br />
          Press <kbd>{isMac ? "⌘" : "Ctrl"} K</kbd> anywhere to jump around.
        </div>
      </nav>
      <main className="content">
        <div key={location.pathname} className="page-enter">
          <Outlet />
        </div>
      </main>
      <CommandPalette open={palette} onClose={() => setPalette(false)} commands={commands} />
    </div>
  );
}
