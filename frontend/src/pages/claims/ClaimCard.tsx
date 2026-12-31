import { AddExample } from "./IntakeHelpers";
import { useEffect, useRef, useState } from "react";
import { ClaimMiniBar } from "./ClaimMiniBar";
import { NetAwareError, useRecovered } from "../../ui/NetError";
import { Link, Route, Routes, useLocation, useParams } from "react-router-dom";
import { api, apiForm, ApiError } from "../../api";
import { DropZone, MEDIA_LIMITS } from "../../components/DropZone";
import { Presence } from "../../components/Presence";
import { countAr, fmtDateTimeAr } from "../../lib/i18n";
import { useCan, useSession } from "../../session";
import { LoadState, NotFound, useLoad, useSubmit } from "../../ui/LoadState";
import { docTitle, useDocTitle } from "../../lib/doctitle";
import { AppealsPanel, NotesPanel } from "./EditorialPanels";
import { useDialog } from "../../ui/useDialog";
import "../../styles/evidence.css";
import { EvidenceExtras } from "../../components/EvidenceExtras";
import { gradeText, labPath, mapUrl, type Attached, type Media } from "../labs/common";
import { Rumors, STATUS, labelPill, type ClaimRow } from "./Rumors";
import { RumorReturn } from "../../components/RumorReturn";
import { SeenBefore, type SeenMatch } from "../../components/SeenBefore";
import { Estimate, type Est } from "../../components/Estimate";
import { CopyToTraining } from "../training/Sandbox";
import { ReplyTemplates } from "../../components/ReplyTemplates";
import { ReachPanel, SendersPanel, TriageBar } from "../../components/PublicOut";
import { DeskPublishPanels, DeskWorkPanels } from "../deskx/ClaimPanels";
import { EnglishOutputs, NewsroomWorkPanel } from "../newsroom/ClaimPanels";
import { GraphicGuard } from "../newsroom/Widgets";
import { ClaimReport, FactCheckPanel, FiguresPanel, ResultCard, WorkflowPanel, cardImages, type FactCheck } from "./ClaimTools";
import { BundleButton, ClaimReviewPanel, CorrectionNotice, IfcnPanel, ProgressStrip, StatementPanel, labelFull, loadGlossary, steps, sublabelsFor,
  type Glossary } from "./Standards";
import { ApprovalDesk } from "./ApprovalDesk";
import { ClaimPlace, HowWeVerified, PrivacyFlag } from "./ObservatoryPanels";
import { PREPUBLISH_STATE, openPrepublish, PrepublishPanel, PrepublishRecord, prepublishGate, prepublishRefused } from "../../components/Prepublish";
import { TranslatePanel } from "../../components/Translate";
import { ConsultedSources } from "../../components/ConsultedSources";
import { ASSISTANT_PILL, ASSISTANT_SETUP, assistantState, type AssistantState } from "../engines/types";
import { CuesPanel, ImpactPanel } from "../reach/Reach";
import { PlanPanel } from "../agents/PlanPanel";
import { approveHowwe, WillPublish } from "./WillPublish";
import { ChecklistToggle, MORE_EVT, boxState, BOX_TITLE, type BoxState } from "./ActionBox";
import "../../styles/card-ui.css";
import { VERDICT_LABELS } from "../../lib/verdicts";
import { DuplicatePanels, PublicationLog, type EditorialView } from "./DuplicatesPanels";

type V = { id: number; label: string; sublabel?: string; evidence_grade: string; explanation: string; status: string; author_id: number; approved_at: string | null; created_at: string; self_approved?: boolean };
type Proposal = { id: number; label: string; sublabel?: string; evidence_grade: string; explanation: string; status: string; author_id: number | null; created_at: string | null; note: string;
  blocked?: string; no_new_evidence?: boolean; no_evidence?: boolean; headline?: string };
type Intake = { relative?: { word: string; date: string; text: string }[]; forwarded_many?: boolean };
type Node = { item_id: number; parent_item_id: number | null; title: string; outlet: string; url: string; time: string; kind: string; source_kind: string };
type Ev = { id: number; kind: string; title: string; url: string; sha256: string; grade: string; note: string; is_conclusive: boolean; added_at: string;
  has_file?: boolean; role?: string; data?: { media_id?: number; media_kind?: string; date_check?: { older: boolean; text: string } | null; gps?: { lat: number; lon: number } | null;
    confidential?: string; public_desc?: string; source_level?: string; derived?: boolean } };
type Full = ClaimRow & { speaker: string; first_item: { id: number; title: string; url: string; outlet: string } | null;
  official_item: { id: number; title: string; url: string } | null; official_suggestions: { item_id: number; title: string; outlet: string; denial: boolean; url: string; tier?: number; tier_ar?: string;
    denial_word?: string; cap?: string; hint?: string }[];
  dialect?: string; arabizi_original?: string;
  spread: { nodes: Node[]; coordination: { start: string; outlets: string[]; note: string }[] }; evidence: Ev[]; history: V[]; claimreview: object | null;
  proposals: Proposal[]; disagreement: boolean;
  factcheck: FactCheck; tip: string | null; assignee_id: number | null; priority: string; due_at: string | null; has_approved: boolean; transcript: { media_id: number; start: number } | null;
  claimreview_status: { ready: boolean; missing: string; published_url: string }; correction: { line: string } | null;
  why_chosen: { text?: string; at?: string }; why_prefill: string; claimant_contact: Record<string, string>;
  statement: { text?: string; approved?: boolean; batch_id?: number | null; approved_at?: string } };

const LABELS = VERDICT_LABELS;
const GRADES = ["قاطع", "مؤشر قوي", "لا يكفي"];
const CONF: [string, string][] = [["public", "يُذكر علنًا"], ["described", "يُوصف دون اسم"], ["internal", "داخلي فقط"]];
// دور الرابط (r2 B1): «أصل الشائعة» لا يُرسَل إليه القارئ أبدًا، فلا يكسب الموقع المضلِّل زيارات ولا روابط
const ROLES: [string, string][] = [["verdict", "مصدر الحكم (يُذكر للجمهور)"], ["origin", "أصل الشائعة (حيث نُشرت)"]];
const ORIGIN_HINT = "«أصل الشائعة» لا يظهر رابطه للجمهور. يظهر فقط «المنشور الأصلي (نسخة مؤرشفة)» إن أرشفته في أرشيف الإنترنت.";
/** «قاطع» يُكتسب: دليل قاطع له مصدر (يتحقق منه الخادم عند الإرفاق)، وليس نسخة معاد ضغطها. */
export function hasConclusive(ev: { grade: string; is_conclusive?: boolean; data?: { derived?: boolean } }[]): boolean {
  return ev.some((e) => (e.grade === "قاطع" || e.is_conclusive) && !e.data?.derived);
}
const fmt = (iso: string) => fmtDateTimeAr(iso);
const TIMES = { one: "مرة", two: "مرتين", few: "مرات", many: "مرة", fem: true };

type Where = "title" | "evidence" | "verdict" | "approve" | "official";
type Msg = { kind: "ok" | "err"; text: string; at: Where };

