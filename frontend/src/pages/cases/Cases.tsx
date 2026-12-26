// الشاشة 10: غرفة التحقيق.
import { askConfirm } from "../../ui/confirm";
import { DateField } from "../../ui/DateField";
import { useEffect, useMemo, useState } from "react";
import { Link, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import { api, apiForm } from "../../api";
import { DropZone } from "../../components/DropZone";
import { ExportMenu } from "../../components/ExportMenu";
import { Presence } from "../../components/Presence";
import { countAr, fmtDateAr, fmtDateTimeAr } from "../../lib/i18n";
import { useCan } from "../../session";
import "../../styles/evidence.css";
import { LoadState, NotFound, isNotFound, useLoad, useSubmit } from "../../ui/LoadState";
import { Sealed } from "../../ui/Sealed";
import { SplitPane, useMinWidth } from "../../ui/SplitPane";

type TableReport = { rows: number; used: number; skipped: { sheet: number; row: number; reason: string; partial?: boolean }[]; duplicates?: number; duplicate_rows?: number[] };
type Doc = { id: number; number: number; filename: string; kind: string; size: number; sha256: string; status: string; method: string;
  pages: number; error: string; added_at: string; entities: { name: string; kind: string; count: number }[]; entity_count: number; text?: string[];
  table_report?: TableReport | null };
type Overview = { id: number; title: string; status: string; summary: string; access: string; members: { user_id: number; email: string; name: string; access: string; access_ar?: string }[];
  documents: Doc[]; counts: Record<string, number>; open_tasks: number; custody: { ok: boolean; entries: number; note: string };
  drafts: { id: number; title: string; status: string; updated_at: string }[] };
type Rec = { id: number; kind: string; status: string; date: string | null; amount: number | null; doc: number | null; [k: string]: any };
type Graph = { nodes: { id: string; name: string; kind: string; degree: number }[]; edges: { id: number; a: string; b: string; relation: string; status: string; sources: { doc: number; page: number; snippet: string }[] }[] };

const KIND_AR: Record<string, string> = { pdf: "PDF", docx: "Word", xlsx: "Excel", image: "صورة", audio: "تسجيل", text: "نص" };
const METHOD_AR: Record<string, string> = { text: "نص قابل للنسخ", ocr: "مسح ضوئي · استُخرج النص", mixed: "نص ومسح ضوئي", sawti: "تفريغ «صوتي»" };
const fmtD = (s: string | null | undefined) => fmtDateAr(s);
const DOC = { one: "وثيقة", two: "وثيقتان", few: "وثائق", many: "وثيقة", fem: true };
const ENT = { one: "اسم", two: "اسمان", few: "أسماء", many: "اسمًا" };
const ROW = { one: "صف", two: "صفان", few: "صفوف", many: "صفًا" };
const ACCESS_AR: Record<string, string> = { owner: "مالك", edit: "تعديل", view: "اطلاع" };
/** الجدول (Excel/CSV) يُحال إليه بالصف لا بالصفحة. */
const isTable = (d?: { kind: string; filename: string }) => !!d && (d.kind === "xlsx" || /\.(csv|tsv)$/i.test(d.filename));
/** الأرقام كما يكتبها الناس: ١٢٬٥٠٠٫٧٥ أو 12,500.75 ← 12500.75؛ وNaN إن لم تُفهم. */
export function parseAmount(s: string): number {
  let t = s.replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d))).replace(/[۰-۹]/g, (d) => String("۰۱۲۳۴۵۶۷۸۹".indexOf(d)))
    .replace(/٬/g, ",").replace(/٫/g, ".").replace(/[^\d.,-]/g, "");
  if (!/\d/.test(t)) return NaN;
  const dots = (t.match(/\./g) ?? []).length, commas = (t.match(/,/g) ?? []).length;
  if (dots && commas) t = t.lastIndexOf(".") > t.lastIndexOf(",") ? t.replace(/,/g, "") : t.replace(/\./g, "").replace(",", ".");
  else if (commas) t = commas > 1 || /,\d{3}$/.test(t) ? t.replace(/,/g, "") : t.replace(",", ".");
  else if (dots > 1) t = t.replace(/\./g, "");
  const n = Number(t);
  return Number.isFinite(n) ? n : NaN;
}
const MOVE = { one: "حركة", two: "حركتان", few: "حركات", many: "حركة", fem: true };
const PAGE = { one: "صفحة", two: "صفحتان", few: "صفحات", many: "صفحة", fem: true };
const money = (n: number | null | undefined) => (n == null ? "" : n.toLocaleString("en-US", { maximumFractionDigits: 2 }));
/** الطرف غير المذكور في الوثيقة يُقال كذلك، لا «؟». */
const party = (x: string | undefined) => (x && x.trim() ? x : "جهة غير مذكورة");

export function Cases() {
  return (
    <Routes>
      <Route index element={<CaseList />} />
      <Route path=":id/*" element={<Room />} />
    </Routes>
  );
}

