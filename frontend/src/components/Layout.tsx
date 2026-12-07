import { useEffect, useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { initials } from "../lib/format";
import { BrandMark, Icon } from "./ui";

const NAV: { to: string; label: string; icon: string; perm?: string; hideFor?: string[] }[] = [
  { to: "/", label: "Today", icon: "home", perm: "studio.view" },
  { to: "/new-visit", label: "Start a visit", icon: "plus", perm: "visit.create" },
  { to: "/visits", label: "Studio visits", icon: "list", perm: "studio.view" },
  { to: "/drafts", label: "Drafts", icon: "edit", perm: "studio.view" },
  { to: "/dd", label: "D&D", icon: "truck", perm: "dd.view" },
  { to: "/customers", label: "Customers", icon: "users", perm: "customers.view" },
  { to: "/catalogue", label: "Catalogue", icon: "grid", perm: "catalogue.view" },
  { to: "/reports", label: "Reports", icon: "chart", perm: "reports.view" },
  { to: "/emails", label: "Emails", icon: "mail", perm: "comms.view" },
  { to: "/audit", label: "Audit trail", icon: "shield", perm: "audit.view" },
  { to: "/admin", label: "Studios & users", icon: "map", perm: "users.view" },
  { to: "/settings", label: "Settings", icon: "gear", perm: "settings.edit" },
];

export function Layout({ children }: { children: ReactNode }) {
  const { me, logout, can } = useAuth();
  const [open, setOpen] = useState(false);
  const [menu, setMenu] = useState(false);
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => setOpen(false), [loc.pathname]);
  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(false);
    document.addEventListener("click", close);
    return () => document.removeEventListener("click", close);
  }, [menu]);
  if (!me) return null;
  const items = NAV.filter((n) => !n.perm || can(n.perm));
  return (
    <div className="shell">
      <aside className={`rail ${open ? "open" : ""}`}>
        <div className="brand"><BrandMark /><span>Studio Sample Desk</span></div>
        <nav aria-label="Main">
          {items.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"} className={({ isActive }) => `nav-i ${isActive || (n.to === "/visits" && loc.pathname.startsWith("/visit/")) || (n.to === "/dd" && loc.pathname.startsWith("/dd/")) ? "on" : ""}`}>
              <Icon n={n.icon} /><span>{n.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="rail-foot muted sm">FC Group · Customer Visit</div>
      </aside>
      <div className="main">
        <header className="top">
          <button className="icon-btn menu-btn" aria-label="Open menu" onClick={() => setOpen(true)}><Icon n="menu" /></button>
          <div className="who">
            <button className="who-btn" aria-haspopup="true" aria-expanded={menu} onClick={(e) => { e.stopPropagation(); setMenu(!menu); }}>
              <span className="av">{initials(me.name)}</span>
              <span className="who-t"><b>{me.name}</b><span>{me.role_name}{me.role === "SM" ? " · " + me.studios.map((s) => s.code).join(", ") : ""}</span></span>
            </button>
            {menu && (
              <div className="who-m">
                <button onClick={() => nav("/account")}><Icon n="key" />Change password</button>
                <button onClick={async () => { await logout(); nav("/"); }}><Icon n="logout" />Sign out</button>
              </div>
            )}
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
