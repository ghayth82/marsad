// الإدخال الذكي: خانة واحدة يُلصق فيها رابط أو نص أو يُسحب إليها ملف. الخادم يقول ما وصل بكلمات بسيطة
// ويقترح الخطوات المسموحة للمستخدم، والواجهة تنفّذ الاختيار عبر المسارات القائمة (المصادر، الادّعاءات، المختبرات، التحقيقات).
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, apiForm } from "../api";
import { countAr, sizeAr, W } from "../lib/i18n";
import { dataChanged } from "../lib/events";
import { type Job, withJob } from "../lib/jobs";
import { tooBig } from "./DropZone";
import "../styles/intake.css";
import { RumorReturn } from "./RumorReturn";
import { SeenBefore, type SeenMatch } from "./SeenBefore";
import { COUNTRIES } from "../lib/countries";
import { DenialNotice, SimilarWarning, firstSimilar, type IntakeCheck, type SimilarRow } from "./IntakeGuard";

/** بصمة SHA-256 لملف كبير يُرسل منه جزء للتعرّف فقط: «شوهدت من قبل» تحتاج بصمة الملف كله. */
async function sha256Hex(f: File): Promise<string> {
  if (!globalThis.crypto?.subtle || f.size > 64 * 1024 * 1024) return "";
  const d = await crypto.subtle.digest("SHA-256", await f.arrayBuffer());
  return Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, "0")).join("");
}

// ---------- حدود النص الملصوق ----------

/** أقصى ما يُعالَج من نص ملصوق في المتصفح؛ ما زاد يُطلب حفظه ملفًا. */
export const TEXT_LIMIT = 200 * 1024;
/** أقصى ما تعرضه المعاينة من النص المنظَّف. */
export const PREVIEW_MAX = 5000;

/** حجم النص بالبايت (UTF-8). */
export function textBytes(t: string): number {
  return t ? new TextEncoder().encode(t).length : 0;
}

/** أول PREVIEW_MAX حرفًا ثم «…»، فلا يثقل عرض نص ضخم الصفحة. */
export function previewText(t: string, max = PREVIEW_MAX): { text: string; cut: boolean } {
  return t.length > max ? { text: t.slice(0, max) + "…", cut: true } : { text: t, cut: false };
}

// ---------- خطأ مفهوم ----------

export class DetailError extends Error {
  constructor(message: string, public status: number, public data: { details?: string; can_force?: boolean; code?: string; url?: string; lookalikes?: { domain: string; why: string }[] } = {}) {
    super(message);
  }
}

/** مثل api() لكنه يحفظ ما يرسله الخادم مع الخطأ: النص التقني و«أضِفه رغم ذلك». */
export async function apiDetail<T = unknown>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, { method: opts.method ?? "GET", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Marsad": "1" },
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body) });
  } catch {
    throw new DetailError("تعذّر الاتصال بالبرنامج. تأكد أنه يعمل ثم حاول ثانية.", 0);
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const d = data?.detail;
    throw new DetailError(typeof d === "string" ? d : res.status >= 500 ? "حدث خطأ داخلي. حاول ثانية، وإن تكرر فأخبر المسؤول." : "تعذّر تنفيذ الطلب.", res.status, data ?? {});
  }
  return data as T;
}

export function ErrorBox({ err, onForce, forceLabel = "أضِفه رغم ذلك" }: { err: unknown; onForce?: () => void; forceLabel?: string }) {
  if (!err) return null;
  const e = err as DetailError;
  return (
    <div className="msg err err-box" role="alert">
      <span>{e.message}</span>
      {e.data?.can_force && onForce && (
        <span><button type="button" className="btn sm" onClick={onForce}>{forceLabel}</button>{" "}
          <span className="mu">يُحفظ دون فحص، ويحاول الرصد قراءته بانتظام.</span></span>
      )}
      {e.data?.details && <details><summary>تفاصيل</summary><pre>{e.data.details}</pre></details>}
    </div>
  );
}

// ---------- معاينة استيراد المصادر ----------

