import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { del, get, post, put } from "../api/client";
import type { Courier, Customer, DDEngagement, DDRow, Line, Page, Sample } from "../api/types";
import { PageHead } from "../components/Layout";
import { Badge, Btn, Callout, DDStatus, Empty, Field, FormModal, Icon, LoadError, Loading, Pager, Stars, Tabs, useLoad, useToast } from "../components/ui";
import { useAuth } from "../lib/auth";
import { BL_CATS, DD_CONTACT_TYPES, DD_TYPES } from "../lib/constants";
import { addDays, fmtDate, fmtDateTime, qtyFmt, todayIso } from "../lib/format";
import { BlacklistDialog } from "./Customers";
import { Activity, ReasonDialog, StaffFeedback } from "./Visit";

const TZ = "Asia/Kolkata";

export function DDDashboard() {
  const { can } = useAuth();
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState("work");
  const [f, setF] = useState({ q: "", status: "" });
  const [offset, setOffset] = useState(0);
  const [creating, setCreating] = useState<string | null>(params.get("new"));
  const dash = useLoad(() => get<{ today: string; follow_ups: DDRow[]; next_actions: DDRow[]; in_transit: DDRow[]; blacklisted: Customer[] }>("/dd/dashboard"), []);
  const list = useLoad(() => get<Page<DDRow>>("/dd/engagements", { ...f, limit: 50, offset }), [JSON.stringify(f), offset]);
  if (dash.error) return <LoadError error={dash.error} reload={dash.reload} />;
  const d = dash.data;
  const overdue = d ? d.follow_ups.filter((e) => e.follow_up_due! <= d.today) : [];
  return (
    <>
      <PageHead title="D&D" sub="Design & development engagements: samples, courier dispatch, delivery follow-up and next actions. Studio data is kept separate."
        actions={can("dd.edit") && <button className="btn primary" onClick={() => setCreating("")}><Icon n="plus" />New engagement</button>} />
      {d && <div className="figs">
        <div className={`fig-i ${overdue.length ? "is-warn" : ""}`}><b>{d.follow_ups.length}</b><span>delivery follow-ups open{overdue.length ? ` · ${overdue.length} due` : ""}</span></div>
        <div className="fig-i"><b>{d.next_actions.length}</b><span>next actions open</span></div>
        <div className="fig-i"><b>{d.in_transit.length}</b><span>dispatches in transit</span></div>
        <div className={`fig-i ${d.blacklisted.length ? "is-bad" : ""}`}><b>{d.blacklisted.length}</b><span>blacklisted customers</span></div>
      </div>}
      <Tabs tabs={[["work", "My work"], ["all", "All engagements"], ["bl", "Blacklist"]]} value={tab} onChange={setTab} />
      {tab === "work" && (!d ? <Loading /> : (
        <div className="cols">
          <section className="panel"><div className="p-head"><h2>Delivery follow-ups</h2></div><DDTable rows={d.follow_ups} show="fu" today={d.today} /></section>
          <section className="panel"><div className="p-head"><h2>Next actions</h2></div><DDTable rows={d.next_actions} show="na" today={d.today} /></section>
          <section className="panel"><div className="p-head"><h2>In transit</h2></div><DDTable rows={d.in_transit} show="tr" today={d.today} /></section>
        </div>))}
      {tab === "all" && (
        <>
          <div className="toolbar">
            <div className="search-in grow"><Icon n="search" /><input type="search" value={f.q} onChange={(e) => { setF({ ...f, q: e.target.value }); setOffset(0); }} placeholder="Engagement number, customer or company" aria-label="Search engagements" /></div>
            <select value={f.status} onChange={(e) => { setF({ ...f, status: e.target.value }); setOffset(0); }} aria-label="Status"><option value="">All</option><option>Open</option><option>Closed</option></select>
          </div>
          {list.error ? <LoadError error={list.error} /> : !list.data ? <Loading /> : <><DDTable rows={list.data.items} show="all" today={d?.today || todayIso(TZ)} /><Pager total={list.data.total} limit={50} offset={offset} onChange={setOffset} /></>}
        </>
      )}
      {tab === "bl" && (!d ? <Loading /> : !d.blacklisted.length ? <Empty>No blacklisted customers.</Empty> : (
        <div className="tbl-wrap"><table className="tbl stack"><thead><tr><th>Customer</th><th>Category</th><th>Reason</th><th>By</th></tr></thead>
          <tbody>{d.blacklisted.map((c) => <tr key={c.id}><td data-l="Customer"><Link to={`/customers/${c.id}`}>{c.name}</Link><div className="muted sm">{c.company}</div></td>
            <td data-l="Category">{BL_CATS[c.bl_category || ""]}</td><td className="wrap" data-l="Reason">{c.bl_reason}</td><td data-l="By">{c.bl_by}<div className="muted sm">{fmtDate(c.bl_at)}</div></td></tr>)}</tbody></table></div>))}
      {creating !== null && <NewEngagement customerId={creating} onClose={() => { setCreating(null); if (params.get("new")) setParams({}); }} onDone={(e) => nav(`/dd/${e.id}`)} />}
    </>
  );
}

