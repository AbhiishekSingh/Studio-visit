import { useState } from "react";
import { get, post, put } from "../api/client";
import type { Courier, Settings, Studio, User } from "../api/types";
import { PageHead } from "../components/Layout";
import { Badge, Btn, ErrorBox, errText, Field, FormModal, Icon, LoadError, Loading, Modal, Tabs, useLoad, useToast } from "../components/ui";
import { fmtDateTime } from "../lib/format";

const ROLES: [string, string, string][] = [
  ["SA", "Super Admin", "Everything, including corrections, voids, links, users and settings."],
  ["STA", "Studio Admin", "All studios; catalogue, emails and audit. No corrections."],
  ["SM", "Studio Manager", "Only the studios assigned below."],
  ["DD", "D&D User", "D&D engagements, dispatch and blacklist. No Studio data."],
];

export function Admin() {
  const [tab, setTab] = useState("users");
  return (
    <>
      <PageHead title="Studios & users" sub="Who can sign in, their role and the studios they work at. Access changes apply immediately." />
      <Tabs tabs={[["users", "Users"], ["studios", "Studios"]]} value={tab} onChange={setTab} />
      {tab === "users" ? <Users /> : <Studios />}
    </>
  );
}

function Users() {
  const toast = useToast();
  const r = useLoad(async () => ({ users: await get<User[]>("/users"), studios: await get<Studio[]>("/studios") }), []);
  const [form, setForm] = useState<User | "new" | null>(null);
  const [temp, setTemp] = useState<{ name: string; pw: string } | null>(null);
  if (r.error) return <LoadError error={r.error} />;
  if (!r.data) return <Loading />;
  return (
    <>
      <div className="p-tools"><button className="btn primary" onClick={() => setForm("new")}><Icon n="plus" />New user</button></div>
      <div className="tbl-wrap"><table className="tbl stack">
        <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Studios</th><th>Last sign-in</th><th>Status</th><th></th></tr></thead>
        <tbody>{r.data.users.map((u) => (
          <tr key={u.id}><td data-l="Name"><b>{u.name}</b></td><td data-l="Email">{u.email}</td><td data-l="Role">{u.role_name}</td>
            <td data-l="Studios">{u.role === "SM" ? u.studios.map((s) => s.code).join(", ") : u.role === "DD" ? "–" : "All"}</td>
            <td data-l="Last sign-in">{fmtDateTime(u.last_login_at)}</td>
            <td data-l="Status"><Badge text={u.active ? "Active" : "Inactive"} />{u.locked && <> <Badge text="Locked" /></>}{u.must_change_password && <div className="muted sm">Temporary password</div>}</td>
            <td className="act"><div className="row-a">
              <button className="btn sm" onClick={() => setForm(u)}>Edit</button>
              <Btn kind="sm" onClick={async () => { const x = await post<{ temporary_password: string }>(`/users/${u.id}/reset-password`); setTemp({ name: u.name, pw: x.temporary_password }); r.reload(); }}>Reset password</Btn>
              <Btn kind="sm ghost" onClick={async () => { await post(`/users/${u.id}/active`, { active: !u.active }); toast(u.active ? `${u.name} deactivated and signed out.` : `${u.name} reactivated.`); r.reload(); }}>{u.active ? "Deactivate" : "Reactivate"}</Btn>
            </div></td></tr>))}
        </tbody></table></div>
      {form && <UserForm u={form === "new" ? null : form} studios={r.data.studios} onClose={() => setForm(null)}
        onSaved={(u, pw) => { r.reload(); if (pw) setTemp({ name: u.name, pw }); else toast("User saved."); }} />}
      {temp && (
        <Modal title={`Temporary password for ${temp.name}`} size="sm" onClose={() => setTemp(null)} footer={<button className="btn primary" onClick={() => setTemp(null)}>Done</button>}>
          <p>Give this to the user in person or by phone. It is shown only once, and they must choose their own password when they sign in.</p>
          <div className="temp-pw">{temp.pw}</div>
          <button className="btn sm mt" onClick={() => navigator.clipboard.writeText(temp.pw)}><Icon n="copy" />Copy</button>
        </Modal>
      )}
    </>
  );
}