function CaseList() {
  const can = useCan();
  const nav = useNavigate();
  const l = useLoad(() => api<{ id: number; title: string; status: string; access: string; documents: number; updated_at: string; private: boolean }[]>("/api/cases"), []);
  const rows = l.data ?? [];
  const [f, setF] = useState({ title: "", summary: "" });
  const [err, setErr] = useState("");
  const [busy, guard] = useSubmit();
  const [info, setInfo] = useState<{ encrypt_files: boolean; can_change: boolean } | null>(null);
  useEffect(() => { api<NonNullable<typeof info>>("/api/cases-info").then(setInfo).catch(() => {}); }, []);
  // النقر المزدوج أو Enter المتكرر لا يُنشئ تحقيقين
  const create = (e: React.FormEvent) => {
    e.preventDefault();
    return guard(async () => {
      setErr("");
      try { const r = await api<{ id: number }>("/api/cases", { method: "POST", body: f }); nav(`/cases/${r.id}`); } catch (x) { setErr((x as Error).message); }
    });
  };
  return (
    <div className="cols">
      <section className="card grow">
        <h2>تحقيقاتي</h2>
        <span className="mu" style={{ fontSize: 12 }}>ترى التحقيقات التي أنت عضو فيها فقط، ولو كان غيرك مديرًا للبرنامج. {info && (info.encrypt_files
          ? "ملفات الوثائق مشفّرة على القرص بمفتاح خاص بكل تحقيق."
          : <>ملفات الوثائق محفوظة على القرص دون تشفير، فتُفتح من مجلد البيانات مباشرة.{info.can_change ? <> <Link to="/admin/data/storage">فعّل تشفيرها من الإعدادات</Link>.</> : " يستطيع المدير تفعيل تشفيرها."}</>)}</span>
        <LoadState l={l} what="تحقيقاتي" />
        {l.data && !rows.length && <span className="mu">لا تحقيقات بعد. اكتب عنوان تحقيقك في «تحقيق جديد» لتفتح أول ملف.</span>}
        {rows.map((c) => (
          <div key={c.id} className="row">
            <span className="f"><Link to={`/cases/${c.id}`}><b>تحقيق #{c.id}: {c.title}</b></Link><br />
              <span className="mu" style={{ fontSize: 12 }}>{countAr(c.documents, { ...DOC, zero: "لا وثائق" })} · {c.private ? "خاصة بك" : "فريق"} · {ACCESS_AR[c.access] ?? c.access} · {fmtD(c.updated_at)}</span></span>
            <span className={`pill ${c.status === "open" ? "p-ac" : "p-n"}`}>{c.status === "open" ? "مفتوح" : "مغلق"}</span>
          </div>
        ))}
      </section>
      {can("cases.create") && (
        <form className="card side" onSubmit={create} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <h2>تحقيق جديد</h2>
          <label className="fld">العنوان<input className="inp" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
          <label className="fld">الملخص<textarea className="inp" rows={3} value={f.summary} onChange={(e) => setF({ ...f, summary: e.target.value })} /></label>
          {err && <div className="msg err">{err}</div>}
          <button className="btn pri" disabled={busy || !f.title.trim()}>{busy ? "يُنشأ…" : "إنشاء"}</button>
        </form>
      )}
    </div>
  );
}

// غرفة التحقيق تُفتح على الوثائق، والتبويبات أربع مجموعات بدل تسعة أزرار متجاورة
type CaseTab = { k: string; label: string };
const GROUPS: { key: string; label: string; tabs: CaseTab[] }[] = [
  { key: "docs", label: "الوثائق", tabs: [{ k: "docs", label: "الملفات" }, { k: "timeline", label: "الخط الزمني" }] },
  { key: "people", label: "الأشخاص والمال", tabs: [{ k: "map", label: "خريطة العلاقات" }, { k: "money", label: "تتبّع المال" }, { k: "sanctions", label: "العقوبات" }] },
  { key: "work", label: "المهام والملاحظات", tabs: [{ k: "tasks", label: "المهام" }, { k: "notes", label: "الملاحظات" }] },
  { key: "team", label: "الفريق والسجل", tabs: [{ k: "team", label: "الفريق" }, { k: "custody", label: "سجل الوثائق" }] },
];
const caseGroupOf = (tab: string) => GROUPS.find((g) => g.tabs.some((t) => t.k === (tab || "docs"))) ?? GROUPS[0];