function DDTable({ rows, show, today }: { rows: DDRow[]; show: "fu" | "na" | "tr" | "all"; today: string }) {
  if (!rows.length) return <div className="empty sm"><p className="muted">Nothing here.</p></div>;
  return (
    <div className="tbl-wrap"><table className="tbl stack">
      <thead><tr><th>Engagement</th><th>Customer</th>{show === "all" && <><th>Date</th><th>Type</th><th className="num">Samples</th></>}
        {(show === "all" || show === "tr") && <th>Dispatch</th>}{show === "fu" && <th>Follow-up due</th>}{show === "na" && <th>Next action</th>}{show === "all" && <th>Status</th>}</tr></thead>
      <tbody>{rows.map((e) => (
        <tr key={e.id}>
          <td data-l="Engagement"><Link to={`/dd/${e.id}`}>{e.no}</Link></td>
          <td data-l="Customer">{e.customer.name} <DDStatus status={e.customer.dd_status} cat={e.customer.bl_category} /><div className="muted sm">{e.customer.company}</div></td>
          {show === "all" && <><td data-l="Date">{fmtDate(e.date)}</td><td data-l="Type">{e.type}</td><td className="num" data-l="Samples">{e.samples}</td></>}
          {(show === "all" || show === "tr") && <td data-l="Dispatch">{e.courier ? <>{e.courier} {e.tracking_no}<div className="muted sm">{e.delivered ? `Delivered ${fmtDate(e.delivered)}` : "In transit"}</div></> : <span className="muted">–</span>}</td>}
          {show === "fu" && <td data-l="Follow-up due">{e.follow_up_due! <= today ? <span className="warn-t">{fmtDate(e.follow_up_due)} · due</span> : fmtDate(e.follow_up_due)}</td>}
          {show === "na" && e.next_action && <td data-l="Next action">{e.next_action.text}<div className={`sm ${e.next_action.due <= today ? "warn-t" : "muted"}`}>{e.next_action.owner} · {fmtDate(e.next_action.due)}</div></td>}
          {show === "all" && <td data-l="Status"><Badge text={e.status} /></td>}
        </tr>))}
      </tbody></table></div>
  );
}

