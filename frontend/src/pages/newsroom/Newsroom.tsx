// «الإدارة ← غرفة الأخبار» (K5): كل ما يحتاجه رئيس التحرير والمانح في مكان واحد. داخلي كله؛ لا شيء يُنشر تلقائيًا.
import { useEffect, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes } from "react-router-dom";
import { api, apiForm } from "../../api";
import { ExportMenu } from "../../components/ExportMenu";
import { fmtDateAr, fmtDateTimeAr } from "../../lib/i18n";
import { useCan } from "../../session";
import { askConfirm } from "../../ui/confirm";
import { DateField } from "../../ui/DateField";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import { ImpactMore, TargetBars, type Target } from "./ImpactMore";

type M = { k: string; t: string } | null;
const Msg = ({ m }: { m: M }) => (m ? <div className={`msg ${m.k}`} role={m.k === "err" ? "alert" : "status"}>{m.t}</div> : null);
function useRun(reload?: () => unknown): [M, (fn: () => Promise<unknown>, ok: string) => Promise<void>, boolean] {
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setM(null);
    await submit(async () => { try { await fn(); setM({ k: "ok", t: ok }); await reload?.(); } catch (x) { setM({ k: (x as { ok?: boolean }).ok ? "ok" : "err", t: (x as Error).message }); await reload?.(); } });
  };
  return [m, run, busy];
}

export const NEWSROOM_TABS = [
  ["", "نظرة عامة"], ["policy", "السياسة التحريرية"], ["accreditation", "ملف الاعتماد"], ["impact", "الأثر والأهداف"],
  ["projects", "المشاريع والمنح"], ["desks", "المكاتب"], ["shifts", "المناوبات"], ["training", "تدريب الفريق"],
  ["coalition", "التحالف"], ["exit", "حزمة الخروج"],
] as const;

export function Newsroom() {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }} data-newsroom>
      <nav className="tabs" aria-label="أقسام غرفة الأخبار">
        {NEWSROOM_TABS.map(([to, ar]) => <NavLink key={to} end={!to} to={`/admin/newsroom${to ? `/${to}` : ""}`} className={({ isActive }) => (isActive ? "on" : "")}>{ar}</NavLink>)}
      </nav>
      <Routes>
        <Route index element={<Overview />} />
        <Route path="policy" element={<Policy />} />
        <Route path="accreditation" element={<Accreditation />} />
        <Route path="impact" element={<ImpactTab />} />
        <Route path="projects" element={<Projects />} />
        <Route path="desks" element={<Desks />} />
        <Route path="shifts" element={<Shifts />} />
        <Route path="training" element={<Training />} />
        <Route path="coalition" element={<Coalition />} />
        <Route path="exit" element={<Exit />} />
        <Route path="*" element={<Navigate to="/admin/newsroom" replace />} />
      </Routes>
    </div>
  );
}

// ---------- نظرة عامة: المساحة التجريبية وبلد غرفة الأخبار ----------

type Ov = { country: string; countries: { code: string; name: string; complete: boolean }[]; sample: { active: boolean; can_load: boolean; counts: Record<string, number> };
  orphaned: number; on_duty: string[]; gap: { text: string } | null; missed_targets: string[]; can_manage: boolean };
type Pack = { code: string; name: string; complete: boolean; places: string[]; electoral_body: { name: string; website: string };
  official_bodies: { name: string; website: string }[]; seed_sources: { name: string }[]; note: string };

function Overview() {
  const l = useLoad(() => api<Ov>("/api/newsroom/overview"), []);
  const [m, run, busy] = useRun(l.reload);
  if (!l.data) return <LoadState l={l} what="غرفة الأخبار" />;
  const d = l.data;
  return (
    <>
      {(d.orphaned > 0 || d.gap || d.missed_targets.length > 0) && (
        <section className="card" aria-label="تنبيهات الإدارة">
          {d.orphaned > 0 && <div className="msg warn">شائعات مُسندة لحساب موقوف: {d.orphaned}. <Link to="/tools/workflow">افتح لوحة سير العمل</Link> أو انقلها من «المستخدمون».</div>}
          {d.gap && <div className="msg warn">{d.gap.text} <Link to="/admin/newsroom/shifts">جدول المناوبة</Link></div>}
          {d.missed_targets.length > 0 && <div className="msg warn">أهداف لم تتحقق شهرين متتاليين: {d.missed_targets.join("، ")}</div>}
        </section>
      )}
      <section className="card" data-sample-card>
        <h2>جرّب على بيانات تجريبية</h2>
        <span className="mu">ليوم التقييم أو التدريب: 40 شائعة مخترعة في كل المراحل، مواقع وحسابات لا وجود لها، حملة وتصحيح واعتراض، وأرقام في الأثر.
          يظهر شريط «مساحة تجريبية — لا شيء هنا حقيقي» ما دامت محمّلة. تُحمَّل في تثبيت لم تُسجَّل فيه شائعة فقط، فلا تختلط بعملكم.</span>
        {d.sample.active ? <>
          <div className="msg warn">المساحة التجريبية محمّلة الآن.</div>
          {d.can_manage && <button className="btn danger" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={async () => {
            if (await askConfirm({ title: "إزالة المساحة التجريبية", message: "تُزال كل البيانات التجريبية التي أضافها البرنامج، ولا يُمس غيرها.", ok: "أزلها" }))
              run(() => api("/api/newsroom/sample", { method: "DELETE" }), "أُزيلت المساحة التجريبية. عدتم إلى تثبيتكم الحقيقي.");
          }}>أزل البيانات التجريبية وعُد إلى البرنامج الحقيقي</button>}
        </> : d.can_manage && <button className="btn pri" style={{ alignSelf: "flex-start" }} disabled={busy || !d.sample.can_load}
          onClick={() => run(() => api("/api/newsroom/sample", { method: "POST" }), "حُمّلت المساحة التجريبية. افتح «الشائعات» و«الإحصاءات» لتراها.")}>
          حمّل المساحة التجريبية</button>}
        {!d.sample.active && !d.sample.can_load && <span className="mu">في البرنامج شائعات حقيقية؛ لا تُحمَّل البيانات التجريبية فوقها.</span>}
      </section>
      <Country codes={d.countries} code={d.country} canManage={d.can_manage} onDone={l.reload} />
      <Msg m={m} />
    </>
  );
}