function UserForm({ u, studios, onClose, onSaved }: { u: User | null; studios: Studio[]; onClose: () => void; onSaved: (u: User, pw?: string) => void }) {
  const [f, setF] = useState({ name: u?.name || "", email: u?.email || "", role: u?.role || "SM", studio_ids: u?.studios.map((s) => s.id) || [] as string[] });
  return (
    <FormModal title={u ? `Edit ${u.name}` : "New user"} submitLabel={u ? "Save user" : "Create user"} onClose={onClose}
      onSubmit={async () => {
        const body = { ...f, studio_ids: f.role === "SM" ? f.studio_ids : [] };
        if (u) onSaved(await put<User>(`/users/${u.id}`, body));
        else { const x = await post<User & { temporary_password: string }>("/users", body); onSaved(x, x.temporary_password); }
      }}>
      <div className="grid2">
        <Field label="Name" req><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} maxLength={80} /></Field>
        <Field label="Work email" req><input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} maxLength={120} /></Field>
      </div>
      <div className="field"><span className="lbl">Role</span>
        {ROLES.map(([k, l, d]) => <label key={k} className="radio"><input type="radio" name="role" checked={f.role === k} onChange={() => setF({ ...f, role: k as User["role"] })} /><span><b>{l}</b> – {d}</span></label>)}
      </div>
      {f.role === "SM" && <div className="field"><span className="lbl">Studios</span>
        {studios.filter((s) => s.active || f.studio_ids.includes(s.id)).map((s) => (
          <label key={s.id} className="chk-row"><input type="checkbox" checked={f.studio_ids.includes(s.id)}
            onChange={(e) => setF({ ...f, studio_ids: e.target.checked ? [...f.studio_ids, s.id] : f.studio_ids.filter((x) => x !== s.id) })} />{s.name}</label>))}
      </div>}
      {u && <p className="muted sm">Changing the role or studios signs the user out so the new access applies straight away.</p>}
    </FormModal>
  );
}

function Studios() {
  const toast = useToast();
  const r = useLoad(() => get<Studio[]>("/studios"), []);
  const [form, setForm] = useState<Studio | "new" | null>(null);
  if (r.error) return <LoadError error={r.error} />;
  if (!r.data) return <Loading />;
  return (
    <>
      <div className="p-tools"><button className="btn primary" onClick={() => setForm("new")}><Icon n="plus" />New studio</button></div>
      <div className="tbl-wrap"><table className="tbl stack">
        <thead><tr><th>Code</th><th>Studio</th><th>City</th><th>Time zone</th><th>Status</th><th></th></tr></thead>
        <tbody>{r.data.map((s) => (
          <tr key={s.id}><td data-l="Code"><b>{s.code}</b></td><td data-l="Studio">{s.name}</td><td data-l="City">{s.city}</td><td data-l="Time zone">{s.timezone}</td>
            <td data-l="Status"><Badge text={s.active ? "Active" : "Inactive"} /></td>
            <td className="act"><div className="row-a"><button className="btn sm" onClick={() => setForm(s)}>Edit</button>
              <Btn kind="sm ghost" onClick={async () => { await post(`/studios/${s.id}/active`, { active: !s.active }); toast(s.active ? "Studio deactivated." : "Studio reactivated."); r.reload(); }}>{s.active ? "Deactivate" : "Reactivate"}</Btn></div></td></tr>))}
        </tbody></table></div>
      {form && <StudioForm s={form === "new" ? null : form} onClose={() => setForm(null)} onSaved={() => { toast("Studio saved."); r.reload(); }} />}
    </>
  );
}

function StudioForm({ s, onClose, onSaved }: { s: Studio | null; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ code: s?.code || "", name: s?.name || "", city: s?.city || "", timezone: s?.timezone || "Asia/Kolkata" });
  return (
    <FormModal title={s ? `Edit ${s.name}` : "New studio"} submitLabel="Save studio" onClose={onClose}
      onSubmit={async () => { if (s) await put(`/studios/${s.id}`, f); else await post("/studios", f); onSaved(); }}>
      <div className="grid2">
        <Field label="Code" req hint={s ? "The code cannot change; it is part of every visit and issue number." : "2–4 letters, used in visit and issue numbers."}><input value={f.code} disabled={!!s} onChange={(e) => setF({ ...f, code: e.target.value.toUpperCase() })} maxLength={4} /></Field>
        <Field label="Name" req><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} maxLength={80} /></Field>
        <Field label="City" req><input value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} maxLength={60} /></Field>
        <Field label="Time zone" req hint="Visit dates and reminders follow this zone."><select value={f.timezone} onChange={(e) => setF({ ...f, timezone: e.target.value })}>
          {["Asia/Kolkata", "America/New_York", "Europe/London", "Asia/Dubai", "Asia/Dhaka", "Asia/Shanghai"].map((z) => <option key={z}>{z}</option>)}</select></Field>
      </div>
    </FormModal>
  );
}