function NewEngagement({ customerId, onClose, onDone }: { customerId: string; onClose: () => void; onDone: (e: DDEngagement) => void }) {
  const { can } = useAuth();
  const [cust, setCust] = useState<Customer | null>(null);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Customer[]>([]);
  const [f, setF] = useState({ date: todayIso(TZ), type: "", contact: "", purpose: "", notes: "", override_reason: "" });
  useEffect(() => { if (customerId) get<Customer>(`/customers/${customerId}`).then(setCust).catch(() => {}); }, [customerId]);
  useEffect(() => {
    if (q.trim().length < 2) return setHits([]);
    const t = setTimeout(() => get<Page<Customer>>("/customers", { q, limit: 8 }).then((r) => setHits(r.items)), 250);
    return () => clearTimeout(t);
  }, [q]);
  const bl = cust?.dd_status === "Blacklisted";
  return (
    <FormModal title="New D&D engagement" submitLabel="Create engagement" onClose={onClose}
      onSubmit={async () => onDone(await post<DDEngagement>("/dd/engagements", { ...f, customer_id: cust?.id }))}>
      {!cust ? (
        <>
          <Field label="Customer" req><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, company, email or mobile" autoFocus /></Field>
          {hits.length > 0 && <div className="cres">{hits.map((c) => <button type="button" key={c.id} className="cres-i" onClick={() => setCust(c)}><b>{c.name}</b> <DDStatus status={c.dd_status} cat={c.bl_category} /><span className="muted">{c.company} · {c.city}</span></button>)}</div>}
        </>
      ) : (
        <div className="picked"><div><b>{cust.name}</b> <DDStatus status={cust.dd_status} cat={cust.bl_category} /><div className="muted sm">{cust.company}</div></div>
          <button type="button" className="btn sm ghost" onClick={() => setCust(null)}>Change</button></div>
      )}
      {bl && (can("dd.override")
        ? <><Callout tone="bad">{cust!.name} is blacklisted ({BL_CATS[cust!.bl_category || ""]}): {cust!.bl_reason}. Give a reason to record a new engagement.</Callout>
          <Field label="Override reason" req><input value={f.override_reason} onChange={(e) => setF({ ...f, override_reason: e.target.value })} maxLength={500} /></Field></>
        : <Callout tone="bad">{cust!.name} is blacklisted ({BL_CATS[cust!.bl_category || ""]}). Only a Super Admin can record a new engagement.</Callout>)}
      <div className="grid2">
        <Field label="Date" req><input type="date" value={f.date} max={todayIso(TZ)} onChange={(e) => setF({ ...f, date: e.target.value })} /></Field>
        <Field label="Type" req><select value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}><option value="">Select</option>{DD_TYPES.map((t) => <option key={t}>{t}</option>)}</select></Field>
        <Field label="Contact person"><input value={f.contact} onChange={(e) => setF({ ...f, contact: e.target.value })} maxLength={80} /></Field>
        <Field label="Purpose"><input value={f.purpose} onChange={(e) => setF({ ...f, purpose: e.target.value })} maxLength={200} /></Field>
        <Field label="Notes" span2><textarea rows={3} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} maxLength={1000} /></Field>
      </div>
    </FormModal>
  );
}

