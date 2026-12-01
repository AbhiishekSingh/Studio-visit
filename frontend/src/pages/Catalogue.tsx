import { useState } from "react";
import { api, get, post, put } from "../api/client";
import type { Page, Sample, SampleType } from "../api/types";
import { PageHead } from "../components/Layout";
import { Badge, Btn, Empty, Field, FormModal, Icon, LoadError, Loading, Pager, Swatch, Tabs, useLoad, useToast } from "../components/ui";
import { useAuth } from "../lib/auth";
import { SEASONS, UNITS } from "../lib/constants";
import { qtyFmt } from "../lib/format";

const LIMIT = 48;

export function Catalogue() {
  const { can } = useAuth();
  const edit = can("samples.edit");
  const [tab, setTab] = useState("samples");
  return (
    <>
      <PageHead title="Catalogue" sub={edit ? "Maintain samples and sample types. Edits never change samples already issued." : "The sample catalogue. Studio Admins maintain it."} />
      {edit && <Tabs tabs={[["samples", "Samples"], ["types", "Sample types"]]} value={tab} onChange={setTab} />}
      {tab === "samples" ? <Samples edit={edit} /> : <Types />}
    </>
  );
}

function Samples({ edit }: { edit: boolean }) {
  const toast = useToast();
  const [f, setF] = useState({ q: "", type_id: "", season: "", status: "Active" });
  const [offset, setOffset] = useState(0);
  const [form, setForm] = useState<Sample | "new" | null>(null);
  const types = useLoad(() => get<SampleType[]>("/sample-types"), []);
  const r = useLoad(() => get<Page<Sample>>("/samples", { ...f, limit: LIMIT, offset }), [JSON.stringify(f), offset]);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => { setF({ ...f, [k]: e.target.value }); setOffset(0); };
  const upload = async (s: Sample, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    await api(`/samples/${s.id}/photo`, { method: "POST", form: fd });
    toast("Photo updated.");
    r.reload();
  };
  return (
    <>
      <div className="toolbar">
        <div className="search-in grow"><Icon n="search" /><input type="search" value={f.q} onChange={set("q")} placeholder="Code, name, collection, composition or colour" aria-label="Search samples" /></div>
        <select value={f.type_id} onChange={set("type_id")} aria-label="Type"><option value="">All types</option>{(types.data || []).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select>
        <select value={f.season} onChange={set("season")} aria-label="Season"><option value="">All seasons</option>{SEASONS.filter(Boolean).map((s) => <option key={s}>{s}</option>)}</select>
        {edit && <select value={f.status} onChange={set("status")} aria-label="Status"><option>Active</option><option>Inactive</option><option value="All">All</option></select>}
        {edit && <button className="btn primary" onClick={() => setForm("new")}><Icon n="plus" />New sample</button>}
      </div>
      {r.error ? <LoadError error={r.error} reload={r.reload} /> : !r.data ? <Loading /> : !r.data.items.length ? <Empty>No samples match.</Empty> : (
        <>
          <div className="tbl-wrap"><table className="tbl stack">
            <thead><tr><th></th><th>Code</th><th>Sample</th><th>Type</th><th>Collection</th><th>Composition</th><th>Status</th>{edit && <th></th>}</tr></thead>
            <tbody>{r.data.items.map((s) => (
              <tr key={s.id}>
                <td className="sw-td"><Swatch s={s} size="sm" /></td><td data-l="Code"><b>{s.code}</b></td>
                <td data-l="Sample">{s.name}<div className="muted sm">{s.colour_name}{s.gsm ? ` · ${s.gsm} GSM` : ""}</div></td>
                <td data-l="Type">{s.type.name}</td><td data-l="Collection">{s.collection} {s.season && <span className="muted sm">· {s.season}</span>}</td>
                <td data-l="Composition">{s.composition}</td><td data-l="Status"><Badge text={s.active ? "Active" : "Inactive"} /></td>
                {edit && <td className="act"><div className="row-a">
                  <button className="btn sm" onClick={() => setForm(s)}>Edit</button>
                  <label className="btn sm">Photo<input type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(e) => e.target.files?.[0] && upload(s, e.target.files[0]).catch((x) => toast(String(x.message), "bad"))} /></label>
                  <Btn kind="sm ghost" onClick={async () => { await post(`/samples/${s.id}/active`, { active: !s.active }); r.reload(); }}>{s.active ? "Deactivate" : "Reactivate"}</Btn>
                </div></td>}
              </tr>))}
            </tbody></table></div>
          <Pager total={r.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
        </>
      )}
      {form && <SampleForm s={form === "new" ? null : form} types={types.data || []} onClose={() => setForm(null)} onSaved={() => { toast("Sample saved."); r.reload(); }} />}
    </>
  );
}

function SampleForm({ s, types, onClose, onSaved }: { s: Sample | null; types: SampleType[]; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({
    code: s?.code || "", name: s?.name || "", type_id: s?.type.id || "", collection: s?.collection || "", season: s?.season || "",
    composition: s?.composition || "", gsm: s?.gsm ? String(s.gsm) : "", colour: s?.colour || "#cccccc", colour_name: s?.colour_name || "", weave: s?.weave || "plain",
  });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <FormModal title={s ? `Edit ${s.code}` : "New sample"} submitLabel="Save sample" onClose={onClose}
      onSubmit={async () => { const body = { ...f, gsm: f.gsm ? Number(f.gsm) : null }; if (s) await put(`/samples/${s.id}`, body); else await post("/samples", body); onSaved(); }}>
      <div className="grid2">
        <Field label="Code" req><input value={f.code} onChange={set("code")} maxLength={20} /></Field>
        <Field label="Type" req><select value={f.type_id} onChange={set("type_id")}><option value="">Select</option>{types.filter((t) => t.active || t.id === f.type_id).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></Field>
        <Field label="Name" req span2><input value={f.name} onChange={set("name")} maxLength={90} /></Field>
        <Field label="Collection"><input value={f.collection} onChange={set("collection")} maxLength={60} /></Field>
        <Field label="Season"><select value={f.season} onChange={set("season")}>{SEASONS.map((x) => <option key={x} value={x}>{x || "None"}</option>)}</select></Field>
        <Field label="Composition"><input value={f.composition} onChange={set("composition")} maxLength={120} /></Field>
        <Field label="GSM"><input value={f.gsm} onChange={set("gsm")} inputMode="numeric" /></Field>
        <Field label="Colour"><input type="color" value={f.colour} onChange={set("colour")} /></Field>
        <Field label="Colour name"><input value={f.colour_name} onChange={set("colour_name")} maxLength={40} /></Field>
        <Field label="Construction"><select value={f.weave} onChange={set("weave")}>{["plain", "twill", "satin", "knit", "print", "book"].map((w) => <option key={w}>{w}</option>)}</select></Field>
      </div>
    </FormModal>
  );
}

function Types() {
  const toast = useToast();
  const r = useLoad(() => get<SampleType[]>("/sample-types"), []);
  const [form, setForm] = useState<SampleType | "new" | null>(null);
  if (r.error) return <LoadError error={r.error} />;
  if (!r.data) return <Loading />;
  return (
    <>
      <div className="p-tools"><button className="btn primary" onClick={() => setForm("new")}><Icon n="plus" />New type</button></div>
      <div className="tbl-wrap"><table className="tbl stack">
        <thead><tr><th>Type</th><th>Unit</th><th className="num">Step</th><th className="num">Max per line</th><th>Status</th><th></th></tr></thead>
        <tbody>{r.data.map((t) => (
          <tr key={t.id}><td data-l="Type"><b>{t.name}</b></td><td data-l="Unit">{t.unit}</td><td className="num" data-l="Step">{qtyFmt(t.step)}</td><td className="num" data-l="Max">{qtyFmt(t.max_qty)}</td>
            <td data-l="Status"><Badge text={t.active ? "Active" : "Inactive"} /></td>
            <td className="act"><div className="row-a"><button className="btn sm" onClick={() => setForm(t)}>Edit</button>
              <Btn kind="sm ghost" onClick={async () => { await post(`/sample-types/${t.id}/active`, { active: !t.active }); toast(t.active ? "Type deactivated." : "Type reactivated."); r.reload(); }}>{t.active ? "Deactivate" : "Reactivate"}</Btn></div></td></tr>))}
        </tbody></table></div>
      {form && <TypeForm t={form === "new" ? null : form} onClose={() => setForm(null)} onSaved={() => { toast("Sample type saved."); r.reload(); }} />}
    </>
  );
}

function TypeForm({ t, onClose, onSaved }: { t: SampleType | null; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ name: t?.name || "", unit: t?.unit || "pcs", step: t ? String(Number(t.step)) : "1", max_qty: t ? String(Number(t.max_qty)) : "5" });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <FormModal title={t ? `Edit ${t.name}` : "New sample type"} submitLabel="Save type" onClose={onClose}
      onSubmit={async () => { if (t) await put(`/sample-types/${t.id}`, f); else await post("/sample-types", f); onSaved(); }}>
      <div className="grid2">
        <Field label="Name" req><input value={f.name} onChange={set("name")} maxLength={40} /></Field>
        <Field label="Unit" req><select value={f.unit} onChange={set("unit")}>{UNITS.map((u) => <option key={u}>{u}</option>)}</select></Field>
        <Field label="Step" req hint="Quantities go up in this step."><input value={f.step} onChange={set("step")} inputMode="decimal" /></Field>
        <Field label="Maximum per line" req><input value={f.max_qty} onChange={set("max_qty")} inputMode="decimal" /></Field>
      </div>
    </FormModal>
  );
}