function Room() {
  const [, guardDraft] = useSubmit();
  const { id } = useParams();
  const nav = useNavigate();
  const loc = useLocation();
  const can = useCan();
  const [o, setO] = useState<Overview | null>(null);
  const [err, setErr] = useState("");
  const [missing, setMissing] = useState(false);
  const load = () => api<Overview>(`/api/cases/${id}`).then((x) => { setO(x); setErr(""); }).catch((x) => { if (isNotFound(x)) setMissing(true); else setErr((x as Error).message); });
  useEffect(() => { setO(null); setMissing(false); load(); }, [id]);
  useEffect(() => { // الوثائق قيد الاستخراج: تحديث تلقائي
    if (!o?.documents.some((d) => d.status === "processing")) return;
    const t = setTimeout(load, 2500); return () => clearTimeout(t);
  }, [o]);
  if (missing || !/^\d+$/.test(id ?? "")) return <NotFound what="التحقيق" back="/cases" backLabel="كل التحقيقات" />;
  if (!o) return <LoadState l={{ data: o, error: err || null, loading: !err, reload: load }} what="التحقيق" />;
  const tab = loc.pathname.split("/")[3] ?? "";
  const group = caseGroupOf(tab);
  const edit = o.access !== "view";
  const newDraft = () => guardDraft(async () => { const d = await api<{ id: number }>(`/api/cases/${o.id}/drafts`, { method: "POST", body: {} }); nav(`/story-builder/${d.id}`); });
  return (
    <>
      <div className="case-head" style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginBottom: 10 }}>
        <span className="mu" style={{ flex: "1 1 100%" }}><Link to="/cases">التحقيقات</Link> › تحقيق #{o.id} · {o.members.length === 1 ? "خاص بك" : countAr(o.members.length, { one: "عضو", two: "عضوان", few: "أعضاء", many: "عضوًا" })}</span>
        <h2 style={{ flex: "1 1 260px", minWidth: 0, margin: 0, overflowWrap: "anywhere" }}>غرفة التحقيق: {o.title}</h2>
        <ExportMenu href={`/api/export/case/${o.id}`} title="ملف التحقيق" formats={["docx", "print", "xlsx"]} />
        <span className={`pill ${o.custody.ok ? "p-ok" : "p-bad"}`} title={o.custody.note}>{o.custody.ok ? "سجل الوثائق سليم" : "سجل الوثائق فيه خلل"}</span>
        {can("stories.write") && edit && <button className="btn pri" onClick={newDraft}>ابنِ القصة من الأدلة</button>}
      </div>
      <Presence path={`/cases/${o.id}`} />
      <nav className="tabs case-groups" role="tablist" aria-label="أقسام التحقيق" style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 8 }}>
        {GROUPS.map((g) => (
          <Link key={g.key} role="tab" aria-selected={group.key === g.key} className={`btn sm ${group.key === g.key ? "pri" : ""}`}
            to={`/cases/${o.id}${g.key === "docs" ? "" : "/" + g.tabs[0].k}`}>
            {g.label}{g.key === "docs" ? ` (${o.documents.length.toLocaleString("en-US")})` : g.key === "work" && o.open_tasks ? ` (${o.open_tasks.toLocaleString("en-US")})` : ""}
          </Link>
        ))}
      </nav>
      <nav className="seg case-sub" role="tablist" aria-label={group.label} style={{ marginBottom: 12, alignSelf: "flex-start", width: "fit-content", maxWidth: "100%", overflowX: "auto" }}>
        {group.tabs.map((t) => {
          const on = (tab || "docs") === t.k;
          return <Link key={t.k} role="tab" aria-selected={on} className={on ? "on" : ""} to={`/cases/${o.id}/${t.k}`}>{t.label}</Link>;
        })}
      </nav>
      <Routes>
        <Route index element={<DocsTab o={o} edit={edit} reload={load} />} />
        <Route path="map" element={<MapTab o={o} edit={edit} />} />
        <Route path="docs/:num?" element={<DocsTab o={o} edit={edit} reload={load} />} />
        <Route path="timeline" element={<RecordsTab o={o} kind="event" edit={edit} />} />
        <Route path="money" element={<MoneyTab o={o} edit={edit} />} />
        <Route path="tasks" element={<RecordsTab o={o} kind="task" edit={edit} />} />
        <Route path="notes" element={<RecordsTab o={o} kind="note" edit={edit} />} />
        <Route path="sanctions" element={<SanctionsTab o={o} />} />
        <Route path="team" element={<TeamTab o={o} reload={load} />} />
        <Route path="custody" element={<CustodyTab o={o} />} />
      </Routes>
      {o.drafts.length > 0 && (
        <section className="card" style={{ marginTop: 12 }}>
          <h2>المسودات</h2>
          {o.drafts.map((d) => <div key={d.id} className="row"><Link className="f" to={`/story-builder/${d.id}`}>{d.title}</Link><span className="pill p-n">{d.status === "approved" ? "معتمدة" : "مسودة"}</span></div>)}
        </section>
      )}
    </>
  );
}

function useRecords(caseId: number, kind: string) {
  const [rows, setRows] = useState<Rec[]>([]);
  const load = () => api<Rec[]>(`/api/cases/${caseId}/records?kind=${kind}`).then(setRows).catch(() => {});
  useEffect(() => { load(); }, [caseId, kind]);
  // التغيير يظهر فورًا (علامة المهمة)، ثم يُقرأ من الخادم؛ إن فشل الحفظ تعود القائمة كما كانت
  const patch = async (r: Rec, body: object) => {
    setRows((cur) => cur.map((x) => (x.id === r.id ? { ...x, ...body } as Rec : x)));
    try { await api(`/api/cases/${caseId}/records/${r.id}`, { method: "PATCH", body: { kind: r.kind, ...body } }); } finally { load(); }
  };
  return { rows, load, patch };
}

