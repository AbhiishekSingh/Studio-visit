import { useState } from "react";
import { get, post } from "../api/client";
import type { AuditRow, Email, Page } from "../api/types";
import { PageHead } from "../components/Layout";
import { Btn, Icon, LoadError, Loading, Pager, useLoad, useToast } from "../components/ui";
import { useAuth } from "../lib/auth";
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

export function Audit() {
  const [q, setQ] = useState("");
  const [entity, setEntity] = useState("");
  const [offset, setOffset] = useState(0);
  const r = useLoad(() => get<Page<AuditRow>>("/audit", { q, entity, limit: 100, offset }), [q, entity, offset]);
  return (
    <>
      <PageHead title="Audit trail" sub="Who did what and when. Entries cannot be edited or deleted." />
      <div className="toolbar">
        <div className="search-in grow"><Icon n="search" /><input type="search" value={q} onChange={(e) => { setQ(e.target.value); setOffset(0); }} placeholder="Action, detail, reference or person" aria-label="Search audit" /></div>
        <select value={entity} onChange={(e) => { setEntity(e.target.value); setOffset(0); }} aria-label="Record type">
          <option value="">All records</option>{["Visit", "Cart", "Issue note", "Feedback", "Feedback link", "Email", "Customer", "Sample", "Sample type", "Studio", "User", "Settings", "D&D", "Courier", "Job"].map((x) => <option key={x}>{x}</option>)}
        </select>
      </div>
      {r.error ? <LoadError error={r.error} reload={r.reload} /> : !r.data ? <Loading /> : <><AuditTable rows={r.data.items} /><Pager total={r.data.total} limit={100} offset={offset} onChange={setOffset} /></>}
    </>
  );
}
