import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError } from "../api/client";
import type { Sample } from "../api/types";

/* ---------------- icons ---------------- */
const ICONS: Record<string, string> = {
  home: "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z", plus: "M12 5v14M5 12h14",
  list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
  users: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75",
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM14 14h7v7h-7zM3 14h7v7H3z", map: "M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.8-7 11-7 11zM12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5",
  chart: "M3 3v18h18M7 15v2M11 11v6M15 7v10M19 12v5", mail: "M4 5h16a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zM3 7l9 6 9-6",
  shield: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z",
  gear: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z",
  search: "M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.35-4.35", x: "M18 6 6 18M6 6l12 12", minus: "M5 12h14",
  trash: "M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6", bag: "M6 7h12l1 14H5zM9 7V5a3 3 0 0 1 6 0v2",
  print: "M6 9V2h12v7M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2M6 14h12v8H6z",
  download: "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3", copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  link: "M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71",
  alert: "M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0zM12 9v4M12 17h.01",
  check: "M20 6 9 17l-5-5", edit: "M12 20h9M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z", menu: "M3 6h18M3 12h18M3 18h18",
  clock: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 6v6l4 2", logout: "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9",
  hanger: "M12 7a2 2 0 1 1 2-2M12 7v2L3 16h18l-9-7", shirt: "M8 3 3 6l2 4 2-1v12h10V9l2 1 2-4-5-3a4 4 0 0 1-8 0z",
  book: "M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5zM6.5 17A2.5 2.5 0 0 0 4 19.5 2.5 2.5 0 0 0 6.5 22H20v-5",
  ruler: "M3 17 17 3l4 4L7 21zM7 13l2 2M10 10l2 2M13 7l2 2",
  truck: "M1 4h14v11H1zM15 8h4l3 3v4h-7zM5.5 20a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM18.5 20a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
  key: "M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.78 7.78 5.5 5.5 0 0 1 7.78-7.78zm0 0L15.5 7.5m0 0 3 3L22 7l-3-3m-3.5 3.5L19 4",
};
export function Icon({ n, className = "" }: { n: string; className?: string }) {
  return <svg className={`ic ${className}`} viewBox="0 0 24 24" aria-hidden="true"><path d={ICONS[n] || ""} /></svg>;
}

export function BrandMark() {
  return (
    <svg className="mark" viewBox="0 0 32 32" aria-hidden="true">
      <rect x="3" y="3" width="26" height="26" rx="5" fill="var(--indigo)" />
      <path d="M3 11h26M3 19h26M11 3v26M19 3v26" stroke="rgba(255,255,255,.35)" strokeWidth="1.2" />
      <rect x="11" y="11" width="8" height="8" fill="var(--marigold)" />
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

export function Loading() {
  return <div className="empty"><p className="muted">Loading…</p></div>;
}
export function LoadError({ error, reload }: { error: unknown; reload?: () => void }) {
  const e = error instanceof ApiError ? error : null;
  if (e?.status === 403) return <div className="empty big"><h2>You can’t open this page</h2><p className="muted">{e.messages[0]}</p></div>;
  if (e?.status === 404) return <div className="empty big"><h2>Not found</h2><p className="muted">{e.messages[0]}</p></div>;
  return <div className="empty"><ErrorBox messages={errText(error)} />{reload && <button className="btn" onClick={reload}>Try again</button>}</div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty"><p className="muted">{children}</p></div>;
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
  if (total <= limit) return total ? <p className="muted sm">{total} row{total === 1 ? "" : "s"}</p> : null;
  return (
    <div className="pager">
      <span className="muted sm">{offset + 1}–{Math.min(offset + limit, total)} of {total}</span>
      <div className="pg-btns">
        <button className="btn sm" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>Previous</button>
        <button className="btn sm" disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>Next</button>
      </div>
    </div>
  );
}

export function Callout({ tone = "warn", children, sm }: { tone?: "warn" | "bad" | "ok" | ""; children: ReactNode; sm?: boolean }) {
  return <div className={`callout ${tone} ${sm ? "sm" : ""}`}><Icon n={tone === "ok" ? "check" : "alert"} /><span>{children}</span></div>;
}

export function Rating({ value, onChange, name = "rating" }: { value: number; onChange: (n: number) => void; name?: string }) {
  return (
    <div className="rate" role="radiogroup" aria-label="Rating">
      {[1, 2, 3, 4, 5].map((n) => (
        <label key={n}><input type="radio" name={name} value={n} checked={value === n} onChange={() => onChange(n)} /><span aria-label={`${n} out of 5`}>{n}</span></label>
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