function Country({ codes, code, canManage, onDone }: { codes: Ov["countries"]; code: string; canManage: boolean; onDone: () => unknown }) {
  const l = useLoad(() => api<{ pack: Pack }>("/api/newsroom/country"), [code]);
  const [m, run, busy] = useRun(async () => { await onDone(); await l.reload(); });
  const [edit, setEdit] = useState<Pack | null>(null);
  useEffect(() => { if (l.data) setEdit(l.data.pack); }, [l.data]);
  if (!l.data || !edit) return <LoadState l={l} what="بلد غرفة الأخبار" />;
  const p = l.data.pack;
  return (
    <section className="card" data-country>
      <h2>بلد غرفة الأخبار</h2>
      <span className="mu">يحدد الأماكن والمواسم والجهات الرسمية وهيئة الانتخابات ومصادر البداية. الأردن الحزمة الكاملة؛ غيره قالب تكمله أنت.</span>
      <label className="fld" style={{ maxWidth: 260 }}>البلد
        <select className="inp" value={code} disabled={!canManage || busy} onChange={(e) => run(() => api("/api/newsroom/country", { method: "PUT", body: { code: e.target.value } }), "اختير البلد، وأُضيفت مواسمه وجهاته الرسمية إلى البرنامج.")}>
          {codes.map((c) => <option key={c.code} value={c.code}>{c.name}{c.complete ? "" : " (قالب)"}</option>)}
        </select></label>
      <span className="mu">{p.note}</span>
      <span>الأماكن: {p.places.join("، ") || "—"}</span>
      <span>هيئة الانتخابات: {p.electoral_body?.name || "لم تُكتب بعد"}</span>
      <span>مصادر البداية لهذا البلد: {p.seed_sources.length}</span>
      {canManage && !p.complete && <details><summary>أكمل حزمة {p.name}</summary>
        <label className="fld">الأماكن (سطر لكل محافظة أو منطقة)<textarea className="inp" rows={4} style={{ height: "auto" }} value={edit.places.join("\n")} onChange={(e) => setEdit({ ...edit, places: e.target.value.split("\n") })} /></label>
        <label className="fld">اسم هيئة الانتخابات<input className="inp" value={edit.electoral_body?.name ?? ""} onChange={(e) => setEdit({ ...edit, electoral_body: { ...edit.electoral_body, name: e.target.value } })} /></label>
        <label className="fld">موقعها<input className="inp" dir="ltr" value={edit.electoral_body?.website ?? ""} onChange={(e) => setEdit({ ...edit, electoral_body: { ...edit.electoral_body, website: e.target.value } })} /></label>
        <button className="btn sm" disabled={busy} onClick={() => run(() => api(`/api/newsroom/country/${p.code}/pack`, { method: "PUT", body: { places: edit.places.filter((x) => x.trim()), electoral_body: edit.electoral_body, official_bodies: edit.official_bodies } }), "حُفظت الحزمة.")}>احفظ الحزمة</button>
      </details>}
      <Msg m={m} />
    </section>
  );
}

// ---------- السياسة التحريرية ----------

type Pol = { rules: { key: string; title: string; where: string; why: string; value: string }[]; methodology: string; corrections: string;
  history: { at: string; by: string; action: string; target: string }[]; facts: { probation: number } };

function Policy() {
  const can = useCan();
  const l = useLoad(() => api<Pol>("/api/newsroom/policy"), []);
  const [prob, setProb] = useState(0);
  const [m, run, busy] = useRun(l.reload);
  useEffect(() => { if (l.data) setProb(l.data.facts.probation); }, [l.data]);
  if (!l.data) return <LoadState l={l} what="السياسة التحريرية" />;
  const d = l.data;
  return (
    <>
      <section className="card" data-policy>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <h2 style={{ flex: 1 }}>السياسة التحريرية كما يطبقها البرنامج</h2>
          <ExportMenu href="/api/newsroom/policy/export" title="السياسة التحريرية" label="صدّر سياستنا" formats={["docx", "print", "text"]} />
        </div>
        <span className="mu">كل قاعدة هنا من الإعدادات الفعلية، مع سببها ومكان تغييرها. «صدّر سياستنا» يعطي مستند Word، ومنه نص المنهجية لصفحة الشفافية.</span>
        <div className="tw"><table>
          <thead><tr><th>القاعدة</th><th>الآن</th><th>لماذا</th><th></th></tr></thead>
          <tbody>{d.rules.map((r) => <tr key={r.key}><td><b>{r.title}</b></td><td>{r.value}</td><td className="mu">{r.why}</td><td><Link to={r.where}>غيّرها</Link></td></tr>)}</tbody>
        </table></div>
      </section>
      {can("users.manage") && <section className="card">
        <h2>فترة التجربة للصحفي الجديد</h2>
        <span className="mu">أول أحكام الصحفي الجديد يعتمدها محرّر غيره دائمًا، حتى لو توقفت «المراجعة الثنائية». 0 = متوقفة.</span>
        <div style={{ display: "flex", gap: 8, alignItems: "end" }}>
          <label className="fld" style={{ width: 160 }}>عدد الأحكام<input className="inp" type="number" min={0} max={100} value={prob} onChange={(e) => setProb(Number(e.target.value))} /></label>
          <button className="btn sm" disabled={busy} onClick={() => run(() => api("/api/newsroom/policy/probation", { method: "PUT", body: { verdicts: prob } }), "حُفظت فترة التجربة.")}>احفظ</button>
        </div>
      </section>}
      <section className="card"><h2>منهجية التحقق (من إعداداتكم)</h2><p dir="auto">{d.methodology}</p>
        <h2>سياسة التصحيح (من إعداداتكم)</h2><p dir="auto">{d.corrections}</p>
        <Link to="/admin/transparency">انقلها إلى صفحة الشفافية</Link></section>
      <section className="card"><h2>آخر التغييرات</h2>
        {!d.history.length && <span className="mu">لا تغييرات مسجّلة بعد.</span>}
        {d.history.map((h, i) => <div key={i} className="row"><span className="f">{h.action} <span className="mu">{h.target}</span></span><span className="mu">{h.by} · {fmtDateTimeAr(h.at)}</span></div>)}
      </section>
      <Msg m={m} />
    </>
  );
}

