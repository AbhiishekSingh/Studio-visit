import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, get, post } from "../api/client";
import type { Customer, PendingAlert, Settings, Studio, Visit } from "../api/types";
import { CustomerForm } from "../components/CustomerForm";
import { PageHead } from "../components/Layout";
import { Callout, DDStatus, ErrorBox, errText, Field, Icon, Loading, Modal, useLoad } from "../components/ui";
import { useAuth } from "../lib/auth";
import { PURPOSES } from "../lib/constants";
import { fmtDate, todayIso } from "../lib/format";

type Hit = { id: string; code: string; name: string; company: string; city: string; active: boolean; linked: boolean; email: string | null; mobile: string | null; dd_status: string; bl_category: string | null };

export function StartVisit() {
  const { me } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const masters = useLoad(async () => {
    const [studios, settings] = await Promise.all([get<Studio[]>("/studios"), get<Settings>("/settings")]);
    return { studios: studios.filter((s) => s.active && me!.studio_ids.includes(s.id)), settings };
  }, []);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[] | null>(null);
  const [picked, setPicked] = useState<Hit | null>(null);
  const [alert, setAlert] = useState<PendingAlert | null>(null);
  const [newCust, setNewCust] = useState(false);
  const [studioId, setStudioId] = useState("");
  const [date, setDate] = useState(todayIso());
  const [purpose, setPurpose] = useState("");
  const [contact, setContact] = useState("");
  const [remarks, setRemarks] = useState("");
  const [ack, setAck] = useState(false);
  const [reason, setReason] = useState("");
  const [errs, setErrs] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [openDraft, setOpenDraft] = useState<string | null>(null);

  const studios = masters.data?.studios || [];
  const studio = useMemo(() => studios.find((s) => s.id === studioId), [studios, studioId]);
  useEffect(() => { if (!studioId && studios.length === 1) setStudioId(studios[0].id); }, [studios, studioId]);
  useEffect(() => { if (studio) setDate(todayIso(studio.timezone)); }, [studio]);

  // Debounced search across the whole customer master.
  useEffect(() => {
    if (q.trim().length < 2) { setHits(null); return; }
    const t = setTimeout(() => get<Hit[]>("/customers/search", { q }).then(setHits).catch(() => setHits([])), 250);
    return () => clearTimeout(t);
  }, [q]);

  const pick = async (h: Hit) => {
    setPicked(h); setContact(h.name); setAck(false); setReason(""); setErrs([]);
    setAlert(await get<PendingAlert>(`/visits/pending/${h.id}`));
  };
  const pickById = async (id: string) => {
    const c = await get<Customer>(`/customers/${id}`).catch(() => null);
    if (c) await pick({ id: c.id, code: c.code, name: c.name, company: c.company, city: c.city, active: c.active, linked: true, email: c.email, mobile: c.mobile, dd_status: c.dd_status, bl_category: c.bl_category });
  };
  useEffect(() => { const id = params.get("customer"); if (id) pickById(id); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const submit = async (openDraftAck = false) => {
    if (!picked) return;
    setBusy(true); setErrs([]);
    try {
      const v = await post<Visit>("/visits", {
        customer_id: picked.id, studio_id: studioId, visit_date: date, purpose, contact, remarks,
        alert_acknowledged: ack, override_reason: reason, open_draft_ack: openDraftAck,
      });
      nav(`/visit/${v.id}`);
    } catch (e) {
      if (e instanceof ApiError && e.code === "open_draft") setOpenDraft(String(e.body.visit_id));
      else if (e instanceof ApiError && e.code === "pending_feedback") { setAlert(e.body.alert as PendingAlert); setErrs(e.messages); }
      else setErrs(errText(e));
    } finally { setBusy(false); }
  };

  if (!masters.data) return <Loading />;
  const needReason = masters.data.settings.require_override_reason;
  return (
    <>
      <PageHead title="Start a visit" sub="Pick the customer first. You will see any samples still awaiting their feedback before you select new ones." />
      <div className="sv-g">
        <section className="panel">
          <div className={`sv-step ${picked ? "done" : ""}`}><span className="sv-n">{picked ? <Icon n="check" /> : 1}</span><h2>Customer</h2></div>
          {!picked ? (
            <>
              <div className="search-in"><Icon n="search" /><input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, company, email or mobile" aria-label="Search customers" autoFocus /></div>
              {hits && (
                <div className="cres">
                  {hits.map((h) => (
                    <button key={h.id} className="cres-i" disabled={!h.active} aria-disabled={!h.active} onClick={() => pick(h)}>
                      <b>{h.name}</b> {!h.active && <span className="badge b-muted">Inactive</span>} <DDStatus status={h.dd_status} cat={h.bl_category} />
                      <span className="muted">{h.linked ? `${h.company} · ${h.email || "no email"} · ${h.mobile}` : `${h.company} · ${h.city} · other studio’s customer`}</span>
                    </button>
                  ))}
                  {!hits.length && <p className="muted sm">No customer matches “{q}”.</p>}
                </div>
              )}
              <button className="btn mt" onClick={() => setNewCust(true)}><Icon n="plus" />New customer</button>
            </>
          ) : (
            <div className="picked">
              <div><b>{picked.name}</b> <DDStatus status={picked.dd_status} cat={picked.bl_category} /><div className="muted sm">{picked.company}{picked.linked && ` · ${picked.email || "no email"} · ${picked.mobile}`}</div></div>
              <button className="btn sm ghost" onClick={() => { setPicked(null); setAlert(null); }}>Change</button>
            </div>
          )}
          {picked?.dd_status === "Blacklisted" && <Callout sm>Blacklisted for D&amp;D (Category {picked.bl_category}). This does not block Studio visits; check with the D&amp;D team before issuing samples.</Callout>}
          {alert?.any && (
            <div className="callout warn ovr" role="alert"><Icon n="alert" />
              <span>
                <b>{alert.total} sample{alert.total === 1 ? "" : "s"} awaiting feedback{alert.expired ? `, ${alert.expired} with an ended link` : ""}.</b>
                {alert.visible.map((v) => (
                  <div key={v.visit_id} className="mt">
                    <Link to={`/visit/${v.visit_id}`}>{v.issue_no}</Link> · {v.studio} · issued {fmtDate(v.issued_at)} · {v.received}/{v.lines} received{v.state !== "open" ? ` · link ${v.state}` : ""}
                    <ul>{v.pending.map((p) => <li key={p.line_id}>{p.code} {p.name}</li>)}</ul>
                  </div>
                ))}
                {alert.hidden_count > 0 && <p>Also pending at studios you are not assigned to: {Object.entries(alert.hidden_studios).map(([n, x]) => `${n} (${x})`).join(", ")}.</p>}
                <label className="chk-row"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />I have reviewed the pending feedback and want to continue.</label>
                {ack && <label className="field">Reason for continuing{needReason ? " (required)" : " (optional)"}<input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="For example: customer asked for more options" /></label>}
              </span>
            </div>
          )}
        </section>
        <section className="panel">
          <div className={`sv-step ${picked ? "" : "wait"}`}><span className="sv-n">2</span><h2>Visit details</h2></div>
          <ErrorBox messages={errs} />
          <Field label="Studio" req>
            <select value={studioId} onChange={(e) => setStudioId(e.target.value)}>
              <option value="">Select a studio</option>
              {studios.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </Field>
          <div className="grid2">
            <Field label="Visit date" req hint={`Up to ${masters.data.settings.max_back_days} days ago.`}><input type="date" value={date} max={todayIso(studio?.timezone)} onChange={(e) => setDate(e.target.value)} /></Field>
            <Field label="Purpose" req>
              <select value={purpose} onChange={(e) => setPurpose(e.target.value)}><option value="">Select</option>{PURPOSES.map((p) => <option key={p}>{p}</option>)}</select>
            </Field>
          </div>
          <Field label="Contact person"><input value={contact} onChange={(e) => setContact(e.target.value)} maxLength={80} /></Field>
          <Field label="Remarks"><textarea value={remarks} onChange={(e) => setRemarks(e.target.value)} maxLength={500} rows={3} /></Field>
          <button className={`btn primary ${busy ? "is-busy" : ""}`} disabled={busy || !picked || (alert?.any && !ack)} onClick={() => submit(false)}>Start visit and pick samples</button>
          {alert?.any && !ack && <p className="hint">Confirm you have reviewed the pending feedback to continue.</p>}
        </section>
      </div>
      {newCust && <CustomerForm prefill={{ name: /\d/.test(q) ? "" : q, mobile: /\d{4,}/.test(q) ? q : "" }} onClose={() => setNewCust(false)}
        onSaved={(c) => pick({ id: c.id, code: c.code, name: c.name, company: c.company, city: c.city, active: c.active, linked: true, email: c.email, mobile: c.mobile, dd_status: c.dd_status, bl_category: c.bl_category })}
        onUseExisting={(id) => pickById(id)} />}
      {openDraft && (
        <Modal title="A draft is already open" onClose={() => setOpenDraft(null)} size="sm"
          footer={<><button className="btn" onClick={() => { setOpenDraft(null); submit(true); }}>Start a new visit anyway</button>
            <button className="btn primary" onClick={() => nav(`/visit/${openDraft}`)}>Resume the open draft</button></>}>
          <p>This customer already has an open draft at this studio. Resume it to avoid duplicate visits.</p>
        </Modal>
      )}
    </>
  );
}
