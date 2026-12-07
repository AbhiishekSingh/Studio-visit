import { useMemo, useState } from "react";
import { get, post } from "../api/client";
import type { AuditRow, Email, Page, Studio } from "../api/types";
import { PageHead } from "../components/Layout";
import { Btn, Callout, Empty, Icon, LoadError, Loading, Pager, useLoad, useToast } from "../components/ui";
import { useAuth } from "../lib/auth";
import { fmtDateTime } from "../lib/format";
import { AuditTable, EmailTable } from "./Visit";

export function Emails() {
  const { can } = useAuth();
  const toast = useToast();
  const [f, setF] = useState({ status: "", kind: "" });
  const [offset, setOffset] = useState(0);
  const r = useLoad(() => get<Page<Email>>("/emails", { ...f, limit: 50, offset }), [JSON.stringify(f), offset]);
  const st = useLoad(() => get<{ mode: string; host: string; port: number; from: string; from_name: string }>("/emails/status"), []);
  return (
    <>
      <PageHead title="Emails" sub="Every issue summary, reminder and link email, with delivery attempts. Failed emails retry automatically."
        actions={can("comms.retry") && <Btn onClick={async () => { const x = await post<{ queued: number; sent: number; failed: number }>("/jobs/reminders"); toast(`${x.queued} reminder(s) queued; ${x.sent} sent, ${x.failed} failed.`); r.reload(); }}><Icon n="clock" />Run reminders now</Btn>} />
      {st.data && (st.data.mode === "smtp"
        ? <Callout tone="ok" sm>Email is set up: sending through {st.data.host}:{st.data.port} from {st.data.from_name} &lt;{st.data.from}&gt;.</Callout>
        : st.data.mode === "unconfigured"
          ? <Callout tone="bad">Email is not set up on the server, so nothing is being sent. Emails wait in the queue and go out automatically once SMTP_HOST, SMTP_LOGIN, SMTP_PASSWORD and MAIL_FROM_EMAIL are filled in the server's .env file and the API is restarted.</Callout>
          : <Callout sm>Email is in test mode ({st.data.mode}): emails are written to the server log, not sent.</Callout>)}
      <div className="toolbar">
        <select value={f.status} onChange={(e) => { setF({ ...f, status: e.target.value }); setOffset(0); }} aria-label="Status"><option value="">All statuses</option>{["Queued", "Sent", "Failed"].map((s) => <option key={s}>{s}</option>)}</select>
        <select value={f.kind} onChange={(e) => { setF({ ...f, kind: e.target.value }); setOffset(0); }} aria-label="Kind"><option value="">All kinds</option>{["Issue summary", "Reminder", "Corrected issue summary", "New feedback link"].map((s) => <option key={s}>{s}</option>)}</select>
      </div>
      {r.error ? <LoadError error={r.error} reload={r.reload} /> : !r.data ? <Loading /> : <><EmailTable rows={r.data.items} reload={r.reload} /><Pager total={r.data.total} limit={50} offset={offset} onChange={setOffset} /></>}
    </>
  );
}

const AUDIT_PAGE = 500;
const GROUP_PAGE = 50;
const RECORD_TYPES = ["Visit", "Cart", "Issue note", "Feedback", "Feedback link", "Email", "Customer", "Sample", "Sample type", "Studio", "User", "Settings", "D&D", "Courier", "Job"];
const EMPTY_F = { q: "", entity: "", user_id: "", studio_id: "", date_from: "", date_to: "" };
type AuditView = "customer" | "person" | "time";
interface CustomerGroup { customer: { id: string; code: string; name: string; company: string; mobile: string; email: string } | null; count: number; last_at: string }