/* =============================== ENGAGEMENT DETAIL =============================== */
export function DDDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const toast = useToast();
  const r = useLoad(() => get<DDEngagement>(`/dd/engagements/${id}`), [id]);
  const [dlg, setDlg] = useState("");
  const [fbLine, setFbLine] = useState<Line | null>(null);
  const [tab, setTab] = useState("main");
  const [sq, setSq] = useState("");
  const [found, setFound] = useState<Sample[]>([]);
  useEffect(() => {
    if (sq.trim().length < 2) return setFound([]);
    const t = setTimeout(() => get<Page<Sample>>("/samples", { q: sq, limit: 6 }).then((x) => setFound(x.items)), 250);
    return () => clearTimeout(t);
  }, [sq]);
  if (r.error) return <LoadError error={r.error} reload={r.reload} />;
  if (!r.data) return <Loading />;
  const e = r.data;
  const set = (x: DDEngagement) => r.setData(x);
  const open = e.status === "Open";
  const edit = can("dd.edit");
  const locked = !!e.dispatch;
  const fu = e.dispatch?.follow_up;
  const na = e.next_action_full;
  return (
    <>
      <PageHead back={{ to: "/dd", label: "D&D" }} title={<>{e.no} <Badge text={e.status} /></>}
        sub={<><Link to={`/customers/${e.customer.id}`}>{e.customer.name}</Link>{e.customer.company && ` · ${e.customer.company}`} · {e.type} · {fmtDate(e.date)} · by {e.created_by}</>}
        actions={<>
          {edit && open && <button className="btn" onClick={() => setDlg("header")}><Icon n="edit" />Edit details</button>}
          {edit && can("dd.blacklist") && <button className="btn" onClick={() => setDlg("bl")}>D&amp;D status</button>}
          {edit && open && <button className="btn" onClick={() => setDlg("close")}>Close engagement</button>}
          {!open && can("dd.override") && <button className="btn" onClick={() => setDlg("reopen")}>Reopen</button>}
        </>} />
      {e.customer_current.dd_status === "Blacklisted" && <Callout tone="bad">Customer blacklisted ({BL_CATS[e.customer_current.bl_category || ""]}): {e.customer_current.bl_reason}</Callout>}
      {e.blacklist_override && <Callout sm>Recorded for a blacklisted customer. Override: {e.blacklist_override}</Callout>}
      {e.closed && <Callout tone="">Closed by {e.closed.by} on {fmtDateTime(e.closed.at)}: {e.closed.outcome}</Callout>}
      {fu && !fu.done_at && (
        <div className={`callout ${fu.due <= todayIso(TZ) ? "warn" : ""}`}><Icon n="clock" />
          <span>Delivery follow-up due <b>{fmtDate(fu.due)}</b> ({fu.days} days after delivery).</span>
          {edit && <button className="btn sm primary" onClick={() => setDlg("fu")}>Complete follow-up</button>}
        </div>
      )}
      <Tabs tabs={[["main", "Engagement"], ["activity", "Activity"]]} value={tab} onChange={setTab} />
      {tab === "activity" ? <Activity url={`/dd/engagements/${e.id}/activity`} /> : (
        <div className="dd-g">
          <div>
            <section className="panel">
              <div className="p-head"><h2>Samples ({e.sample_items.length})</h2>{locked && <span className="muted sm">Locked after dispatch</span>}</div>
              {edit && open && !locked && <div className="pad">
                <input value={sq} onChange={(x) => setSq(x.target.value)} placeholder="Add a sample: search code or name" aria-label="Add a sample" />
                {found.length > 0 && <div className="cres">{found.map((s) => <button key={s.id} className="cres-i" onClick={async () => { set(await post(`/dd/engagements/${e.id}/samples`, { sample_id: s.id, version: e.version })); setSq(""); }}><b>{s.code}</b> {s.name}<span className="muted">{s.type.name}</span></button>)}</div>}
              </div>}
              {e.sample_items.length ? <div className="tbl-wrap"><table className="tbl stack">
                <thead><tr><th>Sample</th><th className="num">Qty</th><th>Feedback</th><th></th></tr></thead>
                <tbody>{e.sample_items.map((l) => (
                  <tr key={l.id}>
                    <td data-l="Sample"><b>{l.code}</b> {l.name}<div className="muted sm">{l.type}</div></td>
                    <td className="num" data-l="Qty">{qtyFmt(l.qty, l.unit)}</td>
                    <td data-l="Feedback">{l.feedback.status === "Received"
                      ? <><Stars n={l.feedback.rating || 0} /> {l.feedback.interest}<div className="muted sm">{l.feedback.by}, {l.feedback.channel}{l.feedback.comment ? ` – “${l.feedback.comment}”` : ""}</div></>
                      : <Badge text="Pending" />}</td>
                    <td className="act"><div className="row-a">
                      {edit && l.feedback.status !== "Received" && <button className="btn sm" onClick={() => setFbLine(l)}>Record feedback</button>}
                      {edit && open && !locked && <Btn kind="sm ghost" onClick={async () => set(await del(`/dd/engagements/${e.id}/samples/${l.id}`, { version: e.version }))}>Remove</Btn>}
                    </div></td>
                  </tr>))}
                </tbody></table></div> : <div className="empty sm"><p className="muted">No samples yet.</p></div>}
            </section>
            <section className="panel">
              <div className="p-head"><h2>Contact log</h2>{edit && <button className="btn sm" onClick={() => setDlg("contact")}><Icon n="plus" />Log contact</button>}</div>
              {e.contacts.length ? <ul className="log pad">{e.contacts.map((c, i) => <li key={i}><b>{c.type}</b> <span className="muted sm">{c.by} · {fmtDateTime(c.at)}</span><p>{c.note}</p></li>)}</ul>
                : <div className="empty sm"><p className="muted">No contacts logged.</p></div>}
            </section>
          </div>
          <div>
            <section className="panel pad">
              <div className="p-head"><h2>Dispatch</h2>{edit && e.sample_items.length > 0 && <button className="btn sm" onClick={() => setDlg("dispatch")}>{e.dispatch ? "Edit dispatch" : "Record dispatch"}</button>}</div>
              {e.dispatch ? <dl className="kv">
                <dt>Courier</dt><dd>{e.dispatch.courier}</dd>
                <dt>Tracking number</dt><dd><b>{e.dispatch.tracking_no}</b>{e.dispatch.tracking_url && <> · <a href={e.dispatch.tracking_url} target="_blank" rel="noopener noreferrer" onClick={() => navigator.clipboard?.writeText(e.dispatch!.tracking_no)}>Open {e.dispatch.courier} tracking</a></>}</dd>
                <dt>Address</dt><dd>{e.dispatch.address}</dd>
                <dt>Dispatched</dt><dd>{fmtDate(e.dispatch.dispatch_date)}</dd>
                <dt>Delivered</dt><dd>{e.dispatch.delivered_date ? fmtDate(e.dispatch.delivered_date) : <span className="muted">In transit</span>}</dd>
                {fu && <><dt>Follow-up</dt><dd>{fu.done_at ? <>Done {fmtDate(fu.done_at)} by {fu.by}: {fu.outcome}</> : <>Due {fmtDate(fu.due)}</>}</dd></>}
              </dl> : <p className="muted">Not dispatched yet. Add samples, then record the courier and tracking number.</p>}
              {e.dispatch?.tracking_url && <p className="muted sm">The tracking number is copied when you open the courier page, in case the page asks for it.</p>}
            </section>
            <section className="panel pad">
              <div className="p-head"><h2>Next action</h2>{edit && open && <button className="btn sm" onClick={() => setDlg("na")}>{na && !na.done_at ? "Change" : "Set next action"}</button>}</div>
              {na ? <>
                <div className="na-t">{na.text}</div>
                <p className="muted sm">{na.owner} · due {fmtDate(na.due)} · set by {na.set_by}</p>
                {na.done_at ? <p className="sm"><Badge text="Completed" /> {na.done_by}, {fmtDate(na.done_at)}: {na.done_note}</p>
                  : edit && <button className="btn sm" onClick={() => setDlg("nadone")}><Icon n="check" />Mark done</button>}
              </> : <p className="muted">No next action.</p>}
            </section>
            <section className="panel pad">
              <div className="p-head"><h2>Order reference</h2>{edit && <button className="btn sm" onClick={() => setDlg("order")}>{e.order_ref ? "Edit" : "Add"}</button>}</div>
              {e.order_ref ? <><b>{e.order_ref}</b>{e.order_details && <p>{e.order_details}</p>}</> : <p className="muted">No order recorded.</p>}
              <p className="muted sm">Reference only. Orders are processed outside this system.</p>
            </section>
            <section className="panel pad"><h2>Details</h2><dl className="kv"><dt>Contact</dt><dd>{e.contact || "–"}</dd><dt>Purpose</dt><dd>{e.purpose || "–"}</dd><dt>Notes</dt><dd>{e.notes || "–"}</dd></dl></section>
          </div>
        </div>
      )}
      {fbLine && <StaffFeedback title={`Feedback for ${fbLine.code}`} onClose={() => setFbLine(null)} submit={async (b) => { set(await post(`/dd/engagements/${e.id}/samples/${fbLine.id}/feedback`, b)); toast("Feedback recorded."); }} />}
      {dlg === "dispatch" && <DispatchDialog e={e} onClose={() => setDlg("")} onDone={(x) => { set(x); toast("Dispatch saved."); }} />}
      {dlg === "fu" && <FollowUpDialog e={e} onClose={() => setDlg("")} onDone={(x) => { set(x); toast("Follow-up completed."); }} />}
      {dlg === "na" && <NextActionDialog title="Next action" onClose={() => setDlg("")} submit={async (n) => { set(await put(`/dd/engagements/${e.id}/next-action`, n)); toast("Next action set."); }} />}
      {dlg === "nadone" && <ReasonDialog title="Mark the next action done" label="What was done?" submit="Mark done" onClose={() => setDlg("")} onSubmit={async (note) => { set(await post(`/dd/engagements/${e.id}/next-action/done`, { note })); }} />}
      {dlg === "order" && <OrderDialog e={e} onClose={() => setDlg("")} onDone={set} />}
      {dlg === "contact" && <ContactDialog onClose={() => setDlg("")} submit={async (b) => set(await post(`/dd/engagements/${e.id}/contacts`, b))} />}
      {dlg === "close" && <ReasonDialog title={`Close ${e.no}?`} label="Closing outcome" submit="Close engagement" info="Closed engagements can only be reopened by a Super Admin." onClose={() => setDlg("")} onSubmit={async (outcome) => { set(await post(`/dd/engagements/${e.id}/close`, { outcome })); toast("Engagement closed."); }} />}
      {dlg === "reopen" && <ReasonDialog title={`Reopen ${e.no}?`} label="Reason for reopening" submit="Reopen" onClose={() => setDlg("")} onSubmit={async (reason) => { set(await post(`/dd/engagements/${e.id}/reopen`, { reason })); toast("Engagement reopened."); }} />}
      {dlg === "header" && <HeaderDialog e={e} onClose={() => setDlg("")} onDone={set} />}
      {dlg === "bl" && <BlacklistDialog c={e.customer_current} onClose={() => setDlg("")} onDone={() => r.reload()} />}
    </>
  );
}

