import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import * as L from "lucide-react";
import { ApiError } from "../api/client";
import type { Sample } from "../api/types";

/* ---------------- icons (Lucide) ---------------- */
type LucideIcon = typeof L.House;
const HANGER = ({ className }: { className?: string }) => (
  <svg className={className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M12 7.5a2.2 2.2 0 1 1 2.2-2.2M12 7.5V9l-8.6 6.4A1.4 1.4 0 0 0 4.2 18h15.6a1.4 1.4 0 0 0 .8-2.6L12 9" />
  </svg>
);
const ICONS: Record<string, LucideIcon> = {
  home: L.House, plus: L.Plus, list: L.ClipboardList, users: L.UsersRound, grid: L.SwatchBook, map: L.Building2, chart: L.ChartColumn,
  mail: L.Mail, shield: L.ShieldCheck, gear: L.Settings, search: L.Search, x: L.X, minus: L.Minus, trash: L.Trash2, bag: L.ShoppingBag,
  print: L.Printer, download: L.Download, copy: L.Copy, link: L.Link, alert: L.CircleAlert, check: L.Check, edit: L.FilePenLine, pencil: L.Pencil,
  menu: L.Menu, clock: L.Clock, logout: L.LogOut, shirt: L.Shirt, book: L.BookOpen, ruler: L.Ruler, truck: L.Truck, key: L.KeyRound,
  collapse: L.PanelLeftClose, expand: L.PanelLeftOpen, chevron: L.ChevronRight, calendar: L.CalendarDays, inbox: L.Inbox, hourglass: L.Hourglass,
  bell: L.BellRing, info: L.Info, ok: L.CircleCheck, arrow: L.ArrowRight, external: L.ExternalLink, layers: L.Layers, star: L.Star,
};
export function Icon({ n, className = "" }: { n: string; className?: string }) {
  if (n === "hanger") return <HANGER className={`ic ${className}`} />;
  const C = ICONS[n] || L.Circle;
  return <C className={`ic ${className}`} strokeWidth={1.75} aria-hidden="true" />;
}

export function BrandMark() {
  return (
    <svg className="mark" viewBox="0 0 32 32" aria-hidden="true">
      <rect x="2" y="2" width="28" height="28" rx="7" fill="#2f3c9e" />
      <path d="M2 10.7h28M2 21.3h28M10.7 2v28M21.3 2v28" stroke="rgba(255,255,255,.22)" strokeWidth="1" />
      <rect x="10.7" y="10.7" width="10.6" height="10.6" rx="1.5" fill="#dc9b1c" />
    </svg>
  );
}

/* ---------------- badges, stars, progress ---------------- */
const TONES: Record<string, string> = {
  Draft: "draft", Issued: "issued", Cancelled: "muted", Completed: "ok", "Partially received": "part", "Awaiting feedback": "wait", Expired: "bad",
  Received: "ok", Pending: "wait", Sent: "ok", Failed: "bad", Queued: "wait", Active: "ok", Inactive: "muted", Voided: "bad", "Link revoked": "bad",
  "Recorded by staff": "part", Open: "issued", Closed: "muted", Blacklisted: "bad", Locked: "bad",
};
export function Badge({ text, tone }: { text: string; tone?: string }) {
  if (!text) return null;
  return <span className={`badge b-${tone || TONES[text] || "muted"}`}>{text}</span>;
}
export function Stars({ n }: { n: number }) {
  return <span className="stars" aria-label={`${n} out of 5`}>{"★".repeat(n)}<span className="off">{"★".repeat(5 - n)}</span></span>;
}
export function Progress({ got, total }: { got: number; total: number }) {
  const pct = total ? Math.round((got / total) * 100) : 0;
  return <span className="prog" title={`${got} of ${total} received`}><span className="prog-bar"><span style={{ width: `${pct}%` }} /></span><span className="prog-t">{got}/{total}</span></span>;
}
export function DDStatus({ status, cat }: { status?: string; cat?: string | null }) {
  return status === "Blacklisted" ? <Badge text={`Blacklisted ${cat || ""}`.trim()} tone="bad" /> : null;
}

/* ---------------- swatch: the sample drawn in its colour and construction ---------------- */
function isLight(hex: string) {
  const n = parseInt((hex || "#999999").slice(1), 16);
  return ((n >> 16) * 299 + ((n >> 8) & 255) * 587 + (n & 255) * 114) / 1000 > 150;
}
function weave(s: Pick<Sample, "colour" | "weave">): string {
  const c = s.colour || "#999";
  const light = isLight(c);
  const th = light ? "rgba(0,0,0,.09)" : "rgba(255,255,255,.11)";
  const sh = light ? "rgba(0,0,0,.05)" : "rgba(0,0,0,.18)";
  switch (s.weave) {
    case "twill": return `repeating-linear-gradient(45deg,${th} 0 2px,transparent 2px 6px),${c}`;
    case "satin": return `linear-gradient(115deg,transparent 30%,rgba(255,255,255,${light ? 0.35 : 0.18}) 48%,transparent 62%),repeating-linear-gradient(90deg,${sh} 0 1px,transparent 1px 3px),${c}`;
    case "knit": return `repeating-linear-gradient(60deg,${th} 0 2px,transparent 2px 5px),repeating-linear-gradient(-60deg,${th} 0 2px,transparent 2px 5px),${c}`;
    case "print": return `radial-gradient(circle at 30% 30%,${light ? "rgba(47,63,134,.55)" : "rgba(255,240,200,.55)"} 0 3px,transparent 4px) 0 0/16px 16px,radial-gradient(circle at 70% 70%,${th} 0 2px,transparent 3px) 0 0/16px 16px,${c}`;
    case "book": return `linear-gradient(90deg,rgba(0,0,0,.18) 0 8%,transparent 8%),repeating-linear-gradient(0deg,${th} 0 1px,transparent 1px 7px),${c}`;
    default: return `repeating-linear-gradient(0deg,${th} 0 1px,transparent 1px 3px),repeating-linear-gradient(90deg,${th} 0 1px,transparent 1px 3px),${c}`;
  }
}
const TYPE_ICON: Record<string, string> = { Hanger: "hanger", Garment: "shirt", "Collection book": "book", Yardage: "ruler" };
export function Swatch({ s, size = "" }: { s?: Partial<Sample> | null; size?: string }) {
  if (!s) return <span className={`sw ${size}`} style={{ background: "var(--sunk)" }} />;
  const ic = s.type ? TYPE_ICON[s.type.name] : undefined;
  const bg = s.image_url ? `url(${s.image_url}) center/cover, ${s.colour || "#999"}` : weave(s as Sample);
  return (
    <span className={`sw ${size} ${s.image_url ? "sw-photo" : ""} ${isLight(s.colour || "#999999") ? "sw-l" : ""}`} style={{ background: bg }}>
      {ic && <span className="sw-ic"><Icon n={ic} /></span>}
    </span>
  );
}

/* ---------------- toasts ---------------- */
type Toast = { id: number; msg: string; tone: "ok" | "bad"; action?: { label: string; run: () => void } };
const ToastCtx = createContext<(msg: string, tone?: "ok" | "bad", action?: Toast["action"]) => void>(() => {});
export function ToastProvider({ children }: { children: ReactNode }) {
  const [list, setList] = useState<Toast[]>([]);
  const push = useCallback((msg: string, tone: "ok" | "bad" = "ok", action?: Toast["action"]) => {
    const id = Date.now() + Math.random();
    setList((l) => [...l, { id, msg, tone, action }]);
    setTimeout(() => setList((l) => l.filter((t) => t.id !== id)), action ? 7000 : 4200);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" aria-live="polite">
        {list.map((t) => (
          <div key={t.id} className={`toast t-${t.tone}`} role={t.tone === "bad" ? "alert" : "status"}>
            <span>{t.msg}</span>
            {t.action && <button className="toast-act" onClick={() => { t.action!.run(); setList((l) => l.filter((x) => x.id !== t.id)); }}>{t.action.label}</button>}
            <button className="toast-x" aria-label="Dismiss" onClick={() => setList((l) => l.filter((x) => x.id !== t.id))}><Icon n="x" /></button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);

export function errText(e: unknown): string[] {
  if (e instanceof ApiError) return e.messages;
  return [e instanceof Error ? e.message : String(e)];
}

/* ---------------- modal ---------------- */
export function Modal({ title, onClose, children, footer, size = "" }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; size?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    document.body.classList.add("locked");
    const first = ref.current?.querySelector<HTMLElement>("input,select,textarea,button:not(.m-x)");
    first?.focus();
    const key = (e: KeyboardEvent) => {
      const scrims = document.querySelectorAll(".scrim");
      if (scrims[scrims.length - 1] !== ref.current?.parentElement) return;
      if (e.key === "Escape") { e.stopPropagation(); onClose(); }
    };
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("keydown", key);
      if (document.querySelectorAll(".scrim").length <= 1) document.body.classList.remove("locked");
      prev?.focus?.();
    };
  }, [onClose]);
  return (
    <div className="scrim" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${size}`} role="dialog" aria-modal="true" aria-label={title} ref={ref}>
        <header className="m-head"><h2>{title}</h2><button className="icon-btn m-x" aria-label="Close" onClick={onClose}><Icon n="x" /></button></header>
        <div className="m-body">{children}</div>
        {footer && <footer className="m-foot">{footer}</footer>}
      </div>
    </div>
  );
}

/** A dialog with a form: runs `submit`, shows server errors inside, closes on success. */
export function FormModal({ title, submitLabel, onClose, onSubmit, children, danger = false, size = "" }: {
  title: string; submitLabel: string; onClose: () => void; onSubmit: () => Promise<unknown>; children: ReactNode; danger?: boolean; size?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [errs, setErrs] = useState<string[]>([]);
  const go = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (busy) return;
    setBusy(true);
    setErrs([]);
    try {
      const r = await onSubmit();
      if (r !== false) onClose();
    } catch (x) {
      setErrs(errText(x));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title={title} onClose={onClose} size={size}
      footer={<><button type="button" className="btn ghost" onClick={onClose}>Cancel</button>
        <button type="submit" form="mform" className={`btn ${danger ? "danger" : "primary"} ${busy ? "is-busy" : ""}`} disabled={busy}>{submitLabel}</button></>}>
      <form id="mform" onSubmit={go} noValidate>
        {errs.length > 0 && <ErrorBox messages={errs} />}
        {children}
      </form>
    </Modal>
  );
}

export function ErrorBox({ messages }: { messages: string[] }) {
  if (!messages.length) return null;
  return (
    <div className="callout bad" role="alert"><Icon n="alert" />
      {messages.length === 1 ? <span>{messages[0]}</span> : <ul>{messages.map((m, i) => <li key={i}>{m}</li>)}</ul>}
    </div>
  );
}

/* ---------------- busy button ---------------- */
export function Btn({ onClick, children, kind = "", className = "", disabled = false, title, type = "button" }: {
  onClick?: () => Promise<unknown> | void; children: ReactNode; kind?: string; className?: string; disabled?: boolean; title?: string; type?: "button" | "submit";
}) {
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  return (
    <button type={type} title={title} className={`btn ${kind} ${className} ${busy ? "is-busy" : ""}`} disabled={disabled || busy}
      onClick={async () => {
        if (!onClick) return;
        try {
          setBusy(true);
          await onClick();
        } catch (e) {
          toast(errText(e).join(" "), "bad");
        } finally {
          setBusy(false);
        }
      }}>
      {children}
    </button>
  );
}

/* ---------------- data loading ---------------- */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const [n, setN] = useState(0);
  useEffect(() => {
    let live = true;
    setLoading(true);
    fn().then((d) => live && (setData(d), setError(null))).catch((e) => live && setError(e)).finally(() => live && setLoading(false));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, n]);
  return { data, error, loading, reload: () => setN((x) => x + 1), setData };
}

export function Loading({ rows = 5 }: { rows?: number }) {
  return (
    <div className="skel" role="status" aria-label="Loading">
      <span className="sr">Loading…</span>
      <div className="skel-card">
        <div className="skel-b h" />
        {Array.from({ length: rows }, (_, i) => (
          <div key={i} className="skel-row"><div className="skel-b" /><div className="skel-b" style={{ width: `${60 + ((i * 17) % 40)}%` }} /><div className="skel-b" /><div className="skel-b" /></div>
        ))}
      </div>
    </div>
  );
}
export function LoadError({ error, reload }: { error: unknown; reload?: () => void }) {
  const e = error instanceof ApiError ? error : null;
  if (e?.status === 403) return <div className="empty big"><h2>You can’t open this page</h2><p className="muted">{e.messages[0]}</p></div>;
  if (e?.status === 404) return <div className="empty big"><h2>Not found</h2><p className="muted">{e.messages[0]}</p></div>;
  return <div className="empty"><ErrorBox messages={errText(error)} />{reload && <button className="btn" onClick={reload}>Try again</button>}</div>;
}

export function Empty({ children, icon = "inbox" }: { children: ReactNode; icon?: string }) {
  return <div className="empty"><span className="empty-ic"><Icon n={icon} /></span><p className="muted">{children}</p></div>;
}

export function Field({ label, children, hint, req, span2 }: { label: string; children: ReactNode; hint?: string; req?: boolean; span2?: boolean }) {
  return (
    <div className={`field ${span2 ? "span2" : ""}`}>
      <label>{label}{req && <span className="req"> *</span>}{children}</label>
      {hint && <p className="hint">{hint}</p>}
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: [string, string][]; value: string; onChange: (k: string) => void }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map(([k, l]) => (
        <button key={k} role="tab" className={`tab ${k === value ? "on" : ""}`} aria-selected={k === value} onClick={() => onChange(k)}>{l}</button>
      ))}
    </div>
  );
}

export function Pager({ total, limit, offset, onChange }: { total: number; limit: number; offset: number; onChange: (o: number) => void }) {
  if (total <= limit) return total ? <p className="pager-n">{total} row{total === 1 ? "" : "s"}</p> : null;
  return (
    <div className="pager">
      <span className="muted sm">{offset + 1}–{Math.min(offset + limit, total)} of {total}</span>
      <div className="pg-btns">
        <button className="btn sm" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}><L.ChevronLeft className="ic" />Previous</button>
        <button className="btn sm" disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>Next<L.ChevronRight className="ic" /></button>
      </div>
    </div>
  );
}

export function Callout({ tone = "warn", children, sm }: { tone?: "warn" | "bad" | "ok" | ""; children: ReactNode; sm?: boolean }) {
  return <div className={`callout ${tone} ${sm ? "sm" : ""}`}><Icon n={tone === "ok" ? "ok" : tone === "" ? "info" : "alert"} /><span>{children}</span></div>;
}

const RATING_WORDS = ["Poor", "Fair", "Good", "Very good", "Excellent"];
export function Rating({ value, onChange, name = "rating" }: { value: number; onChange: (n: number) => void; name?: string }) {
  return (
    <div className="rate" role="radiogroup" aria-label="Rating">
      {[1, 2, 3, 4, 5].map((n) => (
        <label key={n}><input type="radio" name={name} value={n} checked={value === n} onChange={() => onChange(n)} /><span aria-label={`${n} out of 5`}><b>{n}</b><i>{RATING_WORDS[n - 1]}</i></span></label>
      ))}
    </div>
  );
}
export function Radios({ options, value, onChange, name }: { options: string[]; value: string; onChange: (v: string) => void; name: string }) {
  return (
    <div className="radios">
      {options.map((o) => (
        <label key={o} className="radio"><input type="radio" name={name} value={o} checked={value === o} onChange={() => onChange(o)} /><span>{o}</span></label>
      ))}
    </div>
  );
}