export function Audit() {
  const { me } = useAuth();
  const [f, setF] = useState(EMPTY_F);
  const [view, setView] = useState<AuditView>("customer");
  const [offset, setOffset] = useState(0);
  const set = (k: keyof typeof EMPTY_F) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => { setF({ ...f, [k]: e.target.value }); setOffset(0); };
  const people = useLoad(() => get<{ id: string; name: string }[]>("/audit/people"), []);
  const studios = useLoad(() => get<Studio[]>("/studios"), []);
  const mine = (studios.data || []).filter((s) => me!.studio_ids.includes(s.id));
  const filtered = Object.values(f).some(Boolean);
  return (
    <>
      <PageHead title="Audit trail" sub="Who did what and when. Entries cannot be edited or deleted." />
      <div className="toolbar">
        <div className="search-in grow"><Icon n="search" /><input type="search" value={f.q} onChange={set("q")} placeholder="Customer name, phone, email, company, action or reference" aria-label="Search audit" /></div>
        <select value={view} onChange={(e) => { setView(e.target.value as AuditView); setOffset(0); }} aria-label="View">
          <option value="customer">Group by customer</option><option value="person">Group by person</option><option value="time">All entries by time</option>
        </select>
      </div>
      <div className="toolbar">
        <select value={f.entity} onChange={set("entity")} aria-label="Record type"><option value="">All records</option>{RECORD_TYPES.map((x) => <option key={x}>{x}</option>)}</select>
        <select value={f.user_id} onChange={set("user_id")} aria-label="Done by"><option value="">Done by anyone</option>{(people.data || []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
        {mine.length > 1 && <select value={f.studio_id} onChange={set("studio_id")} aria-label="Studio"><option value="">All my studios</option>{mine.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
        <label className="date-f">From <input type="date" value={f.date_from} onChange={set("date_from")} /></label>
        <label className="date-f">To <input type="date" value={f.date_to} onChange={set("date_to")} /></label>
        {filtered && <button type="button" className="btn ghost sm" onClick={() => { setF(EMPTY_F); setOffset(0); }}>Clear filters</button>}
      </div>
      {view === "customer" ? <CustomerGroups f={f} offset={offset} setOffset={setOffset} />
        : <PersonOrTime f={f} grouped={view === "person"} offset={offset} setOffset={setOffset} />}
    </>
  );
}

function useOpenSet() {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const toggle = (k: string) => setOpen((o) => { const n = new Set(o); n.has(k) ? n.delete(k) : n.add(k); return n; });
  return { open, setOpen, toggle };
}

function GroupTools({ keys, setOpen }: { keys: string[]; setOpen: (s: Set<string>) => void }) {
  if (keys.length < 2) return null;
  return (
    <div className="row-a ag-tools">
      <button type="button" className="btn ghost sm" onClick={() => setOpen(new Set(keys))}>Expand all</button>
      <button type="button" className="btn ghost sm" onClick={() => setOpen(new Set())}>Collapse all</button>
    </div>
  );
}

function GroupHead({ id, isOpen, onClick, title, sub, meta }: { id: string; isOpen: boolean; onClick: () => void; title: string; sub?: React.ReactNode; meta: string }) {
  return (
    <button type="button" className="ag-head" aria-expanded={isOpen} aria-controls={id} onClick={onClick}>
      <span className="ag-caret" aria-hidden="true" />
      <span className="ag-title"><span className="ag-name">{title}</span>{sub && <span className="ag-sub">{sub}</span>}</span>
      <span className="ag-meta">{meta}</span>
    </button>
  );
}

const countText = (n: number, last: string) => `${n} ${n === 1 ? "entry" : "entries"} · last ${fmtDateTime(last)}`;

function CustomerGroups({ f, offset, setOffset }: { f: typeof EMPTY_F; offset: number; setOffset: (n: number) => void }) {
  const r = useLoad(() => get<Page<CustomerGroup>>("/audit/customers", { ...f, limit: GROUP_PAGE, offset }), [JSON.stringify(f), offset]);
  const { open, setOpen, toggle } = useOpenSet();
  if (r.error) return <LoadError error={r.error} reload={r.reload} />;
  if (!r.data) return <Loading />;
  if (!r.data.items.length) return <Empty>No activity matches these filters.</Empty>;
  const key = (g: CustomerGroup) => g.customer?.id || "none";
  return (
    <>
      <GroupTools keys={r.data.items.map(key)} setOpen={setOpen} />
      <div className="ag-list">{r.data.items.map((g) => {
        const k = key(g), isOpen = open.has(k), id = "ag-c-" + k;
        const c = g.customer;
        return (
          <section key={k} className={`ag ${isOpen ? "is-open" : ""}`}>
            <GroupHead id={id} isOpen={isOpen} onClick={() => toggle(k)} meta={countText(g.count, g.last_at)}
              title={c ? c.name : "Other activity (no customer)"}
              sub={c ? <>{[c.company, c.mobile, c.email].filter(Boolean).map((x, i) => <span key={i}>{x}</span>)}</> : <span>Sign-ins, users, settings, catalogue and system jobs</span>} />
            {isOpen && <div id={id} className="ag-body"><CustomerEntries f={f} customerId={k} /></div>}
          </section>
        );
      })}</div>
      <Pager total={r.data.total} limit={GROUP_PAGE} offset={offset} onChange={setOffset} />
    </>
  );
}

function CustomerEntries({ f, customerId }: { f: typeof EMPTY_F; customerId: string }) {
  const r = useLoad(() => get<Page<AuditRow>>("/audit", { ...f, customer_id: customerId, limit: AUDIT_PAGE }), [JSON.stringify(f), customerId]);
  if (r.error) return <LoadError error={r.error} reload={r.reload} />;
  if (!r.data) return <Loading />;
  return <>
    <AuditTable rows={r.data.items} />
    {r.data.total > AUDIT_PAGE && <p className="muted sm ag-more">Showing the latest {AUDIT_PAGE} entries. Use the date filters to see older ones.</p>}
  </>;
}

function PersonOrTime({ f, grouped, offset, setOffset }: { f: typeof EMPTY_F; grouped: boolean; offset: number; setOffset: (n: number) => void }) {
  const limit = grouped ? AUDIT_PAGE : 100;
  const r = useLoad(() => get<Page<AuditRow>>("/audit", { ...f, limit, offset }), [JSON.stringify(f), offset, limit]);
  const { open, setOpen, toggle } = useOpenSet();
  const groups = useMemo(() => {
    const m = new Map<string, AuditRow[]>();
    for (const a of r.data?.items || []) (m.get(a.actor) || m.set(a.actor, []).get(a.actor)!).push(a);
    return [...m.entries()].map(([name, rows]) => ({ name, rows })).sort((x, y) => x.name.localeCompare(y.name));
  }, [r.data]);
  if (r.error) return <LoadError error={r.error} reload={r.reload} />;
  if (!r.data) return <Loading />;
  if (!grouped) return <><AuditTable rows={r.data.items} /><Pager total={r.data.total} limit={limit} offset={offset} onChange={setOffset} /></>;
  if (!groups.length) return <Empty>No activity matches these filters.</Empty>;
  return (
    <>
      <GroupTools keys={groups.map((g) => g.name)} setOpen={setOpen} />
      <div className="ag-list">{groups.map((g) => {
        const isOpen = open.has(g.name), id = "ag-p-" + g.name.replace(/[^a-z0-9]+/gi, "-");
        return (
          <section key={g.name} className={`ag ${isOpen ? "is-open" : ""}`}>
            <GroupHead id={id} isOpen={isOpen} onClick={() => toggle(g.name)} title={g.name} meta={countText(g.rows.length, g.rows[0].at)} />
            {isOpen && <div id={id} className="ag-body"><AuditTable rows={g.rows} hideWho /></div>}
          </section>
        );
      })}</div>
      <Pager total={r.data.total} limit={limit} offset={offset} onChange={setOffset} />
    </>
  );
}
