import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { get, post, put } from "../api/client";
import type { AuditRow, Customer, DDRow, Email, Page, PendingAlert, VisitRow } from "../api/types";
import { CustomerForm } from "../components/CustomerForm";
import { PageHead } from "../components/Layout";
import { Badge, Btn, Callout, DDStatus, Empty, Field, FormModal, Icon, LoadError, Loading, Pager, Progress, Radios, Stars, Tabs, useLoad, useToast } from "../components/ui";
import { useAuth } from "../lib/auth";
import { BL_CATS } from "../lib/constants";
import { fmtDate, qtyFmt } from "../lib/format";
import { AuditTable, EmailTable } from "./Visit";

const LIMIT = 50;

export function Customers() {
  const { me, can } = useAuth();
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("Active");
  const [offset, setOffset] = useState(0);
  const [add, setAdd] = useState(false);
  const r = useLoad(() => get<Page<Customer>>("/customers", { q, status, limit: LIMIT, offset }), [q, status, offset]);
  const studio = can("studio.view");
  return (
    <>
      <PageHead title="Customers"
        sub={me!.role === "SM" ? "Customers linked to your studios: their home studio, a visit there, or added by you." : "One customer master shared by Studio and D&D. Customers are deactivated, never deleted."}
        actions={can("customers.edit") && <button className="btn primary" onClick={() => setAdd(true)}><Icon n="plus" />New customer</button>} />
      <div className="toolbar">
        <div className="search-in grow"><Icon n="search" /><input type="search" value={q} onChange={(e) => { setQ(e.target.value); setOffset(0); }} placeholder="Name, company, email or mobile" aria-label="Search customers" /></div>
        <select value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }} aria-label="Status"><option>Active</option><option>Inactive</option><option value="All">All</option></select>
      </div>
      {r.error ? <LoadError error={r.error} reload={r.reload} /> : !r.data ? <Loading /> : !r.data.items.length ? <Empty>No customers match.</Empty> : (
        <>
          <div className="tbl-wrap"><table className="tbl stack">
            <thead><tr><th>Name</th><th>Company</th><th>Email</th><th>Mobile</th><th>City</th>{studio && <><th className="num">Visits</th><th className="num">No feedback</th></>}<th>Status</th></tr></thead>
            <tbody>{r.data.items.map((c) => (
              <tr key={c.id}>
                <td data-l="Name"><Link to={`/customers/${c.id}`}>{c.name}</Link> <DDStatus status={c.dd_status} cat={c.bl_category} /></td>
                <td data-l="Company">{c.company}</td><td data-l="Email">{c.email || <span className="warn-t">No email</span>}</td><td data-l="Mobile">{c.mobile}</td><td data-l="City">{c.city}</td>
                {studio && <><td className="num" data-l="Visits">{c.visits}</td><td className="num" data-l="No feedback">{c.no_feedback || ""}</td></>}
                <td data-l="Status"><Badge text={c.active ? "Active" : "Inactive"} /></td>
              </tr>))}
            </tbody></table></div>
          <Pager total={r.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
        </>
      )}
      {add && <CustomerForm onClose={() => setAdd(false)} onSaved={(c) => nav(`/customers/${c.id}`)} onUseExisting={(id) => nav(`/customers/${id}`)} />}
    </>
  );
}

type Profile = Customer & {
  visits?: VisitRow[];
  samples_issued?: ({ visit_id: string; issue_no: string; studio: string; issued_at: string } & { id: string; code: string; name: string; type: string; unit: string; qty: string; feedback: any })[];
  pending?: PendingAlert; emails?: Email[] | null; dd_engagements?: DDRow[]; activity: AuditRow[];
};