function MapTab({ o, edit }: { o: Overview; edit: boolean }) {
  const [, guard] = useSubmit();
  const [g, setG] = useState<Graph | null>(null);
  const [sel, setSel] = useState<number | null>(null);
  const [f, setF] = useState({ a: "", b: "", relation: "" });
  const load = () => api<Graph>(`/api/cases/${o.id}/graph`).then(setG);
  useEffect(() => { load(); }, [o.id, o.documents.length]);
  const pos = useMemo(() => {
    const p: Record<string, [number, number]> = {};
    const n = g?.nodes.length ?? 0;
    g?.nodes.forEach((x, i) => { const a = (2 * Math.PI * i) / Math.max(n, 1); const r = i === 0 && n > 6 ? 0 : 200; p[x.id] = [330 + r * Math.cos(a), 240 + r * Math.sin(a)]; });
    return p;
  }, [g]);
  if (!g) return null;
  const edge = g.edges.find((e) => e.id === sel);
  const name = (id: string) => g.nodes.find((n) => n.id === id)?.name ?? id;
  const decide = async (status: string) => { await api(`/api/cases/${o.id}/records/${sel}`, { method: "PATCH", body: { kind: "link", status } }); setSel(null); load(); };
  const add = (e: React.FormEvent) => { e.preventDefault(); return guard(async () => { await api(`/api/cases/${o.id}/records`, { method: "POST", body: { kind: "link", data: f } }); setF({ a: "", b: "", relation: "" }); load(); }); };
  const color = (k: string) => (k === "person" ? "var(--ac)" : k === "org" ? "var(--warn)" : "var(--mu)");
  return (
    <div className="cols">
      <section className="card grow" style={{ minWidth: 0 }}>
        <h2>خريطة العلاقات</h2>
        {!g.nodes.length && <span className="mu">تظهر الكيانات والصلات بعد رفع الوثائق، أو أضف صلة يدويًا.</span>}
        {g.nodes.length > 0 && (
          <div className="map-wrap">
          <svg viewBox="0 0 660 480" style={{ width: "100%", minWidth: "min(520px, 100%)", maxHeight: 520 }} role="img" aria-label="خريطة العلاقات">
            {g.edges.map((e) => (
              <g key={e.id} onClick={() => setSel(e.id)} style={{ cursor: "pointer" }}>
                <line x1={pos[e.a][0]} y1={pos[e.a][1]} x2={pos[e.b][0]} y2={pos[e.b][1]} stroke="transparent" strokeWidth={14} />
                <line x1={pos[e.a][0]} y1={pos[e.a][1]} x2={pos[e.b][0]} y2={pos[e.b][1]}
                      stroke={e.id === sel ? "var(--act)" : e.status === "confirmed" ? "var(--tx)" : "var(--mu)"} strokeWidth={e.id === sel ? 4 : e.status === "confirmed" ? 2 : 1.2}
                      strokeDasharray={e.status === "suggested" ? "5 4" : undefined} pointerEvents="none" />
                {(g.edges.length <= 24 || e.id === sel || e.status === "confirmed") && e.relation && (
                  <text x={(pos[e.a][0] + pos[e.b][0]) / 2} y={(pos[e.a][1] + pos[e.b][1]) / 2 - 4} textAnchor="middle" fontSize="10.5"
                        fill={e.status === "confirmed" ? "var(--tx)" : "var(--mu)"} stroke="var(--sf)" strokeWidth={3} paintOrder="stroke" pointerEvents="none">{e.relation}</text>
                )}
              </g>
            ))}
            {g.nodes.map((n) => (
              <g key={n.id}>
                <circle cx={pos[n.id][0]} cy={pos[n.id][1]} r={7 + Math.min(n.degree, 8)} fill={color(n.kind)} />
                <text x={pos[n.id][0]} y={pos[n.id][1] - 14 - Math.min(n.degree, 8)} textAnchor="middle" fontSize="12" fill="var(--tx)" pointerEvents="none">{n.name}</text>
              </g>
            ))}
          </svg>
          </div>
        )}
        <div className="legend" aria-label="مفتاح الخريطة">
          <span><i className="dot" style={{ background: "var(--ac)" }} />شخص</span>
          <span><i className="dot" style={{ background: "var(--warn)" }} />جهة (شركة، وزارة…)</span>
          <span><i className="dot" style={{ background: "var(--mu)" }} />مكان أو غيره</span>
          <span><i className="ln" />صلة مؤكدة</span>
          <span><i className="ln sug" />صلة مقترحة من الوثائق تحتاج تأكيدك</span>
        </div>
        <span className="mu" style={{ fontSize: 12 }}>على كل خط نوع الصلة. «ذُكرا معًا» تعني أن الاسمين وردا في الجملة نفسها فقط. انقر الخط لرؤية مصدره.</span>
      </section>
      <div className="side">
        {edge && (
          <section className="card" aria-label="الصلة المختارة">
            <h2>{name(edge.a)} ↔ {name(edge.b)}</h2>
            <p>{edge.relation}{edge.status === "suggested" ? " · صلة مقترحة تحتاج تأكيدك" : ""}</p>
            {edge.sources.map((s, i) => <div key={i} className="row"><span className="f mu" style={{ fontSize: 12 }}>وثيقة {s.doc}{isTable(o.documents.find((x) => x.number === s.doc)) ? " (جدول)" : ` ص ${s.page}`}: «{s.snippet}»</span></div>)}
            {edit && edge.status !== "confirmed" && <button className="btn" onClick={() => decide("confirmed")}>تأكيد الصلة</button>}
            {edit && edge.status !== "rejected" && <button className="btn" onClick={() => decide("rejected")}>رفض</button>}
          </section>
        )}
        {edit && (
          <form className="card" onSubmit={add} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <h2>صلة جديدة</h2>
            <input className="inp" value={f.a} onChange={(e) => setF({ ...f, a: e.target.value })} placeholder="الطرف الأول" aria-label="الطرف الأول" />
            <input className="inp" value={f.relation} onChange={(e) => setF({ ...f, relation: e.target.value })} placeholder="الصلة (مدير، شريك، عقد…)" aria-label="الصلة" />
            <input className="inp" value={f.b} onChange={(e) => setF({ ...f, b: e.target.value })} placeholder="الطرف الثاني" aria-label="الطرف الثاني" />
            <button className="btn" disabled={!f.a.trim() || !f.b.trim()}>إضافة</button>
          </form>
        )}
      </div>
    </div>
  );
}