// ---------- ملف الاعتماد ----------

type Acc = { months: number; threshold: number; langs: string[]; output: Record<string, number | string>[]; short_months: string[];
  shares: { total: number; two_sources_pct: number | null; primary_pct: number | null; contacted_pct: number | null; non_author_pct: number | null; self_approved: number };
  corrections_12m: number; transparency: { key: string; title: string; ok: boolean; criterion: string }[];
  sample: { id: number; text: string; label: string; grade: string; sources: number; approver: string; non_author: boolean; approved_at: string | null; link: string }[];
  criteria: { title: string; ok: boolean; detail: string }[]; note: string };
type Bal = { total: number; by_role: { key: string; pct: number }[]; by_list: { key: string; pct: number }[]; by_topic: { key: string; pct: number }[]; note: string };
const LANG: Record<string, string> = { ar: "العربية", en: "الإنجليزية" };
const pc = (v: number | null) => (v == null ? "—" : `${v}٪`);

function Accreditation() {
  const [seed, setSeed] = useState(1);
  const l = useLoad(() => api<Acc>(`/api/newsroom/accreditation?seed=${seed}`), [seed]);
  const b = useLoad(() => api<Bal>("/api/newsroom/balance"), []);
  if (!l.data) return <LoadState l={l} what="ملف الاعتماد" />;
  const d = l.data;
  return (
    <>
      <section className="card" data-accreditation>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <h2 style={{ flex: 1 }}>ملف الاعتماد (IFCN وEFCSN)</h2>
          <ExportMenu href="/api/newsroom/accreditation/export" params={{ seed: String(seed) }} title="ملف الاعتماد" label="صدّر الملف" formats={["docx", "print", "xlsx"]} />
        </div>
        <div className="msg" role="note">{d.note}</div>
        {d.criteria.map((c) => <div key={c.title} className="row"><span className={`pill ${c.ok ? "p-ok" : "p-warn"}`}>{c.ok ? "جاهز" : "ينقص"}</span><span className="f"><b>{c.title}</b> <span className="mu">— {c.detail}</span></span></div>)}
      </section>
      <section className="card"><h2>الإنتاج الشهري لكل لغة</h2>
        <span className="mu">الحد: {d.threshold} تحققات شهريًا لكل لغة. الأشهر الناقصة: {d.short_months.length ? d.short_months.join("، ") : "لا شيء"}</span>
        <div className="tw"><table><thead><tr><th>الشهر</th>{d.langs.map((x) => <th key={x}>{LANG[x] ?? x}</th>)}</tr></thead>
          <tbody>{d.output.map((o) => <tr key={String(o.month)}><td dir="ltr">{String(o.month)}</td>{d.langs.map((x) => <td key={x} style={{ color: Number(o[x]) < d.threshold ? "var(--warn)" : undefined }}>{String(o[x])}</td>)}</tr>)}</tbody></table></div>
      </section>
      <section className="card"><h2>جودة التحققات المنشورة ({d.shares.total})</h2>
        <div className="g4">
          <span>بمصدرين مسمَّيين أو أكثر: <b>{pc(d.shares.two_sources_pct)}</b></span><span>بمصدر أولي: <b>{pc(d.shares.primary_pct)}</b></span>
          <span>تواصلنا مع صاحب الشائعة: <b>{pc(d.shares.contacted_pct)}</b></span><span>اعتمدها غير كاتبها: <b>{pc(d.shares.non_author_pct)}</b> (اعتماد ذاتي: {d.shares.self_approved})</span>
        </div>
        <span>تصحيحات آخر 12 شهرًا: {d.corrections_12m} — <Link to="/tools/corrections">سجل التصحيحات</Link></span>
      </section>
      <section className="card"><h2>اكتمال صفحة الشفافية</h2>
        {d.transparency.map((t) => <div key={t.key} className="row"><span className={`pill ${t.ok ? "p-ok" : "p-warn"}`}>{t.ok ? "✓" : "ناقص"}</span><span className="f">{t.title} <span className="mu">({t.criterion})</span></span></div>)}
        <Link to="/admin/transparency">أكمل صفحة الشفافية</Link>
      </section>
      <section className="card"><div style={{ display: "flex", gap: 8, alignItems: "center" }}><h2 style={{ flex: 1 }}>عيّنة عشوائية</h2>
        <button className="btn sm" onClick={() => setSeed(seed + 1)}>اسحب عيّنة أخرى</button></div>
        <span className="mu">كما يسحبها المقيّم: تحققات منشورة بمصادرها ودرجتها ومعتمِدها وتواريخها.</span>
        {!d.sample.length && <span className="mu">لا تحققات منشورة بعد.</span>}
        {d.sample.map((s) => <div key={s.id} className="row"><span className="f"><Link to={s.link}>{s.text}</Link><br />
          <span className="mu">{s.label} · {s.grade} · مصادر: {s.sources} · المعتمِد: {s.approver || "—"}{s.non_author ? "" : " (اعتماد ذاتي)"} · {fmtDateAr(s.approved_at)}</span></span></div>)}
      </section>
      {b.data && <section className="card" data-balance><h2>توازن الاختيار (داخلي)</h2><span className="mu">{b.data.note}</span>
        {!b.data.total ? <span className="mu">لا تحققات في السنة الأخيرة.</span> : <div className="cols">
          {([["حسب صفة القائل", b.data.by_role], ["حسب القائمة أو الحزب", b.data.by_list], ["حسب الموضوع", b.data.by_topic]] as const).map(([t, rows]) =>
            <div key={t} className="grow"><h3>{t}</h3>{!rows.length && <span className="mu">لا شيء يكفي للعرض.</span>}{rows.map((r) => <div key={r.key} className="row"><span className="f">{r.key}</span><b>{r.pct}٪</b></div>)}</div>)}
        </div>}</section>}
    </>
  );
}

