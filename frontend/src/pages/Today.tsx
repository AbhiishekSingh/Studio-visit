import { Link } from "react-router-dom";
import { get } from "../api/client";
import type { Page, VisitRow } from "../api/types";
import { PageHead } from "../components/Layout";
import { Badge, Icon, LoadError, Loading, Progress, useLoad } from "../components/ui";
import { useAuth } from "../lib/auth";
import { fmtDate, fmtDateTime } from "../lib/format";

type Pending = { visit_id: string; issue_no: string; studio: string; customer: string; issued_at: string; pending: number; lines: number; link: string; status: string; next_reminder: { day: number; date: string; overdue: boolean } | null };

export function Today() {
  const { me, can } = useAuth();
  const { data, error, loading, reload } = useLoad(async () => {
    const [drafts, pending] = await Promise.all([
      get<Page<VisitRow>>("/visits", { status: "Draft", limit: 50 }),
      can("reports.view") ? get<Pending[]>("/reports/pending-feedback") : Promise.resolve([] as Pending[]),
    ]);
    return { drafts, pending };
  }, []);
  if (loading && !data) return <Loading />;
  if (error) return <LoadError error={error} reload={reload} />;
  const { drafts, pending } = data!;
  const due = pending.filter((p) => p.next_reminder?.overdue);
  const lapsed = pending.filter((p) => p.link !== "open");
  const scope = me!.role === "SM" ? me!.studios.map((s) => s.name).join(", ") : "All studios";
  return (
    <>
      <PageHead title="Today" sub={`${scope} · ${fmtDate(new Date().toISOString())}`}
        actions={can("visit.create") && <Link to="/new-visit" className="btn primary"><Icon n="plus" />Start a visit</Link>} />
      <div className="figs">
        <div className="fig-i"><b>{drafts.total}</b><span>open drafts</span></div>
        <div className={`fig-i ${pending.length ? "is-warn" : ""}`}><b>{pending.reduce((a, p) => a + p.pending, 0)}</b><span>samples awaiting feedback</span></div>
        <div className={`fig-i ${due.length ? "is-warn" : ""}`}><b>{due.length}</b><span>reminders due</span></div>
        <div className={`fig-i ${lapsed.length ? "is-bad" : ""}`}><b>{lapsed.length}</b><span>links ended without feedback</span></div>
      </div>
      <div className="cols">
        <section className="panel">
          <div className="p-head"><h2>Open drafts</h2></div>
          {drafts.items.length ? (
            <div className="tbl-wrap"><table className="tbl stack"><thead><tr><th>Visit</th><th>Customer</th><th>Studio</th><th className="num">Lines</th><th>Last change</th></tr></thead>
              <tbody>{drafts.items.map((v) => (
                <tr key={v.id}><td data-l="Visit"><Link to={`/visit/${v.id}`}>{v.no}</Link></td><td data-l="Customer">{v.customer.name}</td><td data-l="Studio">{v.studio.name}</td>
                  <td className="num" data-l="Lines">{v.lines}</td><td data-l="Last change">{v.last_edited_by}<div className="muted sm">{fmtDateTime(v.last_edited_at)}</div></td></tr>))}
              </tbody></table></div>
          ) : <div className="empty sm"><p className="muted">No open drafts.</p></div>}
        </section>
        <section className="panel">
          <div className="p-head"><h2>Awaiting feedback</h2>{can("reports.view") && <Link to="/reports" className="lnk">Pending report</Link>}</div>
          {pending.length ? (
            <div className="tbl-wrap"><table className="tbl stack"><thead><tr><th>Issue</th><th>Customer</th><th>Feedback</th><th>Next reminder</th></tr></thead>
              <tbody>{pending.slice(0, 12).map((p) => (
                <tr key={p.visit_id}><td data-l="Issue"><Link to={`/visit/${p.visit_id}`}>{p.issue_no}</Link><div className="muted sm">{p.studio}</div></td>
                  <td data-l="Customer">{p.customer}</td><td data-l="Feedback"><Badge text={p.status} /> <Progress got={p.lines - p.pending} total={p.lines} /></td>
                  <td data-l="Next reminder">{p.next_reminder ? (p.next_reminder.overdue ? <span className="warn-t">Due now</span> : fmtDate(p.next_reminder.date)) : <span className="muted">–</span>}</td></tr>))}
              </tbody></table></div>
          ) : <div className="empty sm"><p className="muted">Nothing is waiting for feedback.</p></div>}
        </section>
      </div>
    </>
  );
}
