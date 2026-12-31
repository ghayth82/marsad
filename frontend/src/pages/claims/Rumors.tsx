import type { Est } from "../../components/Estimate";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { SplitPane, useMinWidth } from "../../ui/SplitPane";
import { api } from "../../api";
import { useCan } from "../../session";
import { ExportMenu } from "../../components/ExportMenu";
import { RumorReturn } from "../../components/RumorReturn";
import { countAr, durationAr, fmtDateAr } from "../../lib/i18n";
import { summary, type CampaignRow } from "../campaigns/campaignsLib";
import "../../styles/intake.css";
import "../../styles/card-ui.css";
import { AddExample, ArabiziHelper, CheckableSuggestion, NearButDifferent, type SimRow } from "./IntakeHelpers";
import { LoadState, useLoad, useSubmit, wait } from "../../ui/LoadState";
import { BulkBar } from "../newsroom/BulkBar";
import { isFalseLabel } from "../../lib/verdicts";
import { IntakeGuard, sameRows, useIntakeCheck } from "../../components/IntakeGuard";
import { CrisisBanner } from "../../components/CrisisBanner";

type Sim = { clean: string; length: number; removed: string[]; whatsapp: { sender: string; time: string | null } | null; links: string[]; phones: string[];
  similar: SimRow[]; arabizi?: boolean; dialect?: string; checkable?: string };
const APPEAR = { one: "ظهور", two: "ظهوران", few: "ظهورات", many: "ظهورًا" };
const TIMES = { one: "مرة", two: "مرتين", few: "مرات", many: "مرة", fem: true };

export type ClaimRow = { id: number; text: string; status: string; origin: string; first_seen_at: string | null; appearances: number; returns: number;
  verdict: { label: string; evidence_grade: string; status: string } | null; priority?: string; assignee?: string;
  // الفرز (r5 #6) والمكررة (E2)
  harm?: number; harm_reasons?: string[]; harm_estimate?: Est | null; spread?: number; due_in_h?: number | null; due_default?: boolean; similar_to?: number | null; versions?: number };
/** «الترتيب» فوق القائمة: الأحدث، الأوسع انتشارًا، الأخطر، الأقرب مهلة. */
export const SORTS: [string, string][] = [["new", "الأحدث"], ["spread", "الأوسع انتشارًا"], ["harm", "الأخطر"], ["deadline", "الأقرب مهلة"]];
/** «المهلة بعد 3 ساعات» أو «تجاوزت المهلة بساعتين». */
export function dueText(h: number | null | undefined, dflt?: boolean): string {
  if (h == null) return "";
  const d = durationAr(Math.abs(h));
  // بعد الباء جرّ: «بساعتين» لا «بساعتان»
  const gen = d.replace("ساعتان", "ساعتين").replace("يومان", "يومين").replace("دقيقتان", "دقيقتين");
  return h < 0 ? `تجاوزت المهلة ب${gen.replace(/^(\d)/, " $1")}` : `المهلة بعد ${d}${dflt ? " (افتراضية)" : ""}`;
}
/** الاسم الأول للمُسند إليه في الصف. */
export const firstName = (n?: string) => (n ?? "").trim().split(/\s+/)[0] ?? "";
/** فلاتر الفرز اليومي فوق القائمة. */
export const CHIPS: { key: string; label: string; params: Record<string, string> }[] = [
  { key: "mine", label: "مسندة إليّ", params: { mine: "true" } },
  { key: "urgent", label: "عاجل", params: { priority: "urgent" } },
  { key: "unassigned", label: "لم تُسند بعد", params: { unassigned: "true" } },
  { key: "proposed", label: "بانتظار الاعتماد", params: { status: "proposed" } },
  { key: "today", label: "معتمدة اليوم", params: { approved_today: "true" } },
];
/** الأحرف الأولى من الاسم: «سارة الخطيب» ← «س.خ». */
export function initials(name: string): string {
  return name.trim().split(/\s+/).slice(0, 2).map((w) => w.replace(/^ال/, "")[0] ?? "").filter(Boolean).join(".");
}
/** سطر الشائعة: «سُجّلت …» حين لا ظهور مرصود، و«أول ظهور …» حين ظهرت في الأخبار (لا «لم تظهر… · أول ظهور» معًا). */
export function seenLine(c: Pick<ClaimRow, "appearances" | "first_seen_at">): string {
  if (!c.first_seen_at) return "";
  return c.appearances > 0 ? ` · أول ظهور ${fmtDateAr(c.first_seen_at)}` : ` · سُجّلت ${fmtDateAr(c.first_seen_at)}`;
}
type Radar = { term: string; label?: string; count: number; expected: number; score: number; samples: string[] };
type Alert = { id: number; text: string; created_at: string; read: boolean };