function DocsTab({ o, edit, reload }: { o: Overview; edit: boolean; reload: () => void }) {
  const { num } = useParams();
  const wide = useMinWidth(1200);
  const nav = useNavigate();
  const [doc, setDoc] = useState<Doc | null>(null);
  const [msg, setMsg] = useState<{ t: string; err?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setDoc(null); if (num) api<Doc>(`/api/cases/${o.id}/documents/${num}`).then(setDoc).catch(() => {}); }, [num, o.id]);
  const up = async (files: File[]) => {
    const f = new FormData(); files.forEach((x) => f.append("files", x));
    setMsg({ t: "يجري الرفع…" }); setBusy(true);
    try { const r = await apiForm<{ added: unknown[]; errors: { file: string; error: string }[] }>(`/api/cases/${o.id}/documents`, f);
      setMsg({ t: `${r.added.length ? `أُضيفت ${countAr(r.added.length, DOC)}` : "لم تُضف أي وثيقة"}${r.errors.length ? ` · ${r.errors.map((e) => `${e.file}: ${e.error}`).join("، ")}` : ""}`
        + (r.added.length ? ". إن كان فيها جدول حركات، يظهر تحت الوثيقة ما أُخذ من صفوفه وما تُرك ولماذا." : ""), err: !r.added.length }); reload(); }
    catch (x) { setMsg({ t: (x as Error).message, err: true }); } finally { setBusy(false); }
  };
  const list = (
      <section className="card grow">
        <h2>الوثائق ({o.documents.length.toLocaleString("en-US")})</h2>
        <Link className="btn sm" style={{ alignSelf: "flex-start" }} to={`/media-lab?case=${o.id}`} data-case-lab>افحص صورة أو فيديو لهذا التحقيق (تبقى لفريقه)</Link>
        {o.documents.map((d) => (
          <div key={d.id} className="row" data-doc={d.number}>
            <span className="f"><Link to={`/cases/${o.id}/docs/${d.number}`}><b>وثيقة {d.number}: {d.filename}</b></Link><br />
              <span className="mu" style={{ fontSize: 12 }}>{isTable(d) ? "" : `${KIND_AR[d.kind]} · `}{d.status === "processing" ? "يجري استخراج النص…" : d.status === "failed" ? d.error : isTable(d) ? (d.kind === "xlsx" ? `جدول Excel · ${countAr(d.pages, { one: "ورقة", two: "ورقتان", few: "أوراق", many: "ورقة", fem: true })}` : "جدول CSV") : `${METHOD_AR[d.method] ?? ""} · ${countAr(d.pages, PAGE)}`} · <span title={`SHA-256 ${d.sha256}`}>✓ مختومة ببصمة</span></span></span>
            {d.status === "ready" && <span className="pill p-n">{countAr(d.entity_count, { ...ENT, zero: "لا أسماء" })}</span>}
            {d.status === "ready" && d.table_report && <TableReportView r={d.table_report} />}
          </div>
        ))}
        {edit && (
          <DropZone accept=".pdf,.docx,.xlsx,.xlsm,.txt,.csv,image/*,audio/*" multiple busy={busy} sizeCheck="case" inputLabel="رفع وثائق" title="اسحب الوثائق إلى هنا"
                    limits="PDF، Word، Excel، CSV، صور، تسجيلات · حتى 200 ميغابايت للملف" onFiles={up} />
        )}
        {msg && <div className={`msg ${msg.err ? "err" : ""}`} role="status">{msg.t}</div>}
        <span className="mu" style={{ fontSize: 12 }}>جدول حركات (Excel أو CSV) بأعمدة مثل التاريخ، الجهة، المستفيد، المبلغ، العملة: كل صف يصير حركة مال وحدثًا في الخط الزمني، بإحالة إلى الوثيقة. يُستخرج نص الوثائق الممسوحة ضوئيًا. كل ملف يُحفظ ببصمته، وكل فتح وتنزيل يُسجَّل في «سجل الوثائق».</span>
      </section>
  );
  const viewer = doc && (
        <section className={`card side${wide ? " pane-card" : ""}`} style={wide ? undefined : { maxWidth: 560 }} aria-label="نص الوثيقة">
          <div style={{ display: "flex", gap: 6 }}>
            <h2 style={{ flex: 1 }}>وثيقة {doc.number}</h2>
            <a className="btn sm" href={`/api/cases/${o.id}/documents/${doc.number}/file`}>تنزيل الأصل</a>
            <button className="btn sm" onClick={() => nav(`/cases/${o.id}/docs`)}>إغلاق</button>
          </div>
          <Sealed hash={doc.sha256} />
          {doc.entities.length > 0 && <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>{doc.entities.map((e) => <span key={e.name} className="pill p-n">{e.name}</span>)}</div>}
          {(doc.text ?? []).map((t, i) => <div key={i}><b className="mu" style={{ fontSize: 12 }}>{isTable(doc) ? (doc.kind === "xlsx" ? `ورقة ${i + 1}` : "الجدول") : `ص ${i + 1}`}</b><p style={{ whiteSpace: "pre-wrap", margin: "4px 0 10px" }}>{t}</p></div>)}
        </section>
  );
  // ≥ 1200: «القائمة | الوثيقة» جنبًا إلى جنب بفاصل يُسحب (والعرض محفوظ، ونقرتان تعيدانه)
  if (wide && viewer) return <SplitPane id="case-docs" first={list} second={viewer} defaultRatio={0.45} minFirst={360} minSecond={420} label="اسحب لتغيير عرض قائمة الوثائق والوثيقة" />;
  return (
    <div className="cols">
      {list}
      {viewer}
    </div>
  );
}

