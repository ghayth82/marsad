// إيقاف موظف دون أن يضيع عمله (K5 B4/N17)، و«ادعُ فريقًا» دفعة واحدة. البرنامج لا يرسل بريدًا: الروابط للمدير يرسلها بنفسه.
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { askConfirm } from "../../ui/confirm";
import { LoadState, useLoad } from "../../ui/LoadState";

type Work = { user: { id: number; name: string; active: boolean }; claims: { id: number; text: string; priority: string; link: string }[];
  proposals: { claim_id: number; label: string; link: string }[]; cases: { id: number; title: string }[]; drafts: { id: number; title: string }[];
  tokens: { id: number; name: string }[]; contacts: number; vault_note: string; total: number };

export function OffboardBox({ userId, onDone }: { userId: number; onDone: () => unknown }) {
  const l = useLoad(() => api<Work>(`/api/newsroom/users/${userId}/open-work`), [userId]);
  const people = useLoad(() => api<{ id: number; full_name: string; email: string; is_active: boolean }[]>("/api/admin/users"), []);
  const [to, setTo] = useState("");
  const [cases, setCases] = useState(true);
  const [tokens, setTokens] = useState(true);
  const [m, setM] = useState<{ k: string; t: string } | null>(null);
  if (!l.data) return <LoadState l={l} what="العمل المفتوح" />;
  const w = l.data;
  const go = async (deactivate: boolean) => {
    if (deactivate && !to && w.claims.length && !(await askConfirm({ message: "لم تختر زميلًا: تعود الشائعات المفتوحة إلى «جديد» دون إسناد. أتابع؟", ok: "تابع" }))) return;
    setM(null);
    try {
      await api(`/api/newsroom/users/${userId}/hand-over`, { method: "POST", body: { to_user_id: to ? Number(to) : null, release_cases: cases, revoke_tokens: tokens, deactivate } });
      setM({ k: "ok", t: deactivate ? "نُقل العمل وأُوقف الحساب." : "نُقل العمل." });
      await l.reload(); await onDone();
    } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  };
  return (
    <div className="card" style={{ gap: 6 }} data-offboard>
      <b>قبل الإيقاف: ما بقي مفتوحًا عند {w.user.name}</b>
      {!w.total && <span className="mu">لا شيء مفتوح باسمه.</span>}
      {w.claims.length > 0 && <span>شائعات مُسندة: {w.claims.map((c) => <Link key={c.id} to={c.link} style={{ marginInlineEnd: 6 }}>#{c.id}{c.priority === "urgent" ? " (عاجل)" : ""}</Link>)}</span>}
      {w.proposals.length > 0 && <span>أحكام مقترحة تنتظر الاعتماد: {w.proposals.length} (تبقى باسمه ويعتمدها محرّر)</span>}
      {w.cases.length > 0 && <span>تحقيقات هو عضو فيها: {w.cases.map((c) => c.title).join("، ")}</span>}
      {w.drafts.length > 0 && <span>مسودات قصص: {w.drafts.length} (تبقى في تحقيقها)</span>}
      {w.tokens.length > 0 && <span>رموز وصول أنشأها: {w.tokens.map((t) => t.name).join("، ")}</span>}
      {w.contacts > 0 && <div className="msg warn" role="note">{w.vault_note}</div>}
      <label className="fld" style={{ maxWidth: 280 }}>انقلها إلى
        <select className="inp" value={to} onChange={(e) => setTo(e.target.value)}>
          <option value="">أعدها إلى «جديد» دون إسناد</option>
          {people.data?.filter((p) => p.is_active && p.id !== userId).map((p) => <option key={p.id} value={p.id}>{p.full_name || p.email}</option>)}
        </select></label>
      <label className="chk"><input type="checkbox" checked={cases} onChange={(e) => setCases(e.target.checked)} />أخرجه من التحقيقات (التحقيق الذي يملكه ينتقل إلى من اخترته)</label>
      <label className="chk"><input type="checkbox" checked={tokens} onChange={(e) => setTokens(e.target.checked)} />ألغِ رموز الوصول التي أنشأها</label>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        {w.user.active && <button type="button" className="btn sm danger" onClick={() => go(true)}>انقل العمل وأوقف الحساب</button>}
        {w.total > 0 && <button type="button" className="btn sm" onClick={() => go(false)}>انقل العمل فقط</button>}
      </div>
      {m && <div className={`msg ${m.k}`} role="status">{m.t}</div>}
    </div>
  );
}

type Prev = { line: number; email: string; full_name: string; role: string; role_ar?: string; invite_token?: string };

export function InviteTeam({ onCreated }: { onCreated: () => unknown }) {
  const [text, setText] = useState("");
  const [prev, setPrev] = useState<{ preview?: Prev[]; created?: Prev[]; errors: string[] } | null>(null);
  const [err, setErr] = useState("");
  const send = async (dry: boolean) => {
    setErr("");
    try { const r = await api<{ preview?: Prev[]; created?: Prev[]; errors: string[] }>("/api/newsroom/users/invite-team", { method: "POST", body: { text, dry_run: dry } }); setPrev(r); if (!dry) await onCreated(); }
    catch (x) { setErr((x as Error).message); }
  };
  const links = (prev?.created ?? []).map((p) => `${p.full_name || p.email}\t${p.email}\t${p.role_ar}\t${window.location.origin}/invite?token=${encodeURIComponent(p.invite_token ?? "")}`).join("\n");
  return (
    <section className="card" data-invite-team>
      <h2>ادعُ فريقًا</h2>
      <span className="mu">سطر لكل شخص: الاسم، البريد، الدور (صحفي، محرّر، مدير، باحث، متدرّب، مدرّس). بفاصلة أو فاصلة منقوطة. تُعرض المعاينة أولًا.</span>
      <textarea className="inp" rows={4} style={{ height: "auto" }} dir="auto" value={text} onChange={(e) => setText(e.target.value)} aria-label="قائمة الفريق" placeholder={"غيث المحادين، ghayth@example.org، صحفي\nغيث — محرّر، editor@example.org، محرّر"} />
      <div className="row" style={{ gap: 8 }}>
        <button type="button" className="btn sm" disabled={!text.trim()} onClick={() => send(true)}>عاين</button>
        {!!prev?.preview?.length && <button type="button" className="btn sm pri" onClick={() => send(false)}>أنشئ {prev.preview.length} حسابات</button>}
      </div>
      {prev?.preview && <ul>{prev.preview.map((p) => <li key={p.line}>{p.full_name || "—"} · <bdi dir="ltr">{p.email}</bdi> · {p.role}</li>)}</ul>}
      {!!prev?.errors.length && <div className="msg warn">{prev.errors.join("؛ ")}</div>}
      {!!prev?.created?.length && <>
        <div className="msg ok" role="status">أُنشئت الحسابات. أرسل لكل شخص رابطه بنفسك؛ البرنامج لا يرسل بريدًا.</div>
        <textarea className="inp" readOnly rows={Math.min(8, prev.created.length + 1)} dir="ltr" style={{ height: "auto", fontSize: 12 }} value={links} aria-label="روابط الدعوة" />
        <a className="btn sm" download="روابط الدعوة.csv" href={`data:text/csv;charset=utf-8,${encodeURIComponent("\ufeff" + links.replace(/\t/g, ","))}`}>نزّلها CSV</a>
      </>}
      {err && <div className="msg err">{err}</div>}
    </section>
  );
}
