import { Fragment, useEffect, useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { initials } from "../lib/format";
import { BrandMark, Icon } from "./ui";

type NavItem = { to: string; label: string; icon: string; perm?: string };
const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Studio desk", items: [
    { to: "/", label: "Today", icon: "home", perm: "studio.view" },
    { to: "/new-visit", label: "Start a visit", icon: "plus", perm: "visit.create" },
    { to: "/visits", label: "Studio visits", icon: "list", perm: "studio.view" },
    { to: "/drafts", label: "Drafts", icon: "edit", perm: "studio.view" },
  ] },
  { group: "Customers", items: [
    { to: "/customers", label: "Customers", icon: "users", perm: "customers.view" },
    { to: "/dd", label: "D&D", icon: "truck", perm: "dd.view" },
  ] },
  { group: "Insight", items: [
    { to: "/catalogue", label: "Catalogue", icon: "grid", perm: "catalogue.view" },
    { to: "/reports", label: "Reports", icon: "chart", perm: "reports.view" },
    { to: "/emails", label: "Emails", icon: "mail", perm: "comms.view" },
    { to: "/audit", label: "Audit trail", icon: "shield", perm: "audit.view" },
  ] },
  { group: "Administration", items: [
    { to: "/admin", label: "Studios & users", icon: "map", perm: "users.view" },
    { to: "/settings", label: "Settings", icon: "gear", perm: "settings.edit" },
  ] },
];
const EXTRA_CRUMBS: [RegExp, string, string][] = [
  [/^\/visit\/[^/]+\/review/, "Studio desk", "Review and issue"], [/^\/visit\//, "Studio desk", "Visit"], [/^\/customers\/.+/, "Customers", "Customer"], [/^\/dd\/.+/, "Customers", "D&D engagement"], [/^\/account/, "Account", "Change password"],
];

function isOn(to: string, path: string) {
  if (to === "/") return path === "/";
  if (to === "/visits") return path === "/visits" || path.startsWith("/visit/");
  return path === to || path.startsWith(to + "/");
}

function crumbFor(path: string): [string, string] {
  for (const [re, g, l] of EXTRA_CRUMBS) if (re.test(path)) return [g, l];
  for (const g of NAV) for (const n of g.items) if (isOn(n.to, path)) return [g.group, n.label];
  return ["Studio Sample Desk", ""];
}

export function Layout({ children }: { children: ReactNode }) {
  const { me, logout, can } = useAuth();
  const [open, setOpen] = useState(false);
  const [menu, setMenu] = useState(false);
  const [collapsed, setCollapsed] = useState(() => { try { return localStorage.getItem("fcv.rail") === "c"; } catch { return false; } });
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => setOpen(false), [loc.pathname]);
  useEffect(() => { try { localStorage.setItem("fcv.rail", collapsed ? "c" : "o"); } catch { /* storage unavailable */ } }, [collapsed]);
  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(false);
    document.addEventListener("click", close);
    return () => document.removeEventListener("click", close);
  }, [menu]);
  if (!me) return null;
  const groups = NAV.map((g) => ({ ...g, items: g.items.filter((n) => !n.perm || can(n.perm)) })).filter((g) => g.items.length);
  const [grp, page] = crumbFor(loc.pathname);
  const scope = me.role === "SM" ? me.studios.map((s) => s.code).join(", ") : me.role === "DD" ? "D&D" : "All studios";
  return (
    <div className={`shell ${collapsed ? "collapsed" : ""}`}>
      <aside className={`rail ${open ? "open" : ""}`}>
        <div className="brand"><BrandMark /><span className="brand-t"><b>Studio Sample Desk</b><span>FC Group · Customer visits</span></span></div>
        <nav aria-label="Main">
          {groups.map((g) => (
            <Fragment key={g.group}>
              <div className="nav-g">{g.group}</div>
              {g.items.map((n) => (
                <NavLink key={n.to} to={n.to} end={n.to === "/"} title={collapsed ? n.label : undefined} className={`nav-i ${isOn(n.to, loc.pathname) ? "on" : ""}`}>
                  <Icon n={n.icon} /><span>{n.label}</span>
                </NavLink>
              ))}
            </Fragment>
          ))}
        </nav>
        <div className="rail-foot">
          <span className="lbl">v1.1 · {scope}</span>
          <button className="icon-btn sm collapse-btn" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={() => setCollapsed(!collapsed)}>
            <Icon n={collapsed ? "expand" : "collapse"} />
          </button>
        </div>
      </aside>
      <div className="main">
        <header className="top">
          <button className="icon-btn menu-btn" aria-label="Open menu" onClick={() => setOpen(true)}><Icon n="menu" /></button>
          <div className="crumbs"><span>{grp}</span>{page && <><Icon n="chevron" /><b>{page}</b></>}</div>
          <div className="top-r">
            <span className="date-chip"><Icon n="calendar" />{new Date().toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric" })}</span>
            <div className="who">
              <button className="who-btn" aria-haspopup="true" aria-expanded={menu} onClick={(e) => { e.stopPropagation(); setMenu(!menu); }}>
                <span className="av">{initials(me.name)}</span>
                <span className="who-t"><b>{me.name}</b><span>{me.role_name}{me.role === "SM" ? " · " + me.studios.map((s) => s.code).join(", ") : ""}</span></span>
              </button>
              {menu && (
                <div className="who-m">
                  <div className="who-m-h"><b>{me.name}</b><span>{me.email}</span></div>
                  <button onClick={() => nav("/account")}><Icon n="key" />Change password</button>
                  <button onClick={async () => { await logout(); nav("/"); }}><Icon n="logout" />Sign out</button>
                </div>
              )}
            </div>
          </div>
        </header>
        <main id="view" tabIndex={-1}>{children}</main>
      </div>
      <div className={`rail-scrim ${open ? "on" : ""}`} onClick={() => setOpen(false)} />
    </div>
  );
}

export function PageHead({ title, sub, back, actions }: { title: ReactNode; sub?: ReactNode; back?: { to: string; label: string }; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        {back && <NavLink to={back.to} className="back">{back.label}</NavLink>}
        <h1>{title}</h1>
        {sub && <p className="sub">{sub}</p>}
      </div>
      {actions && <div className="head-a">{actions}</div>}
    </div>
  );
}