/** رسالة النتيجة بجانب الزر الذي سببها؛ الخطأ يُعلن لقارئ الشاشة ويُمرَّر إليه على الهاتف. */
function ActionMsg({ msg, at }: { msg: Msg | null; at: Where }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { if (msg?.at === at && msg.kind === "err") ref.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" }); }, [msg, at]);
  const back = useRecovered(msg, msg?.kind === "err" ? msg.text : "");
  if (!msg || msg.at !== at) return null;
  // انقطع الاتصال ثم عاد: لا يبقى «تعذّر الاتصال» معروضًا كأن الحفظ فشل الآن
  if (back) return <div ref={ref} className="msg ok" role="status" data-msg={at} data-net-back>عاد الاتصال. ما كتبته باقٍ؛ اضغط الزر مرة أخرى للحفظ.</div>;
  return <div ref={ref} className={`msg ${msg.kind}`} role={msg.kind === "err" ? "alert" : "status"} data-msg={at}>{msg.text}</div>;
}

/** «تفاصيل تقنية»: ما لا يحتاجه الصحفي في عمله اليومي، مطويًا. */
function Tech({ children }: { children: React.ReactNode }) {
  return <details className="tech"><summary className="mu">تفاصيل تقنية</summary>{children}</details>;
}

export function Claims() {
  return (
    <Routes>
      <Route index element={<Rumors />} />
      <Route path="desk" element={<ApprovalDesk />} />
      <Route path=":id" element={<Card />} />
    </Routes>
  );
}

/** بطاقة الشائعة في لوحة بجانب القائمة («الشائعات» على الشاشة العريضة). */
export function ClaimCardPane({ id }: { id: string }) {
  return <div className="claim-pane"><Card id={id} /></div>;
}

function Card({ id: idProp }: { id?: string } = {}) {
  const { id: idParam } = useParams();
  const id = idProp ?? idParam;
  const can = useCan();
  const { me } = useSession();
  const l = useLoad(() => api<Full>(`/api/claims/${id}`), [id], { notFound: true });
  const c = l.data;
  useDocTitle(!idProp && c ? docTitle("شائعة", c.id, c.text) : null);  // اللسان يسمّي الشائعة
  const [msg, setMsg] = useState<Msg | null>(null);
  const [reopened, setReopened] = useState("");
  const [ev, setEv] = useState({ kind: "note", title: "", url: "", grade: "", note: "", conf: "public", desc: "", level: "", role: "verdict" });
  const [editVerdict, setEditVerdict] = useState(false);
  const [vf, setVf] = useState({ label: "", sublabel: "", evidence_grade: "", explanation: "", correction_reason: "", headline: "" });
  const [edit, setEdit] = useState<{ text: string; speaker: string } | null>(null);
  const [correcting, setCorrecting] = useState(false);
  const [another, setAnother] = useState(false);  // محرّر يقترح حكمًا آخر بينما اقتراح زميل ينتظر
  const notice = (useLocation().state as { notice?: string } | null)?.notice ?? "";
  const [gl, setGl] = useState<Glossary | null>(null);
  useEffect(() => { loadGlossary().then(setGl).catch(() => setGl(null)); }, []);
  // حالة «قبل النشر» كما تنشرها اللوحة: خطوات العمل، وتنبيه «قبل الاعتماد…» يزول حين تكتمل القائمة
  const [ppReady, setPpReady] = useState<boolean | null>(null);
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent).detail as { kind: string; id: number; ready: boolean };
      if (d.kind !== "claim" || String(d.id) !== id) return;
      setPpReady(d.ready);
      if (d.ready) setMsg((m) => (m && m.kind === "err" && m.at === "approve" && m.text.includes("قبل النشر") ? null : m));
    };
    addEventListener(PREPUBLISH_STATE, on);
    return () => removeEventListener(PREPUBLISH_STATE, on);
  }, [id]);
  const load = l.reload;
  const [saving, submit] = useSubmit();
  const run = async (fn: () => Promise<unknown>, ok: string, at: Where) => {
    setMsg(null);
    try { await fn(); await load(); setMsg({ kind: "ok", text: ok, at }); return true; }
    catch (e) { setMsg({ kind: "err", text: (e as Error).message, at }); return false; }
  };
  if (l.notFound || !/^\d+$/.test(id ?? "")) return <NotFound what="الشائعة" back="/rumors" backLabel="إلى الشائعات" />;
  if (!c) return <LoadState l={l} what="الشائعة" />;
  // بعد الاعتماد: الحكم ملخّصًا، ونموذج التصحيح خلف «صحّح الحكم»، وسير العمل تحت «المزيد»
  const approvedV = [...c.history].reverse().find((v) => v.status === "approved") ?? null;
  const approved = !!approvedV;
  // بطاقة النتيجة وأسماء سير العمل لمن يعمل على الادّعاءات فقط (المطّلع لا يطلبها فلا أخطاء 403)
  const worker = can("claims.create") || can("verdicts.propose") || can("verdicts.approve");
  // اقتراحي المنتظر: يُطوى النموذج إلى ملخص («أرسلتَ: … — بانتظار الاعتماد») فلا يُظن أن الحكم ضاع
  const mine = me ? [...(c.proposals ?? [])].reverse().find((p) => p.author_id === me.id) ?? null : null;
  const intake = ((c as { intake?: Intake }).intake) ?? {};
  // صندوق العمل الواحد (E4): اقترح الحكم ← بانتظار اعتمادك ← شارك الحكم
  const box: BoxState = boxState({ pending: (c.proposals?.length ?? 0) > 0, approved, correcting, canApprove: can("verdicts.approve"), canPropose: can("verdicts.propose") });
  const showForm = can("verdicts.propose") && (box === "propose" || editVerdict || another) && !(box === "waiting" && mine && !editVerdict);
  // «واجهة كبيرة وبسيطة» (r2 P2-12): خارج النص والأدلة وصندوق العمل كل شيء تحت «المزيد»
  const big = !!me?.preferences?.appearance?.big;
  const extras = <>
    {worker && <PlanPanel cid={c.id} onEvidence={load} />}
    <FactCheckPanel cid={c.id} fc={c.factcheck} can={can("claims.create") || can("verdicts.propose")} onDone={load} />
  </>;

  return (
    <div className="cols">
      <div className="grow">
        <section className="card">
          <span className="mu">الشائعات › شائعة #{c.id}{c.tip ? ` · من البلاغ ${c.tip}` : ""}{c.transcript ? " · من تفريغ تسجيل" : ""}</span>
          <Presence path={`/claims/${c.id}`} editing={!!edit} />
          {edit ? (
            <form onSubmit={async (e) => {
              e.preventDefault(); setMsg(null); setReopened("");
              await submit(async () => {
                try {
                  const r = await api<{ verdict_reopened?: boolean; message?: string }>(`/api/claims/${c.id}`, { method: "PUT", body: { text: edit.text, speaker: edit.speaker, base: { text: c.text, speaker: c.speaker } } });
                  setEdit(null); await load(); setMsg({ kind: "ok", text: "حُفظ.", at: "title" });
                  if (r?.verdict_reopened) setReopened(r.message || "تغيّر نص الشائعة بعد اعتماد حكمها، فأُعيد الحكم إلى المراجعة.");
                }
                catch (x) { setMsg({ kind: "err", text: (x as Error).message, at: "title" }); if (x instanceof ApiError && x.status === 409) await load(); }
              });
            }} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <label className="fld">الادّعاء المراد التحقق منه<textarea className="inp" rows={2} dir="auto" value={edit.text} onChange={(e) => setEdit({ ...edit, text: e.target.value })} /></label>
              <label className="fld">القائل<input className="inp" value={edit.speaker} onChange={(e) => setEdit({ ...edit, speaker: e.target.value })} /></label>
              <div style={{ display: "flex", gap: 6 }}><button className="btn sm pri" disabled={saving}>{saving ? "يُحفظ…" : "حفظ"}</button><button type="button" className="btn sm" onClick={() => setEdit(null)}>إلغاء</button></div>
            </form>
          ) : (
            <div className="claim-head">
              <h2 dir="auto">«{c.text}»</h2>
              <span className="claim-head-btns">
                <ClaimReport cid={c.id} />
                {can("claims.create") && <button className="btn sm" onClick={() => setEdit({ text: c.text, speaker: c.speaker ?? "" })}>تعديل</button>}
              </span>
            </div>
          )}
          {notice && <div className="msg" role="status" data-existing>{notice}</div>}
          <CorrectionNotice line={c.correction?.line} />
          <ProgressStrip list={steps(c, ppReady)} />
          <ClaimMiniBar list={steps(c, ppReady)} cid={c.id} canApprove={can("verdicts.approve")} />
          <div className="tabs">
            <span className={`pill ${STATUS[c.status]?.[0]}`}>{STATUS[c.status]?.[1]}</span>
            {c.verdict && <span className={`pill ${labelPill(c.verdict.label)}`}>{labelFull(c.verdict as V)} · {c.verdict.evidence_grade}{c.verdict.status === "proposed" ? " (مقترح)" : ""}</span>}
            <span className="pill p-n">{countAr(c.appearances, { one: "ظهور", two: "ظهوران", few: "ظهورات", many: "ظهورًا", zero: "لم تظهر في الأخبار بعد" })}</span>{c.returns > 0 && <span className="pill p-bad">عاد {countAr(c.returns, TIMES)}</span>}
            {c.dialect && c.dialect !== "فصحى" && <span className="pill p-n" data-dialect title="تقدير آلي من الكلمات العامية">{c.dialect}</span>}
          </div>
          {c.arabizi_original && <span className="mu" data-arabizi-original>الأصل بالعربيزي: «{c.arabizi_original.slice(0, 200)}»</span>}
          {(intake.relative?.length ?? 0) > 0 && <span className="mu" data-relative-dates>
            {intake.relative!.map((r) => `«${r.word}» أي ${r.text}`).join(" · ")} (محسوبة من وقت الرسالة)
            {can("claims.create") && <> <AddExample task="dates" text={c.text} expected={{ dates: [] }} label="التاريخ خطأ؟ أضف كمثال للفحص"
              hint="يُحفظ النص مثالًا على تاريخ قُرئ خطأً (بعد حذف الأرقام والأسماء الخاصة)، ويراجعه المدير في «جودة التحليل العربي»." /></>}</span>}
          {intake.forwarded_many && <span className="mu">وصلت رسالة معاد توجيهها كثيرًا على واتساب (علامة انتشار).</span>}
          {worker && <SendersPanel cid={c.id} />}
          {c.status === "triage" && <TriageBar cid={c.id} canDecide={can("verdicts.approve")} onDone={load} />}
          {c.first_item && <span className="mu">أول ظهور: <a href={c.first_item.url} target="_blank" rel="noreferrer noopener">{c.first_item.outlet}</a>{c.first_seen_at && ` · ${fmt(c.first_seen_at)}`}</span>}
          <ActionMsg msg={msg} at="title" />
          {reopened && <div className="msg warn" role="status" data-reopened>{reopened}</div>}
          <RumorReturn claimId={c.id} />
          <DuplicatePanels c={c as unknown as { id: number } & EditorialView} onDone={load} />
          <SeenBefore matches={(c as { seen_before_media?: SeenMatch[] }).seen_before_media} compact />
        </section>

        <section className="card action-box" aria-label="قرار الصحفي" data-action-box={box}>
          <div className="ab-head"><h2>{BOX_TITLE[box]}</h2>{approvedV && box !== "share" && <span className="ab-step">الحكم المعتمد الآن: <span className={`pill ${labelPill(approvedV.label)}`}>{labelFull(approvedV)}</span></span>}</div>
          {box === "share" && approvedV ? (
            <div className="verdict-done" data-verdict-done>
              <span>الحكم المعتمد: <span className={`pill ${labelPill(approvedV.label)}`}>{labelFull(approvedV)} · {approvedV.evidence_grade}</span></span>
              {approvedV.approved_at && <span className="mu" style={{ fontSize: 13 }}>اعتُمد {fmt(approvedV.approved_at)}{approvedV.self_approved && <> · <span className="pill p-warn" data-self-approved title="اعتمده كاتبه بنفسه، دون مراجع ثانٍ. يُكتب ذلك في سجل العمليات وفي التصدير.">اعتماد ذاتي</span></>}</span>}
              {approvedV.explanation && <p className="mu verdict-expl" dir="auto">{approvedV.explanation}</p>}
              <span className="ab-row">
                {worker && <button type="button" className="btn sm" onClick={() => dispatchEvent(new CustomEvent(MORE_EVT, { detail: "publish" }))} data-open-publish>بطاقة النتيجة وبقية النشر</button>}
                {can("verdicts.propose") && <button type="button" className="btn sm" onClick={() => setCorrecting(true)}>صحّح الحكم</button>}
              </span>
              {worker && <ReplyTemplates cid={c.id} />}
            </div>
          ) : box === "view" ? <span className="mu">لم يُعتمد حكم بعد.</span> : <>
            {showForm && <span className="mu">الاقتراحات للاستئناس. الحكم لك، ويعتمده محرّر.</span>}
            {showForm && can("engines.use") && can("claims.create") && <EngineSuggest cid={c.id} onUse={(o) => setVf({ ...vf, label: o.label, sublabel: "", evidence_grade: o.evidence, explanation: o.reasoning })} />}
            {can("verdicts.propose") && mine && !editVerdict && (
              <div className="verdict-done" data-verdict-sent>
                <span>أرسلتَ: <span className={`pill ${labelPill(mine.label)}`}>{labelFull(mine)} · {mine.evidence_grade}</span> — بانتظار الاعتماد</span>
                <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => { setVf({ label: mine.label, sublabel: mine.sublabel ?? "", evidence_grade: mine.evidence_grade, explanation: mine.explanation, correction_reason: vf.correction_reason, headline: mine.headline ?? "" }); setEditVerdict(true); }}>عدّل (اقتراح جديد)</button>
              </div>
            )}
            {box === "approve" && can("verdicts.propose") && !mine && !another &&
              <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setAnother(true)} data-propose-another>اقترح حكمًا آخر</button>}
            {box === "waiting" && !mine && <span className="mu" data-waiting>اقتراح زميل ينتظر اعتماد محرّر.{can("verdicts.propose") && !another && <> <button type="button" className="btn sm" onClick={() => setAnother(true)} data-propose-another>اقترح حكمًا آخر</button></>}</span>}
            {showForm && (
              <form style={{ display: "flex", flexDirection: "column", gap: 8 }} aria-label="اقتراح الحكم" onSubmit={(x) => { x.preventDefault(); submit(async () => { if (await run(() => api(`/api/claims/${c.id}/verdict`, { method: "POST", body: vf }), c.has_approved ? "اقتُرح التصحيح، وينتظر اعتماد محرّر." : "اقتُرح الحكم، وينتظر اعتماد محرّر.", "verdict")) { setCorrecting(false); setEditVerdict(false); setAnother(false); } }); }}>
                <label className="fld" htmlFor="vf-label">الحكم<select id="vf-label" aria-label="الحكم" className="inp" value={vf.label} onChange={(x) => setVf({ ...vf, label: x.target.value, sublabel: sublabelsFor(gl, x.target.value).includes(vf.sublabel) ? vf.sublabel : "" })}><option value="">اختر…</option>{LABELS.map((l) => <option key={l}>{l}</option>)}</select></label>
                {sublabelsFor(gl, vf.label).length > 0 && (
                  <label className="fld" htmlFor="vf-sub">وصف إضافي (اختياري)
                    <select id="vf-sub" aria-label="وصف إضافي للحكم" className="inp" value={vf.sublabel} onChange={(x) => setVf({ ...vf, sublabel: x.target.value })}>
                      <option value="">بلا وصف إضافي</option>{sublabelsFor(gl, vf.label).map((k) => <option key={k}>{k}</option>)}
                    </select>
                    {vf.sublabel && <span className="mu" style={{ fontSize: 12 }}>{gl?.glossary.find((g) => g.term === vf.sublabel)?.definition} الحكم يبقى «{vf.label}» في الإحصاءات.</span>}
                  </label>)}
                <label className="fld" htmlFor="vf-grade">درجة الدليل<select id="vf-grade" aria-label="درجة الدليل" className="inp" value={vf.evidence_grade} onChange={(x) => setVf({ ...vf, evidence_grade: x.target.value })}><option value="">اختر…</option>{GRADES.map((g) => <option key={g} value={g} disabled={g === "قاطع" && !hasConclusive(c.evidence)}>{g === "قاطع" && !hasConclusive(c.evidence) ? "قاطع (يحتاج دليلًا قاطعًا له مصدر)" : g}</option>)}</select>
                  {!hasConclusive(c.evidence) && <span className="mu" style={{ fontSize: 12 }} data-grade-rule>«قاطع» يُتاح حين يُرفق دليل قاطع له مصدر: رابط أو ملف أو مادة مؤرشفة أو نتيجة فحص من المختبر.</span>}
                  {!c.evidence.length && <span className="mu" style={{ fontSize: 12 }}>لا أدلة مرفقة بعد؛ يرى المحرّر ذلك عند الاعتماد.</span>}</label>
                <label className="fld" htmlFor="vf-expl">الشرح<textarea id="vf-expl" aria-label="الشرح" className="inp" rows={4} dir="auto" style={{ height: "auto", padding: 10 }} value={vf.explanation} onChange={(x) => setVf({ ...vf, explanation: x.target.value })} /></label>
                <label className="fld" htmlFor="vf-headline">العنوان المقترح (اختياري)
                  <input id="vf-headline" className="inp" dir="auto" maxLength={200} value={vf.headline} onChange={(x) => setVf({ ...vf, headline: x.target.value })}
                    placeholder="الحقيقة أولًا: لا قرار بإغلاق المدارس" />
                  <span className="mu" style={{ fontSize: 12 }}>يراه المحرّر في «ما سيُنشر» قبل أن يعتمد.</span></label>
                {c.has_approved && <label className="fld" htmlFor="vf-reason">سبب التصحيح (يظهر للجمهور في سجل التصحيحات: لا أسماء ولا ملاحظات عمل)<textarea id="vf-reason" className="inp" rows={2} value={vf.correction_reason} onChange={(x) => setVf({ ...vf, correction_reason: x.target.value })} /></label>}
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <button className="btn pri" disabled={saving || !vf.label || !vf.evidence_grade || (c.has_approved && vf.correction_reason.trim().length < 5)}>{c.has_approved ? "أرسل التصحيح للاعتماد" : "أرسل الحكم للاعتماد"}</button>
                  {(correcting || another || editVerdict) && <button type="button" className="btn" onClick={() => { setCorrecting(false); setAnother(false); setEditVerdict(false); }}>إلغاء</button>}
                </div>
              </form>
            )}
          </>}
          <ActionMsg msg={msg} at="verdict" />
          {can("verdicts.approve") && (c.proposals?.length ?? 0) > 0 && (
            <Approvals c={c} onDone={load} ppReady={ppReady} setMsg={(m) => setMsg(m && { ...m, at: "approve" })} />
          )}
          {(c.proposals?.length ?? 0) > 0 && !can("verdicts.approve") && <PrepublishPanel kind="claim" id={c.id} collapsed />}
          <ActionMsg msg={msg} at="approve" />
        </section>

        <section className="card" aria-label="الأدلة">
          <h2>الأدلة</h2>
          {!c.evidence.length && <span className="mu">لا أدلة بعد. أرفق صورة أو فيديو أو تسجيلًا، أو رابطًا، أو اكتب الدليل.</span>}
          {c.evidence.map((e) => <EvidenceRow key={e.id} e={e} cid={c.id} />)}
          {can("claims.create") && <AddEvidence cid={c.id} canLab={can("labs.use")} onDone={load} manual={
            <form style={{ display: "flex", flexDirection: "column", gap: 8 }} onSubmit={async (x) => {
              x.preventDefault();
              const body = { kind: ev.kind, title: ev.title, url: ev.url, grade: ev.grade, note: ev.note,
                data: { confidential: ev.conf, ...(ev.conf === "described" ? { public_desc: ev.desc } : {}), ...(ev.level ? { source_level: ev.level } : {}), ...(ev.url.trim() ? { role: ev.role } : {}) } };
              if (await submit(() => run(() => api(`/api/claims/${c.id}/evidence`, { method: "POST", body }), "أُضيف الدليل.", "evidence"))) setEv({ ...ev, title: "", url: "", note: "", desc: "" });
            }}>
              <label className="fld" htmlFor="ev-kind">نوع الدليل
                <select id="ev-kind" aria-label="نوع الدليل" className="inp" style={{ maxWidth: 260 }} value={ev.kind} onChange={(x) => setEv({ ...ev, kind: x.target.value })}>
                  <option value="note">ملاحظة</option><option value="official">بيان رسمي</option><option value="document">وثيقة أو بيانات رسمية أولية</option>
                  <option value="check">نتيجة فحص</option><option value="link">رابط</option>
                </select></label>
              <label className="fld" htmlFor="ev-title">ما الذي وجدته وما الذي يثبته؟
                <textarea id="ev-title" aria-label="ما الذي وجدته وما الذي يثبته؟" className="inp" rows={3} dir="auto" style={{ height: "auto", padding: 10 }} value={ev.title} onChange={(x) => setEv({ ...ev, title: x.target.value })}
                  placeholder="مثال: اتصلت بالناطق باسم الوزارة فنفى صدور أي قرار بهذا الشأن." /></label>
              <label className="fld" htmlFor="ev-url">رابط المصدر (اختياري؛ يلزم لدرجة «قاطع» إلا لنتيجة فحص)
                <input id="ev-url" aria-label="رابط الدليل (اختياري)" className="inp" dir="ltr" value={ev.url} onChange={(x) => setEv({ ...ev, url: x.target.value, grade: !x.target.value.trim() && ev.grade === "قاطع" && ev.kind !== "check" ? "" : ev.grade })} placeholder="https://…" /></label>
              <div className="tabs">
                <label className="fld" htmlFor="ev-grade" style={{ width: 200 }}>درجة هذا الدليل
                  <select id="ev-grade" aria-label="درجة هذا الدليل" className="inp" value={ev.grade} onChange={(x) => setEv({ ...ev, grade: x.target.value })}>
                    <option value="">اختر…</option>{GRADES.map((g) => <option key={g} value={g} disabled={g === "قاطع" && !ev.url.trim() && ev.kind !== "check"}>{g === "قاطع" && !ev.url.trim() && ev.kind !== "check" ? "قاطع (يحتاج رابطًا للمصدر)" : g}</option>)}
                  </select></label>
                <label className="fld" htmlFor="ev-level" style={{ width: 180 }}>نوع المصدر
                  <select id="ev-level" aria-label="نوع المصدر" className="inp" value={ev.level} onChange={(x) => setEv({ ...ev, level: x.target.value })}>
                    <option value="">لم يُحدَّد</option><option value="primary">أولي (الجهة أو الوثيقة نفسها)</option><option value="secondary">ثانوي (خبر ينقل عنها)</option>
                  </select></label>
                <label className="fld" htmlFor="ev-conf" style={{ width: 180 }}>هل يُذكر المصدر للجمهور؟
                  <select id="ev-conf" aria-label="هل يُذكر المصدر للجمهور؟" className="inp" value={ev.conf} onChange={(x) => setEv({ ...ev, conf: x.target.value })}>
                    {CONF.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
                  </select></label>
              </div>
              {ev.url.trim() && <label className="fld" htmlFor="ev-role" style={{ maxWidth: 360 }}>دور هذا الرابط
                <select id="ev-role" aria-label="دور هذا الرابط" className="inp" value={ev.role} onChange={(x) => setEv({ ...ev, role: x.target.value })}>
                  {ROLES.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
                </select></label>}
              {ev.url.trim() && ev.role === "origin" && <span className="mu" style={{ fontSize: 13 }}>{ORIGIN_HINT}</span>}
              {ev.conf === "described" && <label className="fld" htmlFor="ev-desc">الوصف الذي يظهر للجمهور بدل الاسم
                <input id="ev-desc" className="inp" value={ev.desc} onChange={(x) => setEv({ ...ev, desc: x.target.value })} placeholder="مثال: مصدر طبي في المستشفى" /></label>}
              {ev.conf === "internal" && <span className="mu" style={{ fontSize: 13 }}>«داخلي فقط»: لا يدخل «كيف تحققنا» ولا التقارير المصدّرة ولا ما يصل إلى الشركاء.</span>}
              <div><button className="btn" disabled={saving || !ev.title.trim() || (ev.conf === "described" && ev.desc.trim().length < 3)}>إضافة دليل</button></div>
              <ActionMsg msg={msg} at="evidence" />
            </form>
          } />}
        </section>
        {!big && extras}
        {!big && <ConsultedSources claimId={c.id} />}

        <section className="card" data-big-hide="1">
          <h2>شجرة الانتشار</h2>
          {c.spread.coordination.map((x, k) => <div key={k} className="msg warn">مؤشر تنسيق: {x.note} ({x.outlets.join("، ")}). مؤشر لا حكم.</div>)}
          {!c.spread.nodes.length && <span className="mu">لم تظهر في الأخبار بعد.</span>}
          {c.spread.nodes.map((n) => {
            const depth = depthOf(c.spread.nodes, n);
            return (
              <div key={n.item_id} className="row" style={{ paddingInlineStart: depth * 22 }}>
                <span className="f">{depth > 0 && "↳ "}<b>{n.outlet}</b> · {fmt(n.time)}<br /><a href={n.url} target="_blank" rel="noreferrer noopener" className="mu" dir="auto">{n.title}</a></span>
                {n.kind === "first" && <span className="pill p-ok">الأصل</span>}{n.kind === "return" && <span className="pill p-bad">عودة</span>}
              </div>
            );
          })}
        </section>
        {approved && <HowWeVerified cid={c.id} key={c.history.length} />}
      </div>

      <div className="side">
        {can("verdicts.approve") && (c.proposals?.length ?? 0) > 0 && (
          // على الهاتف: الاعتماد في متناول الإبهام مهما نزل المحرّر في البطاقة
          <div className="claim-mobile-bar" role="toolbar" aria-label="قرار المحرّر">
            <button type="button" className="btn pri" onClick={() => dispatchEvent(new CustomEvent(APPROVALS_EVT, { detail: "approve" }))}>اعتماد</button>
            <button type="button" className="btn" onClick={() => dispatchEvent(new CustomEvent(APPROVALS_EVT, { detail: "reject" }))}>رفض</button>
            <button type="button" className="btn" onClick={() => openPrepublish("claim", c.id)}>قبل النشر</button>
          </div>
        )}
        {worker && !approved && !big && <WorkflowPanel c={c} onDone={load} />}
        <MoreTabs tabs={[
          { key: "work", label: "العمل", body: <>
            {big && extras}
            {big && <ConsultedSources claimId={c.id} />}
            {big && worker && !approved && <WorkflowPanel c={c} onDone={load} />}
            <CuesPanel cid={c.id} text={c.text} />
            <section className="card">
              <h2>البيان الرسمي</h2>
              {c.official_item ? <a href={c.official_item.url} target="_blank" rel="noreferrer noopener">{c.official_item.title}</a> : <span className="mu">لم يُربط بيان.</span>}
              {c.official_suggestions.map((s) => (
                <div key={s.item_id} className="row"><span className="f">{s.title}<br /><span className="mu">{s.outlet}{s.denial ? " · ينفي" : ""}{s.tier_ar ? ` · ${s.tier_ar}` : ""}{s.denial_word ? ` · عبارة النفي: «${s.denial_word}»` : ""}</span>
                  {s.cap && <span className="mu" data-other-factcheck style={{ display: "block", fontSize: 12 }}>{s.hint} (درجته «{s.cap}» على الأكثر)</span>}</span>
                  {can("claims.create") && <button className="btn sm" onClick={() => run(() => api(`/api/claims/${c.id}`, { method: "PUT", body: { official_item_id: s.item_id } }), "رُبط البيان.", "official")}>ربط</button>}</div>
              ))}
              <ActionMsg msg={msg} at="official" />
            </section>
            {worker && approved && <WorkflowPanel c={c} onDone={load} />}
            {worker && <NotesPanel cid={c.id} />}
            {worker && approved && <AppealsPanel cid={c.id} onUpheld={() => setCorrecting(true)} />}
            <FiguresPanel cid={c.id} />
            {/* «سرية» و«يذكر أشخاصًا عاديين» و«مرتبطة بتحقيق»: ظاهرة دائمًا، لا مطويّة (r3 #1) */}
            <PrivacyFlag cid={c.id} />
            {/* ما لا يحتاجه الصحفي في كل خطوة مطويّ تحت «تفاصيل التحرير» */}
            <details className="card edit-details" data-secondary-fold>
              <summary><b>تفاصيل التحرير</b> <span className="mu">لماذا اخترناها، والتواصل مع صاحبها، والمكان والموضوع</span></summary>
              {worker && <IfcnPanel key={`ifcn-${c.id}`} cid={c.id} why={c.why_chosen ?? {}} prefill={c.why_prefill ?? ""} contact={c.claimant_contact ?? {}} can={can("claims.create") || can("verdicts.propose")} onDone={load} />}
              <ClaimPlace cid={c.id} />
            </details>
            {worker && <DeskWorkPanels cid={c.id} />}
            {worker && <NewsroomWorkPanel cid={c.id} />}
            {c.has_approved && can("training.copy") && <CopyToTraining cid={c.id} />}
          </> },
          { key: "publish", label: "النشر", body: <>
            {c.has_approved && worker && <PublicationLog cid={c.id} initial={(c as unknown as EditorialView).publications} />}
            {c.has_approved && worker && <ReachPanel cid={c.id} canSend={can("verdicts.approve")} />}
            {c.has_approved && worker && <ImpactPanel cid={c.id} />}
            {approved && worker ? <ResultCard cid={c.id} extra={(d, link, el) => <BundleButton cid={c.id} render={async () => ({ ...(await cardImages(d, link, el)), link })} />} />
              : <section className="card"><h2>بطاقة النتيجة للنشر</h2><span className="mu">تظهر هنا بعد اعتماد الحكم.</span></section>}
            {/* الردود الجاهزة في صندوق العمل أعلى البطاقة («شارك الحكم»)، فلا تتكرر هنا ولا تتكرر تنبيهاتها */}
            {approved && can("verdicts.approve") && (
              // مصطلحات النشر على الويب للمحرّر وحده، لا للصحفي (r2 P3-3)
              <details className="card" data-web-publish>
                <summary><b>للمحرّر: النشر على الويب</b> <span className="mu">مواقع التحقق ومحركات البحث، والمخارج بالإنجليزية</span></summary>
                <ClaimReviewPanel cid={c.id} status={c.claimreview_status} cr={c.claimreview} can={worker} onDone={load} />
                <EnglishOutputs cid={c.id} />
              </details>)}
            {approved && worker && <DeskPublishPanels cid={c.id} />}
            {approved && worker && <StatementPanel cid={c.id} st={c.statement ?? {}} aiReady={can("engines.use")} onDone={load} />}
          </> },
          { key: "log", label: "السجل", body: (<>
            {!(c.proposals?.length) && approved && <PrepublishRecord kind="claim" id={c.id} />}
            <section className="card">
              <h2>سجل الحكم</h2>
              {c.history.map((v) => <div key={v.id} className="row"><span className="f">{v.label} · {v.evidence_grade}<br /><span className="mu">{fmt(v.created_at)}</span></span><span className="pill p-n">{v.status === "approved" ? (v.self_approved ? "معتمد · اعتماد ذاتي" : "معتمد") : v.status === "rejected" ? "مرفوض" : v.status === "superseded" ? "مستبدَل" : "مقترح"}</span></div>)}
              {!c.history.length && <span className="mu">لا أحكام بعد.</span>}
            </section>
          </>) },
        ]} />
        <Link className="btn" to="/rumors">كل الشائعات</Link>
      </div>
    </div>
  );
}