// ---------- الأثر والأهداف ----------

type Tg = { targets: Record<string, number | null>; spec: Record<string, { label: string; example: number }>; progress: Target[] };

function ImpactTab() {
  const can = useCan();
  const [days, setDays] = useState(30);
  const [project, setProject] = useState(0);
  const pl = useLoad(() => api<{ projects: { id: number; name: string }[] }>("/api/newsroom/projects"), []);
  const t = useLoad(() => api<Tg>("/api/newsroom/targets"), []);
  const mon = useLoad(() => api<{ monthly_report: { enabled: boolean; last: string } }>("/api/newsroom/impact?days=30"), []);
  const [vals, setVals] = useState<Record<string, string>>({});
  const [m, run, busy] = useRun(async () => { await t.reload(); await mon.reload(); });
  useEffect(() => { if (t.data) setVals(Object.fromEntries(Object.entries(t.data.targets).map(([k, v]) => [k, v == null ? "" : String(v)]))); }, [t.data]);
  return (
    <>
      <section className="card" style={{ flexDirection: "row", gap: 8, flexWrap: "wrap", alignItems: "end" }}>
        <label className="fld" style={{ width: 150 }}>الفترة<select className="inp" value={days} onChange={(e) => setDays(Number(e.target.value))}>
          <option value={30}>آخر 30 يومًا</option><option value={90}>آخر 90 يومًا</option><option value={365}>آخر سنة</option></select></label>
        <label className="fld" style={{ width: 220 }}>المشروع<select className="inp" value={project} onChange={(e) => setProject(Number(e.target.value))}>
          <option value={0}>كل العمل</option>{pl.data?.projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        <ExportMenu href="/api/newsroom/impact/export" params={{ kind: "management", days: String(days) }} title="تقرير الإدارة" label="تقرير الإدارة" formats={["docx", "print"]} />
      </section>
      <ImpactMore qs={`days=${days}`} project={project || undefined} />
      {t.data && <section className="card" data-targets-edit><h2>الأهداف</h2>
        <span className="mu">اختيارية وداخلية، للفريق كله لا لشخص. تظهر في الإحصاءات والتقارير، وتنبّه «الجاهزية» إن لم تتحقق شهرين متتاليين.</span>
        <TargetBars targets={t.data.progress} />
        {can("users.manage") && <>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {Object.entries(t.data.spec).map(([k, s]) => <label key={k} className="fld" style={{ width: 260 }}>{s.label}
              <input className="inp" type="number" min={0} placeholder={`مثلًا ${s.example}`} value={vals[k] ?? ""} onChange={(e) => setVals({ ...vals, [k]: e.target.value })} /></label>)}
          </div>
          <button className="btn sm" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={() => run(() => api("/api/newsroom/targets", { method: "PUT", body: vals }), "حُفظت الأهداف.")}>احفظ الأهداف</button>
        </>}
      </section>}
      {mon.data && can("users.manage") && <section className="card"><h2>تقرير الإدارة الشهري</h2>
        <span className="mu">في أول كل شهر يُحفظ «تقرير الإدارة» للشهر السابق (Word) في مجلد «التقارير»، ويصل تنبيه للمديرين. آخر تقرير: {mon.data.monthly_report.last || "لم يصدر بعد"}.</span>
        <label className="chk"><input type="checkbox" checked={mon.data.monthly_report.enabled} disabled={busy}
          onChange={(e) => run(() => api("/api/newsroom/impact/monthly", { method: "PUT", body: { enabled: e.target.checked } }), "حُفظ.")} />أنشئه تلقائيًا كل شهر</label>
      </section>}
      <Msg m={m} />
    </>
  );
}

// ---------- المشاريع والمنح ----------

type Proj = { id: number; name: string; funder: string; starts_on: string; ends_on: string; rules: { topics?: string[]; tags?: string[] }; note: string; active: boolean; counts: Record<string, number> };
const EMPTY_P = { name: "", funder: "", starts_on: "", ends_on: "", topics: "", tags: "", note: "" };

function Projects() {
  const can = useCan();
  const l = useLoad(() => api<{ projects: Proj[]; kinds: Record<string, string> }>("/api/newsroom/projects"), []);
  const [f, setF] = useState(EMPTY_P);
  const [editing, setEditing] = useState<number | null>(null);
  const [m, run, busy] = useRun(l.reload);
  if (!l.data) return <LoadState l={l} what="المشاريع" />;
  const save = () => run(async () => {
    const body = { ...f, rules: { topics: f.topics.split(/[،,]/).map((x) => x.trim()).filter(Boolean), tags: f.tags.split(/[،,]/).map((x) => x.trim()).filter(Boolean) } };
    const r = await api<{ auto_tagged: number }>(editing ? `/api/newsroom/projects/${editing}` : "/api/newsroom/projects", { method: editing ? "PUT" : "POST", body });
    setF(EMPTY_P); setEditing(null);
    if (r.auto_tagged) throw Object.assign(new Error(`حُفظ المشروع، ووُسمت به ${r.auto_tagged} شائعة تلقائيًا من قواعده.`), { ok: true });
  }, "حُفظ المشروع.");
  return (
    <>
      <section className="card" data-projects>
        <h2>المشاريع والمنح</h2>
        <span className="mu">كل ممول يريد مخرجاته وحدها. اوسم الشائعات والحملات والصفوف والنشرات بمشروعها (من بطاقة الشائعة)، ثم صدّر «تقرير المشروع». اسم الممول داخلي ما لم تكتبه في صفحة الشفافية.</span>
        {!l.data.projects.length && <span className="mu">لا مشاريع بعد.</span>}
        {l.data.projects.map((p) => (
          <div key={p.id} className="row" data-project={p.id}>
            <span className="f"><b>{p.name}</b>{p.funder && <span className="mu"> · {p.funder}</span>}<br />
              <span className="mu">{p.starts_on ? fmtDateAr(p.starts_on) : "—"} — {p.ends_on ? fmtDateAr(p.ends_on) : "مستمر"} · {Object.entries(p.counts).filter(([, n]) => n).map(([k, n]) => `${l.data!.kinds[k]}: ${n}`).join(" · ") || "لا عمل موسوم بعد"}</span></span>
            <ExportMenu href={`/api/newsroom/projects/${p.id}/report`} title={`تقرير المشروع — ${p.name}`} label="تقرير المشروع" formats={["docx", "print", "xlsx"]} />
            {can("users.manage") && <button className="btn sm" onClick={() => { setEditing(p.id); setF({ name: p.name, funder: p.funder, starts_on: p.starts_on, ends_on: p.ends_on, topics: (p.rules.topics ?? []).join("، "), tags: (p.rules.tags ?? []).join("، "), note: p.note }); }}>عدّل</button>}
          </div>
        ))}
      </section>
      {can("users.manage") && <section className="card"><h2>{editing ? "عدّل المشروع" : "مشروع جديد"}</h2>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <label className="fld" style={{ flex: "1 1 220px" }}>اسم المشروع<input className="inp" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="fld" style={{ flex: "1 1 200px" }}>الممول<input className="inp" value={f.funder} onChange={(e) => setF({ ...f, funder: e.target.value })} /></label>
          <DateField label="البداية" style={{ width: 190 }} value={f.starts_on} onChange={(v) => setF({ ...f, starts_on: v })} />
          <DateField label="النهاية" style={{ width: 190 }} value={f.ends_on} onChange={(v) => setF({ ...f, ends_on: v })} />
        </div>
        <details><summary className="mu">وسم تلقائي (اختياري)</summary>
          <label className="fld">المواضيع (بفاصلة)<input className="inp" placeholder="الصحة، الانتخابات" value={f.topics} onChange={(e) => setF({ ...f, topics: e.target.value })} /></label>
          <label className="fld">الوسوم (بفاصلة)<input className="inp" value={f.tags} onChange={(e) => setF({ ...f, tags: e.target.value })} /></label>
        </details>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn pri" disabled={busy || f.name.trim().length < 2} onClick={save}>{editing ? "احفظ التعديل" : "أضف المشروع"}</button>
          {editing && <button className="btn" onClick={() => { setEditing(null); setF(EMPTY_P); }}>ألغِ</button>}
        </div>
      </section>}
      <Msg m={m} />
    </>
  );
}

// ---------- المكاتب ----------

type Desk = { id: number; name: string; lang: string; sla: Record<string, number>; members: { user_id: number; name: string; approver: boolean }[] };
type Person = { id: number; full_name: string; email: string; is_active: boolean };

function Desks() {
  const can = useCan();
  const l = useLoad(() => api<{ desks: Desk[] }>("/api/newsroom/desks"), []);
  const u = useLoad(() => (can("users.manage") ? api<Person[]>("/api/admin/users") : Promise.resolve([] as Person[])), []);
  const [f, setF] = useState<{ id?: number; name: string; lang: string; urgent: string; members: Record<number, "member" | "approver"> }>({ name: "", lang: "", urgent: "", members: {} });
  const [m, run, busy] = useRun(l.reload);
  if (!l.data) return <LoadState l={l} what="المكاتب" />;
  const save = () => run(() => api(f.id ? `/api/newsroom/desks/${f.id}` : "/api/newsroom/desks", { method: f.id ? "PUT" : "POST", body: {
    name: f.name, lang: f.lang, sla: f.urgent ? { urgent: Number(f.urgent) } : {},
    members: Object.entries(f.members).map(([id, r]) => ({ user_id: Number(id), approver: r === "approver" })) } }).then(() => setF({ name: "", lang: "", urgent: "", members: {} })), "حُفظ المكتب.");
  return (
    <>
      <section className="card" data-desks><h2>المكاتب</h2>
        <span className="mu">لغرف الأخبار متعددة المكاتب واللغات: لكل مكتب أعضاؤه ومعتمدوه ولغته ومهله. تتبع الشائعة مكتبها حسب لغتها، أو يحدده المحرّر. اللوحة ومكتب الاعتماد تُصفّى بـ«مكاتبي». الرؤية تبقى للمؤسسة كلها.</span>
        {!l.data.desks.length && <span className="mu">لا مكاتب: غرفة أخبار واحدة.</span>}
        {l.data.desks.map((d) => <div key={d.id} className="row"><span className="f"><b>{d.name}</b> <span className="mu">{LANG[d.lang] ?? "كل اللغات"} · {d.members.map((x) => x.name + (x.approver ? " (يعتمد)" : "")).join("، ") || "دون أعضاء"}</span></span>
          {can("users.manage") && <><button className="btn sm" onClick={() => setF({ id: d.id, name: d.name, lang: d.lang, urgent: d.sla.urgent ? String(d.sla.urgent) : "", members: Object.fromEntries(d.members.map((x) => [x.user_id, x.approver ? "approver" : "member"])) })}>عدّل</button>
            <button className="btn sm danger" onClick={async () => { if (await askConfirm({ message: `حذف مكتب «${d.name}»؟ لا تُحذف شائعاته.`, ok: "احذف المكتب", danger: true })) run(() => api(`/api/newsroom/desks/${d.id}`, { method: "DELETE" }), "حُذف المكتب."); }}>احذف</button></>}
        </div>)}
      </section>
      {can("users.manage") && <section className="card"><h2>{f.id ? "عدّل المكتب" : "مكتب جديد"}</h2>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <label className="fld" style={{ flex: "1 1 200px" }}>الاسم<input className="inp" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="fld" style={{ width: 150 }}>اللغة<select className="inp" value={f.lang} onChange={(e) => setF({ ...f, lang: e.target.value })}><option value="">كل اللغات</option><option value="ar">العربية</option><option value="en">الإنجليزية</option></select></label>
          <label className="fld" style={{ width: 170 }}>مهلة العاجل (ساعات)<input className="inp" type="number" min={0.25} step={0.25} value={f.urgent} placeholder="مهلة المؤسسة" onChange={(e) => setF({ ...f, urgent: e.target.value })} /></label>
        </div>
        <fieldset><legend>الأعضاء</legend>
          {(u.data ?? []).filter((p) => p.is_active).map((p) => <label key={p.id} className="row" style={{ gap: 8 }}><span className="f">{p.full_name || p.email}</span>
            <select className="inp" style={{ width: 130, height: 30 }} aria-label={`دور ${p.full_name || p.email} في المكتب`} value={f.members[p.id] ?? ""} onChange={(e) => { const mm = { ...f.members }; if (e.target.value) mm[p.id] = e.target.value as "member"; else delete mm[p.id]; setF({ ...f, members: mm }); }}>
              <option value="">ليس عضوًا</option><option value="member">عضو</option><option value="approver">يعتمد</option></select></label>)}
        </fieldset>
        <button className="btn pri" style={{ alignSelf: "flex-start" }} disabled={busy || f.name.trim().length < 2} onClick={save}>{f.id ? "احفظ" : "أضف المكتب"}</button>
      </section>}
      <Msg m={m} />
    </>
  );
}

// ---------- المناوبات ----------

type Slot = { id: number; user: string; kind: string; day?: string; start?: string; end?: string; date_from?: string; date_to?: string; note: string };
type Ro = { slots: Slot[]; leave: Slot[]; days: string[]; on_duty: { id: number; name: string }[]; gap: { text: string } | null };

function Shifts() {
  const can = useCan();
  const l = useLoad(() => api<Ro>("/api/newsroom/shifts"), []);
  const people = useLoad(() => api<{ people: { id: number; name: string }[] }>("/api/newsroom/handoffs"), []);
  const [f, setF] = useState({ user_id: "", kind: "slot", weekday: "0", start: "08:00", end: "16:00", date_from: "", date_to: "" });
  const [m, run, busy] = useRun(l.reload);
  if (!l.data) return <LoadState l={l} what="المناوبات" />;
  const d = l.data;
  const edit = can("verdicts.approve") || can("users.manage");
  return (
    <>
      <section className="card" data-shifts>
        <h2>المناوب الآن</h2>
        <span>{d.on_duty.length ? d.on_duty.map((x) => x.name).join("، ") : "لا أحد في المناوبة الآن (أو الجدول فارغ)."}</span>
        {d.gap && <div className="msg warn" role="note">{d.gap.text}</div>}
        <span className="mu">تنبيهات الانتشار السريع والمهل تصل المناوب حتى في ساعات هدوئه؛ غيرها يتبع إعدادات كل شخص. التوقيت بتوقيت غرفة الأخبار.</span>
      </section>
      <section className="card"><h2>الجدول الأسبوعي</h2>
        <div className="tw"><table><thead><tr><th>اليوم</th><th>من</th><th>إلى</th><th>الشخص</th><th></th></tr></thead>
          <tbody>{d.slots.map((s) => <tr key={s.id}><td>{s.day}</td><td dir="ltr">{s.start}</td><td dir="ltr">{s.end}</td><td>{s.user}</td>
            <td>{edit && <button className="btn sm" onClick={() => run(() => api(`/api/newsroom/shifts/${s.id}`, { method: "DELETE" }), "حُذفت.")}>احذف</button>}</td></tr>)}</tbody></table></div>
        {!d.slots.length && <span className="mu">لا مناوبات بعد.</span>}
        {d.leave.length > 0 && <><h3>الإجازات</h3>{d.leave.map((s) => <div key={s.id} className="row"><span className="f">{s.user}: {fmtDateAr(s.date_from)} — {fmtDateAr(s.date_to)}</span>
          {edit && <button className="btn sm" onClick={() => run(() => api(`/api/newsroom/shifts/${s.id}`, { method: "DELETE" }), "حُذفت.")}>احذف</button>}</div>)}</>}
      </section>
      {edit && <section className="card"><h2>أضف مناوبة أو إجازة</h2>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "end" }}>
          <label className="fld" style={{ width: 200 }}>الشخص<select className="inp" value={f.user_id} onChange={(e) => setF({ ...f, user_id: e.target.value })}>
            <option value="">اختر</option>{people.data?.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
          <label className="fld" style={{ width: 130 }}>النوع<select className="inp" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="slot">مناوبة</option><option value="leave">إجازة</option></select></label>
          {f.kind === "slot" ? <>
            <label className="fld" style={{ width: 130 }}>اليوم<select className="inp" value={f.weekday} onChange={(e) => setF({ ...f, weekday: e.target.value })}>{d.days.map((x, i) => <option key={i} value={i}>{x}</option>)}</select></label>
            <label className="fld" style={{ width: 110 }}>من<input className="inp" type="time" value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} /></label>
            <label className="fld" style={{ width: 110 }}>إلى<input className="inp" type="time" value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} /></label>
          </> : <>
            <DateField label="من" style={{ width: 190 }} value={f.date_from} onChange={(v) => setF({ ...f, date_from: v })} />
            <DateField label="إلى" style={{ width: 190 }} value={f.date_to} onChange={(v) => setF({ ...f, date_to: v })} />
          </>}
          <button className="btn pri" disabled={busy || !f.user_id} onClick={() => run(() => api("/api/newsroom/shifts", { method: "POST", body: { ...f, user_id: Number(f.user_id), weekday: Number(f.weekday) } }), "أُضيفت.")}>أضف</button>
        </div>
        <span className="mu">مناوبة تعبر منتصف الليل: اكتب «إلى» أصغر من «من» (مثل 22:00 إلى 06:00).</span>
      </section>}
      <Msg m={m} />
    </>
  );
}