type PreviewRow = { line: number; input: string; outlet: string; url: string; kind: string; kind_label: string; kind_given?: boolean; tags: string[]; country: string; duplicate: string; error: string };
type Preview = { rows: PreviewRow[]; total: number; new: number; duplicates: number; errors: number;
  info: { format?: string; encoding?: string; delimiter?: string; has_header?: boolean; columns?: Record<string, string> } };
export type ImportResult = { added: number; skipped: number; errors: { url: string; line?: number; error: string }[]; results?: { line: number; url: string; status: "added" | "duplicate" | "error"; reason: string }[] };

/** يقرأ الملف أو النص على الخادم ويعرض ما فهمه سطرًا سطرًا، ثم «أضف N مصدرًا». لا يُحفظ شيء قبل الضغط. */
export function SourceImportPreview({ file, text, onDone, onCancel }: { file?: File | null; text?: string; onDone: (r: ImportResult) => void; onCancel?: () => void }) {
  const [p, setP] = useState<Preview | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<ImportResult | null>(null);
  const [progress, setProgress] = useState("");
  // بلد المواقع التي لا عمود «البلد» لها في الملف (يحدد توقيت وقت النشر)؛ ما في الملف يبقى كما هو
  const [country, setCountry] = useState("الأردن");
  useEffect(() => {
    setP(null); setErr(null); setRes(null);
    if (!file && !text?.trim()) return;
    const f = new FormData();
    if (file) f.append("file", file); else f.append("text", text ?? "");
    apiForm<Preview>("/api/sources/import/preview", f).then(setP).catch(setErr);
  }, [file, text]);
  const add = async () => {
    if (!p) return;
    setBusy(true); setErr(null);
    try {
      // النوع يُرسل إن كتبه المستخدم في الملف فقط؛ وإلا يكتشفه البرنامج عند الإضافة (RSS قبل الصفحة)
      const rows = p.rows.filter((r) => !r.error && !r.duplicate).map((r) => ({ line: r.line, outlet: r.outlet, url: r.url, kind: r.kind_given ? r.kind : "", kind_given: !!r.kind_given, tags: r.tags, country: r.country || country }));
      const r = await withJob(await api<ImportResult | Job<ImportResult>>("/api/sources/import?background=1", { method: "POST", body: { rows } }), setProgress);
      setProgress(""); setRes(r); onDone(r); if (r.added) dataChanged();
    } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  if (err) return <ErrorBox err={err} />;
  if (!p) return <span className="mu" role="status">نقرأ القائمة…</span>;
  const cols = Object.entries(p.info.columns ?? {});
  return (
    <div className="smart" aria-label="معاينة الاستيراد">
      <div className="import-info">
        {p.info.format && <span className="pill p-n">{p.info.format}</span>}
        {p.info.encoding && <span className="pill p-n">الترميز: {p.info.encoding}</span>}
        {p.info.delimiter && <span className="pill p-n">الفاصل: {p.info.delimiter}</span>}
        {!p.info.has_header && <span className="pill p-n">بلا سطر عناوين</span>}
      </div>
      {cols.length > 0 && <span className="mu">فهمنا الأعمدة هكذا: {cols.map(([k, v]) => `${k} ← «${v}»`).join("، ")}</span>}
      {p.rows.some((r) => !r.error && !r.duplicate && !r.country) && (
        <label className="fld" style={{ maxWidth: 420 }}>بلد المواقع التي لم يُذكر بلدها في الملف
          <select className="inp" value={country} onChange={(e) => setCountry(e.target.value)} aria-label="البلد الافتراضي للاستيراد">
            {COUNTRIES.map((c) => <option key={c} value={c}>{c}</option>)}
            <option value="دولي">دولي أو غير محدد (يُفترض توقيت عمّان)</option>
          </select>
          <span className="mu" style={{ fontSize: 12.5 }}>البلد يحدد توقيت وقت النشر. ما فيه عمود «البلد» في الملف يبقى كما كُتب.</span>
        </label>
      )}
      <b>في الملف {countAr(p.total, W.source)}. جديدة: {p.new}{p.duplicates ? ` · مكررة: ${p.duplicates}` : ""}{p.errors ? ` · فيها خطأ: ${p.errors}` : ""}.</b>
      <div className="preview-table">
        <table>
          <thead><tr><th>السطر</th><th>الجهة</th><th>الرابط</th><th>النوع</th><th>البلد</th><th>الحالة</th></tr></thead>
          <tbody>{p.rows.map((r) => (
            <tr key={r.line} className={r.error ? "bad" : r.duplicate ? "dup" : ""}>
              <td>{r.line}</td><td>{r.outlet || "—"}</td><td><bdi>{r.url || r.input || "—"}</bdi></td><td>{r.kind_label || "—"}</td><td>{r.country || (!r.error && !r.duplicate ? <span className="mu">{country}</span> : "—")}</td>
              <td>{r.error || r.duplicate || "جديد"}</td>
            </tr>))}
          </tbody>
        </table>
      </div>
      {res ? <ResultList r={res} /> : (
        <div className="dialog-actions" style={{ justifyContent: "flex-start" }}>
          <button type="button" className="btn pri" disabled={!p.new || busy} onClick={add}>
            {busy ? (progress || "تجري الإضافة…") : p.new === 1 ? "أضف المصدر الجديد" : p.new ? `أضف المصادر الجديدة (${p.new})` : "لا مصادر جديدة للإضافة"}</button>
          {onCancel && <button type="button" className="btn" onClick={onCancel}>إلغاء</button>}
        </div>
      )}
    </div>
  );
}

/** التعرّف صالح للتنفيذ فقط إن كان على ما في الصندوق الآن تمامًا، وانتهى، ولم يفشل بعده. */
export function detFresh(hasDet: boolean, detecting: boolean, detFor: string | File | null, current: string | File): boolean {
  return hasDet && !detecting && detFor !== null && detFor === current;
}

export function ResultList({ r }: { r: ImportResult }) {
  const bad = (r.results ?? []).filter((x) => x.status === "error");
  return (
    <div className="smart" role="status">
      <div className={`msg ${r.added ? "ok" : "warn"}`}>
        {r.added ? `أُضيف ${countAr(r.added, W.source)}. يكتشف البرنامج الآن طريقة قراءة كل موقع (خلاصة أخبار أو خريطة الموقع أو صفحته) ويبدأ رصده؛ تظهر حالة كل مصدر في الجدول.` : "لم يُضف أي مصدر."}
        {r.skipped ? ` موجودة من قبل فلم تُكرَّر: ${r.skipped}.` : ""}
        {r.errors.length ? ` لم يُضف منها: ${r.errors.length}، والسبب بجانب كل واحد:` : ""}
      </div>
      {bad.length > 0 && <ul className="smart-results">{bad.map((x, i) => <li key={i}><span className="pill p-bad">لم يُضف</span><bdi>{x.url || `السطر ${x.line}`}</bdi><span>{x.reason}</span></li>)}</ul>}
    </div>
  );
}

// ---------- الإدخال الذكي ----------

type Action = { id: string; label: string; hint: string };
type Parsed = { clean: string; links: string[]; phones: string[]; dates: string[]; whatsapp: { sender: string; time: string | null; messages: number } | null; removed: string[]; first_seen: string | null };
type Detect = { kind: string; label: string; details: string[]; actions: Action[]; hidden: string[]; url?: string; urls?: string[]; text?: string; parsed?: Parsed;
  filename?: string; size?: number; table?: { links: number }; seen_before?: SeenMatch[] };
type Similar = SimilarRow;
type Case = { id: number; title: string; access: string };

const SAMPLE = 6 * 1024 * 1024;
const ROLE_OF: Record<string, string> = { "تابع هذا الموقع": "المحرّر", "أضفها كلها مصادر": "المحرّر", "استورد مصادر": "المحرّر",
  "احفظ الصفحة الآن": "الصحفي", "تحقق من هذا الخبر": "الصحفي", "سجّله شائعة للتحقق": "الصحفي", "أضفه إلى تحقيق": "الصحفي" };

export function SmartInput({ initialText = "", initialFile = null }: { initialText?: string; initialFile?: File | null } = {}) {
  const nav = useNavigate();
  const [text, setText] = useState(initialText);
  const [file, setFile] = useState<File | null>(initialFile);
  const [det, setDet] = useState<Detect | null>(null);
  /** ما تعرّفنا عليه فعلًا (النص أو الملف): إن تغيّر الصندوق بعده فالتعرّف قديم ولا يُنفَّذ عليه شيء. */
  const [detFor, setDetFor] = useState<string | File | null>(null);
  const [detecting, setDetecting] = useState(false);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [force, setForce] = useState<(() => void) | null>(null);
  const [done, setDone] = useState<React.ReactNode>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [panel, setPanel] = useState<"" | "import" | "case" | "similar" | "claim" | "rumor_media">("");
  const [claimText, setClaimText] = useState("");
  const [claimItem, setClaimItem] = useState<number | null>(null);
  const [titleBusy, setTitleBusy] = useState(false);
  const [newCase, setNewCase] = useState("");
  const [pendingClaim, setPendingClaim] = useState<{ text: string; url: string; item: number | null } | null>(null);
  const [similar, setSimilar] = useState<Similar[]>([]);
  const [intake, setIntake] = useState<IntakeCheck | null>(null);
  const [cases, setCases] = useState<Case[] | null>(null);
  const [caseId, setCaseId] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const seq = useRef(0);

  const reset = (keepInput = false) => {
    setErr(null); setForce(null); setDone(null); setResult(null); setPanel(""); setSimilar([]);
    if (!keepInput) { setText(""); setFile(null); setDet(null); }
  };

  // التعرّف: النص بعد توقف الكتابة قليلًا، والملف فور وصوله
  useEffect(() => {
    const n = ++seq.current;
    reset(true);
    if (!file && !text.trim()) { setDet(null); return; }
    if (!file && text.length * 2 > TEXT_LIMIT && textBytes(text) > TEXT_LIMIT) {
      // نص ضخم: لا يُرسل ولا يُعالج في المتصفح فلا تتجمد الصفحة
      setDet(null);
      setErr(new DetailError(`النص طويل جدًا (${sizeAr(textBytes(text))}). الحد ${sizeAr(TEXT_LIMIT)}: الصق الجزء الذي تريد التحقق منه، أو احفظ النص في ملف (TXT أو Word) واسحبه إلى هنا.`, 413));
      return;
    }
    const run = async () => {
      setDetecting(true);
      try {
        let d: Detect;
        if (file) {
          const f = new FormData();
          f.append("file", file.size > SAMPLE ? new File([file.slice(0, 1024 * 1024)], file.name) : file);
          f.append("size", String(file.size));
          if (file.size > SAMPLE && /^(image|video)\//.test(file.type)) f.append("sha256", await sha256Hex(file).catch(() => ""));
          d = await apiForm<Detect>("/api/intake/detect", f);
        } else d = await api<Detect>("/api/intake/detect", { method: "POST", body: { text } });
        if (n === seq.current) { setDet(d); setDetFor(file ?? text); }
      } catch (x) { if (n === seq.current) { setErr(x); setDetFor(null); } } finally { if (n === seq.current) setDetecting(false); }
    };
    const t = setTimeout(run, file ? 0 : 350);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, file]);

  const takeFile = (f: File | undefined | null) => {
    if (!f) return;
    if (f.size === 0) { setErr(new DetailError(`الملف «${f.name}» فارغ (0 بايت)، فلا شيء فيه نتعرّف عليه. تأكد أنه حُفظ كاملًا ثم اختره من جديد.`, 422)); return; }
    setFile(f); setText("");
  };

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label); setErr(null); setForce(null); setDone(null); setResult(null);
    try { await fn(); } catch (x) { setErr(x); } finally { setBusy(""); }
  };

  /** يسجّل الادّعاء. من رابط: الجملة نص الادّعاء، والرابط يُحفظ رابطَ مصدره (أو تُربط المادة المرصودة نفسها). */
  // قبل الحفظ (E2، E3): الشبيهة بصاحبها وحالتها، أو النفي الرسمي؛ لا يُحفظ شيء حتى يختار الصحفي
  const createClaim = async (body: string, skipSimilar = false, src?: { url: string; item: number | null },
    choice: "" | "independent" | "join" = "", denial?: { text: string; body: string }) => {
    if (!skipSimilar) {
      const { row, check } = await firstSimilar(body);
      if (row || check?.denial) {
        setIntake(check); setSimilar(row ? [row] : []); setPendingClaim({ text: body, url: src?.url ?? "", item: src?.item ?? null }); setPanel("similar");
        return;
      }
    }
    const c = await api<{ id: number; joined?: boolean; message?: string }>("/api/claims", { method: "POST", body: {
      text: body, ...(src?.item ? { item_id: src.item } : {}),
      ...(choice ? { on_similar: choice, similar_id: similar[0]?.id, ...(src?.url ? { version_url: src.url } : {}) } : {}),
      ...(denial ? { denial_text: denial.text, denial_body: denial.body } : {}) } });
    if (c.joined) { dataChanged(); nav(`/claims/${c.id}`, { state: { notice: c.message } }); return; }
    if (src?.url && !src.item) {
      await api(`/api/claims/${c.id}/evidence`, { method: "POST", body: { kind: "link", title: "رابط المصدر الذي وردت فيه الشائعة", url: src.url } }).catch(() => {});
    }
    dataChanged();
    nav(`/claims/${c.id}`);
  };

  const askClaim = async (url: string) => {
    setPanel("claim"); setClaimText(""); setClaimItem(null); setTitleBusy(true);
    try {
      const t = await api<{ title: string; item_id: number | null }>(`/api/intake/title?${new URLSearchParams({ url })}`);
      setClaimText((cur) => cur || t.title); setClaimItem(t.item_id);
    } catch { /* يكتب الصحفي الجملة بنفسه */ } finally { setTitleBusy(false); }
  };

  const follow = async (url: string) => {
    try {
      const r = await apiDetail<{ source: { title: string }; also: unknown[] }>("/api/sources", { method: "POST", body: { url } });
      dataChanged();
      setDone(<>أصبح «{r.source.title}» مصدرًا متابعًا، وبدأ رصده الآن. <Link to="/sources">المصادر</Link></>);
    } catch (x) {
      if ((x as DetailError).data?.can_force) setForce(() => () => run("force", async () => {
        const r = await apiDetail<{ source: { title: string } }>("/api/sources/force", { method: "POST", body: { url } });
        dataChanged();
        setDone(<>أُضيف «{r.source.title}» دون فحص. سيحاول الرصد قراءته بانتظام، وتظهر حالته في <Link to="/sources">المصادر</Link>.</>);
      }));
      throw x;
    }
  };

  const toLab = async (lab: "media" | "audio", body: FormData) => {
    const m = await apiForm<{ id: number; kind: string }>("/api/labs/media", body);
    dataChanged();
    nav(m.kind === "audio" || lab === "audio" ? `/audio-lab/${m.id}` : `/media-lab/${m.id}`);
  };

  const fresh = detFresh(!!det, detecting, detFor, file ?? text);
  const act = (a: Action) => {
    if (!det || !fresh) return; // النص تغيّر بعد التعرّف: لا يُحفظ النص القديم
    const url = det.url ?? "";
    switch (a.id) {
      case "follow": return run(a.id, () => follow(url));
      case "claim": return void askClaim(url);
      case "snapshot": return run(a.id, async () => {
        const s = await api<{ id: number; status: string; error?: string; sha256?: string }>("/api/snapshots", { method: "POST", body: { url } });
        if (s.status === "ok") setDone(<>حُفظت نسخة من الصفحة ببصمتها. <Link to="/tools/archive">الأرشيف</Link></>);
        else throw new DetailError("لم نستطع حفظ الصفحة الآن. تأكد من الرابط ومن اتصال الإنترنت، ثم حاول ثانية.", 422, { details: s.error });
      });
      case "add_all": return run(a.id, async () => {
        const r = await withJob(await api<ImportResult | Job<ImportResult>>("/api/sources/import?background=1", { method: "POST", body: { rows: (det.urls ?? []).map((u, i) => ({ url: u, line: i + 1 })) } }),
          (t) => setDone(<span role="status">{t}</span>));
        setDone(null);
        setResult(r);
        if (r.added) dataChanged();
      });
      case "media_lab": case "audio_lab": return run(a.id, async () => {
        const big = tooBig(file as File, "lab");
        if (big) throw new DetailError(big, 413);
        const f = new FormData(); f.append("file", file as File);
        await toLab(a.id === "audio_lab" ? "audio" : "media", f);
      });
      case "media_url": return run(a.id, async () => { const f = new FormData(); f.append("url", url); await toLab("media", f); });
      case "media_fetch": return run(a.id, async () => {
        const m = await api<{ id: number }>("/api/labs/media/fetch", { method: "POST", body: { url } });
        dataChanged(); nav(`/media-lab/${m.id}`);
      });
      case "rumor_media": setPanel("rumor_media"); setClaimText(""); return;
      case "import_sources": setPanel("import"); return;
      case "case": case "case_keep": setPanel("case"); if (!cases) api<Case[]>("/api/cases").then((c) => { const w = c.filter((x) => x.access !== "view"); setCases(w); setCaseId(w[0] ? String(w[0].id) : ""); }).catch(setErr); return;
      case "rumor": return run(a.id, () => createClaim(det.text ?? text));
    }
  };

  /** «سجّلها شائعة وأرفقها»: جملة الادّعاء ← ادّعاء جديد، ثم يُفحص الملف ويُرفق به دليلًا في الخطوة نفسها. */
  const rumorWithMedia = (sentence: string) => run("rumor_media", async () => {
    const big = tooBig(file as File, "lab");
    if (big) throw new DetailError(big, 413);
    const c = await api<{ id: number }>("/api/claims", { method: "POST", body: { text: sentence } });
    const f = new FormData(); f.append("file", file as File); f.append("claim_id", String(c.id));
    await apiForm("/api/labs/media", f);
    dataChanged();
    nav(`/claims/${c.id}`);
  });

  const toCase = (target?: string) => run("case", async () => {
    const big = tooBig(file as File, "case");
    if (big) throw new DetailError(big, 413);
    let cid = target ?? caseId;
    if (!cid) {
      const c = await api<{ id: number }>("/api/cases", { method: "POST", body: { title: newCase.trim() } });
      cid = String(c.id);
    }
    const f = new FormData(); f.append("files", file as File);
    const r = await apiForm<{ added: unknown[]; errors: { error: string }[] }>(`/api/cases/${cid}/documents`, f);
    if (r.errors.length) throw new DetailError(r.errors[0].error, 422);
    dataChanged();
    nav(`/cases/${cid}`);
  });

  const hiddenRoles = Array.from(new Set((det?.hidden ?? []).map((h) => ROLE_OF[h] ?? "المدير")));
  return (
    <section className="card smart" aria-label="الإدخال الذكي">
      <h2>ابدأ بما لديك</h2>
      <div className={`smart-box${over ? " over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault(); setOver(false);
          if (e.dataTransfer.files.length) takeFile(e.dataTransfer.files[0]);
          else { const t = e.dataTransfer.getData("text/uri-list") || e.dataTransfer.getData("text/plain"); if (t) { setFile(null); setText(t); } }
        }}>
        {file ? (
          <div style={{ padding: "14px 16px" }}>
            <span className="smart-file"><span aria-hidden>📎</span><bdi>{file.name}</bdi><span className="mu">{sizeAr(file.size)}</span>
              <button type="button" className="btn sm" onClick={() => reset()} aria-label="إزالة الملف">إزالة</button></span>
          </div>
        ) : (
          <textarea value={text} onChange={(e) => setText(e.target.value)} aria-label="الإدخال الذكي" dir="auto"
            placeholder="الصق رابطًا أو نصًا، أو اسحب ملفًا هنا"
            onPaste={(e) => { if (e.clipboardData.files.length) { e.preventDefault(); takeFile(e.clipboardData.files[0]); } }} />
        )}
        <div className="smart-bar">
          <span className="grow-x">رابط موقع أو قناة، رسالة من واتساب، صورة أو فيديو أو تسجيل صوتي، ملف PDF أو Word أو Excel، أو قائمة روابط.</span>
          {(text || file) && <button type="button" className="btn sm" onClick={() => reset()}>مسح</button>}
          <button type="button" className="btn sm" onClick={() => fileRef.current?.click()}>اختر ملفًا</button>
          <input ref={fileRef} type="file" className="sr" tabIndex={-1} aria-hidden onChange={(e) => { takeFile(e.target.files?.[0]); e.target.value = ""; }} />
        </div>
      </div>

      {detecting && !det && <span className="mu" role="status">نتعرّف على ما أدخلته…</span>}
      {det && !fresh && !err && <span className="mu" role="status">تغيّر ما أدخلته؛ نتعرّف عليه من جديد…</span>}
      {det && det.kind !== "empty" && (
        <div className="smart-found" role="status" aria-live="polite">
          <span className="what">تعرّفنا عليه: <b>{det.label}</b></span>
          {det.kind === "url" && det.url && <bdi className="mu" dir="ltr">{det.url}</bdi>}
          {det.parsed && det.parsed.clean && det.kind === "text" && <>
            <span className="mu">سيُحفظ نص الشائعة هكذا (والأصل محفوظ معه):</span>
            <p className="smart-clean" dir="auto">{previewText(det.parsed.clean).text}</p>
            {previewText(det.parsed.clean).cut && <span className="mu" style={{ fontSize: 12 }}>تُعرض أول {PREVIEW_MAX.toLocaleString("en-US")} حرف فقط؛ النص كاملًا يُحفظ.</span>}
          </>}
          {det.parsed && det.parsed.links.length > 0 && det.kind === "text" && (
            <div className="smart-links"><span className="mu">روابط في الرسالة:</span>
              <ul>{det.parsed.links.slice(0, 8).map((l) => <li key={l}><bdi dir="ltr">{l}</bdi></li>)}</ul>
              <span className="mu" style={{ fontSize: 12 }}>تُحفظ في البطاقة روابطَ للمصدر.</span></div>
          )}
          {det.details.length > 0 && <ul>{det.details.map((d, i) => <li key={i}>{d}</li>)}</ul>}
          {det.kind === "text" && <RumorReturn text={det.parsed?.clean || text} />}
          <SeenBefore matches={det.seen_before} />
          {det.actions.length > 0 ? (
            <div className="smart-actions">
              {det.actions.map((a, i) => (
                <button key={a.id} type="button" className={`btn${i === 0 ? " pri" : ""}`} disabled={!!busy || !fresh} onClick={() => act(a)}>
                  <span>{busy === a.id ? "لحظة…" : a.label}</span><small>{a.hint}</small>
                </button>))}
            </div>
          ) : !det.hidden.length && det.kind !== "blocked" && <span className="mu">لا خطوة متاحة لهذا النوع هنا.</span>}
          {det.hidden.length > 0 && <span className="mu">{det.hidden.map((h) => `«${h}»`).join("، ")}: يقوم بها {hiddenRoles.join(" أو ")}؛ اطلبها منه.</span>}
        </div>
      )}

      {panel === "similar" && pendingClaim && intake?.denial && (
        <DenialNotice d={intake.denial} matches={intake.denial_matches ?? []} busy={!!busy}
          onAddEvidence={(id) => run("rumor", async () => {
            await api(`/api/claims/${id}/denial-evidence`, { method: "POST", body: { text: pendingClaim.text, body: intake.denial!.body } });
            dataChanged(); nav(`/claims/${id}`, { state: { notice: `أُضيف النفي دليلًا «بيان رسمي» للشائعة #${id}؛ لم تُسجَّل شائعة جديدة.` } });
          })}
          onUseCirculating={(circ) => run("rumor", () => createClaim(circ, true, undefined, "", { text: pendingClaim.text, body: intake.denial!.body }))} />
      )}
      {panel === "similar" && pendingClaim && !intake?.denial && similar[0] && (
        <SimilarWarning row={similar[0]} busy={!!busy}
          onJoin={() => run("rumor", () => createClaim(pendingClaim.text, true, pendingClaim, "join"))}
          onIndependent={() => run("rumor", () => createClaim(pendingClaim.text, true, pendingClaim, "independent"))}
          onCancel={() => setPanel("")} />
      )}
      {panel === "claim" && det?.url && (
        <form className="smart-claim" aria-label="جملة الشائعة" onSubmit={(e) => {
          e.preventDefault();
          const t = claimText.trim();
          if (t.length < 10) { setErr(new DetailError("اكتب الادّعاء جملة كاملة (10 أحرف على الأقل)، مثل: «الحكومة ترفع سعر الخبز غدًا».", 422)); return; }
          run("claim", () => createClaim(t, false, { url: det.url ?? "", item: claimItem }));
        }}>
          <label className="fld">ما الادّعاء المراد التحقق منه؟ اكتبه جملة واحدة كما ورد.
            <textarea className="inp" rows={2} value={claimText} onChange={(e) => setClaimText(e.target.value)} dir="auto"
              placeholder={titleBusy ? "نقرأ عنوان الخبر…" : "مثال: الحكومة ترفع سعر الخبز غدًا"} autoFocus /></label>
          <span className="mu">{claimItem ? "الخبر مرصود عندنا؛ ستُربط الشائعة به." : "الرابط يُحفظ في البطاقة رابطًا لمصدر الشائعة."}
            {claimText && !titleBusy ? " اقترحنا عنوان الخبر؛ عدّله ليكون الشائعة نفسها." : ""}</span>
          <div className="smart-actions">
            <button type="submit" className="btn pri" disabled={!!busy || titleBusy}>{busy === "claim" ? "لحظة…" : "سجّل الشائعة"}</button>
            <button type="button" className="btn" onClick={() => setPanel("")}>إلغاء</button>
          </div>
        </form>
      )}
      {panel === "rumor_media" && file && (
        <form className="smart-claim" aria-label="جملة الشائعة" onSubmit={(e) => {
          e.preventDefault();
          const t = claimText.trim();
          if (t.length < 10) { setErr(new DetailError("اكتب الادّعاء جملة كاملة (10 أحرف على الأقل)، مثل: «صورة لانهيار جسر في عمّان أمس».", 422)); return; }
          rumorWithMedia(t);
        }}>
          <label className="fld">ما الذي يُقال عن هذا الملف؟ اكتبه جملة واحدة كما ورد.
            <textarea className="inp" rows={2} value={claimText} onChange={(e) => setClaimText(e.target.value)} dir="auto" placeholder="مثال: صورة لانهيار جسر في عمّان أمس" autoFocus /></label>
          <span className="mu">تُسجَّل الشائعة، ويُفحص الملف في المختبر ويُرفق بها دليلًا بدرجته.</span>
          <div className="smart-actions">
            <button type="submit" className="btn pri" disabled={!!busy}>{busy === "rumor_media" ? "لحظة…" : "سجّل الشائعة وأرفق الملف"}</button>
            <button type="button" className="btn" onClick={() => setPanel("")}>إلغاء</button>
          </div>
        </form>
      )}
      {panel === "import" && file && <SourceImportPreview file={file} onDone={() => {}} onCancel={() => setPanel("")} />}
      {panel === "case" && (
        cases === null ? <span className="mu">نقرأ تحقيقاتك…</span>
          : cases.length ? (
            <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
              <label className="fld" style={{ flex: "1 1 240px" }}>التحقيق
                <select className="inp" value={caseId} onChange={(e) => setCaseId(e.target.value)} aria-label="التحقيق">
                  {cases.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
                </select></label>
              <button type="button" className="btn pri" disabled={!caseId || !!busy} onClick={() => toCase()}>{busy === "case" ? "يُرفع…" : "ارفعه إلى التحقيق"}</button>
            </div>
          ) : (
            <form className="row" style={{ flexWrap: "wrap", gap: 8, alignItems: "end" }} onSubmit={(e) => { e.preventDefault(); if (newCase.trim().length >= 3) toCase(""); }}>
              <span className="mu" style={{ flexBasis: "100%" }}>لا تحقيق عندك بعد. أنشئ واحدًا الآن ويُرفع الملف إليه مباشرة.</span>
              <label className="fld" style={{ flex: "1 1 240px" }}>عنوان التحقيق الجديد
                <input className="inp" value={newCase} onChange={(e) => setNewCase(e.target.value)} placeholder="مثال: عقود صيانة المدارس" /></label>
              <button type="submit" className="btn pri" disabled={newCase.trim().length < 3 || !!busy}>{busy === "case" ? "يُرفع…" : "أنشئ التحقيق وارفع الملف"}</button>
            </form>
          )
      )}
      {result && <ResultList r={result} />}
      {done && <div className="msg ok" role="status">{done}</div>}
      <ErrorBox err={err} onForce={force ?? undefined} />
    </section>
  );
}