type MoreTab = { key: string; label: string; body: React.ReactNode };

/** «المزيد»: ما لا يحتاجه الصحفي في كل خطوة، مطويًّا تحت صندوق العمل (E4): تبويبات صغيرة (العمل / النشر / السجل)
 * ولا يُفتح أيها حتى تختاره، والضغط على التبويب المفتوح يطويه. «بطاقة النتيجة وبقية النشر» يفتح «النشر» ويمرّر إليه. */
function MoreTabs({ tabs }: { tabs: MoreTab[] }) {
  const [on, setOn] = useState<string | null>(null);
  const box = useRef<HTMLElement>(null);
  useEffect(() => {
    const open = (e: Event) => { setOn((e as CustomEvent).detail as string); setTimeout(() => box.current?.scrollIntoView?.({ block: "start", behavior: "smooth" }), 30); };
    addEventListener(MORE_EVT, open);
    return () => removeEventListener(MORE_EVT, open);
  }, []);
  const cur = tabs.find((t) => t.key === on) ?? null;
  return (
    <>
      <section ref={box} className="card more-tabs" aria-label="المزيد" data-more-open={cur ? cur.key : ""}>
        <h2>المزيد</h2>
        {!cur && <span className="mu" style={{ fontSize: 13 }}>أدوات العمل الأخرى، وبطاقة النتيجة والنشر، وسجل الحكم. اختر ما تحتاجه.</span>}
        <div className="seg" role="tablist" aria-label="المزيد">
          {tabs.map((t) => (
            <button key={t.key} type="button" role="tab" id={`more-${t.key}`} aria-selected={cur?.key === t.key} aria-controls={`more-p-${t.key}`}
              className={cur?.key === t.key ? "on" : ""} onClick={() => setOn(cur?.key === t.key ? null : t.key)}>{t.label}</button>
          ))}
        </div>
      </section>
      {cur && <div role="tabpanel" id={`more-p-${cur.key}`} aria-labelledby={`more-${cur.key}`} className="more-panel">{cur.body}</div>}
    </>
  );
}