// ---------- تدريب الفريق ----------

type Step = { key: string; title: string; done: boolean; auto: boolean };
type Prog = { user_id: number; name: string; tracks: Record<string, { title: string; steps: Step[]; done: number; total: number; completed: boolean; cert_no: string }>;
  probation: { on: boolean; limit: number; approved: number } | null };

function Training() {
  const can = useCan();
  const l = useLoad(() => api<{ people: Prog[]; probation: number }>("/api/newsroom/training"), []);
  const [m, run, busy] = useRun(l.reload);
  if (!l.data) return <LoadState l={l} what="تدريب الفريق" />;
  const mark = (p: Prog, track: string, step: string, done: boolean) => run(() => api(`/api/newsroom/training/${p.user_id}`, { method: "PUT", body: { track, step, done } }), "حُفظ.");
  return (
    <>
      <section className="card" data-staff-training>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <h2 style={{ flex: 1 }}>تدريب الفريق على منهجيتنا</h2>
          <ExportMenu href="/api/newsroom/training/export" title="سجل تدريب الفريق" label="سجل تدريب الفريق" formats={["xlsx", "docx", "print", "csv"]} />
        </div>
        <span className="mu">«مسار الصحفي»: الدروس الستة (تُحسب من تقدّمه) وخطوات عملية يؤكدها المحرّر. «مسار المحرّر» يؤكده المدير. إتمام المسار يعطي رقم شهادة يظهر في السجل للممول. فترة التجربة: {l.data.probation ? `أول ${l.data.probation} أحكام` : "متوقفة"} (<Link to="/admin/newsroom/policy">غيّرها</Link>).</span>
      </section>
      {l.data.people.map((p) => (
        <section key={p.user_id} className="card" aria-label={p.name}>
          <h3>{p.name}{p.probation?.on && <> <span className="pill p-warn">في فترة التجربة ({p.probation.approved} من {p.probation.limit})</span></>}</h3>
          {Object.entries(p.tracks).map(([k, t]) => (
            <details key={k}><summary>{t.title}: {t.done} من {t.total}{t.completed && ` · أتمّه (شهادة ${t.cert_no})`}</summary>
              {t.steps.map((s) => <label key={s.key} className="chk"><input type="checkbox" checked={s.done} disabled={busy || s.auto || (k === "editor" ? !can("users.manage") : !can("verdicts.approve"))}
                onChange={(e) => mark(p, k, s.key, e.target.checked)} />{s.title}{s.auto && <span className="mu"> (من الدروس)</span>}</label>)}
              {!t.completed && t.done === t.total && <button className="btn sm pri" disabled={busy} onClick={() => mark(p, k, "done", true)}>سجّل إتمام المسار</button>}
            </details>
          ))}
        </section>
      ))}
      <Msg m={m} />
    </>
  );
}