function DispatchDialog({ e, onClose, onDone }: { e: DDEngagement; onClose: () => void; onDone: (x: DDEngagement) => void }) {
  const couriers = useLoad(() => get<Courier[]>("/couriers"), []);
  const x = e.dispatch;
  const [f, setF] = useState({ courier_id: x?.courier_id || "", tracking_no: x?.tracking_no || "", address: x?.address || "", dispatch_date: x?.dispatch_date || todayIso(TZ), delivered_date: x?.delivered_date || "" });
  const set = (k: keyof typeof f) => (ev: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: ev.target.value });
  return (
    <FormModal title={x ? "Edit dispatch" : "Record dispatch"} submitLabel="Save dispatch" onClose={onClose}
      onSubmit={async () => onDone(await put<DDEngagement>(`/dd/engagements/${e.id}/dispatch`, { ...f, delivered_date: f.delivered_date || null }))}>
      <p className="muted sm">Samples are locked once a dispatch is recorded. Entering the delivery date starts the follow-up.</p>
      <div className="grid2">
        <Field label="Courier" req><select value={f.courier_id} onChange={set("courier_id")}><option value="">Select</option>{(couriers.data || []).filter((c) => c.active || c.id === f.courier_id).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
        <Field label="Tracking number" req><input value={f.tracking_no} onChange={set("tracking_no")} maxLength={30} /></Field>
        <Field label="Delivery address" req span2><textarea rows={2} value={f.address} onChange={set("address")} maxLength={400} /></Field>
        <Field label="Dispatch date" req><input type="date" value={f.dispatch_date} max={todayIso(TZ)} onChange={set("dispatch_date")} /></Field>
        <Field label="Actual delivery date" hint="Leave empty while in transit."><input type="date" value={f.delivered_date} min={f.dispatch_date} max={todayIso(TZ)} onChange={set("delivered_date")} /></Field>
      </div>
    </FormModal>
  );
}