const APPROVALS_EVT = "marsad:approvals";

/** الاقتراحات المنتظرة كلها أمام المعتمِد. إن اختلفت يُقال ذلك صراحة، ويختار هو واحدًا (تُستبدل البقية وتبقى في السجل). */
function Approvals({ c, onDone, setMsg, ppReady }: { c: Full; onDone: () => Promise<unknown>; ppReady: boolean | null; setMsg: (m: { kind: "ok" | "err"; text: string } | null) => void }) {
  const [list, setList] = useState<Proposal[] | null>(null);  // قائمة أحدث من الخادم حين يرد 409
  const [differ, setDiffer] = useState(false);
  const [rejecting, setRejecting] = useState<Proposal | null>(null);
  const [warning, setWarning] = useState("");
  const [why, setWhy] = useState<Record<number, string>>({});  // سبب اعتماد تصحيح دون دليل جديد
  const [withHow, setWithHow] = useState<Record<number, boolean>>({});  // «اعتمد «كيف تحققنا» معه»
  const [ppKey, setPpKey] = useState(0);  // تُحمَّل البنود من جديد بعد «راجعتُها كلها»
  const [busy, submit] = useSubmit();
  const { me } = useSession();
  const props = list ?? c.proposals;
  const disagree = differ || c.disagreement;
  const many = props.length > 1;
  const boxRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // شريط الهاتف: اقتراح واحد يُعتمد أو يُرفض مباشرة؛ أكثر من اقتراح يُمرَّر إليها ليختار المحرّر
    const on = (e: Event) => {
      const what = (e as CustomEvent).detail as string;
      if (many) { boxRef.current?.scrollIntoView?.({ block: "center", behavior: "smooth" }); return; }
      if (what === "approve") approve(props[0]); else setRejecting(props[0]);
    };
    addEventListener(APPROVALS_EVT, on);
    return () => removeEventListener(APPROVALS_EVT, on);
  });
  const approve = (p: Proposal) => submit(async () => {
    setMsg(null); setWarning("");
    // القائمة لم تكتمل: تنفتح ويقف المؤشر على أول بند لم يُعلَّم، والتنبيه يزول وحده حين تكتمل
    const gate = await prepublishGate("claim", c.id); if (!gate.ok) { setMsg({ kind: "err", text: gate.message }); return; }
    try {
      const r = await api<{ warning?: string }>(`/api/claims/${c.id}/approve`, { method: "POST", body: { approve: true, verdict_id: p.id, resolve_others: true, note: (why[p.id] ?? "").trim() } });
      setList(null); setDiffer(false);
      const how = withHow[p.id] ? await approveHowwe(c.id, true) : null;
      await onDone();
      const done = many ? `اعتُمد «${p.label}» وسُجّل اسمك ووقته؛ الاقتراحات الأخرى صارت «مستبدَلة» وبقيت في السجل.` : "اعتُمد الحكم وسُجّل اسمك ووقته.";
      setMsg({ kind: how && !how.ok ? "err" : "ok", text: how ? `${done} ${how.text}` : done });
      if (r?.warning) setWarning(r.warning);
    } catch (x) {
      // 409: اقتراحات مختلفة لم تكن ظاهرة (أضافها زميل في الأثناء): تُعرض كلها والقرار لك
      if (prepublishRefused(x, "claim", c.id)) { setMsg({ kind: "err", text: (x as Error).message }); return; }
      if (x instanceof ApiError && x.status === 409) { await onDone(); setDiffer(true); }
      setMsg({ kind: "err", text: (x as Error).message });
    }
  });
  return (
    <div ref={boxRef} className={`approvals${disagree ? " msg warn" : ""}`} style={{ display: "flex", flexDirection: "column", gap: 8 }} aria-label="الأحكام بانتظار الاعتماد" data-disagreement={disagree ? "1" : "0"}>
      {disagree ? <>
        <b role="status">المقترحات مختلفة — القرار لك</b>
        <span>{countAr(props.length, { one: "اقتراح", two: "اقتراحان", few: "اقتراحات", many: "اقتراحًا" })} بانتظار الاعتماد بأحكام مختلفة. اختر الحكم الذي تعتمده؛ تصير البقية «مستبدَلة» ويبقى أثرها في السجل، ويُبلَّغ أصحابها.</span>
      </> : null}
      {/* «قبل النشر» في خطوة الاعتماد نفسها: «راجعتُها كلها» ضغطة واحدة، والبنود تبقى ظاهرة لمن يريدها */}
      <ChecklistToggle cid={c.id} ready={ppReady} onDone={() => setPpKey((k) => k + 1)} />
      <PrepublishPanel key={ppKey} kind="claim" id={c.id} collapsed startClosed title="بنود «قبل النشر»" />
      {props.map((p) => (
        <div key={p.id} className="row" data-proposal={p.id} style={{ alignItems: "flex-start", flexWrap: "wrap" }}>
          <span className="f" style={{ minWidth: 160 }}>
            <b>{labelFull(p)}</b> ({p.evidence_grade}){p.explanation && <> — {p.explanation}</>}
            {(p.created_at || p.note) && <><br /><span className="mu" style={{ fontSize: 12 }}>{p.created_at ? fmt(p.created_at) : ""}{p.note ? ` · ${p.note}` : ""}</span></>}
            {p.blocked ? <><br /><span className="self-approve" role="note" data-self-blocked>{p.blocked}</span></>
              : me && p.author_id === me.id && <><br /><span className="self-approve" role="note">اقتراحك أنت: اعتماده اعتماد ذاتي (انظر «المراجعة الثنائية» أدناه).</span></>}
            {p.no_new_evidence && <><br /><span className="self-approve" role="note">لم يُضف دليل منذ الحكم السابق. لاعتماد التصحيح دونه اكتب السبب:</span>
              <input className="inp" value={why[p.id] ?? ""} onChange={(e) => setWhy({ ...why, [p.id]: e.target.value })} aria-label="سبب اعتماد التصحيح دون دليل جديد" placeholder="يُحفظ مع اسمك" /></>}
            <WillPublish cid={c.id} vid={p.id} open={!many} withHow={!!withHow[p.id]} setWithHow={(v) => setWithHow({ ...withHow, [p.id]: v })} />
          </span>
          <span style={{ display: "flex", gap: 6 }}>
            <button type="button" className="btn sm pri" disabled={busy || !!p.blocked || (!!p.no_new_evidence && (why[p.id] ?? "").trim().length < 5)} onClick={() => approve(p)} aria-label={many ? `اعتماد «${p.label}»` : "اعتماد"}>{many ? "اعتماد هذا" : "اعتماد"}</button>
            <button type="button" className="btn sm" disabled={busy} onClick={() => setRejecting(p)} aria-label={many ? `ارفض الاقتراح «${p.label}» وأعده للكاتب` : "ارفض الاقتراح وأعده للكاتب"}>ارفض الاقتراح وأعده للكاتب</button>
          </span>
        </div>
      ))}
      {warning && <div className="msg warn" role="status" data-warning>{warning}</div>}
      <details className="mu" style={{ fontSize: 13 }} data-four-eyes-help><summary>ما «المراجعة الثنائية»؟</summary>
        حين يفعّلها المدير لا يعتمد كاتب الحكم حكمه بنفسه؛ يعتمده محرّر آخر. وإن كان في البرنامج معتمِد واحد فقط يُسمح له
        باعتماد عمله مع تنبيه يُسجَّل. «ارفض الاقتراح وأعده للكاتب» يعيد الحكم المقترح إلى كاتبه بسببك؛ أما إغلاق الشائعة
        لأنها لا تستحق التحقق فمن «سير العمل».</details>
      {rejecting && <RejectDialog p={rejecting} onCancel={() => setRejecting(null)} onConfirm={(note) => submit(async () => {
        setMsg(null);
        try {
          await api(`/api/claims/${c.id}/approve`, { method: "POST", body: { approve: false, verdict_id: rejecting.id, note } });
          setRejecting(null); await onDone(); setMsg({ kind: "ok", text: "رُفض الحكم المقترح، ووصل السبب إلى من اقترحه." });
        } catch (x) { setMsg({ kind: "err", text: (x as Error).message }); }
      })} busy={busy} />}
    </div>
  );
}