// ---------- التحالف ----------

type Co = { days: number; partners: { name: string; n: number }[]; topics: { name: string; n: number }[]; working_in: number; working_out: number; joint: number; note: string; feeds: Feed[] };
type Feed = { id: number; name: string };

function Coalition() {
  const can = useCan();
  const l = useLoad(() => api<Co>("/api/newsroom/coalition"), []);
  const [feed, setFeed] = useState("");
  const [camps, setCamps] = useState("");
  const [m, run, busy] = useRun(l.reload);
  if (!l.data) return <LoadState l={l} what="التحالف" />;
  const d = l.data;
  const feeds = { data: d.feeds };
  return (
    <>
      <section className="card" data-coalition><h2>وضع التحالف</h2>
        <span className="mu">مع مراصد شريكة في مشروع مشترك (انتخابات، أزمة): «نعمل عليها» تمنع تكرار العمل، و«حكم مشترك» يحمل أسماء الجميع، و«خلاف مع مرصد شريك» يظهر على البطاقة والقرار لكم. التبادل بملف يرسله المحرّر بنفسه؛ البرنامج لا يرسل شيئًا.</span>
        <div className="g4"><span>نعمل عليها مع شركاء: <b>{d.working_out}</b></span><span>يعمل عليها شركاؤنا: <b>{d.working_in}</b></span><span>أحكام مشتركة: <b>{d.joint}</b></span></div>
        <h3>أحكام الشركاء آخر {d.days} يومًا</h3>
        {!d.partners.length && <span className="mu">لا أحكام مستوردة من شركاء.</span>}
        {d.partners.map((p) => <div key={p.name} className="row"><span className="f">{p.name}</span><b>{p.n}</b></div>)}
        {d.topics.length > 0 && <span className="mu">حسب الموضوع: {d.topics.map((t) => `${t.name} ${t.n}`).join(" · ")}</span>}
        <span className="mu">{d.note}</span>
      </section>
      {can("verdicts.approve") && <section className="card"><h2>ملف التحالف</h2>
        <span className="mu">يحوي نصوص «نعمل عليها» بعد فحص الخصوصية (دون أي رابط بتحقيق أو مصدر)، ومؤشرات حملات تختارها: روابط منشورات عامة وبصماتها وحسابات عامة نرصدها فقط.</span>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "end" }}>
          <label className="fld" style={{ width: 220 }}>الشريك<select className="inp" value={feed} onChange={(e) => setFeed(e.target.value)}><option value="">كل من شاركناهم</option>{feeds.data?.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</select></label>
          <label className="fld" style={{ width: 220 }}>أرقام حملات للمشاركة (اختياري)<input className="inp" dir="ltr" placeholder="12, 15" value={camps} onChange={(e) => setCamps(e.target.value)} /></label>
          <a className="btn sm pri" href={`/api/newsroom/coalition/export?${new URLSearchParams({ ...(feed ? { feed_id: feed } : {}), campaigns: camps.replace(/\s/g, "") })}`} download>نزّل ملف التحالف</a>
        </div>
        {can("users.manage") && feeds.data && feeds.data.length > 0 && <>
          <h3>استورد ملف تحالف من شريك</h3>
          {feeds.data.map((f) => <label key={f.id} className="row"><span className="f">{f.name}</span>
            <input type="file" accept=".json,application/json" aria-label={`ملف تحالف من ${f.name}`} disabled={busy} onChange={(e) => { const file = e.target.files?.[0]; if (!file) return; const fd = new FormData(); fd.append("file", file);
              run(() => apiForm(`/api/newsroom/coalition/import/${f.id}`, fd), "استُورد الملف. ما يعمل عليه الشريك يظهر الآن في «هل تحقق منها أحد قبلي؟» على البطاقات."); }} /></label>)}
        </>}
      </section>}
      <Msg m={m} />
    </>
  );
}