export const STATUS: Record<string, [string, string]> = {
  new: ["p-warn", "جديد"], assigned: ["p-n", "مُسند"], investigating: ["p-ac", "قيد التحقق"], proposed: ["p-warn", "حكم مقترح"], verdict: ["p-ok", "حكم معتمد"], dismissed: ["p-n", "أُغلقت (لا تستحق)"], archived: ["p-n", "مؤرشف"], triage: ["p-warn", "بانتظار الفرز"], merged: ["p-n", "مدموجة"] };
export const labelPill = (l?: string) => (l === "صحيح" ? "p-ok" : isFalseLabel(l) ? "p-bad" : l ? "p-warn" : "p-n");

// البطاقة في لوحة بجانب القائمة تُحمَّل عند الحاجة (ClaimCard يستورد هذه الصفحة نفسها)
const ClaimCardPane = lazy(() => import("./ClaimCard").then((m) => ({ default: m.ClaimCardPane })));

export function Rumors() {
  const can = useCan();
  const [picked, setPicked] = useState<Set<number>>(new Set());  // تحديد عدة شائعات لإجراء واحد (K5 N9)
  const nav = useNavigate();
  const wide = useMinWidth(1200);  // ≥ 1200: «القائمة | البطاقة» جنبًا إلى جنب، كالقارئ في الرصد
  const [sp, setSp] = useSearchParams();
  const open = wide && /^\d+$/.test(sp.get("open") ?? "") ? sp.get("open")! : null;
  const openLink = (id: number) => (wide ? `/rumors?${new URLSearchParams({ ...Object.fromEntries(sp), open: String(id) })}` : `/claims/${id}`);
  const close = () => { const n = new URLSearchParams(sp); n.delete("open"); setSp(n); };
  const [radar, setRadar] = useState<Radar[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [status, setStatus] = useState("");
  const [chip, setChip] = useState("");
  const [sort, setSort] = useState("new");
  const [q, setQ] = useState("");
  const first = useRef(true);
  const l = useLoad(async () => {
    if (!first.current) await wait(250);  // بحث أثناء الكتابة: طلب واحد بعد أن يتوقف المستخدم
    first.current = false;
    const extra = CHIPS.find((x) => x.key === chip)?.params ?? {};
    return api<ClaimRow[]>(`/api/claims?${new URLSearchParams({ q, ...(status ? { status } : {}), ...extra, ...(sort !== "new" ? { sort } : {}) })}`);
  }, [q, status, chip, sort], { keep: true });
  const claims = l.data ?? [];
  const [text, setText] = useState("");
  const [original, setOriginal] = useState("");  // نص العربيزي الأصلي إن حُوّل إلى العربية
  const [err] = useState("");
  const [sim, setSim] = useState<{ text: string; r: Sim } | null>(null);
  const [busy] = useSubmit();
  // «+ سجّل شائعة» في رأس القائمة (r2 P2-2): يُظهر بطاقة «شائعة جديدة» في أعلى الشاشة على الهاتف ويضع المؤشر فيها
  const [newOpen, setNewOpen] = useState(false);
  const openNew = () => {
    setNewOpen(true);
    setTimeout(() => {
      const t = document.querySelector<HTMLTextAreaElement>('textarea[aria-label="نص الشائعة"]');
      t?.scrollIntoView?.({ block: "center", behavior: "smooth" }); t?.focus({ preventScroll: true });
    }, 40);
  };
  useEffect(() => {
    api<Radar[]>("/api/rumors/radar").then(setRadar).catch(() => {});
    api<Alert[]>("/api/rumors/alerts").then(setAlerts).catch(() => {});
  }, []);
  // قبل التسجيل: كيف سيُحفظ النص (دون زوائد واتساب)، وهل في السجل ادّعاء مشابه
  useEffect(() => {
    if (text.trim().length < 10) { setSim(null); return; }
    const t = setTimeout(() => api<Sim>(`/api/claims/similar?${new URLSearchParams({ text: text.slice(0, 20000) })}`).then((r) => setSim({ text, r })).catch(() => {}), 400);
    return () => clearTimeout(t);
  }, [text]);
  const cur = sim && sim.text === text ? sim.r : null;
  const guardCheck = useIntakeCheck(text);
  const same = sameRows(guardCheck);  // «شبيهة لكن تختلف» لا تمنع التسجيل
  useEffect(() => { if (!text.trim()) setOriginal(""); }, [text]);
  const tooShort = text.trim().length < 10 || (cur !== null && cur.length < 10);
  // الحفظ من زر «تسجيل وفتح البطاقة» في IntakeGuard وحده، بعد فحص الشبيهة والنفي (E2، E3)
  const add = (e?: React.FormEvent) => { e?.preventDefault(); };
  const listCol = (<>
        <CrisisBanner />
        {alerts.filter((a) => !a.read).slice(0, 5).map((a) => {
          const m = a.text.match(/\/claims\/(\d+)/);
          return (
            <div key={a.id} className="msg err" role="alert" style={{ display: "flex", gap: 10, alignItems: "center" }}>
              <span style={{ flex: 1 }}>{a.text.replace(/التحقق السابق: \/claims\/\d+/, "")}</span>
              {m && <Link className="btn sm" to={`/claims/${m[1]}`}>التحقق السابق</Link>}
            </div>
          );
        })}
        <section className="card">
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <h2 style={{ flex: 1 }}>سجل الشائعات</h2>
            {can("claims.create") && <button type="button" className="btn sm pri" onClick={openNew} data-new-rumor>+ سجّل شائعة</button>}
            {can("verdicts.approve") && <Link className="btn sm" to="/claims/desk">مكتب الاعتماد</Link>}
            <ExportMenu dataset="claims" params={{ q }} status={status} />
            <input className="inp" style={{ width: 220, height: 36 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="بحث" aria-label="بحث في الشائعات" />
            <select className="inp" style={{ width: 150, height: 36 }} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="الحالة">
              <option value="">كل الحالات</option>{Object.entries(STATUS).map(([k, [, l]]) => <option key={k} value={k}>{l}</option>)}
            </select>
            <select className="inp" style={{ width: 150, height: 36 }} value={sort} onChange={(e) => setSort(e.target.value)} aria-label="الترتيب" data-sort>
              {SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </div>
          <div className="tabs" role="group" aria-label="فرز سريع">
            {CHIPS.filter((x) => x.key !== "proposed" || can("verdicts.approve") || can("verdicts.propose")).map((x) => (
              <button key={x.key} type="button" className={`btn sm${chip === x.key ? " pri" : ""}`} aria-pressed={chip === x.key}
                onClick={() => setChip(chip === x.key ? "" : x.key)}>{x.label}</button>))}
          </div>
          <LoadState l={l} what="الشائعات" />
          {l.data && !claims.length && (q || status || chip) && <span className="mu">لا شائعات تطابق البحث أو الفرز المختار.</span>}
          {l.data && !claims.length && !q && !status && !chip && <span className="mu">لا شائعات بعد. اكتب أول جملة تريد التحقق منها في بطاقة «شائعة جديدة». وتُسجَّل شائعات تلقائيًا من الأخبار المرصودة.</span>}
          {can("verdicts.approve") && <BulkBar ids={[...picked]} onDone={() => { setPicked(new Set()); void l.reload(); }} />}
          {claims.map((c) => (
            <div key={c.id} className={`row${open === String(c.id) ? " on" : ""}`} aria-current={open === String(c.id) ? "true" : undefined}>
              {/* عمود التحديد ثابت لكل الصفوف (r2 P2-11): المحسومة والمغلقة بخانة معطّلة فتصطف الصفوف */}
              {can("verdicts.approve") && (["new", "assigned", "investigating", "proposed"].includes(c.status)
                ? <input type="checkbox" aria-label={`حدّد الشائعة ${c.id}`} checked={picked.has(c.id)} onChange={() => { const n = new Set(picked); if (n.has(c.id)) n.delete(c.id); else n.add(c.id); setPicked(n); }} />
                : <input type="checkbox" disabled aria-hidden="true" tabIndex={-1} style={{ visibility: "hidden" }} />)}
              <span className="f"><Link to={openLink(c.id)}>{c.text}</Link><br />
                <span className="mu">{countAr(c.appearances, { ...APPEAR, zero: "لم تظهر في الأخبار بعد" })}{c.returns ? ` · عادت ${countAr(c.returns, TIMES)}` : ""}{c.origin === "auto" ? " · رُصدت تلقائيًا" : ""}{seenLine(c)}{c.versions ? ` · ${countAr(c.versions, { one: "رواية أخرى", two: "روايتان أخريان", few: "روايات أخرى", many: "رواية أخرى" })}` : ""}</span>
                {(c.due_in_h != null || c.assignee) && <span className="mu" data-row-triage>{c.assignee ? `مُسندة إلى ${firstName(c.assignee)}` : ""}{c.assignee && c.due_in_h != null ? " · " : ""}<span style={c.due_in_h != null && c.due_in_h < 0 ? { color: "var(--bad, #B42318)", fontWeight: 700 } : undefined}>{dueText(c.due_in_h, c.due_default)}</span></span>}</span>
              {(c.harm ?? 0) >= 0.4 && <span className="pill p-bad" title={(c.harm_estimate?.why ?? [`خطر محتمل: ${(c.harm_reasons ?? []).join("، ")}`]).join(" ")} data-harm>خطر محتمل{c.harm_estimate ? ` ${c.harm_estimate.pct}%` : ""}</span>}
              {c.similar_to && <Link className="pill p-warn" to={`/claims/${c.similar_to}`} title="تشبه شائعة أخرى؛ يدمجهما المحرّر إن كانتا واحدة" data-similar-pill>تشبه #{c.similar_to}</Link>}
              {c.priority === "urgent" && <span className="pill p-bad">عاجل</span>}{c.priority === "high" && <span className="pill p-warn">مهم</span>}
              {c.assignee && <span className="pill p-n" title={`مُسندة إلى ${c.assignee}`} aria-label={`مُسندة إلى ${c.assignee}`}>{initials(c.assignee)}</span>}
              {c.verdict && <span className={`pill ${labelPill(c.verdict.label)}`}>{c.verdict.label}</span>}
              <span className="pill pill-wf">{STATUS[c.status]?.[1] ?? c.status}</span>
            </div>
          ))}
        </section>
      </>);
  const sideCol = (<>
        <Campaigns />
        {can("claims.create") && (
          <form className="card" onSubmit={add}>
            <h2>شائعة جديدة</h2>
            <textarea className="inp" rows={4} style={{ height: "auto", padding: 10 }} value={text} onChange={(e) => setText(e.target.value)}
              placeholder="الجملة القابلة للتحقق كما وردت، أو الصق رسالة واتساب كما هي" aria-label="نص الشائعة" />
            {cur && (cur.removed.length > 0 || cur.whatsapp) && cur.clean && <>
              <span className="mu">سيُحفظ هكذا (والأصل محفوظ معه){cur.whatsapp ? `، وأول ظهور وقت رسالة ${cur.whatsapp.sender}` : ""}:</span>
              <p className="smart-clean">{cur.clean.length > 5000 ? cur.clean.slice(0, 5000) + "…" : cur.clean}</p>
            </>}
            {cur?.arabizi && !original && <ArabiziHelper text={text} onUse={(ar, orig) => { setOriginal(orig); setText(ar); }} />}
            {original && <span className="mu" data-arabizi-original>الأصل بالعربيزي محفوظ معها: «{original.slice(0, 120)}»</span>}
            {cur && !cur.arabizi && cur.checkable && cur.checkable !== text.trim() && <CheckableSuggestion text={cur.checkable} onUse={setText} />}
            {same.length > 0 && <AddExample task="match" text={text} expected={{ ref: same[0].text, same: false }} label="ليست هي (أضف كمثال للفحص)" />}
            {cur && <NearButDifferent rows={cur.similar.filter((s) => s.differs?.length)} />}
            <RumorReturn text={text} />
            {err && <div className="msg err">{err}</div>}
            {/* قبل الحفظ (E2، E3): «تشبه شائعة موجودة» بثلاثة أزرار، أو «يبدو هذا نفيًا رسميًا» */}
            <IntakeGuard text={text} body={original ? { original } : {}} check={guardCheck} disabled={tooShort || busy}
              onCancel={() => setText("")} onText={setText}
              onCreated={(c) => nav(`/claims/${c.id}`, c.joined ? { state: { notice: c.message } } : undefined)} />
            {tooShort && <span className="why-disabled" role="note">اكتب جملة كاملة: 10 أحرف على الأقل{cur && text.trim().length >= 10 ? " (بعد حذف الرموز وزوائد واتساب)" : ""}.</span>}
          </form>
        )}
        <section className="card">
          <h2>مواضيع تتصاعد الآن</h2>
          <span className="mu">آخر 3 ساعات مقارنة بمعدل الأسبوع.</span>
          {!radar.length && <span className="mu">لا تصاعد غير معتاد.</span>}
          {radar.map((r) => (
            <div key={r.term} className="row"><span className="f"><Link to={`/live?q=${encodeURIComponent(r.label || r.term)}`}><b>{r.label || r.term}</b></Link><br /><span className="mu">{r.samples[0]}</span></span>
              <span className="pill p-warn">{r.count} مقابل {r.expected}</span></div>
          ))}
        </section>
        {can("verdicts.approve") && <a className="btn" href="/api/claims/export/claimreview" title="ملف بصيغة مفتوحة تقرؤها مواقع التحقق ومحركات البحث">تصدير لمواقع التحقق</a>}
      </>);
  if (open) {
    const pane = (
      <section className="card pane-card" aria-label="بطاقة الشائعة">
        <div className="pane-bar">
          <b style={{ flex: 1 }}>بطاقة الشائعة</b>
          <Link className="btn sm" to={`/claims/${open}`}>افتح في صفحة كاملة</Link>
          <button type="button" className="btn sm" onClick={close} aria-label="إغلاق البطاقة">إغلاق</button>
        </div>
        <Suspense fallback={<div className="mu" role="status">جارٍ التحميل…</div>}><ClaimCardPane id={open} /></Suspense>
      </section>
    );
    return <SplitPane id="rumors" first={<div className="pane-list rumors-cols" data-new-open={newOpen ? "1" : "0"}>{listCol}{sideCol}</div>} second={pane} defaultRatio={0.42} minFirst={380} minSecond={520} label="اسحب لتغيير عرض القائمة والبطاقة" />;
  }
  return (
    <div className="cols rumors-cols" data-new-open={newOpen ? "1" : "0"}>
      <div className="grow">{listCol}</div>
      <div className="side">{sideCol}</div>
      {can("claims.create") && !newOpen && <button type="button" className="btn pri fab-new" onClick={openNew} aria-label="سجّل شائعة جديدة">+ سجّل شائعة</button>}
    </div>
  );
}

/** آخر الحملات المنسّقة (24 ساعة) من صفحة «الحملات المنسّقة» نفسها: المواقع والمنصات وتيليغرام معًا، فلا يختلف العدد بين الشاشتين. */
export function Campaigns() {
  const [d, setD] = useState<{ campaigns: CampaignRow[]; note: string } | null>(null);
  useEffect(() => { api<typeof d>("/api/campaigns?days=1").then(setD).catch(() => {}); }, []);
  if (!d) return null;
  const rows = d.campaigns.filter((c) => c.status !== "dismissed").slice(0, 5);
  return (
    <section className="card" aria-label="الحملات المنسّقة">
      <h2>الحملات المنسّقة · آخر 24 ساعة</h2>
      <span className="mu" style={{ fontSize: 12 }}>مؤشر لا حكم. <Link to="/campaigns">كل الحملات المنسّقة وتوقيتها</Link></span>
      {!rows.length && <span className="mu">لا حملات منسّقة محتملة في آخر 24 ساعة.</span>}
      {rows.map((c) => (
        <Link key={c.id} to={`/campaigns/${c.id}`} className="row" style={{ textDecoration: "none", color: "var(--tx)" }}>
          <span className="f" dir="auto">{c.text.slice(0, 110)}{c.text.length > 110 ? "…" : ""}<br /><span className="mu">{summary(c)}</span></span>
          <span className={`pill ${c.status === "new" ? "p-warn" : "p-n"}`}>{c.status_ar}</span>
        </Link>
      ))}
      {d.campaigns.length > rows.length && <span className="mu">وغيرها في صفحة الحملات.</span>}
    </section>
  );
}