/** تأكيد الرفض بسبب إلزامي: يصل السبب إلى صاحب الاقتراح. */
function RejectDialog({ p, onCancel, onConfirm, busy }: { p: Proposal; onCancel: () => void; onConfirm: (note: string) => unknown; busy: boolean }) {
  const [note, setNote] = useState("");
  const box = useDialog<HTMLFormElement>(onCancel);
  const ok = note.trim().length >= 3;
  return (
    <div role="dialog" aria-modal="true" aria-label="رفض الحكم المقترح"
      style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,.45)", display: "grid", placeItems: "center", zIndex: 90, padding: 16 }} onClick={(e) => { if (e.target === e.currentTarget) onCancel(); }}>
      <form ref={box} className="card" style={{ maxWidth: 460, width: "100%", display: "flex", flexDirection: "column", gap: 10 }}
        onSubmit={(e) => { e.preventDefault(); if (ok) onConfirm(note.trim()); }}>
        <h2>ارفض الاقتراح «{p.label}» وأعده للكاتب؟</h2>
        <label className="fld" htmlFor="reject-reason">سبب الرفض (يصل إلى من اقترحه)
          <textarea id="reject-reason" className="inp" rows={3} style={{ height: "auto", padding: 10 }} required value={note} onChange={(e) => setNote(e.target.value)}
            placeholder="مثال: الدليل لا يكفي للحكم بالفبركة؛ نحتاج تأكيدًا من الجهة الرسمية." /></label>
        {!ok && note.length > 0 && <span className="mu" style={{ fontSize: 12 }}>اكتب سببًا من ثلاثة أحرف على الأقل.</span>}
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn danger" disabled={!ok || busy}>{busy ? "يُرفض…" : "تأكيد الرفض"}</button>
          <button type="button" className="btn" onClick={onCancel}>إلغاء</button>
        </div>
      </form>
    </div>
  );
}

