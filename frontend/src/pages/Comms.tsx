import { useMemo, useState } from "react";
import { get, post } from "../api/client";
import type { AuditRow, Email, Page } from "../api/types";
import { PageHead } from "../components/Layout";
import { Btn, Icon, LoadError, Loading, Pager, useLoad, useToast } from "../components/ui";
import { useAuth } from "../lib/auth";
import { fmtDateTime } from "../lib/format";
import { AuditTable, EmailTable } from "./Visit";

export function Emails() {
  const { can } = useAuth();
  const toast = useToast();
  const [f, setF] = useState({ status: "", kind: "" });
  const [offset, setOffset] = useState(0);
  const r = useLoad(() => get<Page<Email>>("/emails", { ...f, limit: 50, offset }), [JSON.stringify(f), offset]);
  return (
    <>
      <PageHead title="Emails" sub="Every issue summary, reminder and link email, with delivery attempts. Failed emails retry automatically."
        actions={can("comms.retry") && <Btn onClick={async () => { const x = await post<{ queued: number; sent: number; failed: number }>("/jobs/reminders"); toast(`${x.queued} reminder(s) queued; ${x.sent} sent, ${x.failed} failed.`); r.reload(); }}><Icon n="clock" />Run reminders now</Btn>} />
      <div className="toolbar">
        <select value={f.status} onChange={(e) => { setF({ ...f, status: e.target.value }); setOffset(0); }} aria-label="Status"><option value="">All statuses</option>{["Queued", "Sent", "Failed"].map((s) => <option key={s}>{s}</option>)}</select>
        <select value={f.kind} onChange={(e) => { setF({ ...f, kind: e.target.value }); setOffset(0); }} aria-label="Kind"><option value="">All kinds</option>{["Issue summary", "Reminder", "Corrected issue summary", "New feedback link"].map((s) => <option key={s}>{s}</option>)}</select>
      </div>
      {r.error ? <LoadError error={r.error} reload={r.reload} /> : !r.data ? <Loading /> : <><EmailTable rows={r.data.items} reload={r.reload} /><Pager total={r.data.total} limit={50} offset={offset} onChange={setOffset} /></>}
    </>
  );
}

const AUDIT_PAGE = 500;

export function Audit() {
  const [q, setQ] = useState("");
  const [entity, setEntity] = useState("");
  const [offset, setOffset] = useState(0);
  const [grouped, setGrouped] = useState(true);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const limit = grouped ? AUDIT_PAGE : 100;
  const r = useLoad(() => get<Page<AuditRow>>("/audit", { q, entity, limit, offset }), [q, entity, offset, limit]);
  const groups = useMemo(() => {
    const m = new Map<string, AuditRow[]>();
    for (const a of r.data?.items || []) (m.get(a.actor) || m.set(a.actor, []).get(a.actor)!).push(a);
    return [...m.entries()].map(([name, rows]) => ({ name, rows })).sort((x, y) => x.name.localeCompare(y.name));
  }, [r.data]);
  const toggle = (name: string) => setOpen((o) => { const n = new Set(o); n.has(name) ? n.delete(name) : n.add(name); return n; });
  return (
    <>
      <PageHead title="Audit trail" sub="Who did what and when. Entries cannot be edited or deleted." />
      <div className="toolbar">
        <div className="search-in grow"><Icon n="search" /><input type="search" value={q} onChange={(e) => { setQ(e.target.value); setOffset(0); }} placeholder="Action, detail, reference or person" aria-label="Search audit" /></div>
        <select value={entity} onChange={(e) => { setEntity(e.target.value); setOffset(0); }} aria-label="Record type">
          <option value="">All records</option>{["Visit", "Cart", "Issue note", "Feedback", "Feedback link", "Email", "Customer", "Sample", "Sample type", "Studio", "User", "Settings", "D&D", "Courier", "Job"].map((x) => <option key={x}>{x}</option>)}
        </select>
        <select value={grouped ? "person" : "time"} onChange={(e) => { setGrouped(e.target.value === "person"); setOffset(0); }} aria-label="View">
          <option value="person">Group by person</option><option value="time">All entries by time</option>
        </select>
      </div>
      {r.error ? <LoadError error={r.error} reload={r.reload} /> : !r.data ? <Loading /> : !grouped
        ? <><AuditTable rows={r.data.items} /><Pager total={r.data.total} limit={limit} offset={offset} onChange={setOffset} /></>
        : <>
          {groups.length > 1 && <div className="row-a ag-tools">
            <button type="button" className="btn ghost sm" onClick={() => setOpen(new Set(groups.map((g) => g.name)))}>Expand all</button>
            <button type="button" className="btn ghost sm" onClick={() => setOpen(new Set())}>Collapse all</button>
          </div>}
          {!groups.length ? <AuditTable rows={[]} /> : <div className="ag-list">{groups.map((g) => {
            const isOpen = open.has(g.name);
            const id = "ag-" + g.name.replace(/[^a-z0-9]+/gi, "-");
            return (
              <section key={g.name} className={`ag ${isOpen ? "is-open" : ""}`}>
                <button type="button" className="ag-head" aria-expanded={isOpen} aria-controls={id} onClick={() => toggle(g.name)}>
                  <span className="ag-caret" aria-hidden="true" />
                  <span className="ag-name">{g.name}</span>
                  <span className="ag-meta">{g.rows.length} {g.rows.length === 1 ? "entry" : "entries"} · last {fmtDateTime(g.rows[0].at)}</span>
                </button>
                {isOpen && <div id={id} className="ag-body"><AuditTable rows={g.rows} hideWho /></div>}
              </section>
            );
          })}</div>}
          <Pager total={r.data.total} limit={limit} offset={offset} onChange={setOffset} />
        </>}
    </>
  );
}