function NextActionFields({ n, setN }: { n: { text: string; due: string; owner_id: string }; setN: (n: { text: string; due: string; owner_id: string }) => void }) {
  const owners = useLoad(() => get<{ id: string; name: string }[]>("/users/owners"), []);
  return (
    <div className="grid2">
      <Field label="Next action" req span2><input value={n.text} onChange={(e) => setN({ ...n, text: e.target.value })} maxLength={300} /></Field>
      <Field label="Due" req><input type="date" value={n.due} min={todayIso(TZ)} onChange={(e) => setN({ ...n, due: e.target.value })} /></Field>
      <Field label="Owner" req><select value={n.owner_id} onChange={(e) => setN({ ...n, owner_id: e.target.value })}><option value="">Select</option>{(owners.data || []).map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select></Field>
    </div>
  );
}

function NextActionDialog({ title, onClose, submit }: { title: string; onClose: () => void; submit: (n: { text: string; due: string; owner_id: string }) => Promise<void> }) {
  const { me } = useAuth();
  const [n, setN] = useState({ text: "", due: addDays(todayIso(TZ), 3), owner_id: me!.id });
  return <FormModal title={title} submitLabel="Save next action" onClose={onClose} onSubmit={() => submit(n)}><NextActionFields n={n} setN={setN} /></FormModal>;
}

function FollowUpDialog({ e, onClose, onDone }: { e: DDEngagement; onClose: () => void; onDone: (x: DDEngagement) => void }) {
  const { me } = useAuth();
  const [outcome, setOutcome] = useState("");
  const [withNa, setWithNa] = useState(false);
  const [n, setN] = useState({ text: "", due: addDays(todayIso(TZ), 3), owner_id: me!.id });
  return (
    <FormModal title="Complete delivery follow-up" submitLabel="Complete follow-up" onClose={onClose}
      onSubmit={async () => onDone(await post<DDEngagement>(`/dd/engagements/${e.id}/follow-up`, { outcome, next_action: withNa ? n : null }))}>
      <Field label="Outcome" req><textarea rows={3} value={outcome} onChange={(x) => setOutcome(x.target.value)} maxLength={500} placeholder="For example: received in good condition; buyer reviewing" /></Field>
      <label className="chk-row"><input type="checkbox" checked={withNa} onChange={(x) => setWithNa(x.target.checked)} />Set a next action</label>
      {withNa && <NextActionFields n={n} setN={setN} />}
    </FormModal>
  );
}

function OrderDialog({ e, onClose, onDone }: { e: DDEngagement; onClose: () => void; onDone: (x: DDEngagement) => void }) {
  const [f, setF] = useState({ order_ref: e.order_ref, order_details: e.order_details });
  return (
    <FormModal title="Order reference" submitLabel="Save" onClose={onClose} onSubmit={async () => onDone(await put<DDEngagement>(`/dd/engagements/${e.id}/order`, f))}>
      <Field label="Order reference"><input value={f.order_ref} onChange={(x) => setF({ ...f, order_ref: x.target.value })} maxLength={40} /></Field>
      <Field label="Details"><textarea rows={3} value={f.order_details} onChange={(x) => setF({ ...f, order_details: x.target.value })} maxLength={500} /></Field>
    </FormModal>
  );
}

function ContactDialog({ onClose, submit }: { onClose: () => void; submit: (b: { type: string; note: string }) => Promise<unknown> }) {
  const [f, setF] = useState({ type: "Call", note: "" });
  return (
    <FormModal title="Log contact" submitLabel="Add to log" onClose={onClose} onSubmit={() => submit(f)}>
      <Field label="Type"><select value={f.type} onChange={(x) => setF({ ...f, type: x.target.value })}>{DD_CONTACT_TYPES.map((t) => <option key={t}>{t}</option>)}</select></Field>
      <Field label="Note" req><textarea rows={3} value={f.note} onChange={(x) => setF({ ...f, note: x.target.value })} maxLength={1000} /></Field>
    </FormModal>
  );
}

function HeaderDialog({ e, onClose, onDone }: { e: DDEngagement; onClose: () => void; onDone: (x: DDEngagement) => void }) {
  const [f, setF] = useState({ date: e.date, type: e.type, contact: e.contact, purpose: e.purpose, notes: e.notes });
  return (
    <FormModal title="Edit engagement" submitLabel="Save" onClose={onClose} onSubmit={async () => onDone(await put<DDEngagement>(`/dd/engagements/${e.id}`, { ...f, version: e.version }))}>
      <div className="grid2">
        <Field label="Date" req><input type="date" value={f.date} max={todayIso(TZ)} onChange={(x) => setF({ ...f, date: x.target.value })} /></Field>
        <Field label="Type" req><select value={f.type} onChange={(x) => setF({ ...f, type: x.target.value })}>{DD_TYPES.map((t) => <option key={t}>{t}</option>)}</select></Field>
        <Field label="Contact person"><input value={f.contact} onChange={(x) => setF({ ...f, contact: x.target.value })} /></Field>
        <Field label="Purpose"><input value={f.purpose} onChange={(x) => setF({ ...f, purpose: x.target.value })} /></Field>
        <Field label="Notes" span2><textarea rows={3} value={f.notes} onChange={(x) => setF({ ...f, notes: x.target.value })} /></Field>
      </div>
    </FormModal>
  );
}
