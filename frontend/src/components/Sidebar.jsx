import { useEffect, useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { useTheme } from "@/context/ThemeContext";
import { toast } from "sonner";
import {
  LayoutDashboard,
  ListTodo,
  TableProperties,
  ClipboardCheck,
  CalendarDays,
  FolderKanban,
  ReceiptText,
  HelpCircle,
  ScrollText,
  Settings as SettingsIcon,
  LogOut,
  LogIn,
  PanelLeftClose,
  PanelLeftOpen,
  Sun,
  Moon,
} from "lucide-react";

const NAV = [
  { to: "/workspace", label: "My Workspace", icon: ListTodo, id: "workspace" },
  { to: "/", label: "Dashboard", icon: LayoutDashboard, id: "dashboard", end: true },
  { to: "/attendance", label: "Attendance", icon: ClipboardCheck, id: "attendance" },
  { to: "/calendar", label: "Calendar", icon: CalendarDays, id: "calendar" },
  { to: "/programs", label: "Programs", icon: FolderKanban, id: "programs" },
  { to: "/sow", label: "Mentor SOW", icon: ReceiptText, id: "sow" },
  { to: "/help", label: "Help & Guidelines", icon: HelpCircle, id: "help" },
];

const ADMIN_NAV = [
  { to: "/all-programs", label: "All Programs", icon: TableProperties, id: "all-programs" },
  { to: "/audit", label: "Audit Log", icon: ScrollText, id: "audit" },
  { to: "/settings", label: "Settings", icon: SettingsIcon, id: "settings" },
];

const FOOTER_BTN = "mb-2 flex w-full items-center rounded-md border border-white/10 py-2 text-sm text-slate-300 transition-colors hover:bg-white/5 hover:text-white";

// One of the buttons under the menu; folded, only its icon shows.
function FooterButton({ icon: Icon, label, folded, ...props }) {
  return (
    <button type="button" title={folded ? label : undefined} aria-label={label} className={`${FOOTER_BTN} ${folded ? "justify-center" : "gap-2 px-3"}`} {...props}>
      <Icon className="h-4 w-4 shrink-0" />{!folded && label}
    </button>
  );
}

function Heading({ folded, first, children }) {
  if (folded) return first ? null : <div className="mx-2 my-3 border-t border-white/10" />;
  return <p className={`px-3 pb-2 text-[10px] uppercase tracking-[0.2em] text-slate-400 ${first ? "" : "pt-4"}`}>{children}</p>;
}

export default function Sidebar({ folded = false, onToggle }) {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const nav = useNavigate();
  const isAdmin = user?.role === "admin";
  const hasWorkspace = !!user && user.role !== "viewer";
  const [todo, setTodo] = useState(0);

  // The sidebar is drawn again on every page, so the number is never far behind.
  useEffect(() => {
    if (!hasWorkspace) return undefined;
    let current = true;
    const load = () => api.get("/workspace/count")
      .then((r) => { if (current) setTodo(r.data.todo); })
      .catch((err) => console.debug("Couldn't count the to-do list", err));
    load();
    window.addEventListener("workspace-changed", load);
    return () => { current = false; window.removeEventListener("workspace-changed", load); };
  }, [hasWorkspace]);

  const doLogout = async () => {
    await logout();
    toast.success("Signed out");
    nav("/login");
  };

  const renderItem = (item) => {
    const Icon = item.icon;
    return (
      <NavLink
        key={item.id}
        to={item.to}
        end={item.end}
        data-testid={`sidebar-nav-${item.id}`}
        title={folded ? item.label : undefined}
        aria-label={folded ? item.label : undefined}
        className={({ isActive }) =>
          `relative flex items-center rounded-md py-2.5 text-sm font-medium transition-colors ${folded ? "justify-center" : "gap-3 px-3"} ${
            isActive
              ? "bg-blue-500/20 text-white before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:rounded-full before:bg-blue-400"
              : "text-slate-300 hover:bg-white/5 hover:text-white"
          }`
        }
      >
        <Icon className="h-[18px] w-[18px] shrink-0" />
        {!folded && item.label}
        {item.id === "workspace" && todo > 0 && (
          <span className={`rounded-full font-mono-data font-semibold text-white ${folded ? "absolute right-0.5 top-0.5 bg-blue-500 px-1 text-[10px]" : "ml-auto bg-white/15 px-2 py-0.5 text-[11px]"}`} data-testid="workspace-badge" aria-label={`${todo} to do`}>
            {todo > 99 ? "99+" : todo}
          </span>
        )}
      </NavLink>
    );
  };

  // viewers only see dashboard
  const mainNav = user?.role === "viewer" ? NAV.filter((n) => n.id === "dashboard") : NAV;

  return (
    <aside data-testid="sidebar" className={`fixed left-0 top-0 z-30 flex h-screen flex-col bg-nav text-white transition-[width] duration-200 motion-reduce:transition-none ${folded ? "w-16" : "w-64"}`}>
      <div className={`flex items-center border-b border-white/10 ${folded ? "justify-center py-5" : "gap-3 px-5 py-5"}`}>
        <img src="/niit-enterprise-logo.png" alt="NIIT Enterprise" className={`w-auto shrink-0 rounded-md object-contain ${folded ? "h-6" : "h-10"}`} />
        {!folded && <div className="min-w-0 leading-tight">
          <div className="font-display text-base font-bold tracking-tight">Delivery Automation</div>
          <div className="text-[10px] uppercase tracking-[0.2em] text-slate-400">NIIT StackRoute</div>
        </div>}
      </div>

      <nav className={`flex-1 space-y-1 overflow-y-auto py-5 ${folded ? "px-2" : "px-3"}`}>
        <Heading folded={folded} first>Operations</Heading>
        {mainNav.map(renderItem)}
        {isAdmin && (
          <>
            <Heading folded={folded}>Administration</Heading>
            {ADMIN_NAV.map(renderItem)}
          </>
        )}
      </nav>

      <div className={`border-t border-white/10 pb-2 pt-3 ${folded ? "px-2" : "px-3"}`}>
        <FooterButton icon={theme === "dark" ? Sun : Moon} label={theme === "dark" ? "Light mode" : "Dark mode"} folded={folded}
          onClick={toggleTheme} data-testid="theme-toggle-btn" />
        {user ? (
          <div className={`mb-3 mt-1 flex items-center gap-2.5 ${folded ? "justify-center" : "px-1"}`} title={folded ? user.name : undefined} data-testid="sidebar-user">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-blue-500/30 text-xs font-bold uppercase">
              {(user.name || user.username || "?").slice(0, 1)}
            </div>
            {!folded && <div className="min-w-0 leading-tight">
              <div className="truncate text-sm font-medium text-white">{user.name}</div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400">{user.role.replace("_", " ")}</div>
            </div>}
          </div>
        ) : null}
        {user ? (
          <FooterButton icon={LogOut} label="Logout" folded={folded} onClick={doLogout} data-testid="logout-btn" />
        ) : (
          <FooterButton icon={LogIn} label="Login" folded={folded} onClick={() => nav("/login")} data-testid="login-link-btn" />
        )}
        {onToggle && (
          <button type="button" onClick={onToggle} data-testid="sidebar-toggle" aria-expanded={!folded} aria-label={folded ? "Open the menu" : "Fold the menu"} title={folded ? "Open the menu" : undefined}
            className={`flex w-full items-center rounded-md py-2 text-xs text-slate-400 transition-colors hover:text-white ${folded ? "justify-center" : "gap-2 px-3"}`}>
            {folded ? <PanelLeftOpen className="h-4 w-4" /> : <><PanelLeftClose className="h-4 w-4" /> Fold the menu</>}
          </button>
        )}
      </div>
    </aside>
  );
}