function RecordsTab({ o, kind, edit }: { o: Overview; kind: "event" | "task" | "note"; edit: boolean }) {
  const [, guard] = useSubmit();
  const { rows, load, patch } = useRecords(o.id, kind);
  const [f, setF] = useState({ title: "", date: "", text: "" });
  const add = (e: React.FormEvent) => {
    e.preventDefault();
    return guard(async () => {
      await api(`/api/cases/${o.id}/records`, { method: "POST", body: { kind, date: f.date || null, data: kind === "note" ? { text: f.text } : { title: f.title } } });
      setF({ title: "", date: "", text: "" }); load();
    });
  };
  const title = kind === "event" ? "الخط الزمني" : kind === "task" ? "المهام" : "الملاحظات";
  const shown = kind === "event" ? rows.filter((r) => r.status !== "rejected") : rows;
  return (
    <section className="card">
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <h2 style={{ flex: 1 }}>{title}</h2>
        {kind === "event" && <ExportMenu href={`/api/export/case/${o.id}/timeline`} title="الخط الزمني" label="تصدير الخط الزمني" formats={["xlsx", "csv", "print", "docx"]} />}
      </div>
      {kind === "event" && <span className="mu" style={{ fontSize: 12 }}>التواريخ المستخرجة من نص الوثائق مقترحة؛ أكّد ما يخص التحقيق ليدخل القصة. صفوف جداول الحركات تدخل مؤكدة.</span>}
      {!shown.length && <span className="mu">لا شيء بعد.</span>}
      {shown.map((r) => (
        <div key={r.id} className="row">
          {kind === "event" && <b style={{ width: 96 }}>{r.precision === "month" ? r.date_label : fmtD(r.date)}</b>}
          {kind === "task" && <input type="checkbox" checked={r.status === "done"} disabled={!edit} aria-label={r.title} onChange={(e) => patch(r, { status: e.target.checked ? "done" : "open" })} />}
          <span className="f">{kind === "note" ? <span style={{ whiteSpace: "pre-wrap" }}>{r.text}</span> : r.title}
            {r.doc && <span className="mu" style={{ fontSize: 12 }}> · <Link to={`/cases/${o.id}/docs/${r.doc}`}>وثيقة {r.doc}</Link>{r.source === "table" ? ` صف ${r.row}` : r.page ? ` ص ${r.page}` : ""}</span>}</span>
          {kind === "event" && (r.status === "suggested" ? (edit && <><button className="btn sm" onClick={() => patch(r, { status: "confirmed" })}>تأكيد</button><button className="btn sm" onClick={() => patch(r, { status: "rejected" })}>استبعاد</button></>) : <span className="pill p-ok">مؤكد</span>)}
          {kind === "task" && <span className={`pill ${r.status === "done" ? "p-ok" : "p-warn"}`}>{r.status === "done" ? "منجزة" : "مفتوحة"}</span>}
        </div>
      ))}
      {edit && (
        <form onSubmit={add} style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
          {kind === "event" && <DateField label="التاريخ" hideLabel compact style={{ width: 190 }} value={f.date} onChange={(v) => setF({ ...f, date: v })} />}
          {kind === "note" ? <textarea className="inp" rows={2} style={{ flex: 1 }} value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} aria-label="ملاحظة" />
            : <input className="inp" style={{ flex: 1 }} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} aria-label={kind === "task" ? "مهمة جديدة" : "الحدث"} />}
          <button className="btn" disabled={kind === "note" ? !f.text.trim() : !f.title.trim()}>إضافة</button>
        </form>
      )}
    </section>
  );
}

function MoneyTab({ o, edit }: { o: Overview; edit: boolean }) {
  const [, guard] = useSubmit();
  const [d, setD] = useState<{ rows: Rec[]; flows: { from: string; to: string; currency: string; total: number; count: number; docs: number[] }[] } | null>(null);
  const [f, setF] = useState({ from: "", to: "", amount: "", currency: "د.أ", date: "", doc: "" });
  const [err, setErr] = useState("");
  const amount = parseAmount(f.amount);
  const why = !f.amount.trim() ? "اكتب المبلغ" : Number.isNaN(amount) ? "المبلغ غير مفهوم: اكتبه أرقامًا، مثل 12500 أو ١٢٬٥٠٠" : !f.from.trim() && !f.to.trim() ? "اكتب طرفًا واحدًا على الأقل (من أو إلى)" : "";
  const load = () => api<typeof d>(`/api/cases/${o.id}/money`).then(setD);
  useEffect(() => { load(); }, [o.id, o.documents.length]);
  const patch = async (r: Rec, status: string) => { await api(`/api/cases/${o.id}/records/${r.id}`, { method: "PATCH", body: { kind: "money", status } }); load(); };
  const add = (e: React.FormEvent) => { e.preventDefault(); return guard(async () => {
    setErr("");
    try {
      await api(`/api/cases/${o.id}/records`, { method: "POST", body: { kind: "money", amount: f.amount, date: f.date || null, doc: f.doc ? Number(f.doc) : null, data: { from: f.from, to: f.to, currency: f.currency } } });
      setF({ ...f, from: "", to: "", amount: "", doc: "" }); load();
    } catch (x) { setErr((x as Error).message); }
  }); };
  if (!d) return null;
  const shown = d.rows.filter((r) => r.status !== "rejected");
  return (
    <div className="cols">
      <section className="card grow" aria-label="تتبّع المال">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <h2 style={{ flex: 1 }}>تتبّع المال</h2>
          <ExportMenu href={`/api/export/case/${o.id}/money`} title="تدفقات المال" label="تصدير المال" formats={["xlsx", "csv", "print", "docx"]} />
        </div>
        <h3 style={{ fontSize: 14 }}>التدفقات المؤكدة</h3>
        {!d.flows.length && <span className="mu">أكّد الحركات المقترحة، أو أضف حركة، أو ارفع جدول حركات (Excel أو CSV) في «الوثائق».</span>}
        {d.flows.map((x, i) => (
          <div key={i} className="row" data-flow={i}>
            <span className="f"><b>{party(x.from)}</b> ← <b>{party(x.to)}</b> · {countAr(x.count, MOVE)}{x.docs.length ? ` · ${x.docs.length === 1 ? "وثيقة" : "وثائق"} ${x.docs.join("، ")}` : ""}</span>
            <b>{money(x.total)} {x.currency}</b>
          </div>
        ))}
        <h3 style={{ fontSize: 14 }}>كل الحركات</h3>
        {shown.map((r) => (
          <div key={r.id} className="row">
            <span className="f">{party(r.from)} ← {party(r.to)} · {money(r.amount)} {r.currency}{r.date && r.precision !== "month" ? ` · ${fmtD(r.date)}` : ""}
              {r.date && r.precision === "month" ? ` (${r.date_label})` : ""}
              {r.doc ? <> · <Link to={`/cases/${o.id}/docs/${r.doc}`}>وثيقة {r.doc}</Link>{r.source === "table" ? ` صف ${r.row}` : r.page ? ` ص ${r.page}` : ""}</> : ""}<br />
              <span className="mu" style={{ fontSize: 12 }}>{r.purpose}{r.note ? ` · ${r.note}` : ""}</span></span>
            {r.status === "suggested" ? (edit && <><button className="btn sm" onClick={() => patch(r, "confirmed")}>تأكيد</button><button className="btn sm" onClick={() => patch(r, "rejected")}>استبعاد</button></>)
              : <span className="pill p-ok">{r.source === "table" ? "من جدول" : "مؤكدة"}</span>}
          </div>
        ))}
      </section>
      {edit && (
        <form className="card side" onSubmit={add} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <h2>حركة مال</h2>
          <input className="inp" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} placeholder="من (الجهة الدافعة)" aria-label="من" />
          <input className="inp" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} placeholder="إلى (المستفيد)" aria-label="إلى" />
          <div style={{ display: "flex", gap: 6 }}>
            <input className="inp" inputMode="decimal" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} placeholder="المبلغ" aria-label="المبلغ" />
            <input className="inp" style={{ width: 90 }} list="case-currencies" value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value })} aria-label="العملة" />
            <datalist id="case-currencies">{["د.أ", "دولار", "يورو", "ر.س", "د.إ", "ج.م", "شيكل", "د.ك", "د.ع"].map((c) => <option key={c} value={c} />)}</datalist>
          </div>
          {f.amount && !Number.isNaN(amount) && <span className="mu" style={{ fontSize: 12 }}>يُسجَّل: {money(amount)} {f.currency}</span>}
          <DateField label="تاريخ الحركة" compact value={f.date} onChange={(v) => setF({ ...f, date: v })} />
          <select className="inp" value={f.doc} onChange={(e) => setF({ ...f, doc: e.target.value })} aria-label="الوثيقة المصدر">
            <option value="">الوثيقة المصدر (اختياري)…</option>
            {o.documents.map((x) => <option key={x.number} value={x.number}>وثيقة {x.number}: {x.filename}</option>)}
          </select>
          <button className="btn" disabled={!!why} data-why={why}>إضافة</button>
          {why && <span className="mu" style={{ fontSize: 12 }}>{why} ليتفعّل الزر.</span>}
          {err && <div className="msg err" role="alert">{err}</div>}
        </form>
      )}
    </div>
  );
}

