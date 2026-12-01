import { useState } from "react";
import { ApiError, get, post, put } from "../api/client";
import type { Customer, Studio } from "../api/types";
import { useAuth } from "../lib/auth";
import { Field, FormModal, Modal, useLoad, useToast } from "./ui";

type Dup = { id: string; code: string; name: string; company: string; reasons: string[] };

/** Create or edit a customer. Handles duplicate warnings and offers to move open issues to a new email. */
export function CustomerForm({ customer, prefill, onClose, onSaved, onUseExisting }: {
  customer?: Customer | null; prefill?: Partial<Customer>; onClose: () => void; onSaved: (c: Customer) => void; onUseExisting?: (id: string) => void;
}) {
  const { me } = useAuth();
  const toast = useToast();
  const studios = useLoad(() => get<Studio[]>("/studios"), []);
  const c = customer;
  const [f, setF] = useState({
    name: c?.name ?? prefill?.name ?? "", company: c?.company ?? "", email: c?.email ?? "", mobile: c?.mobile ?? prefill?.mobile ?? "",
    city: c?.city ?? "", home_studio_id: c?.home_studio?.id ?? (me!.role === "SM" ? me!.studio_ids[0] : ""),
  });
  const [dups, setDups] = useState<Dup[]>([]);
  const [reason, setReason] = useState("");
  const [oldEmails, setOldEmails] = useState<{ saved: Customer; issues: { visit_id: string; issue_no: string; studio: string; email: string }[] } | null>(null);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const allowed = (studios.data || []).filter((s) => s.active && (me!.role !== "SM" || me!.studio_ids.includes(s.id) || s.id === f.home_studio_id));

  if (oldEmails) {
    return (
      <Modal title="Update open issues to the new email?" onClose={() => { onSaved(oldEmails.saved); onClose(); }}
        footer={<>
          <button className="btn ghost" onClick={() => { onSaved(oldEmails.saved); onClose(); }}>Keep the old address</button>
          <button className="btn primary" onClick={async () => {
            await post(`/customers/${oldEmails.saved.id}/issue-emails`, { visit_ids: oldEmails.issues.map((i) => i.visit_id) });
            toast("Reminders will go to the new email.");
            onSaved(oldEmails.saved); onClose();
          }}>Update {oldEmails.issues.length} issue{oldEmails.issues.length === 1 ? "" : "s"}</button></>}>
        <p>Reminders for these open issues still go to the old address:</p>
        <ul>{oldEmails.issues.map((i) => <li key={i.visit_id}>{i.issue_no} ({i.studio}) – {i.email}</li>)}</ul>
      </Modal>
    );
  }

  return (
    <FormModal title={c ? `Edit ${c.name}` : "New customer"} submitLabel={c ? "Save changes" : "Add customer"} onClose={onClose}
      onSubmit={async () => {
        const body = { ...f, home_studio_id: f.home_studio_id || null, duplicate_reason: reason, ...(c ? { version: c.version } : {}) };
        try {
          const saved = c ? await put<Customer & { issues_with_old_email: any[] }>(`/customers/${c.id}`, body) : await post<Customer>("/customers", body);
          toast(c ? "Customer updated." : `${saved.name} added.`);
          const issues = (saved as any).issues_with_old_email as any[] | undefined;
          if (issues && issues.length) {
            setOldEmails({ saved, issues });
            return false;
          }
          onSaved(saved);
          return true;
        } catch (e) {
          if (e instanceof ApiError && e.code === "duplicate") setDups((e.body.matches as Dup[]) || []);
          throw e;
        }
      }}>
      {dups.length > 0 && (
        <div className="callout warn">
          <span>
            <b>Possible duplicate.</b>
            <ul className="dup-l">{dups.map((d) => (
              <li key={d.id}>{d.name}{d.company ? ` (${d.company})` : ""} – {d.reasons.join(", ")}
                {onUseExisting && <button type="button" className="btn sm" onClick={() => { onUseExisting(d.id); onClose(); }}>Use this customer</button>}</li>))}
            </ul>
            <label className="field">Why is this a different customer?<input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="For example: sister company with a shared mobile" /></label>
          </span>
        </div>
      )}
      <div className="grid2">
        <Field label="Name" req><input value={f.name} onChange={set("name")} maxLength={80} /></Field>
        <Field label="Company"><input value={f.company} onChange={set("company")} maxLength={100} /></Field>
        <Field label="Email" hint="Needed to issue samples: the summary and feedback link go here."><input type="email" value={f.email} onChange={set("email")} maxLength={120} /></Field>
        <Field label="Mobile" req><input value={f.mobile} onChange={set("mobile")} inputMode="tel" maxLength={20} /></Field>
        <Field label="City"><input value={f.city} onChange={set("city")} maxLength={60} /></Field>
        <Field label="Home studio" hint="Studio Managers see customers linked to their studios.">
          <select value={f.home_studio_id || ""} onChange={set("home_studio_id")}>
            {me!.role !== "SM" && <option value="">None</option>}
            {allowed.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </Field>
      </div>
    </FormModal>
  );
}
