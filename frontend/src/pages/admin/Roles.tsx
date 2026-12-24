import { useEffect, useState } from "react";
import { askConfirm } from "../../ui/confirm";
import { api } from "../../api";
import { useSubmit } from "../../ui/LoadState";
import { ROLE_WORDS, type Perm, type Role } from "./Users";
import { countAr } from "../../lib/i18n";
import "../../styles/assistant.css";

export function Roles() {
  const [roles, setRoles] = useState<Role[]>([]);
  const [perms, setPerms] = useState<Perm[]>([]);
  const [edit, setEdit] = useState<Role | null>(null);
  const [draft, setDraft] = useState<Set<string>>(new Set());
  const [nf, setNf] = useState({ name_ar: "", description: "" });
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const load = async () => {
    const [r, p] = await Promise.all([api<Role[]>("/api/admin/roles"), api<Perm[]>("/api/admin/permissions")]);
    setRoles(r); setPerms(p);
  };
  useEffect(() => { load().catch((e) => setMsg({ kind: "err", text: e.message })); }, []);
  const [busy, guard] = useSubmit();
  const run = (fn: () => Promise<unknown>, ok: string) => guard(async () => {
    setMsg(null);
    try { await fn(); await load(); setMsg({ kind: "ok", text: ok }); } catch (e) { setMsg({ kind: "err", text: (e as Error).message }); }
  });
  const startEdit = (r: Role | null) => { setEdit(r); setDraft(new Set(r?.permissions ?? [])); };
  const groups = [...new Set(perms.map((p) => p.group))];
  const isNew = edit === null;  // الصلاحيات ظاهرة فورًا في «دور جديد»؛ المفتاح الداخلي يولّده البرنامج من الاسم

  const PermBoxes = ({ disabled }: { disabled?: boolean }) => (
    <>
      {groups.map((g) => (
        <div key={g}>
          <div className="mu" style={{ fontWeight: 700, margin: "8px 0 4px" }}>{g}</div>
          <div className="perm-grid">
            {perms.filter((p) => p.group === g).map((p) => (
              <label key={p.key} className="chk">
                <input type="checkbox" disabled={disabled} checked={draft.has(p.key)} onChange={(e) => {
                  const d = new Set(draft); if (e.target.checked) d.add(p.key); else d.delete(p.key); setDraft(d);
                }} />{p.ar}
              </label>
            ))}
          </div>
        </div>
      ))}
    </>
  );

  return (
    <div className="cols">
      <div className="grow">
        {msg && <div className={`msg ${msg.kind}`} role="status">{msg.text}</div>}
        <section className="card">
          <h2>الأدوار</h2>
          {roles.map((r) => (
            <div className="row" key={r.key}>
              <span className="f"><b>{r.name_ar}</b> {r.builtin ? <span className="pill p-n">جاهز</span> : <span className="pill p-ac">أضفتموه</span>}
                {ROLE_WORDS[r.key] && <p className="rl-desc">{ROLE_WORDS[r.key]}</p>}
                <span className="mu">{r.description} · {countAr(r.permissions.length, { one: "صلاحية", two: "صلاحيتان", few: "صلاحيات", many: "صلاحية", fem: true })}</span></span>
              <button className="btn sm" onClick={() => startEdit(r)}>الصلاحيات</button>
              {!r.builtin && <button className="btn sm danger" onClick={async () => { if (await askConfirm({ message: `حذف دور «${r.name_ar}»؟ من يحمله يفقد صلاحياته، وتبقى أدواره الأخرى.`, ok: "احذف الدور", danger: true })) run(() => api(`/api/admin/roles/${r.key}`, { method: "DELETE" }), "حُذف الدور."); }}>حذف</button>}
            </div>
          ))}
        </section>
        {edit && (
          <section className="card">
            <h2>صلاحيات: {edit.name_ar}</h2>
            {edit.key === "admin" && <div className="msg warn">دور المدير يحمل كل الصلاحيات دائمًا.</div>}
            <PermBoxes disabled={edit.key === "admin"} />
            {edit.key !== "admin" && (
              <div className="tabs">
                <button className="btn pri" onClick={() => run(() => api(`/api/admin/roles/${edit.key}/permissions`, { method: "PUT", body: { permissions: [...draft] } }), "حُفظت صلاحيات الدور، وتسري فورًا على كل من يحمله.")}>حفظ</button>
                <button className="btn" onClick={() => setEdit(null)}>إغلاق</button>
              </div>
            )}
          </section>
        )}
      </div>
      <div className="side">
        <section className="card">
          <h2>دور جديد</h2>
          <span className="mu">إن لم يناسبك دور جاهز: مثل «مدقق صور» أو «منسّق تدريب». اختر ما يستطيع فعله من القائمة.</span>
          <label className="fld">الاسم<input className="inp" placeholder="مدقق صور" value={nf.name_ar} onChange={(e) => { setNf({ ...nf, name_ar: e.target.value }); if (edit) startEdit(null); }} /></label>
          <label className="fld">الوصف<input className="inp" value={nf.description} onChange={(e) => setNf({ ...nf, description: e.target.value })} /></label>
          {isNew ? <PermBoxes /> : <button className="btn sm" onClick={() => startEdit(null)}>أغلق «{edit?.name_ar}» وابدأ دورًا جديدًا</button>}
          <button className="btn pri" disabled={busy || !nf.name_ar.trim() || !draft.size || !isNew}
            data-why={!nf.name_ar.trim() ? "اكتب اسم الدور" : !draft.size ? "اختر صلاحية واحدة على الأقل" : ""}
            onClick={() => run(async () => { await api("/api/admin/roles", { method: "POST", body: { ...nf, permissions: [...draft] } }); setNf({ name_ar: "", description: "" }); setDraft(new Set()); }, "أُنشئ الدور.")}>إنشاء الدور</button>
          {isNew && (!nf.name_ar.trim() || !draft.size) && <span className="mu" style={{ fontSize: 12 }}>{!nf.name_ar.trim() ? "اكتب اسم الدور" : "اختر صلاحية واحدة على الأقل"} ليتفعّل الزر.</span>}
        </section>
      </div>
    </div>
  );
}
