import { useState } from "react";
import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { Page, Studio, VisitRow } from "../api/types";
import { PageHead } from "../components/Layout";
import { Badge, Icon, LoadError, Loading, Pager, Progress, useLoad } from "../components/ui";
import { useAuth } from "../lib/auth";
import { fmtDate } from "../lib/format";

const LIMIT = 50;

export function Visits() {
  const { me, can } = useAuth();
  const [f, setF] = useState({ q: "", status: "", feedback: "", studio_id: "", date_from: "", date_to: "" });
  const [offset, setOffset] = useState(0);
  const studios = useLoad(() => get<Studio[]>("/studios"), []);
  const r = useLoad(() => get<Page<VisitRow>>("/visits", { ...f, limit: LIMIT, offset }), [JSON.stringify(f), offset]);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => { setF({ ...f, [k]: e.target.value }); setOffset(0); };
  const mine = (studios.data || []).filter((s) => me!.studio_ids.includes(s.id));
  return (
    <>
      <PageHead title="Studio visits" sub="Drafts, issued samples, voided issues and cancelled drafts at the studios you can access."
        actions={can("visit.create") && <Link className="btn primary" to="/new-visit"><Icon n="plus" />Start a visit</Link>} />
      <div className="toolbar">
        <div className="search-in grow"><Icon n="search" /><input type="search" value={f.q} onChange={set("q")} placeholder="Issue, visit number or customer" aria-label="Search visits" /></div>
        <select value={f.status} onChange={set("status")} aria-label="Status"><option value="">All statuses</option>{["Draft", "Issued", "Cancelled", "Voided"].map((s) => <option key={s}>{s}</option>)}</select>
        <select value={f.feedback} onChange={set("feedback")} aria-label="Feedback">
          <option value="">Any feedback</option><option value="Waiting">Waiting on feedback</option>
          {["Awaiting feedback", "Partially received", "Completed", "Expired", "Link revoked"].map((s) => <option key={s}>{s}</option>)}
        </select>
        {mine.length > 1 && <select value={f.studio_id} onChange={set("studio_id")} aria-label="Studio"><option value="">All my studios</option>{mine.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
        <label className="date-f">From <input type="date" value={f.date_from} onChange={set("date_from")} /></label>
        <label className="date-f">To <input type="date" value={f.date_to} onChange={set("date_to")} /></label>
        {Object.values(f).some(Boolean) && <button className="btn ghost sm" onClick={() => setF({ q: "", status: "", feedback: "", studio_id: "", date_from: "", date_to: "" })}>Clear</button>}
      </div>
      {r.error ? <LoadError error={r.error} reload={r.reload} /> : !r.data ? <Loading /> : !r.data.items.length ? (
        <div className="empty"><p className="muted">No visits match these filters.</p></div>
      ) : (
        <>
          <div className="tbl-wrap"><table className="tbl stack">
            <thead><tr><th>Issue / visit</th><th>Date</th><th>Studio</th><th>Customer</th><th className="num">Lines</th><th>Status</th><th>Feedback</th><th>Started by</th></tr></thead>
            <tbody>{r.data.items.map((v) => (
              <tr key={v.id}>
                <td data-l="Issue / visit"><Link to={`/visit/${v.id}`}>{v.ref}</Link>{v.issue_no && <div className="muted sm">{v.no}</div>}</td>
                <td data-l="Date">{fmtDate(v.visit_date)}</td><td data-l="Studio">{v.studio.name}</td>
                <td data-l="Customer"><Link to={`/customers/${v.customer.id}`}>{v.customer.name}</Link></td>
                <td className="num" data-l="Lines">{v.lines}</td><td data-l="Status"><Badge text={v.status} /></td>
                <td data-l="Feedback">{v.feedback_status && <><Badge text={v.feedback_status} /> <Progress got={v.received} total={v.lines} /></>}</td>
                <td data-l="Started by">{v.created_by}</td>
              </tr>))}
            </tbody></table></div>
          <Pager total={r.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
        </>
      )}
    </>
  );
}
