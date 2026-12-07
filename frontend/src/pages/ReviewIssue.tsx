import { useCallback, useEffect, useRef, useState } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { ApiError, del, get, post, put } from "../api/client";
import type { Customer, Line, Visit } from "../api/types";
import { PageHead } from "../components/Layout";
import { Badge, Empty, ErrorBox, errText, Icon, LoadError, Loading, Swatch, useLoad, useToast } from "../components/ui";
import { fmtDate, fmtDateTime, qtyFmt } from "../lib/format";

interface Review {
  status: string; issue_no?: string | null;
  checks: { key: string; label: string; ok: boolean }[];
  errors: { field: string; msg: string; line_id?: string }[];
  issue_no_pattern: string; link_days: number; expires_on: string; reminder_days: number[]; reminder_dates: string[];
  email: { to: string; cc: string; subject: string; body: string; mode: string; from: string; from_name: string };
  pending: { total: number; expired: number; hidden_count: number; hidden_studios: Record<string, number>; any: boolean;
    visible: { visit_id: string; issue_no: string; studio: string; state: string; issued_at: string; received: number; lines: number; pending: { line_id: string; code: string; name: string }[] }[] };
  samples: Record<string, { colour: string; colour_name: string; weave: string; collection: string; season: string; composition: string; gsm: number | null; image_url: string | null }>;
}

const STEPS = ["Cart", "Review", "Issued"];