function depthOf(nodes: Node[], n: Node): number {
  let d = 0, cur: Node | undefined = n;
  while (cur?.parent_item_id && d < 8) { cur = nodes.find((x) => x.item_id === cur!.parent_item_id); d++; }
  return d;
}

const KIND_AR: Record<string, string> = { note: "ملاحظة", link: "رابط", check: "نتيجة فحص", official: "بيان رسمي", item: "خبر مرصود", file: "ملف" };

type FieldLoc = { lat: number; lon: number; coarse?: boolean; accuracy_note?: string };
type FieldData = { field?: { flags?: string[]; sealed_ar?: string; location?: FieldLoc | null }; place?: FieldLoc | null };

/** «مصدر الحكم» أو «أصل الشائعة»، يغيّره الصحفي بضغطة (r2 B1). */
function EvidenceRole({ e, cid }: { e: Ev; cid: number }) {
  const [role, setRole] = useState(e.role || "verdict");
  const [err, setErr] = useState("");
  const set = (r: string) => api(`/api/claims/${cid}/evidence/${e.id}`, { method: "PATCH", body: { role: r } }).then(() => { setRole(r); setErr(""); }, (x) => setErr((x as Error).message));
  return (
    <span className="mu" style={{ fontSize: 12 }} data-evidence-role={role}> · {role === "origin" ? "أصل الشائعة (لا يُربط للجمهور)" : "مصدر الحكم"}{" "}
      <button type="button" className="btn sm" onClick={() => set(role === "origin" ? "verdict" : "origin")}>{role === "origin" ? "اجعله مصدرًا للحكم" : "هذا أصل الشائعة"}</button>
      {err && <span className="msg err" role="alert">{err}</span>}</span>
  );
}

