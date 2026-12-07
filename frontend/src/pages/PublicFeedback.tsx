import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import { BrandMark, ErrorBox, errText, Icon, Rating, Stars } from "../components/ui";
import { INTERESTS } from "../lib/constants";
import { fmtDate, qtyFmt } from "../lib/format";

type Line = { id: string; code: string; name: string; type: string; qty: string; unit: string; answered: boolean; rating: number | null; interest: string | null };
type Page = { ok: true; studio: string; issue_no: string; first_name: string; issued_on: string; expires_at: string; status: string; lines: Line[] } | { ok: false; code: string; message: string; studio?: string };

/** The customer's page, opened from the emailed link. No sign-in; nothing internal is shown. */
export function PublicFeedback() {
  const { token = "" } = useParams();
  const [page, setPage] = useState<Page | null>(null);
  const [err, setErr] = useState<string[]>([]);
  useEffect(() => {
    // Keep the token out of the browser history's visible URL bar after loading.
    api<Page>(`/public/feedback/${encodeURIComponent(token)}`, { retry: false }).then(setPage).catch((e) => setErr(errText(e)));
  }, [token]);
  if (err.length) return <Shell><div className="fb-body"><ErrorBox messages={err} /></div></Shell>;
  if (!page) return <Shell><div className="fb-body"><div className="fb-skel"><div className="skel-b h" /><div className="skel-b" style={{ marginTop: 12 }} /></div></div></Shell>;
  if (!page.ok) return <Shell studio={page.studio}><div className="fb-body"><div className="fb-msg"><span className="fb-msg-ic"><Icon n="clock" /></span><h1>{page.message}</h1><p className="muted">If you still want to share feedback, reply to the email you received or contact the studio.</p></div></div></Shell>;
  const done = page.lines.filter((l) => l.answered).length;
  const all = done === page.lines.length;
  return (
    <Shell studio={page.studio} no={page.issue_no} hero={<>
      <h1>Hello {page.first_name || "there"}, how were the samples?</h1>
      <p>Issued {fmtDate(page.issued_on)} at {page.studio}. Rate each sample; you can answer some now and the rest later. This link works until {fmtDate(page.expires_at)}.</p>
    </>}>
      <div className="fb-body">
        <div className="fb-prog" aria-live="polite"><span className="prog-bar"><span style={{ width: `${Math.round((done / page.lines.length) * 100)}%` }} /></span><span><b>{done}</b> of {page.lines.length} answered</span></div>
        {all && <div className="callout ok"><Icon n="ok" /><span>Thank you! We have your feedback on every sample, and you will not receive more reminders.</span></div>}
        <div className="fb-list">{page.lines.map((l, i) => <Item key={l.id} l={l} n={i + 1} token={token} onSaved={setPage} />)}</div>
      </div>
    </Shell>
  );
}

function Shell({ children, studio, no, hero }: { children: React.ReactNode; studio?: string; no?: string; hero?: React.ReactNode }) {
  return (
    <div className="fb">
      <header className="fb-band">
        <div className="fb-band-in">
          <div className="fb-h"><div className="brand"><BrandMark /><span className="brand-t"><b>{studio || "FC Group"}</b><span>FC Group sampling</span></span></div>{no && <span className="fb-no">{no}</span>}</div>
          {hero && <div className="fb-intro">{hero}</div>}
        </div>
      </header>
      <main>{children}</main>
      <footer className="fb-f">Your answers go only to the FC Group studio team that issued these samples.</footer>
    </div>
  );
}

function Item({ l, n, token, onSaved }: { l: Line; n: number; token: string; onSaved: (p: Page) => void }) {
  const [rating, setRating] = useState(0);
  const [interest, setInterest] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [errs, setErrs] = useState<string[]>([]);
  const head = <div className="fb-s"><span className="fb-n">{l.answered ? <Icon n="check" /> : n}</span><div><div className="fb-meta">{l.code} · {l.type} · {qtyFmt(l.qty, l.unit)}</div><h2>{l.name}</h2></div></div>;
  if (l.answered) return <article className="fb-item done">{head}<div className="fb-done"><span>{l.rating && <Stars n={l.rating} />}<span className="muted"> · {l.interest}</span></span><span className="fb-sent"><Icon n="check" />Sent</span></div></article>;
  return (
    <article className="fb-item">
      {head}
      <form noValidate onSubmit={async (e) => {
        e.preventDefault();
        if (!rating) return setErrs(["Choose a rating from 1 to 5."]);
        if (!interest) return setErrs(["Tell us whether you are interested."]);
        setBusy(true); setErrs([]);
        try { onSaved(await api<Page>(`/public/feedback/${encodeURIComponent(token)}/lines/${l.id}`, { method: "POST", body: { rating, interest, comment }, retry: false })); }
        catch (x) { setErrs(x instanceof ApiError ? x.messages : errText(x)); } finally { setBusy(false); }
      }}>
        <ErrorBox messages={errs} />
        <div className="field"><span className="lbl">How would you rate it?</span><Rating value={rating} onChange={setRating} name={`r-${l.id}`} /></div>
        <div className="field"><span className="lbl">Are you interested?</span><div className="seg">{INTERESTS.map((x) => <label key={x}><input type="radio" name={`i-${l.id}`} value={x} checked={interest === x} onChange={() => setInterest(x)} /><span>{x}</span></label>)}</div></div>
        <div className="field"><label>Comments (optional)<textarea rows={2} value={comment} maxLength={500} placeholder="Hand feel, drape, price, lead time…" onChange={(e) => setComment(e.target.value)} /></label></div>
        <button className={`btn primary ${busy ? "is-busy" : ""}`} disabled={busy} type="submit">Send feedback for {l.code}</button>
      </form>
    </article>
  );
}