/* ---------------- settings + couriers ---------------- */
export function SettingsPage() {
  const toast = useToast();
  const r = useLoad(async () => ({ s: await get<Settings>("/settings"), couriers: await get<Courier[]>("/couriers") }), []);
  const [s, setS] = useState<(Omit<Settings, "reminder_days"> & { reminder_days: string }) | null>(null);
  const [errs, setErrs] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [cform, setCform] = useState<Courier | "new" | null>(null);
  if (r.error) return <LoadError error={r.error} />;
  if (!r.data) return <Loading />;
  const cur = s || { ...r.data.s, reminder_days: r.data.s.reminder_days.join(", ") };
  const set = (k: string, v: unknown) => setS({ ...cur, [k]: v } as any);
  return (
    <>
      <PageHead title="Settings" sub="Business rules FC Group confirms (CR §9). Link validity and reminder days apply to issues and links created from now on." />
      <div className="cols">
        <section className="panel pad">
          <h2>Feedback, reminders and sessions</h2>
          <ErrorBox messages={errs} />
          <div className="grid2">
            <Field label="Feedback link validity (days)"><input inputMode="numeric" value={cur.link_days} onChange={(e) => set("link_days", e.target.value)} /></Field>
            <Field label="Reminder days after issue" hint="For example 3, 7, 14"><input value={cur.reminder_days} onChange={(e) => set("reminder_days", e.target.value)} /></Field>
            <Field label="Automatic email attempts"><input inputMode="numeric" value={cur.auto_retry_max} onChange={(e) => set("auto_retry_max", e.target.value)} /></Field>
            <Field label="Sign out after idle (minutes)"><input inputMode="numeric" value={cur.session_minutes} onChange={(e) => set("session_minutes", e.target.value)} /></Field>
            <Field label="Back-dating limit (days)"><input inputMode="numeric" value={cur.max_back_days} onChange={(e) => set("max_back_days", e.target.value)} /></Field>
            <Field label="D&D follow-up after delivery (days)"><input inputMode="numeric" value={cur.dd_follow_up_days} onChange={(e) => set("dd_follow_up_days", e.target.value)} /></Field>
          </div>
          <label className="chk-row"><input type="checkbox" checked={cur.require_override_reason} onChange={(e) => set("require_override_reason", e.target.checked)} />Require a reason to continue despite pending feedback</label>
          <label className="chk-row"><input type="checkbox" checked={cur.log_views} onChange={(e) => set("log_views", e.target.checked)} />Record who opens visits, customers and engagements</label>
          <button className={`btn primary mt ${busy ? "is-busy" : ""}`} disabled={busy} onClick={async () => {
            setBusy(true); setErrs([]);
            try {
              const body = { ...cur, link_days: Number(cur.link_days), auto_retry_max: Number(cur.auto_retry_max), session_minutes: Number(cur.session_minutes), max_back_days: Number(cur.max_back_days),
                dd_follow_up_days: Number(cur.dd_follow_up_days), reminder_days: String(cur.reminder_days).split(",").map((x) => Number(x.trim())).filter((x) => !Number.isNaN(x)) };
              await put("/settings", body); toast("Settings saved."); setS(null); r.reload();
            } catch (e) { setErrs(errText(e)); } finally { setBusy(false); }
          }}>Save settings</button>
        </section>
        <section className="panel pad">
          <div className="p-head"><h2>Couriers (D&amp;D)</h2><button className="btn sm" onClick={() => setCform("new")}><Icon n="plus" />New courier</button></div>
          <p className="muted sm">The tracking page opens when D&amp;D users click a tracking number. Put {"{tracking}"} in the address where the courier accepts the number.</p>
          <table className="tbl"><thead><tr><th>Courier</th><th>Tracking page</th><th></th></tr></thead>
            <tbody>{r.data.couriers.map((c) => (
              <tr key={c.id}><td><b>{c.name}</b> {!c.active && <Badge text="Inactive" />}</td><td className="wrap">{c.url || <span className="muted">None</span>}</td>
                <td className="act"><div className="row-a"><button className="btn sm" onClick={() => setCform(c)}>Edit</button>
                  <Btn kind="sm ghost" onClick={async () => { await post(`/couriers/${c.id}/active`, { active: !c.active }); r.reload(); }}>{c.active ? "Deactivate" : "Reactivate"}</Btn></div></td></tr>))}
            </tbody></table>
        </section>
      </div>
      {cform && <CourierForm c={cform === "new" ? null : cform} onClose={() => setCform(null)} onSaved={() => { toast("Courier saved."); r.reload(); }} />}
    </>
  );
}

function CourierForm({ c, onClose, onSaved }: { c: Courier | null; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ name: c?.name || "", url: c?.url || "" });
  return (
    <FormModal title={c ? `Edit ${c.name}` : "New courier"} submitLabel="Save courier" onClose={onClose}
      onSubmit={async () => { if (c) await put(`/couriers/${c.id}`, f); else await post("/couriers", f); onSaved(); }}>
      <Field label="Courier name" req><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} maxLength={40} /></Field>
      <Field label="Tracking page" hint="https:// address. Example: https://www.example.com/track?awb={tracking}"><input value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} maxLength={300} /></Field>
    </FormModal>
  );
}
