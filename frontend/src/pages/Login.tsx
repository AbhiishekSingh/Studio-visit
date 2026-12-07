import { useState } from "react";
import { post } from "../api/client";
import { BrandMark, ErrorBox, errText, Swatch, useToast } from "../components/ui";
import { PageHead } from "../components/Layout";
import { useAuth } from "../lib/auth";

const CLOTH: [string, string][] = [["#2f3c9e", "twill"], ["#c8a24a", "satin"], ["#7d8f69", "plain"], ["#b4363f", "twill"], ["#e9e4da", "knit"],
  ["#3d6f8e", "plain"], ["#d9b8a0", "satin"], ["#5b3a5e", "twill"], ["#9fb7c9", "knit"], ["#dc9b1c", "plain"]];

export function Login() {
  const { login, notice } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [errs, setErrs] = useState<string[]>([]);
  return (
    <div className="signin">
      <aside className="si-art" aria-hidden="true">
        <div className="brand"><BrandMark /><span className="brand-t"><b>Studio Sample Desk</b><span>FC Group</span></span></div>
        <div>
          <div className="si-cloth">{CLOTH.map(([c, w], i) => <Swatch key={i} s={{ colour: c, weave: w }} />)}</div>
          <div className="si-copy">
            <h2>Every sample issued, every buyer's verdict, in one place.</h2>
            <p>Studio visits, sample issue notes, feedback follow-up and D&amp;D dispatch for Noida, Surat, Jaipur, Tirupur and New York.</p>
          </div>
        </div>
        <div className="si-foot">Customer Visit Digitization · CR v1.1</div>
      </aside>
      <form className="si-card" noValidate onSubmit={async (e) => {
        e.preventDefault();
        if (!email.trim() || !password) return setErrs(["Enter your email and password."]);
        setBusy(true);
        setErrs([]);
        try { await login(email.trim(), password); } catch (x) { setErrs(errText(x)); } finally { setBusy(false); }
      }}>
        <div className="brand big"><BrandMark /><span>Studio Sample Desk</span></div>
        <h1>Sign in</h1>
        <p className="muted">FC Group studio sample issuance and D&amp;D follow-up.</p>
        {notice && !errs.length && <div className="callout warn sm" role="status"><span>{notice}</span></div>}
        <ErrorBox messages={errs} />
        <div className="field"><label>Work email<input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} autoFocus /></label></div>
        <div className="field"><label>Password<input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></label></div>
        <button className={`btn primary block ${busy ? "is-busy" : ""}`} disabled={busy} type="submit">Sign in</button>
        <p className="muted sm">Forgot your password? Ask your administrator to reset it.</p>
      </form>
    </div>
  );
}

export function ChangePassword({ forced = false }: { forced?: boolean }) {
  const { reload, logout } = useAuth();
  const toast = useToast();
  const [cur, setCur] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [busy, setBusy] = useState(false);
  const [errs, setErrs] = useState<string[]>([]);
  const form = (
    <form className={forced ? "si-card" : "form-col"} noValidate onSubmit={async (e) => {
      e.preventDefault();
      if (pw !== pw2) return setErrs(["The new passwords do not match."]);
      setBusy(true);
      setErrs([]);
      try {
        await post("/auth/change-password", { current_password: cur, new_password: pw });
        toast("Password changed. Other sign-ins were signed out.");
        setCur(""); setPw(""); setPw2("");
        await reload();
      } catch (x) { setErrs(errText(x)); } finally { setBusy(false); }
    }}>
      {forced && <><div className="brand big"><BrandMark /><span>Studio Sample Desk</span></div><h1>Choose a new password</h1>
        <p className="muted">You signed in with a temporary password. Choose your own before continuing.</p></>}
      <ErrorBox messages={errs} />
      <div className="field"><label>{forced ? "Temporary password" : "Current password"}<input type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} /></label></div>
      <div className="field"><label>New password<input type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} /></label>
        <p className="hint">At least 10 characters, with upper and lower case letters and a digit.</p></div>
      <div className="field"><label>Repeat new password<input type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} /></label></div>
      <div className="form-actions">
        <button className={`btn primary ${busy ? "is-busy" : ""}`} disabled={busy} type="submit">Change password</button>
        {forced && <button type="button" className="btn ghost" onClick={logout}>Sign out</button>}
      </div>
    </form>
  );
  if (forced) return <div className="signin solo">{form}</div>;
  return <><PageHead title="Change password" sub="Changing your password signs you out on other devices." />
    <div className="acct-g"><div className="panel">{form}</div>
      <aside className="panel acct-tips"><h2>A good password</h2><ul className="plain muted"><li>At least 10 characters</li><li>Upper and lower case letters</li><li>At least one digit</li><li>Not used for any other system</li></ul>
        <p className="muted sm mt">After the change, every other device you are signed in on is signed out.</p></aside></div></>;
}