// ---------- حزمة الخروج ----------

type Ex = { tables: { table: string; rows: number; sensitive: string }[]; confirm: string; decrypt: string; note: string };

function Exit() {
  const l = useLoad(() => api<Ex>("/api/newsroom/exit"), []);
  const [sens, setSens] = useState(false);
  const [confirm, setConfirm] = useState("");
  const [pass, setPass] = useState("");
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  if (!l.data) return <LoadState l={l} what="حزمة الخروج" />;
  const d = l.data;
  const build = () => submit(async () => {
    setM(null);
    try {
      const r = await fetch("/api/newsroom/exit", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Marsad": "1" },
        body: JSON.stringify({ include_sensitive: sens, confirm, passphrase: pass }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `تعذّر التصدير (${r.status})`);
      const blob = await r.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob); a.download = pass ? "حزمة الخروج.marsadx" : "حزمة الخروج.zip"; a.click();
      setM({ k: "ok", t: "نُزّلت الحزمة، وحُفظت نسخة في مجلد «ملفات النقل»." });
    } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  return (
    <>
      <section className="card" data-exit>
        <h2>حزمة الخروج</h2>
        <span className="mu">كل بياناتكم بصيغ مفتوحة لا تحتاج البرنامج: ملف JSON Lines لكل جدول ونسخة CSV منه، و`schema.md` بالعربية والإنجليزية، وكل أحكامكم المنشورة بصيغة ClaimReview. لمن يغادر البرنامج أو يندمج أو يبحث. {d.note}</span>
        <div className="tw"><table><thead><tr><th>الجدول</th><th>الصفوف</th><th></th></tr></thead>
          <tbody>{d.tables.filter((t) => t.rows).map((t) => <tr key={t.table}><td dir="ltr">{t.table}</td><td>{t.rows}</td><td>{t.sensitive && <span className="pill p-warn">{t.sensitive}: خارج الحزمة افتراضيًا</span>}</td></tr>)}</tbody></table></div>
        <label className="chk"><input type="checkbox" checked={sens} onChange={(e) => setSens(e.target.checked)} />أدخل البيانات الشخصية (جهات الاتصال، أرقام المرسلين، التحقيقات)</label>
        {sens && <label className="fld">اكتب العبارة كما هي<span className="mu">{d.confirm}</span><input className="inp" value={confirm} onChange={(e) => setConfirm(e.target.value)} /></label>}
        <label className="fld" style={{ maxWidth: 360 }}>عبارة مرور (اختيارية، 8 أحرف على الأقل)<input className="inp" type="password" autoComplete="new-password" value={pass} onChange={(e) => setPass(e.target.value)} /></label>
        {pass && <details><summary className="mu">كيف تُفتح الحزمة المشفّرة دون البرنامج</summary><pre dir="ltr" style={{ whiteSpace: "pre-wrap", fontSize: 12 }}>{d.decrypt}</pre></details>}
        <button className="btn pri" style={{ alignSelf: "flex-start" }} disabled={busy || (sens && confirm.trim() !== d.confirm) || (!!pass && pass.length < 8)} onClick={build}>{busy ? "يجهّز الحزمة…" : "نزّل حزمة الخروج"}</button>
        <Msg m={m} />
      </section>
    </>
  );
}