function EvidenceRow({ e, cid }: { e: Ev; cid: number }) {
  const lab = useCan()("labs.use");  // رابط المختبر لمن يفتحه وحده (r1 #11)
  const d = (e.data ?? {}) as NonNullable<Ev["data"]> & FieldData;  // اللقطة الميدانية: تنبيهات الوقت والموقع، والموقع التقريبي (K2)
  return (
    <div className="row" data-evidence={e.id}>
      <span className="f"><b dir="auto">{e.title || KIND_AR[e.kind] || e.kind}</b>{e.url && <> · <a href={e.url} target="_blank" rel="noreferrer noopener">الرابط</a></>}
        {d.media_id && lab && <> · <Link to={labPath({ kind: d.media_kind ?? "image", id: d.media_id }, cid)}>افتح في المختبر</Link></>}
        {e.has_file && !d.media_id && e.kind === "file" && <> · <a href={`/api/claims/${cid}/evidence/${e.id}/file`} download>نزّل الملف</a></>}
        {d.gps && <> · <a href={mapUrl(d.gps)} target="_blank" rel="noreferrer noopener">موقع الالتقاط على الخريطة</a></>}
        {d.date_check?.older ? <div className="msg warn" style={{ marginTop: 4, padding: "6px 10px" }}>{d.date_check.text}</div>
          : e.note && <><br /><span className="mu" dir="auto">{e.note}</span></>}
        <EvidenceExtras e={e} />
        {e.url && <EvidenceRole e={e} cid={cid} />}
        {d.field?.flags?.length ? <div className="msg warn" data-field-flags style={{ marginTop: 4, padding: "6px 10px" }}>{d.field.flags.join("؛ ")}</div> : null}
        {d.field?.sealed_ar && <span className="mu"> · {d.field.sealed_ar}</span>}
        {(d.place?.coarse || d.field?.location?.coarse) && <span className="mu"> · {(d.place ?? d.field?.location)?.accuracy_note}</span>}
        {e.sha256 && <Tech><span className="mu" style={{ fontSize: 12 }}>بصمة الملف (تثبت أنه لم يتغيّر): <bdi dir="ltr">{e.sha256.slice(0, 16)}…</bdi></span></Tech>}
        <TranslatePanel kind="evidence" id={e.id} compact /></span>
      {e.grade && <span className={`pill ${e.grade === "قاطع" ? "p-ok" : e.grade === "مؤشر قوي" ? "p-warn" : e.grade === "مؤشر" ? "p-ac" : "p-n"}`}>{e.grade === "مؤشر" ? gradeText(e.grade) : e.grade}</span>}
    </div>
  );
}

type Mode = "file" | "link" | "manual";

/** إضافة دليل من البطاقة نفسها: ملف يُفحص ويُرفق في خطوة، أو رابط يُؤرشف ويُرفق، أو دليل مكتوب. */
function AddEvidence({ cid, canLab, onDone, manual }: { cid: number; canLab: boolean; onDone: () => Promise<unknown>; manual: React.ReactNode }) {
  const [mode, setMode] = useState<Mode>(canLab ? "file" : "link");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [res, setRes] = useState<{ m: Media; a: Attached } | null>(null);
  const [url, setUrl] = useState("");
  const [wb, setWb] = useState(false);
  const [linkGrade, setLinkGrade] = useState("");
  const [linkNote, setLinkNote] = useState("");
  const [linkMsg, setLinkMsg] = useState("");
  const upload = async (files: File[]) => {
    setBusy(true); setErr(""); setRes(null);
    const f = new FormData(); f.append("file", files[0]); f.append("claim_id", String(cid));
    try { const r = await apiForm<Media & { attached: Attached }>("/api/labs/media", f); setRes({ m: r, a: r.attached }); await onDone(); }
    catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  const archive = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(""); setLinkMsg("");
    try {
      const s = await api<{ status: string; error: string; sha256: string }>("/api/snapshots", { method: "POST", body: { url: url.trim(), wayback: wb, claim_id: cid, grade: linkGrade, note: linkNote.trim() } });
      if (s.status === "ok") { setLinkMsg("أُرشفت الصفحة كما هي الآن وأُرفقت دليلًا."); setUrl(""); setLinkNote(""); setLinkGrade(""); await onDone(); }
      else setErr(s.error || "تعذّرت أرشفة الصفحة");
    } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  const modes: [Mode, string][] = [...(canLab ? [["file", "أرفق صورة أو فيديو أو تسجيلًا"] as [Mode, string]] : []), ["link", "أرفق رابطًا"], ["manual", "اكتب دليلًا"]];
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10, marginTop: 6 }}>
      <div className="ev-modes chips" role="tablist" aria-label="طريقة إضافة الدليل">
        {modes.map(([k, l]) => <button key={k} type="button" role="tab" aria-selected={mode === k} className={`chip${mode === k ? " on" : ""}`} onClick={() => { setMode(k); setErr(""); }}>{l}</button>)}
      </div>
      {mode === "file" && (
        <>
          <DropZone accept="image/*,video/*,audio/*" busy={busy} pasteAnywhere limits={MEDIA_LIMITS} sizeCheck="lab" inputLabel="ملف الدليل"
                    title="اسحب الصورة أو الفيديو أو التسجيل إلى هنا" onFiles={upload} />
          <span className="mu" style={{ fontSize: 12 }}>يُفحص الملف في المختبر (هل ظهر من قبل، ومتى وبأي جهاز التُقط، وهل عُدّل) ويُرفق دليلًا بدرجته كما هي. لا يُرسل إلى أي جهة خارجية.</span>
          {res && <AttachResult m={res.m} a={res.a} />}
        </>
      )}
      {mode === "link" && (
        <form onSubmit={archive} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <input className="inp" dir="ltr" placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} aria-label="رابط الصفحة" />
          <label className="fld" htmlFor="ln-note">ما الذي تثبته هذه الصفحة؟
            <input id="ln-note" className="inp" dir="auto" value={linkNote} onChange={(e) => setLinkNote(e.target.value)}
              placeholder="مثال: بيان الوزارة الرسمي ينفي صدور القرار بتاريخه" /></label>
          <label className="fld" htmlFor="ln-grade" style={{ maxWidth: 220 }}>درجة هذا الدليل
            <select id="ln-grade" className="inp" value={linkGrade} onChange={(e) => setLinkGrade(e.target.value)}>
              <option value="">اختر…</option>{GRADES.map((g) => <option key={g}>{g}</option>)}
            </select></label>
          <label className="chk"><input type="checkbox" checked={wb} onChange={(e) => setWb(e.target.checked)} />احفظها في «أرشيف الإنترنت» العام أيضًا (يُرسل الرابط إلى جهة خارجية)</label>
          <button className="btn" disabled={busy || !/^https?:\/\/\S+/.test(url.trim())}>{busy ? "يؤرشف…" : "أرشف الصفحة وأرفقها"}</button>
          <span className="mu" style={{ fontSize: 12 }}>تُحفظ نسخة من الصفحة كما هي الآن مع بصمتها، فتبقى دليلًا ولو حُذفت.</span>
          {linkMsg && <div className="msg ok" role="status">{linkMsg}</div>}
        </form>
      )}
      {mode === "manual" && manual}
      {err && <NetAwareError text={err} onClear={() => setErr("")}
        onRetry={mode === "link" && url.trim() ? () => { void archive({ preventDefault() {} } as React.FormEvent); } : undefined} />}
    </div>
  );
}

