import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, del, get, post, put } from "../api/client";
import type { AuditRow, Email, Line, Page, Sample, SampleType, Visit } from "../api/types";
import { PageHead } from "../components/Layout";
import {
  Badge, Btn, Callout, Empty, ErrorBox, errText, Field, FormModal, Icon, LoadError, Loading, Modal, Radios, Rating,
  Stars, Swatch, Tabs, useLoad, useToast,
} from "../components/ui";
import { useAuth } from "../lib/auth";
import { CANCEL_REASONS, CHANNELS, INTERESTS } from "../lib/constants";
import { fmtDate, fmtDateTime, qtyFmt } from "../lib/format";

export function VisitPage() {
  const { id } = useParams();
  const { data, error, loading, reload, setData } = useLoad(() => get<Visit>(`/visits/${id}`), [id]);
  if (loading && !data) return <Loading />;
  if (error) return <LoadError error={error} reload={reload} />;
  const v = data!;
  return v.status === "Draft" ? <Workspace v={v} set={setData} reload={reload} /> : <IssuedVisit v={v} set={setData} reload={reload} />;
}

/* =============================== DRAFT WORKSPACE =============================== */
function Workspace({ v, set, reload }: { v: Visit; set: (v: Visit) => void; reload: () => void }) {
  const toast = useToast();
  const { me } = useAuth();
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [offset, setOffset] = useState(0);
  const [cartOpen, setCartOpen] = useState(false);
  const [checkout, setCheckout] = useState(false);
  const [cancel, setCancel] = useState(false);
  const types = useLoad(() => get<SampleType[]>("/sample-types"), []);
  const [debQ, setDebQ] = useState("");
  useEffect(() => { const t = setTimeout(() => { setDebQ(q); setOffset(0); }, 250); return () => clearTimeout(t); }, [q]);
  const gallery = useLoad(() => get<Page<Sample>>("/samples", { q: debQ, type_id: type, limit: 24, offset }), [debQ, type, offset]);
  const inCart = useMemo(() => new Map(v.line_items.map((l) => [l.sample_id, l])), [v.line_items]);

  /** Every cart call sends the version we last saw; a 409 means someone else changed the draft. */
  const run = useCallback(async (fn: () => Promise<Visit>, ok?: string) => {
    try {
      const nv = await fn();
      set(nv);
      if (ok) toast(ok);
      return nv;
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) { toast(e.messages[0], "bad"); reload(); return null; }
      if (e instanceof ApiError && e.code === "locked") { toast(e.messages[0], "bad"); reload(); return null; }
      toast(errText(e).join(" "), "bad");
      return null;
    }
  }, [set, toast, reload]);

  const add = (s: Sample) => run(() => post<Visit>(`/visits/${v.id}/lines`, { sample_id: s.id, version: v.version }), inCart.has(s.id) ? `${s.code} quantity increased.` : `${s.code} added.`);
  const setQty = (l: Line, qty: string) => run(() => put<Visit>(`/visits/${v.id}/lines/${l.id}`, { qty, version: v.version }));
  const remove = async (l: Line) => {
    const nv = await run(() => del<Visit>(`/visits/${v.id}/lines/${l.id}`, { version: v.version }));
    if (nv) toast(`${l.code} removed.`, "ok", { label: "Undo", run: () => run(() => post<Visit>(`/visits/${v.id}/lines/${l.id}/restore`)) });
  };
  const someoneElse = v.last_edited_by && v.last_edited_by !== me!.name;

  return (
    <div className="ws">
      <div>
        <div className="ws-head">
          <div>
            <Link to="/visits" className="back">Visits</Link>
            <h1>{v.no} <Badge text="Draft" /></h1>
            <p className="sub"><b><Link to={`/customers/${v.customer.id}`}>{v.customer.name}</Link></b>{v.customer.company && ` · ${v.customer.company}`} · {v.studio.name} · {v.purpose} · {fmtDate(v.visit_date)}</p>
            <p className="muted sm">Started by {v.created_by} · last change {v.last_edited_by}, {fmtDateTime(v.last_edited_at)}</p>
          </div>
          <div className="head-a">
            <button className="btn cart-toggle" onClick={() => setCartOpen(true)}><Icon n="bag" />Cart ({v.line_items.length})</button>
            <button className="btn ghost" onClick={() => setCancel(true)}>Cancel draft</button>
          </div>
        </div>
        {someoneElse && <div className="callout sm"><Icon n="users" /><span>{v.last_edited_by} changed this draft last. </span><Btn kind="sm" onClick={() => run(() => post<Visit>(`/visits/${v.id}/take-over`), "You are now editing this draft.")}>Take over</Btn></div>}
        {v.customer_current.dd_status === "Blacklisted" && <Callout sm>Customer is blacklisted for D&amp;D (Category {v.customer_current.bl_category}). This does not block Studio issues.</Callout>}
        <div className="toolbar">
          <div className="search-in grow"><Icon n="search" /><input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search code, name, collection, composition or colour" aria-label="Search samples" /></div>
        </div>
        <div className="chips" role="group" aria-label="Sample type">
          <button className={`chip ${!type ? "on" : ""}`} aria-pressed={!type} onClick={() => { setType(""); setOffset(0); }}>All types</button>
          {(types.data || []).filter((t) => t.active).map((t) => <button key={t.id} className={`chip ${type === t.id ? "on" : ""}`} aria-pressed={type === t.id} onClick={() => { setType(t.id); setOffset(0); }}>{t.name}</button>)}
        </div>
        {gallery.error ? <LoadError error={gallery.error} /> : !gallery.data ? <Loading /> : gallery.data.items.length === 0 ? <Empty>No active samples match. Try another search or type.</Empty> : (
          <>
            <p className="muted sm res-c">{gallery.data.total} sample{gallery.data.total === 1 ? "" : "s"}</p>
            <div className="tiles">
              {gallery.data.items.map((s) => {
                const l = inCart.get(s.id);
                return (
                  <article key={s.id} className={`tile ${l ? "in" : ""}`}>
                    <Swatch s={s} size="lg" />
                    <div className="tile-b">
                      <div className="tile-code">{s.code}</div>
                      <h3>{s.name}</h3>
                      <p className="muted sm">{s.type.name} · {s.composition}{s.gsm ? ` · ${s.gsm} GSM` : ""}</p>
                      <button className={`btn sm ${l ? "" : "primary"} add`} onClick={() => add(s)} aria-label={`${l ? "Add more of" : "Add"} ${s.code}`}>
                        <Icon n="plus" />{l ? `In cart · ${qtyFmt(l.qty, l.unit)}` : "Add"}
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>
            <div className="pager">
              <span className="muted sm">{offset + 1}–{Math.min(offset + 24, gallery.data.total)} of {gallery.data.total}</span>
              <div className="pg-btns">
                <button className="btn sm" disabled={offset === 0} onClick={() => setOffset(offset - 24)}>Previous</button>
                <button className="btn sm" disabled={offset + 24 >= gallery.data.total} onClick={() => setOffset(offset + 24)}>Next</button>
              </div>
            </div>
          </>
        )}
      </div>
      <aside className={`cart ${cartOpen ? "open" : ""}`} aria-label="Cart">
        <header className="cart-h"><h2>Cart</h2><span className="muted">{v.line_items.length} line{v.line_items.length === 1 ? "" : "s"}</span>
          <button className="icon-btn cart-close" aria-label="Close cart" onClick={() => setCartOpen(false)}><Icon n="x" /></button></header>
        <div className="cart-l">
          {v.line_items.length ? v.line_items.map((l) => <CartLine key={l.id} l={l} onQty={(q) => setQty(l, q)} onRemove={() => remove(l)} />)
            : <div className="empty sm"><p className="muted">Add samples from the gallery.</p></div>}
        </div>
        <div className="cart-meta muted sm">{v.saved_at ? `Draft saved ${fmtDateTime(v.saved_at)}` : "Not saved yet. Lines are kept as you add them."}</div>
        <div className="cart-a">
          <button className="btn primary block" disabled={!v.line_items.length} onClick={() => setCheckout(true)}>Review and issue</button>
          <Btn kind="block" disabled={!v.line_items.length} onClick={() => run(() => post<Visit>(`/visits/${v.id}/save`, { version: v.version }), "Draft saved.")}>Save draft</Btn>
        </div>
      </aside>
      {checkout && <CheckoutDialog v={v} onClose={() => setCheckout(false)} onDone={(nv) => { set(nv); toast(`Issued as ${nv.issue!.no}. The summary email is on its way.`); }} />}
      {cancel && <CancelDialog v={v} onClose={() => setCancel(false)} onDone={set} />}
    </div>
  );
}

function CartLine({ l, onQty, onRemove }: { l: Line; onQty: (q: string) => void; onRemove: () => void }) {
  const [val, setVal] = useState(l.qty);
  useEffect(() => setVal(String(Number(l.qty))), [l.qty]);
  const step = Number(l.step) || 1;
  const max = Number(l.max_qty) || Infinity;
  return (
    <div className="cl">
      <div className="cl-n"><b>{l.code}</b> {l.name}<div className="muted sm">{l.type} · steps of {qtyFmt(l.step)}, max {qtyFmt(l.max_qty, l.unit)}</div>
        {!l.sample_active && <div className="bad-t sm">No longer active. Remove it before issuing.</div>}</div>
      <div className="step">
        <button className="icon-btn sm" aria-label="Decrease" disabled={Number(l.qty) <= step} onClick={() => onQty(String(Number(l.qty) - step))}><Icon n="minus" /></button>
        <input className="qty" value={val} inputMode="decimal" aria-label={`Quantity in ${l.unit}`} onChange={(e) => setVal(e.target.value)}
          onBlur={() => Number(val) !== Number(l.qty) && onQty(val)} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} />
        <span className="unit">{l.unit}</span>
        <button className="icon-btn sm" aria-label="Increase" disabled={Number(l.qty) + step > max} onClick={() => onQty(String(Number(l.qty) + step))}><Icon n="plus" /></button>
        <button className="icon-btn sm rm" aria-label={`Remove ${l.code}`} onClick={onRemove}><Icon n="trash" /></button>
      </div>
    </div>
  );
}

function CheckoutDialog({ v, onClose, onDone }: { v: Visit; onClose: () => void; onDone: (v: Visit) => void }) {
  const chk = useLoad(() => get<{ errors: { field: string; msg: string }[] }>(`/visits/${v.id}/checkout-check`), []);
  const [busy, setBusy] = useState(false);
  const [errs, setErrs] = useState<string[]>([]);
  const blocked = (chk.data?.errors.length || 0) > 0;
  return (
    <Modal title="Review and issue" onClose={onClose}
      footer={<><button className="btn ghost" onClick={onClose}>Back to cart</button>
        <button className={`btn primary ${busy ? "is-busy" : ""}`} disabled={busy || blocked || !chk.data} onClick={async () => {
          if (busy) return;
          setBusy(true); setErrs([]);
          try { onDone(await post<Visit>(`/visits/${v.id}/checkout`, { version: v.version })); onClose(); }
          catch (e) { setErrs(errText(e)); } finally { setBusy(false); }
        }}>Issue samples</button></>}>
      <ErrorBox messages={errs} />
      {chk.data && blocked && <ErrorBox messages={chk.data.errors.map((e) => e.msg)} />}
      {blocked && chk.data!.errors.some((e) => e.field === "email") && <p><Link to={`/customers/${v.customer.id}`}>Open the customer</Link> to add an email, then come back.</p>}
      <div className="ck-sum">
        <div><span className="muted">Customer</span><b>{v.customer_current.name}</b><span>{v.customer_current.email || "No email"}</span></div>
        <div><span className="muted">Studio</span><b>{v.studio.name}</b><span>{fmtDate(v.visit_date)}</span></div>
      </div>
      <table className="tbl"><thead><tr><th>Code</th><th>Sample</th><th className="num">Quantity</th></tr></thead>
        <tbody>{v.line_items.map((l) => <tr key={l.id}><td>{l.code}</td><td>{l.name}</td><td className="num">{qtyFmt(l.qty, l.unit)}</td></tr>)}</tbody></table>
      <p className="muted sm">Issuing locks this visit, creates the Sample Issue Note and emails the customer a summary with a feedback link. Only a Super Admin can correct it afterwards.</p>
    </Modal>
  );
}

function CancelDialog({ v, onClose, onDone }: { v: Visit; onClose: () => void; onDone: (v: Visit) => void }) {
  const [reason, setReason] = useState("");
  const [remarks, setRemarks] = useState("");
  return (
    <FormModal title={`Cancel ${v.no}?`} submitLabel="Cancel draft" danger onClose={onClose}
      onSubmit={async () => onDone(await post<Visit>(`/visits/${v.id}/cancel`, { reason, remarks }))}>
      <p>The draft becomes read-only. It stays in the history and audit trail.</p>
      <Field label="Reason" req><select value={reason} onChange={(e) => setReason(e.target.value)}><option value="">Select</option>{CANCEL_REASONS.map((r) => <option key={r}>{r}</option>)}</select></Field>
      <Field label={reason === "Other" ? "Describe the reason" : "Remarks"} req={reason === "Other"}><textarea rows={3} value={remarks} onChange={(e) => setRemarks(e.target.value)} maxLength={500} /></Field>
    </FormModal>
  );
}

/* =============================== ISSUED / CLOSED VISIT =============================== */
function IssuedVisit({ v, set }: { v: Visit; set: (v: Visit) => void; reload: () => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const [tab, setTab] = useState("samples");
  const [dialog, setDialog] = useState<"" | "correct" | "void" | "regen" | "revoke">("");
  const [fbLine, setFbLine] = useState<Line | null>(null);
  const issue = v.issue;
  const got = v.line_items.filter((l) => l.feedback.status === "Received").length;
  const linkOpen = issue?.link.state === "open";
  const tabs: [string, string][] = [["samples", `Samples & feedback (${v.line_items.length})`]];
  if (issue) tabs.push(["note", "Issue note"], ["emails", "Emails"]);
  tabs.push(["activity", "Activity"]);

  const copyLink = async () => {
    const r = await get<{ url: string }>(`/visits/${v.id}/link`);
    await navigator.clipboard.writeText(r.url).catch(() => {});
    toast("Customer feedback link copied.");
  };

  return (
    <>
      <PageHead back={{ to: "/visits", label: "Visits" }}
        title={<>{v.ref} <Badge text={v.status} /> {v.feedback_status && <Badge text={v.feedback_status} />}</>}
        sub={<><Link to={`/customers/${v.customer.id}`}>{v.customer.name}</Link>{v.customer.company && ` · ${v.customer.company}`} · {v.studio.name} · {v.purpose} · {fmtDate(v.visit_date)}</>}
        actions={v.status === "Issued" && <>
          {can("feedback.record") && linkOpen && <Btn onClick={copyLink}><Icon n="copy" />Copy customer link</Btn>}
          {can("issue.correct") && <button className="btn" onClick={() => setDialog("correct")}><Icon n="edit" />Correct issue</button>}
          {can("link.control") && <button className="btn" onClick={() => setDialog("regen")}><Icon n="link" />New link</button>}
          {can("link.control") && linkOpen && <button className="btn ghost" onClick={() => setDialog("revoke")}>Withdraw link</button>}
          {can("issue.void") && <button className="btn danger" onClick={() => setDialog("void")}>Void issue</button>}
        </>} />
      {v.void && <Callout tone="bad">Voided by {v.void.by} on {fmtDateTime(v.void.at)}: {v.void.reason}</Callout>}
      {v.cancel && <Callout tone="">Draft cancelled by {v.cancel.by} on {fmtDateTime(v.cancel.at)}: {v.cancel.reason}{v.cancel.remarks && ` – ${v.cancel.remarks}`}</Callout>}
      {issue && (
        <div className="figs">
          <div className="fig-i"><b>v{issue.version}</b><span>issued {fmtDate(issue.issued_at)} by {issue.issued_by}{issue.corrected_at ? ` · corrected by ${issue.corrected_by}` : ""}</span></div>
          <div className="fig-i"><b>{got}/{v.line_items.length}</b><span>feedback received</span></div>
          <div className={`fig-i ${issue.link.state !== "open" ? "is-bad" : ""}`}><b>{issue.link.state === "open" ? fmtDate(issue.link.expires_at) : issue.link.state === "revoked" ? "Withdrawn" : issue.link.state === "expired" ? "Expired" : "–"}</b><span>{issue.link.state === "open" ? "feedback link valid until" : "feedback link"} · {issue.email}</span></div>
          <div className="fig-i"><b>{issue.reminders_sent.length ? `Day ${issue.reminders_sent.join(", ")}` : "None"}</b>
            <span>reminders sent{issue.next_reminder ? ` · next day ${issue.next_reminder.day} (${issue.next_reminder.overdue ? "due now" : fmtDate(issue.next_reminder.date)})` : ""}</span></div>
        </div>
      )}
      {v.override && <div className="callout warn sm"><Icon n="alert" /><span>Started despite {v.override.pending} pending feedback item(s){v.override.reason ? `: ${v.override.reason}` : ""} – by {v.override.by}.</span></div>}
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {tab === "samples" && (
        <div className="tbl-wrap"><table className="tbl stack">
          <thead><tr><th>Sample</th><th className="num">Qty</th><th>Feedback</th><th>Rating</th><th>Interest</th><th>Comment</th><th></th></tr></thead>
          <tbody>{v.line_items.map((l) => (
            <tr key={l.id}>
              <td data-l="Sample"><b>{l.code}</b> {l.name}<div className="muted sm">{l.type}{l.added_in_version ? ` · added in v${l.added_in_version}` : ""}</div></td>
              <td className="num" data-l="Qty">{qtyFmt(l.qty, l.unit)}</td>
              <td data-l="Feedback">{l.feedback.status === "Received"
                ? <>{l.feedback.source === "staff" ? <Badge text="Recorded by staff" /> : <Badge text="Received" />}<div className="muted sm">{fmtDate(l.feedback.at)}{l.feedback.source === "staff" ? ` · ${l.feedback.by}, ${l.feedback.channel}` : ""}</div></>
                : <Badge text="Pending" />}</td>
              <td data-l="Rating">{l.feedback.rating ? <Stars n={l.feedback.rating} /> : ""}</td>
              <td data-l="Interest">{l.feedback.interest || ""}</td>
              <td className="wrap" data-l="Comment">{l.feedback.comment || ""}</td>
              <td className="act">{v.status === "Issued" && l.feedback.status !== "Received" && can("feedback.record") && <button className="btn sm" onClick={() => setFbLine(l)}>Record feedback</button>}</td>
            </tr>))}
          </tbody></table></div>
      )}
      {tab === "note" && issue && <IssueNote v={v} />}
      {tab === "emails" && <VisitEmails v={v} />}
      {tab === "activity" && <Activity url={`/visits/${v.id}/activity`} />}
      {fbLine && <StaffFeedback title={`Feedback for ${fbLine.code}`} onClose={() => setFbLine(null)}
        submit={async (b) => { set(await post<Visit>(`/visits/${v.id}/lines/${fbLine.id}/feedback`, b)); toast("Feedback recorded."); }} />}
      {dialog === "correct" && <CorrectDialog v={v} onClose={() => setDialog("")} onDone={(nv) => { set(nv); toast(`Corrected. Issue note is now version ${nv.issue!.version}.`); }} />}
      {dialog === "void" && (
        <ReasonDialog title={`Void ${v.ref}?`} label="Reason for voiding" submit="Void issue" danger
          info="The feedback link is withdrawn and reminders stop. The record stays in the history."
          onClose={() => setDialog("")} onSubmit={async (reason) => { set(await post<Visit>(`/visits/${v.id}/void`, { reason })); toast("Issue voided."); }} />
      )}
      {dialog === "revoke" && (
        <Modal title="Withdraw the feedback link?" size="sm" onClose={() => setDialog("")}
          footer={<><button className="btn ghost" onClick={() => setDialog("")}>Keep it</button>
            <Btn kind="danger" onClick={async () => { set(await post<Visit>(`/visits/${v.id}/link/revoke`)); setDialog(""); toast("Link withdrawn."); }}>Withdraw link</Btn></>}>
          <p>The customer will no longer be able to give feedback with the current link, and reminders stop.</p>
        </Modal>
      )}
      {dialog === "regen" && <RegenDialog v={v} onClose={() => setDialog("")} onDone={(nv) => { set(nv); toast("New feedback link created."); }} />}
    </>
  );
}

export function StaffFeedback({ title, onClose, submit }: { title: string; onClose: () => void; submit: (b: { rating: number; interest: string; channel: string; comment: string }) => Promise<void> }) {
  const [rating, setRating] = useState(0);
  const [interest, setInterest] = useState("");
  const [channel, setChannel] = useState("");
  const [comment, setComment] = useState("");
  return (
    <FormModal title={title} submitLabel="Save feedback" onClose={onClose} onSubmit={() => submit({ rating, interest, channel, comment })}>
      <p className="muted sm">Feedback the customer gave by phone, in person or another way. It is marked as recorded by you.</p>
      <div className="field"><span className="lbl">Rating</span><Rating value={rating} onChange={setRating} /></div>
      <div className="field"><span className="lbl">Interest</span><Radios name="interest" options={INTERESTS} value={interest} onChange={setInterest} /></div>
      <div className="field"><span className="lbl">How did the customer give this feedback?</span><Radios name="channel" options={CHANNELS} value={channel} onChange={setChannel} /></div>
      <Field label="Comment"><textarea rows={3} value={comment} onChange={(e) => setComment(e.target.value)} maxLength={500} /></Field>
    </FormModal>
  );
}

export function ReasonDialog({ title, label, submit, info, danger, onClose, onSubmit }: {
  title: string; label: string; submit: string; info?: string; danger?: boolean; onClose: () => void; onSubmit: (reason: string) => Promise<void>;
}) {
  const [reason, setReason] = useState("");
  return (
    <FormModal title={title} submitLabel={submit} danger={danger} onClose={onClose} onSubmit={() => onSubmit(reason)}>
      {info && <p>{info}</p>}
      <Field label={label} req><textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} /></Field>
    </FormModal>
  );
}

function RegenDialog({ v, onClose, onDone }: { v: Visit; onClose: () => void; onDone: (v: Visit) => void }) {
  const [resend, setResend] = useState(true);
  return (
    <FormModal title="Create a new feedback link?" submitLabel="Create new link" onClose={onClose}
      onSubmit={async () => onDone(await post<Visit>(`/visits/${v.id}/link/regenerate`, { resend }))}>
      <p>The current link stops working. The new link gets the current validity and reminder schedule.</p>
      <label className="chk-row"><input type="checkbox" checked={resend} onChange={(e) => setResend(e.target.checked)} />Email the new link to {v.issue?.email}</label>
    </FormModal>
  );
}

function CorrectDialog({ v, onClose, onDone }: { v: Visit; onClose: () => void; onDone: (v: Visit) => void }) {
  const [qty, setQty] = useState<Record<string, string>>({});
  const [remove, setRemove] = useState<Record<string, boolean>>({});
  const [adds, setAdds] = useState<{ sample: Sample; qty: string }[]>([]);
  const [sq, setSq] = useState("");
  const [found, setFound] = useState<Sample[]>([]);
  const [custQ, setCustQ] = useState("");
  const [custHits, setCustHits] = useState<{ id: string; name: string; company: string; email: string | null }[]>([]);
  const [newCust, setNewCust] = useState<{ id: string; name: string } | null>(null);
  const [email, setEmail] = useState("");
  const [reason, setReason] = useState("");
  const [resend, setResend] = useState(true);
  useEffect(() => {
    if (sq.trim().length < 2) return setFound([]);
    const t = setTimeout(() => get<Page<Sample>>("/samples", { q: sq, limit: 6 }).then((r) => setFound(r.items)), 250);
    return () => clearTimeout(t);
  }, [sq]);
  useEffect(() => {
    if (custQ.trim().length < 2) return setCustHits([]);
    const t = setTimeout(() => get<any[]>("/customers/search", { q: custQ }).then(setCustHits), 250);
    return () => clearTimeout(t);
  }, [custQ]);
  return (
    <FormModal title={`Correct ${v.ref}`} submitLabel="Save correction" size="wide" onClose={onClose}
      onSubmit={async () => onDone(await post<Visit>(`/visits/${v.id}/correct`, {
        reason, resend, email, customer_id: newCust?.id || null,
        qty: Object.fromEntries(Object.entries(qty).filter(([, q]) => q !== "")),
        remove: Object.keys(remove).filter((k) => remove[k]),
        add: adds.map((a) => ({ sample_id: a.sample.id, qty: a.qty })),
      }))}>
      <p className="muted sm">Each correction creates a new version of the Sample Issue Note. Earlier versions and all feedback are kept.</p>
      <table className="tbl"><thead><tr><th>Sample</th><th>Feedback</th><th className="num">Quantity</th><th>Remove</th></tr></thead>
        <tbody>{v.line_items.map((l) => (
          <tr key={l.id} className={remove[l.id] ? "row-bad" : ""}>
            <td><b>{l.code}</b> {l.name}</td><td><Badge text={l.feedback.status} /></td>
            <td className="num"><input className="qty-in" aria-label={`Quantity for ${l.code}`} placeholder={qtyFmt(l.qty)} value={qty[l.id] ?? ""} onChange={(e) => setQty({ ...qty, [l.id]: e.target.value })} /> {l.unit}</td>
            <td><input type="checkbox" aria-label={`Remove ${l.code}`} checked={!!remove[l.id]} onChange={(e) => setRemove({ ...remove, [l.id]: e.target.checked })} /></td>
          </tr>))}
          {adds.map((a, i) => (
            <tr key={a.sample.id} className="row-new"><td><b>{a.sample.code}</b> {a.sample.name} <Badge text="New" tone="issued" /></td><td></td>
              <td className="num"><input className="qty-in" value={a.qty} onChange={(e) => setAdds(adds.map((x, j) => (j === i ? { ...x, qty: e.target.value } : x)))} /> {a.sample.type.unit}</td>
              <td><button type="button" className="icon-btn sm" aria-label="Remove new line" onClick={() => setAdds(adds.filter((_, j) => j !== i))}><Icon n="x" /></button></td></tr>))}
        </tbody></table>
      <Field label="Add a sample"><input value={sq} onChange={(e) => setSq(e.target.value)} placeholder="Search code or name" /></Field>
      {found.length > 0 && <div className="cres">{found.map((s) => (
        <button type="button" key={s.id} className="cres-i" onClick={() => { setAdds([...adds, { sample: s, qty: s.type.step }]); setSq(""); }}><b>{s.code}</b> {s.name}<span className="muted">{s.type.name}</span></button>))}</div>}
      <div className="grid2">
        <Field label="Change customer" hint={newCust ? `New customer: ${newCust.name}. The old link is withdrawn and a new one emailed.` : "Leave empty to keep the customer."}>
          <input value={custQ} onChange={(e) => setCustQ(e.target.value)} placeholder="Search customers" />
        </Field>
        <Field label="Email for this issue" hint="Leave empty to keep the current email."><input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder={v.issue?.email} /></Field>
      </div>
      {custHits.length > 0 && <div className="cres">{custHits.map((c) => (
        <button type="button" key={c.id} className="cres-i" onClick={() => { setNewCust({ id: c.id, name: c.name }); setCustQ(""); setCustHits([]); }}><b>{c.name}</b><span className="muted">{c.company} · {c.email || "no email"}</span></button>))}</div>}
      <Field label="Reason for the correction" req><textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} /></Field>
      <label className="chk-row"><input type="checkbox" checked={resend} onChange={(e) => setResend(e.target.checked)} />Email the corrected summary to the customer</label>
    </FormModal>
  );
}

function IssueNote({ v }: { v: Visit }) {
  const versions = v.issue!.versions;
  const [idx, setIdx] = useState(versions.length - 1);
  const ver = versions[idx];
  const cs = ver.customer || {};
  return (
    <div>
      <div className="note-a">
        {versions.length > 1 && <label className="date-f">Version <select value={idx} onChange={(e) => setIdx(Number(e.target.value))}>
          {versions.map((x, i) => <option key={x.version} value={i}>v{x.version} · {fmtDate(x.at)}{i === versions.length - 1 ? " (current)" : ""}</option>)}</select></label>}
        <button className="btn" onClick={() => window.print()}><Icon n="print" />Print or save as PDF</button>
      </div>
      <article className="note" id="note">
        <header className="note-h">
          <div><div className="note-k">Sample Issue Note</div><div className="note-no">{v.issue!.no}</div>
            {ver.version > 1 && <div className="note-v">Version {ver.version}, corrected {fmtDate(ver.at)}</div>}
            {v.status === "Voided" && <div className="note-v">VOIDED</div>}</div>
          <div className="note-st"><b>{ver.studio?.name}</b><br />{ver.studio?.city}</div>
        </header>
        <div className="note-g">
          <div><h4>Issued to</h4><p><b>{cs.name}</b><br />{cs.company}<br />{ver.email}<br />{cs.mobile}</p></div>
          <div><h4>Issued</h4><p>{fmtDateTime(v.issue!.issued_at)}<br />by {v.issue!.issued_by}<br />Visit {v.no} · {fmtDate(v.visit_date)}</p></div>
        </div>
        <table className="note-t"><thead><tr><th>#</th><th>Code</th><th>Sample</th><th>Type</th><th className="num">Quantity</th></tr></thead>
          <tbody>{ver.lines.map((l, i) => <tr key={i}><td>{i + 1}</td><td>{l.code}</td><td>{l.name}</td><td>{l.type}</td><td className="num">{qtyFmt(l.qty, l.unit)}</td></tr>)}</tbody></table>
        <footer className="note-f">
          {ver.version > 1 && ver.reason && <p>Correction reason: {ver.reason}</p>}
          <p>Samples are issued for evaluation and are not for resale. Please share feedback on each sample using the link in your email.</p>
          <div className="sig"><span>Received by</span><span>Issued by</span></div>
        </footer>
      </article>
    </div>
  );
}

function VisitEmails({ v }: { v: Visit }) {
  const r = useLoad(() => get<Email[]>(`/visits/${v.id}/emails`), [v.id, v.version]);
  if (r.error) return <LoadError error={r.error} />;
  if (!r.data) return <Loading />;
  return <EmailTable rows={r.data} reload={r.reload} />;
}

export function EmailTable({ rows, reload }: { rows: Email[]; reload: () => void }) {
  const { can } = useAuth();
  const toast = useToast();
  if (!rows.length) return <Empty>No emails yet.</Empty>;
  return (
    <div className="tbl-wrap"><table className="tbl stack">
      <thead><tr><th>Email</th><th>Issue</th><th>To</th><th>Status</th><th>Attempts</th><th></th></tr></thead>
      <tbody>{rows.map((e) => (
        <tr key={e.id}>
          <td data-l="Email"><b>{e.kind}</b><div className="muted sm">{e.no} · {fmtDateTime(e.created_at)}</div></td>
          <td data-l="Issue">{e.issue_no}</td>
          <td data-l="To">{e.to}{e.cc && <div className="muted sm">cc {e.cc}</div>}</td>
          <td data-l="Status"><Badge text={e.status} />{e.last_error && <div className="muted sm">{e.last_error}</div>}{e.status === "Failed" && e.next_attempt_at && <div className="muted sm">Automatic retry {fmtDateTime(e.next_attempt_at)}</div>}</td>
          <td data-l="Attempts">{e.attempts.length}</td>
          <td className="act">{e.status !== "Sent" && can("comms.retry") && <Btn kind="sm" onClick={async () => { const x = await post<Email>(`/emails/${e.id}/retry`); toast(x.status === "Sent" ? "Email sent." : `Still failing: ${x.last_error}`, x.status === "Sent" ? "ok" : "bad"); reload(); }}>Retry now</Btn>}</td>
        </tr>))}
      </tbody></table></div>
  );
}

export function Activity({ url, rows }: { url?: string; rows?: AuditRow[] }) {
  const r = useLoad(() => (rows ? Promise.resolve(rows) : get<AuditRow[]>(url!)), [url, rows]);
  if (r.error) return <LoadError error={r.error} />;
  if (!r.data) return <Loading />;
  return <AuditTable rows={r.data} />;
}

export function AuditTable({ rows, hideWho = false }: { rows: AuditRow[]; hideWho?: boolean }) {
  if (!rows.length) return <Empty>No activity yet.</Empty>;
  return (
    <div className="tbl-wrap audit"><table className="tbl stack">
      <thead><tr><th>When</th>{!hideWho && <th>Who</th>}<th>Record</th><th>Action</th><th>Detail</th></tr></thead>
      <tbody>{rows.map((a) => (
        <tr key={a.id}>
          <td className="nowrap" data-l="When">{fmtDateTime(a.at)}</td>{!hideWho && <td data-l="Who">{a.actor}</td>}<td data-l="Record">{a.entity} {a.ref}</td>
          <td data-l="Action"><b>{a.action}</b></td>
          <td className="wrap" data-l="Detail">{a.detail}
            {(a.before || a.after) && <details><summary className="muted sm">Changes</summary>
              <dl className="kv">{Object.keys({ ...(a.before || {}), ...(a.after || {}) }).map((k) => <Fragment key={k}><dt>{k}</dt><dd>{String(a.before?.[k] ?? "–")} → {String(a.after?.[k] ?? "–")}</dd></Fragment>)}</dl></details>}
          </td>
        </tr>))}
      </tbody></table></div>
  );
}