function SanctionsTab({ o }: { o: Overview }) {
  const [d, setD] = useState<{ lists: { name: string; entries: number }[]; checked: number; matches: { name: string; match: string; list: string; score: number; countries: string; programs: string; pep: boolean }[]; note: string } | null>(null);
  useEffect(() => { api<typeof d>(`/api/cases/${o.id}/sanctions`).then(setD); }, [o.id]);
  if (!d) return null;
  return (
    <section className="card">
      <h2>مطابقة العقوبات والأشخاص ذوي النفوذ</h2>
      {!d.lists.length ? <p className="mu">لم تُستورد قوائم بعد. يستوردها المدير من «الإدارة» (ملف OpenSanctions أو قائمة CSV).</p>
        : <p className="mu" style={{ fontSize: 12 }}>فُحص {countAr(d.checked, { one: "اسم", two: "اسمان", few: "أسماء", many: "اسمًا" })} مقابل: {d.lists.map((l) => `${l.name} (${l.entries})`).join("، ")}</p>}
      <div className="msg" role="note">{d.note}</div>
      {d.matches.map((m, i) => (
        <div key={i} className="row"><span className="f"><b>{m.name}</b> ≈ {m.match} {m.pep && <span className="pill p-warn">شخص ذو نفوذ</span>}<br />
          <span className="mu" style={{ fontSize: 12 }}>{m.list} · {m.countries} · {m.programs}</span></span><span className="pill p-warn">تطابق {Math.round(m.score * 100)}٪</span></div>
      ))}
      {d.lists.length > 0 && !d.matches.length && <span className="mu">لا تطابق.</span>}
    </section>
  );
}

