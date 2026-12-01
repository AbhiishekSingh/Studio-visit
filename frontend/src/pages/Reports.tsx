import { useState } from "react";
import { Link } from "react-router-dom";
import { download, get } from "../api/client";
import type { Studio } from "../api/types";
import { PageHead } from "../components/Layout";
import { Badge, Btn, Empty, LoadError, Loading, Progress, Tabs, useLoad } from "../components/ui";
import { useAuth } from "../lib/auth";
import { fmtDate, todayIso } from "../lib/format";

const KINDS: [string, string][] = [["studio-wise", "Studio-wise"], ["customer-wise", "Customer-wise"], ["pending-feedback", "Pending feedback"]];

export function Reports() {
  const { me } = useAuth();
  const [kind, setKind] = useState("studio-wise");
  const [f, setF] = useState({ date_from: "", date_to: "", studio_id: "", q: "" });
  const studios = useLoad(() => get<Studio[]>("/studios"), []);
  const r = useLoad(() => get<any[]>(`/reports/${kind}`, { ...f, q: kind === "customer-wise" ? f.q : "" }), [kind, JSON.stringify(f)]);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const mine = (studios.data || []).filter((s) => me!.studio_ids.includes(s.id));
  return (
    <>
      <PageHead title="Reports" sub="Studio visits, samples issued and feedback, limited to the studios you can access." />
      <Tabs tabs={KINDS} value={kind} onChange={setKind} />
      <div className="toolbar">
        <label className="date-f">From <input type="date" value={f.date_from} onChange={set("date_from")} /></label>
        <label className="date-f">To <input type="date" value={f.date_to} onChange={set("date_to")} /></label>
        {mine.length > 1 && <select value={f.studio_id} onChange={set("studio_id")} aria-label="Studio"><option value="">All my studios</option>{mine.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
        {kind === "customer-wise" && <input type="search" className="grow" value={f.q} onChange={set("q")} placeholder="Customer or company" aria-label="Customer" />}
        <Btn onClick={() => download(`/reports/${kind}`, { ...f, format: "csv" }, `${kind}-${todayIso()}.csv`)}>Export CSV</Btn>
      </div>
      {r.error ? <LoadError error={r.error} reload={r.reload} /> : !r.data ? <Loading /> : !r.data.length ? <Empty>No data for these filters.</Empty> : (
        <div className="tbl-wrap">
          {kind === "studio-wise" && <table className="tbl stack"><thead><tr><th>Studio</th><th className="num">Visits</th><th className="num">Issued</th><th className="num">Drafts</th><th className="num">Cancelled</th><th className="num">Voided</th><th className="num">Customers</th><th className="num">Lines</th><th>Feedback</th></tr></thead>
            <tbody>{r.data.map((x) => <tr key={x.studio_id}><td data-l="Studio"><b>{x.studio}</b></td><td className="num">{x.visits}</td><td className="num">{x.issued}</td><td className="num">{x.drafts}</td><td className="num">{x.cancelled}</td><td className="num">{x.voided}</td><td className="num">{x.customers}</td><td className="num">{x.lines}</td>
              <td data-l="Feedback">{x.lines ? <><Progress got={x.received} total={x.lines} /> {x.feedback_rate}%</> : "–"}</td></tr>)}</tbody></table>}
          {kind === "customer-wise" && <table className="tbl stack"><thead><tr><th>Customer</th><th>Last visit</th><th className="num">Visits</th><th className="num">Issued</th><th className="num">Lines</th><th className="num">Pending</th><th>Feedback</th></tr></thead>
            <tbody>{r.data.map((x) => <tr key={x.customer_id}><td data-l="Customer"><Link to={`/customers/${x.customer_id}`}>{x.customer}</Link><div className="muted sm">{x.company}</div></td><td data-l="Last visit">{fmtDate(x.last_visit)}</td>
              <td className="num">{x.visits}</td><td className="num">{x.issued}</td><td className="num">{x.lines}</td><td className="num">{x.pending}</td><td data-l="Feedback">{x.lines ? `${x.feedback_rate}%` : "–"}</td></tr>)}</tbody></table>}
          {kind === "pending-feedback" && <table className="tbl stack"><thead><tr><th>Issue</th><th>Customer</th><th>Issued</th><th>Feedback</th><th>Link</th><th>Reminders sent</th><th>Next reminder</th></tr></thead>
            <tbody>{r.data.map((x) => <tr key={x.visit_id}><td data-l="Issue"><Link to={`/visit/${x.visit_id}`}>{x.issue_no}</Link><div className="muted sm">{x.studio}</div></td><td data-l="Customer">{x.customer}</td><td data-l="Issued">{fmtDate(x.issued_at)}</td>
              <td data-l="Feedback"><Badge text={x.status} /> <Progress got={x.lines - x.pending} total={x.lines} /></td><td data-l="Link">{x.link}</td>
              <td data-l="Reminders">{x.reminders_sent.length ? `Day ${x.reminders_sent.join(", ")}` : "None"}</td>
              <td data-l="Next">{x.next_reminder ? (x.next_reminder.overdue ? <span className="warn-t">Due now</span> : fmtDate(x.next_reminder.date)) : "–"}</td></tr>)}</tbody></table>}
        </div>
      )}
    </>
  );
}