function AttachResult({ m, a }: { m: Media; a: Attached }) {
  return (
    <div className="ev-result" role="status" aria-label="نتيجة الفحص">
      <div className="hd">
        {m.kind === "image" && <GraphicGuard sha256={m.sha256} compact><img className="ev-thumb" src={`/api/labs/files/${m.sha256}`} alt="" /></GraphicGuard>}
        <b>{a.already ? "الملف مرفق بهذه الشائعة من قبل." : "فُحص الملف وأُرفق دليلًا."}</b>
        <span className={`pill ${a.grade === "قاطع" ? "p-ok" : a.grade === "مؤشر قوي" ? "p-warn" : a.grade === "مؤشر" ? "p-ac" : "p-n"}`}>{a.grade_text}</span>
      </div>
      {a.summary && <span>{a.summary}</span>}
      {a.date_check && <div className={`msg ${a.date_check.older ? "warn" : ""}`}>{a.date_check.text}</div>}
      <SeenBefore matches={a.seen_before} compact />
      <Tech><span className="mu">{m.reused ? "فُحص الملف نفسه من قبل. " : ""}بصمة الملف: <bdi dir="ltr">{m.sha256.slice(0, 16)}…</bdi></span></Tech>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {a.gps && <a className="btn sm" href={mapUrl(a.gps)} target="_blank" rel="noreferrer noopener">موقع الالتقاط على الخريطة</a>}
        <Link className="btn sm" to={labPath(m)}>التفاصيل في المختبر</Link>
      </div>
    </div>
  );
}

type Run = { id: number; engine: string; status: string; error: string; output: { label?: string; evidence?: string; reasoning?: string } | null };
type Batch = { id: number; status: string; runs: Run[]; comparison: { succeeded?: number; votes?: Record<string, number>; unanimous?: boolean; suggested?: string | null }; confidence?: Est | null };
type Suggestion = { label: string; evidence: string; reasoning: string };

/** اقتراح الحكم داخل البطاقة: كل محرك باقتراحه بكلمات واضحة، والخلاف ظاهر، والقرار للصحفي. */
function EngineSuggest({ cid, onUse }: { cid: number; onUse: (o: Suggestion) => void }) {
  const key = `marsad.claimEngines.${cid}`;
  const [b, setB] = useState<Batch | null>(null);
  const [state, setState] = useState<AssistantState | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const timer = useRef<number | undefined>(undefined);
  const poll = (id: number) => {
    api<Batch>(`/api/engines/batches/${id}`).then((x) => {
      setB(x);
      if (x.status !== "done" && x.status !== "error") timer.current = window.setTimeout(() => poll(id), 1200);
    }).catch(() => { localStorage.removeItem(key); setB(null); });
  };
  useEffect(() => {
    api<Parameters<typeof assistantState>[0]>("/api/engines").then((r) => setState(assistantState(r))).catch(() => setState(null));
    const last = Number(localStorage.getItem(key));
    if (last) poll(last);
    return () => window.clearTimeout(timer.current);
  }, [cid]); // eslint-disable-line react-hooks/exhaustive-deps
  const ask = async () => {
    setBusy(true); setErr("");
    try { const r = await api<{ batch_id: number }>(`/api/claims/${cid}/engines`, { method: "POST", body: {} }); localStorage.setItem(key, String(r.batch_id)); poll(r.batch_id); }
    catch (x) { const m = (x as Error).message; if (m.includes("محرك") || m.includes("غير جاهز")) setState("setup"); else if (m.includes("متوقف")) setState("off"); setErr(m); }
    finally { setBusy(false); }
  };
  if (state === "setup" || state === "off") {
    return (
      <div className="msg warn" role="note"><span className={`pill ${ASSISTANT_PILL[state][0]}`}>{ASSISTANT_PILL[state][1]}</span>{" "}
        {state === "off" ? "المساعد الذكي متوقف الآن" : `المساعد الذكي ${ASSISTANT_SETUP}`}، فلا اقتراحات. الحكم يبقى لك في كل الأحوال.{" "}
        <Link to="/engines">افتح «المساعد الذكي»</Link> (يفعّله المدير).</div>
    );
  }
  const running = !!b && b.status !== "done" && b.status !== "error";
  const ok = (b?.runs ?? []).filter((r) => r.status === "ok" && r.output?.label);
  const labels = Array.from(new Set(ok.map((r) => r.output!.label!)));
  const grades = Array.from(new Set(ok.map((r) => r.output!.evidence!)));
  const differ = labels.length > 1 || grades.length > 1;
  return (
    <div className="eng-panel" aria-label="اقتراحات المساعد الذكي">
      <button className="btn" disabled={busy || running} onClick={ask}>{running ? "المساعد الذكي يعمل…" : b ? "اطلب اقتراحًا جديدًا" : "اقترح حكمًا بالمساعد الذكي"}</button>
      {err && <div className="msg err" role="alert">{err}</div>}
      {b && !running && (
        <>
          {ok.length > 1 && (differ
            ? <div className="msg warn" role="status"><b>اقتراحات المساعد الذكي مختلفة:</b> {ok.map((r) => `${r.engine} يقترح «${r.output!.label}» (${r.output!.evidence})`).join("، و")}. القرار لك.</div>
            : <div className="msg" role="status">اقتراحات المساعد الذكي متفقة على «{labels[0]}» ({grades[0]}). اقتراح لا حكم: القرار لك.</div>)}
          {ok.length === 1 && <div className="msg" role="status">اقتراح واحد من المساعد الذكي، لا حكم. القرار لك.</div>}
          {!ok.length && <div className="msg err" role="status">لم يُعد المساعد الذكي اقتراحًا صالحًا.</div>}
          <Estimate e={b.confidence} open />
          {b.runs.map((r) => (
            <div key={r.id} className="eng-run">
              <div className="hd"><b>{r.engine}</b>
                {r.status === "ok" && r.output?.label ? <span className={`pill ${labelPill(r.output.label)}`}>{r.output.label} · {r.output.evidence}</span>
                  : <span className="pill p-n">{r.status === "limit" ? "بلغ حد الإنفاق" : "تعذّر"}</span>}
              </div>
              {r.status === "ok" && r.output?.reasoning && <span style={{ fontSize: 14 }}>{r.output.reasoning}</span>}
              {r.status !== "ok" && r.error && <span className="mu" style={{ fontSize: 13 }}>{plainError(r.error)}</span>}
              {r.status === "ok" && r.output?.label && (
                <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }}
                        onClick={() => onUse({ label: r.output!.label!, evidence: r.output!.evidence ?? "", reasoning: r.output!.reasoning ?? "" })}>
                  انقل اقتراح {r.engine} إلى النموذج
                </button>
              )}
            </div>
          ))}
        </>
      )}
    </div>
  );
}

/** رسالة العطل دون رموز تقنية (أسعار بالدولار أو أرقام إصدارات). */
const plainError = (s: string) => s.replace(/\(?\s*[\d.,]+\s*\$\s*\)?/g, "").replace(/@[\w.]+/g, "").trim() || "تعذّر الاتصال بالمساعد الذكي";