function TeamTab({ o, reload }: { o: Overview; reload: () => void }) {
  const [, guard] = useSubmit();
  const [f, setF] = useState({ user_id: "", access: "edit" });
  const [people, setPeople] = useState<{ id: number; name: string; email: string }[]>([]);
  const [msg, setMsg] = useState<{ t: string; err?: boolean } | null>(null);
  const owner = o.access === "owner";
  const loadPeople = () => { if (owner) api<{ people: typeof people }>(`/api/cases/${o.id}/people`).then((r) => setPeople(r.people)).catch(() => setPeople([])); };
  useEffect(loadPeople, [o.id, owner, o.members.length]);  // eslint-disable-line react-hooks/exhaustive-deps
  const set = (body: { user_id?: number; email?: string; access: string | null }, ok: string) => guard(async () => {
    setMsg(null);
    try { await api(`/api/cases/${o.id}/members`, { method: "POST", body }); reload(); setF({ user_id: "", access: "edit" }); setMsg({ t: ok }); }
    catch (x) { setMsg({ t: (x as Error).message, err: true }); }
  });
  const remove = async (m: Overview["members"][number]) => {
    if (await askConfirm({ message: `إزالة ${m.name || m.email} من التحقيق؟ لن يرى التحقيق ولا وثائقه بعد الآن، ويبقى ما أضافه في السجل.`, ok: "أزله من التحقيق", danger: true }))
      set({ user_id: m.user_id, access: null }, `أُزيل ${m.name || m.email}.`);
  };
  return (
    <section className="card">
      <h2>الفريق</h2>
      {o.members.map((m) => (
        <div key={m.user_id} className="row"><span className="f">{m.name || m.email}<br /><span className="mu" style={{ fontSize: 12 }}>{m.email}</span></span>
          {owner ? <select className="inp" style={{ width: 130 }} value={m.access} onChange={(e) => set({ user_id: m.user_id, access: e.target.value }, "تغيّرت الصلاحية.")} aria-label={`صلاحية ${m.name || m.email}`}>
            {Object.entries(ACCESS_AR).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select> : <span className="pill p-n">{m.access_ar ?? ACCESS_AR[m.access] ?? m.access}</span>}
          {owner && <button className="btn sm danger" onClick={() => remove(m)}>إزالة</button>}
        </div>
      ))}
      {owner && (
        <form onSubmit={(e) => { e.preventDefault(); const p = people.find((x) => String(x.id) === f.user_id); set({ user_id: Number(f.user_id), access: f.access }, `أُضيف ${p?.name ?? "الزميل"}.`); }}
              style={{ display: "flex", gap: 6, marginTop: 8, flexWrap: "wrap" }}>
          <select className="inp" style={{ flex: "1 1 180px" }} value={f.user_id} onChange={(e) => setF({ ...f, user_id: e.target.value })} aria-label="الزميل">
            <option value="">{people.length ? "اختر زميلًا…" : "لا زملاء آخرون يملكون صلاحية التحقيقات"}</option>
            {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <select className="inp" style={{ width: 130 }} value={f.access} onChange={(e) => setF({ ...f, access: e.target.value })} aria-label="الصلاحية">
            <option value="edit">تعديل</option><option value="view">اطلاع</option></select>
          <button className="btn" disabled={!f.user_id} data-why="اختر زميلًا">إضافة</button>
        </form>
      )}
      {msg && <div className={`msg ${msg.err ? "err" : "ok"}`} role="status">{msg.t}</div>}
      <span className="mu" style={{ fontSize: 12 }}>«مالك» يدير الفريق، ومن تجعله «مالكًا» يستطيع أن يزيل غيره من الملّاك، ومنهم أنت. «تعديل» يضيف ويعدّل، «اطلاع» يقرأ فقط. القائمة تعرض من يملك صلاحية التحقيقات؛ غيرهم لا يستطيع فتح التحقيق ولو أُضيف. التحقيق لأعضائه فقط، ولو كان المستخدم مديرًا للبرنامج.</span>
    </section>
  );
}

function TableReportView({ r }: { r: TableReport }) {
  const left = r.skipped.filter((x) => !x.partial);
  const partial = r.skipped.filter((x) => x.partial);
  const dup = r.duplicates ?? 0;
  const ok = !left.length && !partial.length && !dup;
  return (
    <div style={{ flex: "1 1 100%" }}>
      <details className={ok ? "" : "msg warn"} style={{ fontSize: 13 }}>
        <summary style={{ cursor: "pointer" }}>
          جدول حركات: {r.used === r.rows ? `أُخذت كل صفوفه (${countAr(r.rows, ROW)})` : `أُخذ ${countAr(r.used, { ...ROW, zero: "لا شيء" })}، وعدد صفوفه ${countAr(r.rows, ROW)}`}
          {left.length ? ` · تُرك ${countAr(left.length, ROW)}` : ""}{partial.length ? ` · ${countAr(partial.length, ROW)} ${partial.length === 1 ? "فُهم" : partial.length === 2 ? "فُهما" : "فُهمت"} جزئيًا` : ""}
          {dup ? ` · ${countAr(dup, ROW)} مرفوعة من قبل فلم تتكرر` : ""}
        </summary>
        {!ok && <ul style={{ margin: "4px 0", paddingInlineStart: 18 }}>
          {r.skipped.map((x) => <li key={`${x.sheet}-${x.row}`}>صف {x.row}{x.sheet > 1 ? ` (ورقة ${x.sheet})` : ""}: {x.reason}</li>)}
          {dup > 0 && <li>صفوف مرفوعة من قبل بالتاريخ والمبلغ والطرفين أنفسهم{r.duplicate_rows?.length ? `: ${r.duplicate_rows.slice(0, 20).join("، ")}` : ""}.</li>}
        </ul>}
        {!ok && <span className="mu">صحّح الصفوف في الملف ثم ارفعه من جديد: ما رُفع من قبل لا يتكرر.</span>}
      </details>
    </div>
  );
}

function CustodyTab({ o }: { o: Overview }) {
  const [d, setD] = useState<{ verify: { ok: boolean; note: string; entries: number }; rows: { at: string; user: string; action: string; text?: string; detail: string; sha256: string }[] } | null>(null);
  useEffect(() => { api<typeof d>(`/api/cases/${o.id}/custody`).then(setD); }, [o.id]);
  if (!d) return null;
  return (
    <section className="card">
      <h2>سجل الوثائق</h2>
      <span className="mu">من رفع كل وثيقة أو فتحها أو نزّلها ومتى. لا يُمحى، ويثبت أن الأدلة لم تُمس.</span>
      <div className={`msg ${d.verify.ok ? "" : "err"}`} role="status">{d.verify.note} · {countAr(d.verify.entries, { one: "قيد", two: "قيدان", few: "قيود", many: "قيدًا" })}</div>
      {d.rows.map((r, i) => <div key={i} className="row"><span className="mu" style={{ width: 150, fontSize: 12 }}>{fmtDateTimeAr(r.at)}</span><span className="f">{r.text ?? `${r.user} · ${r.detail || r.action}`}
        {r.sha256 && <details className="tech"><summary className="mu">تفاصيل تقنية</summary><span className="mu" style={{ fontSize: 11 }}>بصمة الملف (تثبت أنه لم يتغيّر): <bdi dir="ltr">{r.sha256}</bdi></span></details>}</span></div>)}
    </section>
  );
}