export function CustomerPage() {
  const { id } = useParams();
  const { can } = useAuth();
  const toast = useToast();
  const nav = useNavigate();
  const r = useLoad(() => get<Profile>(`/customers/${id}`), [id]);
  const [tab, setTab] = useState("");
  const [edit, setEdit] = useState(false);
  const [bl, setBl] = useState(false);
  if (r.error) return <LoadError error={r.error} reload={r.reload} />;
  if (!r.data) return <Loading />;
  const c = r.data;
  const isStudio = !!c.visits, isDD = !!c.dd_engagements;
  const tabs: [string, string][] = [];
  if (isStudio) {
    tabs.push(["samples", `Studio samples issued (${c.samples_issued!.length})`], ["visits", `Studio visits (${c.visits!.length})`]);
    if (c.emails) tabs.push(["emails", `Emails (${c.emails.length})`]);
  }
  if (isDD) tabs.push(["dd", `D&D engagements (${c.dd_engagements!.length})`]);
  tabs.push(["activity", `Activity (${c.activity.length})`]);
  const t = tab && tabs.some(([k]) => k === tab) ? tab : tabs[0][0];
  const got = c.samples_issued?.filter((l) => l.feedback.status === "Received").length || 0;
  return (
    <>
      <PageHead back={{ to: "/customers", label: "Customers" }}
        title={<>{c.name} <Badge text={c.active ? "Active" : "Inactive"} /> <DDStatus status={c.dd_status} cat={c.bl_category} /></>}
        sub={<>{c.code} · {c.company || "No company"} · {c.email || <span className="warn-t">No email</span>} · {c.mobile}{c.city && ` · ${c.city}`}{c.home_studio && ` · home studio ${c.home_studio.name}`}</>}
        actions={<>
          {can("customers.edit") && <button className="btn" onClick={() => setEdit(true)}><Icon n="edit" />Edit</button>}
          {can("dd.blacklist") && <button className="btn" onClick={() => setBl(true)}>D&amp;D status</button>}
          {can("customers.deactivate") && <Btn kind="ghost" onClick={async () => { await post(`/customers/${c.id}/active`, { active: !c.active }); toast(c.active ? "Customer deactivated." : "Customer reactivated."); r.reload(); }}>{c.active ? "Deactivate" : "Reactivate"}</Btn>}
          {can("visit.create") && c.active && <button className="btn primary" onClick={() => nav(`/new-visit?customer=${c.id}`)}><Icon n="plus" />Start a Studio visit</button>}
          {can("dd.edit") && c.active && <button className="btn primary" onClick={() => nav(`/dd?new=${c.id}`)}><Icon n="plus" />New D&amp;D engagement</button>}
        </>} />
      {c.dd_status === "Blacklisted" && (isDD
        ? <Callout tone="bad">Blacklisted for D&amp;D, {BL_CATS[c.bl_category || ""]}: {c.bl_reason} ({c.bl_by}, {fmtDate(c.bl_at)})</Callout>
        : <Callout sm>Blacklisted for D&amp;D ({BL_CATS[c.bl_category || ""]}). This does not block Studio visits; check with the D&amp;D team before issuing samples.</Callout>)}
      {isStudio && (
        <div className="figs">
          <div className="fig-i"><b>{c.visits!.length}</b><span>Studio visits{c.pending && c.pending.hidden_count ? ` (+ pending at ${Object.keys(c.pending.hidden_studios).join(", ")})` : ""}</span></div>
          <div className="fig-i"><b>{c.samples_issued!.length}</b><span>sample lines issued</span></div>
          <div className="fig-i"><b>{c.samples_issued!.length ? Math.round((got / c.samples_issued!.length) * 100) + "%" : "–"}</b><span>feedback received ({got}/{c.samples_issued!.length})</span></div>
          <div className={`fig-i ${c.pending?.total ? "is-warn" : ""}`}><b>{c.pending?.total || 0}</b><span>awaiting feedback</span></div>
          <div className={`fig-i ${c.pending?.expired ? "is-bad" : ""}`}><b>{c.pending?.expired || 0}</b><span>link ended, no feedback</span></div>
        </div>
      )}
      <Tabs tabs={tabs} value={t} onChange={setTab} />
      {t === "samples" && (c.samples_issued!.length ? (
        <div className="tbl-wrap"><table className="tbl stack"><thead><tr><th>Issued</th><th>Issue</th><th>Studio</th><th>Sample</th><th className="num">Qty</th><th>Feedback</th><th>Rating</th><th>Interest</th><th>Comment</th></tr></thead>
          <tbody>{c.samples_issued!.map((l) => (
            <tr key={l.id}><td className="nowrap" data-l="Issued">{fmtDate(l.issued_at)}</td><td data-l="Issue"><Link to={`/visit/${l.visit_id}`}>{l.issue_no}</Link></td><td data-l="Studio">{l.studio}</td>
              <td data-l="Sample"><b>{l.code}</b> {l.name}<div className="muted sm">{l.type}</div></td><td className="num" data-l="Qty">{qtyFmt(l.qty, l.unit)}</td>
              <td data-l="Feedback"><Badge text={l.feedback.status} /></td><td data-l="Rating">{l.feedback.rating ? <Stars n={l.feedback.rating} /> : ""}</td>
              <td data-l="Interest">{l.feedback.interest}</td><td className="wrap" data-l="Comment">{l.feedback.comment}</td></tr>))}
          </tbody></table></div>) : <Empty>No samples issued to this customer at your studios.</Empty>)}
      {t === "visits" && (c.visits!.length ? (
        <div className="tbl-wrap"><table className="tbl stack"><thead><tr><th>Visit</th><th>Date</th><th>Studio</th><th>Purpose</th><th className="num">Lines</th><th>Status</th><th>Feedback</th></tr></thead>
          <tbody>{c.visits!.map((v) => (
            <tr key={v.id}><td data-l="Visit"><Link to={`/visit/${v.id}`}>{v.ref}</Link></td><td data-l="Date">{fmtDate(v.visit_date)}</td><td data-l="Studio">{v.studio.name}</td><td data-l="Purpose">{v.purpose}</td>
              <td className="num" data-l="Lines">{v.lines}</td><td data-l="Status"><Badge text={v.status} /></td>
              <td data-l="Feedback">{v.feedback_status && <><Badge text={v.feedback_status} /> <Progress got={v.received} total={v.lines} /></>}</td></tr>))}
          </tbody></table></div>) : <Empty>No visits at your studios yet.</Empty>)}
      {t === "emails" && <EmailTable rows={c.emails || []} reload={r.reload} />}
      {t === "dd" && (c.dd_engagements!.length ? (
        <div className="tbl-wrap"><table className="tbl stack"><thead><tr><th>Engagement</th><th>Date</th><th>Type</th><th className="num">Samples</th><th>Dispatch</th><th>Status</th></tr></thead>
          <tbody>{c.dd_engagements!.map((e) => (
            <tr key={e.id}><td data-l="Engagement"><Link to={`/dd/${e.id}`}>{e.no}</Link></td><td data-l="Date">{fmtDate(e.date)}</td><td data-l="Type">{e.type}</td>
              <td className="num" data-l="Samples">{e.samples}</td><td data-l="Dispatch">{e.courier ? `${e.courier} ${e.tracking_no}` : <span className="muted">–</span>}</td><td data-l="Status"><Badge text={e.status} /></td></tr>))}
          </tbody></table></div>) : <Empty>No D&amp;D engagements yet.</Empty>)}
      {t === "activity" && <AuditTable rows={c.activity} />}
      {edit && <CustomerForm customer={c} onClose={() => setEdit(false)} onSaved={() => r.reload()} />}
      {bl && <BlacklistDialog c={c} onClose={() => setBl(false)} onDone={() => r.reload()} />}
    </>
  );
}

export function BlacklistDialog({ c, onClose, onDone }: { c: Customer; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [choice, setChoice] = useState(c.dd_status === "Blacklisted" ? `Blacklisted: ${c.bl_category}` : "Active");
  const [reason, setReason] = useState("");
  return (
    <FormModal title={`D&D status for ${c.name}`} submitLabel="Save status" onClose={onClose}
      onSubmit={async () => {
        const [status, cat] = choice.split(": ");
        await put(`/dd/customers/${c.id}/blacklist`, { status, category: cat || null, reason });
        toast(status === "Active" ? "Blacklist removed." : `Blacklisted (${cat}).`);
        onDone();
      }}>
      <div className="field"><span className="lbl">Status</span><Radios name="bl" options={["Active", "Blacklisted: A", "Blacklisted: B", "Blacklisted: C"]} value={choice} onChange={setChoice} /></div>
      <Field label="Reason" req><textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} /></Field>
      <p className="muted sm">Blacklisted customers cannot get new D&amp;D engagements unless a Super Admin records a reason. Studio staff see a warning only.</p>
    </FormModal>
  );
}