export function ReviewIssue() {
  const { id } = useParams();
  const nav = useNavigate();
  const toast = useToast();
  const visit = useLoad(() => get<Visit>(`/visits/${id}`), [id]);
  const rev = useLoad(() => get<Review>(`/visits/${id}/review`), [id]);
  const [busy, setBusy] = useState(false);
  const [errs, setErrs] = useState<string[]>([]);
  const v = visit.data, r = rev.data;
  const reloadAll = useCallback(() => { visit.reload(); rev.reload(); }, [visit, rev]);

  if (visit.error) return <LoadError error={visit.error} reload={visit.reload} />;
  if (rev.error) return <LoadError error={rev.error} reload={rev.reload} />;
  if (!v || !r) return <Loading rows={6} />;
  if (v.status !== "Draft") return <Navigate to={`/visit/${v.id}`} replace />;

  const c = v.customer_current;
  const blocked = r.errors.length > 0 || !v.line_items.length;
  const units = v.line_items.reduce<Record<string, number>>((a, l) => { a[l.unit] = (a[l.unit] || 0) + Number(l.qty); return a; }, {});

  /** Every change sends the version we last saw; a 409 means someone else changed the draft. */
  const change = async (fn: () => Promise<Visit>, ok?: string) => {
    try { visit.setData(await fn()); rev.reload(); if (ok) toast(ok); }
    catch (e) {
      if (e instanceof ApiError && (e.status === 409 || e.code === "locked")) { toast(e.messages[0], "bad"); reloadAll(); return; }
      toast(errText(e).join(" "), "bad");
    }
  };
  const issue = async () => {
    if (busy) return;
    setBusy(true); setErrs([]);
    try {
      const nv = await post<Visit>(`/visits/${v.id}/checkout`, { version: v.version });
      toast(`Issued as ${nv.issue!.no}. The summary email is on its way.`);
      nav(`/visit/${v.id}`, { replace: true, state: { justIssued: true } });
    } catch (e) { setErrs(errText(e)); rev.reload(); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHead back={{ to: `/visit/${v.id}`, label: "Back to cart" }} title={<>Review and issue {v.no} <Badge text="Draft" /></>}
        sub={`Check everything below. Issuing locks the visit, creates the Sample Issue Note and emails ${c.name} straight away.`}
        actions={<ol className="rv-steps" aria-label="Progress">{STEPS.map((s, i) => <li key={s} className={i === 1 ? "on" : i < 1 ? "done" : ""} aria-current={i === 1 ? "step" : undefined}><span>{i < 1 ? <Icon n="check" /> : i + 1}</span>{s}</li>)}</ol>} />
      <ErrorBox messages={errs} />
      <div className="rv">
        <div className="rv-main">
          <section className="panel">
            <div className="p-head"><h2>Customer</h2><Link to={`/customers/${c.id}`} className="lnk">Open customer</Link></div>
            <dl className="rv-facts">
              <div><dt>Name</dt><dd><b>{c.name}</b> <span className="muted sm">{c.code}</span></dd></div>
              <div><dt>Company</dt><dd>{c.company || "–"}</dd></div>
              <div><dt>Mobile</dt><dd>{c.mobile}</dd></div>
              <div><dt>Email</dt><dd>{c.email ? c.email : <span className="bad-t">Missing</span>}</dd></div>
              <div><dt>City</dt><dd>{c.city || "–"}</dd></div>
              <div><dt>Home studio</dt><dd>{c.home_studio?.name || "–"}</dd></div>
            </dl>
            {r.errors.some((e) => e.field === "email") && <EmailFix customerId={c.id} message={r.errors.find((e) => e.field === "email")!.msg} onSaved={reloadAll} />}
          </section>

          {r.pending.any && (
            <section className="panel">
              <div className="p-head"><h2>Earlier samples still awaiting feedback</h2><Badge text={`${r.pending.total + r.pending.expired} pending`} tone="wait" /></div>
              {v.override && <div className="callout warn sm"><Icon n="alert" /><span>{v.override.by} continued despite this on {fmtDateTime(v.override.at)}{v.override.reason ? `: ${v.override.reason}` : "."}</span></div>}
              <div className="tbl-wrap"><table className="tbl stack">
                <thead><tr><th>Issue</th><th>Studio</th><th>Issued</th><th>Samples without feedback</th><th>Link</th></tr></thead>
                <tbody>{r.pending.visible.map((p) => (
                  <tr key={p.visit_id}>
                    <td data-l="Issue"><Link to={`/visit/${p.visit_id}`}>{p.issue_no}</Link></td>
                    <td data-l="Studio">{p.studio}</td>
                    <td data-l="Issued">{fmtDate(p.issued_at)}</td>
                    <td data-l="Samples without feedback">{p.pending.map((x) => `${x.code} ${x.name}`).join(", ")}<div className="muted sm">{p.received} of {p.lines} received</div></td>
                    <td data-l="Link">{p.state === "open" ? <Badge text="Open" tone="ok" /> : <Badge text="Ended" tone="muted" />}</td>
                  </tr>))}
                </tbody></table></div>
              {r.pending.hidden_count > 0 && <p className="muted sm mt">Also {r.pending.hidden_count} sample(s) at {Object.keys(r.pending.hidden_studios).join(", ")}, which you cannot open.</p>}
            </section>
          )}

          <section className="panel">
            <div className="p-head"><h2>Visit</h2><Link to={`/visit/${v.id}`} className="lnk">Edit in cart</Link></div>
            <dl className="rv-facts">
              <div><dt>Studio</dt><dd>{v.studio.name}</dd></div>
              <div><dt>Visit date</dt><dd>{fmtDate(v.visit_date)}</dd></div>
              <div><dt>Purpose</dt><dd>{v.purpose}</dd></div>
              <div><dt>Contact person</dt><dd>{v.contact || "–"}</dd></div>
              <div><dt>Started by</dt><dd>{v.created_by}</dd></div>
              <div><dt>Last change</dt><dd>{v.last_edited_by || v.created_by}{v.last_edited_at && <span className="muted sm">, {fmtDateTime(v.last_edited_at)}</span>}</dd></div>
              {v.remarks && <div className="span2"><dt>Remarks</dt><dd>{v.remarks}</dd></div>}
            </dl>
          </section>

          <section className="panel rv-lines">
            <div className="p-head"><h2>Samples being issued ({v.line_items.length})</h2><Link to={`/visit/${v.id}`} className="lnk">Add more samples</Link></div>
            {!v.line_items.length ? <Empty icon="bag">The cart is empty. Go back and add samples.</Empty> : <>
              <div className="tbl-wrap"><table className="tbl stack">
                <thead><tr><th></th><th>Sample</th><th>Collection and composition</th><th className="num">Quantity</th><th></th></tr></thead>
                <tbody>{v.line_items.map((l) => {
                  const s = r.samples[l.id];
                  const err = r.errors.find((e) => e.line_id === l.id);
                  return (
                    <tr key={l.id} className={err ? "row-bad" : ""}>
                      <td className="sw-td">{s && <Swatch s={{ colour: s.colour, weave: s.weave, image_url: s.image_url }} size="sm" />}</td>
                      <td data-l="Sample" className="rv-sample"><b>{l.code}</b> {l.name}<div className="muted sm">{l.type}{s?.colour_name ? ` · ${s.colour_name}` : ""}{s?.gsm ? ` · ${s.gsm} GSM` : ""}</div>{err && <div className="bad-t sm">{err.msg}</div>}</td>
                      <td data-l="Collection">{s?.collection || "–"}{s?.season ? <span className="muted"> · {s.season}</span> : null}<div className="muted sm">{s?.composition}</div></td>
                      <td data-l="Quantity" className="num"><QtyStepper l={l} onSet={(q) => change(() => put<Visit>(`/visits/${v.id}/lines/${l.id}`, { qty: q, version: v.version }))} /></td>
                      <td className="act"><button className="icon-btn sm rm" aria-label={`Remove ${l.code}`} title="Remove" onClick={() => change(() => del<Visit>(`/visits/${v.id}/lines/${l.id}`, { version: v.version }), `${l.code} removed.`)}><Icon n="trash" /></button></td>
                    </tr>
                  );
                })}</tbody>
              </table></div>
              <p className="rv-tot">Total: {Object.entries(units).map(([u, n]) => qtyFmt(String(n), u)).join(" · ")}</p>
            </>}
          </section>

          <section className="panel">
            <div className="p-head"><h2>Email the customer will receive</h2>
              {r.email.mode === "smtp" ? <Badge text="Email is set up" tone="ok" /> : <Badge text="Email not set up on the server" tone="bad" />}</div>
            <dl className="mail-h">
              <div><dt>From</dt><dd>{r.email.from ? `${r.email.from_name} <${r.email.from}>` : "Not set up"}</dd></div>
              <div><dt>To</dt><dd>{r.email.to || <span className="bad-t">No email address</span>}</dd></div>
              {r.email.cc && <div><dt>Cc</dt><dd>{r.email.cc}</dd></div>}
              <div><dt>Subject</dt><dd><b>{r.email.subject}</b></dd></div>
            </dl>
            <pre className="rv-mail">{r.email.body}</pre>
            <p className="muted sm">The issue number replaces the underscores, and a personal feedback link is created at the moment you issue.</p>
          </section>

          <section className="panel">
            <div className="p-head"><h2>Sample Issue Note preview</h2><span className="muted sm">Number assigned on issue</span></div>
            <div className="note rv-note">
              <div className="note-h">
                <div><div className="note-k">Sample Issue Note</div><div className="note-no">{r.issue_no_pattern}</div><div className="note-v">Preview · not yet issued</div></div>
                <div className="note-st"><b>{v.studio.name}</b><span className="note-k">{fmtDate(v.visit_date)}</span></div>
              </div>
              <div className="note-g">
                <div><h4>Issued to</h4><p><b>{c.name}</b><br />{c.company}<br />{c.email}<br />{c.mobile}</p></div>
                <div><h4>Visit</h4><p>{v.no}<br />{v.purpose}<br />Contact: {v.contact || "–"}</p></div>
                <div><h4>Feedback</h4><p>Link valid {r.link_days} days, until {fmtDate(r.expires_on)}</p></div>
              </div>
              <table className="note-t"><thead><tr><th>#</th><th>Code</th><th>Sample</th><th>Type</th><th className="num">Quantity</th></tr></thead>
                <tbody>{v.line_items.map((l, i) => <tr key={l.id}><td>{i + 1}</td><td>{l.code}</td><td>{l.name}</td><td>{l.type}</td><td className="num">{qtyFmt(l.qty, l.unit)}</td></tr>)}</tbody></table>
            </div>
          </section>
        </div>

        <aside className="rv-side">
          <div className="panel rv-sum">
            <h2>Ready to issue?</h2>
            <ul className="rv-checks">
              {r.checks.map((k) => <li key={k.key} className={k.ok ? "ok" : "bad"}><Icon n={k.ok ? "ok" : "alert"} /><span>{k.label}</span></li>)}
            </ul>
            {r.errors.length > 0 && <div className="callout bad sm"><Icon n="alert" /><span>{r.errors.length === 1 ? "Fix this before issuing." : `Fix these ${r.errors.length} things before issuing.`}</span></div>}
            <dl className="rv-kv">
              <div><dt>Samples</dt><dd>{v.line_items.length}</dd></div>
              <div><dt>Customer</dt><dd>{c.name}</dd></div>
              <div><dt>Feedback link</dt><dd>until {fmtDate(r.expires_on)}</dd></div>
              <div><dt>Reminders</dt><dd>{r.reminder_dates.length ? r.reminder_dates.map((d) => fmtDate(d)).join(", ") : "None"}</dd></div>
              <div><dt>Email</dt><dd>{r.email.mode === "smtp" ? "Sent straight away" : <span className="warn-t">Queued until email is set up</span>}</dd></div>
            </dl>
            <p className="muted sm rv-lock"><Icon n="key" />After issuing, the visit is locked. Only a Super Admin can correct or void it.</p>
            <button className={`btn primary block rv-go ${busy ? "is-busy" : ""}`} disabled={busy || blocked} onClick={issue}>Issue samples</button>
            <div className="row2">
              <button className="btn" disabled={!v.line_items.length} onClick={() => change(() => post<Visit>(`/visits/${v.id}/save`, { version: v.version }), "Draft saved.")}>Save draft</button>
              <Link className="btn" to={`/visit/${v.id}`}>Back to cart</Link>
            </div>
          </div>
        </aside>
      </div>
      <div className="rv-mbar">
        <span>{r.errors.length ? <span className="bad-t">{r.errors.length} thing{r.errors.length === 1 ? "" : "s"} to fix</span> : <>{v.line_items.length} sample{v.line_items.length === 1 ? "" : "s"} · ready</>}</span>
        <button className={`btn primary ${busy ? "is-busy" : ""}`} disabled={busy || blocked} onClick={issue}>Issue samples</button>
      </div>
    </>
  );
}

function QtyStepper({ l, onSet }: { l: Line; onSet: (q: string) => void }) {
  const fmt = (n: number) => String(Math.round(n * 1000) / 1000);
  const shown = fmt(Number(l.qty));
  const [val, setVal] = useState(shown);
  const t = useRef<number>();
  useEffect(() => setVal(shown), [shown]);
  const step = Number(l.step) || 1, max = Number(l.max_qty) || Infinity, cur = Number(l.qty);
  const commit = (q: string) => { if (Number(q) !== cur && Number(q) > 0) onSet(q); else setVal(shown); };
  return (
    <span className="step rv-step">
      <button className="icon-btn sm" aria-label={`Less ${l.code}`} disabled={cur - step <= 0} onClick={() => onSet(fmt(cur - step))}><Icon n="minus" /></button>
      <input className="qty" inputMode="decimal" aria-label={`Quantity of ${l.code}`} value={val} onChange={(e) => { setVal(e.target.value); window.clearTimeout(t.current); }}
        onBlur={() => commit(val)} onKeyDown={(e) => e.key === "Enter" && commit(val)} />
      <span className="unit">{l.unit}</span>
      <button className="icon-btn sm" aria-label={`More ${l.code}`} disabled={cur + step > max} onClick={() => onSet(fmt(cur + step))}><Icon n="plus" /></button>
    </span>
  );
}

function EmailFix({ customerId, message, onSaved }: { customerId: string; message: string; onSaved: () => void }) {
  const toast = useToast();
  const [email, setEmail] = useState("");
  const [errs, setErrs] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  return (
    <form className="rv-fix" noValidate onSubmit={async (e) => {
      e.preventDefault(); setBusy(true); setErrs([]);
      try {
        const cur = await get<Customer>(`/customers/${customerId}`);
        await put(`/customers/${customerId}`, { name: cur.name, company: cur.company, email: email.trim(), mobile: cur.mobile, city: cur.city,
          home_studio_id: cur.home_studio?.id || null, version: cur.version });
        toast("Email added to the customer."); onSaved();
      } catch (x) { setErrs(errText(x)); } finally { setBusy(false); }
    }}>
      <div className="callout bad sm"><Icon n="alert" /><span>{message}</span></div>
      <ErrorBox messages={errs} />
      <div className="inline-f">
        <label className="field"><span className="lbl">Customer email</span><input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@company.com" required /></label>
        <button className={`btn primary ${busy ? "is-busy" : ""}`} disabled={busy || !email.trim()}>Save email</button>
      </div>
    </form>
  );
}
