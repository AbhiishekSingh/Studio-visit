import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { get } from "../api/client";
import type { Page, Studio, Visit, VisitRow } from "../api/types";
import { PageHead } from "../components/Layout";
import { Badge, Empty, Icon, LoadError, Loading, Modal, Pager, useLoad } from "../components/ui";
import { useAuth } from "../lib/auth";
import { fmtDate, fmtDateTime, qtyFmt } from "../lib/format";

const LIMIT = 50;
const EMPTY_F = { q: "", state: "open", studio_id: "", person_id: "", date_from: "", date_to: "", idle_days: "", sort: "recent" };

interface DraftRow extends Omit<VisitRow, "customer"> {
  customer: { id: string; code: string; name: string; company: string; email: string; mobile: string };
  created_at: string; last_change_at: string; contact: string;
  cancel: { reason: string; at: string; by: string } | null;
}

function idle(iso: string): string {
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  return days <= 0 ? "today" : days === 1 ? "1 day" : `${days} days`;
}

export function Drafts() {
  const { me } = useAuth();
  const [f, setF] = useState(EMPTY_F);
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const studios = useLoad(() => get<Studio[]>("/studios"), []);
  const people = useLoad(() => get<{ id: string; name: string }[]>("/visits/drafts/people"), []);
  const r = useLoad(() => get<Page<DraftRow>>("/visits/drafts", { ...f, limit: LIMIT, offset }), [JSON.stringify(f), offset]);
  const set = (k: keyof typeof EMPTY_F) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => { setF({ ...f, [k]: e.target.value }); setOffset(0); };
  const mine = (studios.data || []).filter((s) => me!.studio_ids.includes(s.id));
  const changed = JSON.stringify(f) !== JSON.stringify(EMPTY_F);
  const cancelled = f.state !== "open";
  return (
    <>
      <PageHead title="Drafts" sub="Carts that were started but not issued yet, at the studios you can access. Select a draft to see everything in it." />
      <div className="toolbar">
        <div className="search-in grow"><Icon n="search" /><input type="search" value={f.q} onChange={set("q")} placeholder="Visit number, customer name, phone, email, company or purpose" aria-label="Search drafts" /></div>
        <select value={f.state} onChange={set("state")} aria-label="Status">
          <option value="open">Open drafts</option><option value="cancelled">Cancelled drafts</option><option value="all">Open and cancelled</option>
        </select>
        <select value={f.sort} onChange={set("sort")} aria-label="Sort">
          <option value="recent">Latest change first</option><option value="oldest">Oldest change first</option><option value="visit_date">Visit date</option>
        </select>
      </div>
      <div className="toolbar">
        {mine.length > 1 && <select value={f.studio_id} onChange={set("studio_id")} aria-label="Studio"><option value="">All my studios</option>{mine.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
        <select value={f.person_id} onChange={set("person_id")} aria-label="Started or changed by"><option value="">Started or changed by anyone</option>{(people.data || []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
        <select value={f.idle_days} onChange={set("idle_days")} aria-label="Untouched for">
          <option value="">Any last change</option>{[1, 3, 7, 14, 30].map((d) => <option key={d} value={d}>Untouched for {d}+ day{d === 1 ? "" : "s"}</option>)}
        </select>
        <label className="date-f">Visit from <input type="date" value={f.date_from} onChange={set("date_from")} /></label>
        <label className="date-f">To <input type="date" value={f.date_to} onChange={set("date_to")} /></label>
        {changed && <button type="button" className="btn ghost sm" onClick={() => { setF(EMPTY_F); setOffset(0); }}>Clear filters</button>}
      </div>
      {r.error ? <LoadError error={r.error} reload={r.reload} /> : !r.data ? <Loading /> : !r.data.items.length
        ? <Empty>{changed ? "No drafts match these filters." : "No open drafts. Every started cart has been issued or cancelled."}</Empty>
        : <>
          <div className="tbl-wrap"><table className="tbl stack draft-tbl">
            <thead><tr><th>Visit</th><th>Customer</th><th>Contact</th><th>Studio</th><th>Visit date</th><th className="num">Lines</th><th>Started by</th><th>Last change</th>{cancelled && <th>Status</th>}</tr></thead>
            <tbody>{r.data.items.map((d) => (
              <tr key={d.id} className="row-open" tabIndex={0} onClick={() => setOpen(d.id)}
                onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), setOpen(d.id))} aria-label={`Show details of draft ${d.no}`}>
                <td data-l="Visit"><b>{d.no}</b><div className="muted sm">{d.purpose}</div></td>
                <td data-l="Customer">{d.customer.name}{d.customer.company && <div className="muted sm">{d.customer.company}</div>}</td>
                <td data-l="Contact"><div className="sm">{d.customer.mobile}</div><div className="muted sm">{d.customer.email || "No email"}</div></td>
                <td data-l="Studio">{d.studio.name}</td>
                <td data-l="Visit date">{fmtDate(d.visit_date)}</td>
                <td className="num" data-l="Lines">{d.lines}</td>
                <td data-l="Started by">{d.created_by}<div className="muted sm">{fmtDateTime(d.created_at)}</div></td>
                <td data-l="Last change">{d.last_edited_by || d.created_by}<div className="muted sm">{fmtDateTime(d.last_change_at)} · {idle(d.last_change_at)}</div></td>
                {cancelled && <td data-l="Status"><Badge text={d.status} /></td>}
              </tr>))}
            </tbody></table></div>
          <Pager total={r.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
        </>}
      {open && <DraftDetail id={open} onClose={() => setOpen(null)} />}
    </>
  );
}

function DraftDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const nav = useNavigate();
  const r = useLoad(() => get<Visit>(`/visits/${id}`), [id]);
  const v = r.data;
  const c = v?.customer_current;
  return (
    <Modal title={v ? `Draft ${v.no}` : "Draft"} size="wide" onClose={onClose}
      footer={v && <>
        <button type="button" className="btn" onClick={onClose}>Close</button>
        {v.status === "Draft" && <button type="button" className="btn primary" onClick={() => nav(`/visit/${v.id}`)}>Open draft</button>}
      </>}>
      {r.error ? <LoadError error={r.error} reload={r.reload} /> : !v || !c ? <Loading /> : <div className="draft-d">
        <div className="row-a"><Badge text={v.status} /><span className="muted sm">{v.studio.name} · visit on {fmtDate(v.visit_date)}</span></div>
        <h3 className="dd-h">Customer</h3>
        <dl className="facts">
          <div><dt>Name</dt><dd><Link to={`/customers/${c.id}`}>{c.name}</Link> <span className="muted sm">{c.code}</span></dd></div>
          <div><dt>Company</dt><dd>{c.company || "–"}</dd></div>
          <div><dt>Phone</dt><dd>{c.mobile}</dd></div>
          <div><dt>Email</dt><dd>{c.email || <span className="warn-t">No email: add one before issuing</span>}</dd></div>
          <div><dt>City</dt><dd>{c.city || "–"}</dd></div>
          <div><dt>Contact person at visit</dt><dd>{v.contact || "–"}</dd></div>
        </dl>
        <h3 className="dd-h">Visit</h3>
        <dl className="facts">
          <div><dt>Purpose</dt><dd>{v.purpose}</dd></div>
          <div><dt>Started by</dt><dd>{v.created_by}</dd></div>
          <div><dt>Last change</dt><dd>{v.last_edited_by || v.created_by}{v.last_edited_at && `, ${fmtDateTime(v.last_edited_at)}`}</dd></div>
          <div><dt>Draft saved</dt><dd>{v.saved_at ? fmtDateTime(v.saved_at) : "Not saved yet"}</dd></div>
          {v.remarks && <div className="span2"><dt>Remarks</dt><dd>{v.remarks}</dd></div>}
          {v.override && <div className="span2"><dt>Continued despite pending feedback</dt><dd>{v.override.by}, {fmtDateTime(v.override.at)}: {v.override.pending} sample(s) awaiting feedback{v.override.reason && ` – ${v.override.reason}`}</dd></div>}
          {v.cancel && <div className="span2"><dt>Cancelled</dt><dd>{v.cancel.by}, {fmtDateTime(v.cancel.at)}: {v.cancel.reason}{v.cancel.remarks && ` – ${v.cancel.remarks}`}</dd></div>}
        </dl>
        <h3 className="dd-h">Samples in the cart ({v.line_items.length})</h3>
        {!v.line_items.length ? <Empty>The cart is empty.</Empty> : <div className="tbl-wrap"><table className="tbl stack">
          <thead><tr><th>Code</th><th>Sample</th><th>Type</th><th className="num">Quantity</th></tr></thead>
          <tbody>{v.line_items.map((l) => (
            <tr key={l.id}>
              <td data-l="Code"><b>{l.code}</b></td>
              <td data-l="Sample">{l.name}{!l.sample_active && <div className="bad-t sm">No longer active. Remove it before issuing.</div>}</td>
              <td data-l="Type">{l.type}</td>
              <td className="num" data-l="Quantity">{qtyFmt(l.qty, l.unit)}</td>
            </tr>))}
          </tbody></table></div>}
      </div>}
    </Modal>
  );
}
