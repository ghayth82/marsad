// الإدخال الذكي: خانة واحدة يُلصق فيها رابط أو نص أو يُسحب إليها ملف. الخادم يقول ما وصل بكلمات بسيطة
// ويقترح الخطوات المسموحة للمستخدم، والواجهة تنفّذ الاختيار عبر المسارات القائمة (المصادر، الادّعاءات، المختبرات، التحقيقات).
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, apiForm } from "../api";
import { countAr, W } from "../lib/i18n";
import "../styles/intake.css";

// ---------- خطأ مفهوم ----------

export class DetailError extends Error {
  constructor(message: string, public status: number, public data: { details?: string; can_force?: boolean; code?: string; url?: string } = {}) {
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

type PreviewRow = { line: number; input: string; outlet: string; url: string; kind: string; kind_label: string; tags: string[]; country: string; duplicate: string; error: string };
type Preview = { rows: PreviewRow[]; total: number; new: number; duplicates: number; errors: number;
  info: { format?: string; encoding?: string; delimiter?: string; has_header?: boolean; columns?: Record<string, string> } };
export type ImportResult = { added: number; skipped: number; errors: { url: string; line?: number; error: string }[]; results?: { line: number; url: string; status: "added" | "duplicate" | "error"; reason: string }[] };

/** يقرأ الملف أو النص على الخادم ويعرض ما فهمه سطرًا سطرًا، ثم «أضف N مصدرًا». لا يُحفظ شيء قبل الضغط. */
export function SourceImportPreview({ file, text, onDone, onCancel }: { file?: File | null; text?: string; onDone: (r: ImportResult) => void; onCancel?: () => void }) {
  const [p, setP] = useState<Preview | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<ImportResult | null>(null);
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
      const rows = p.rows.filter((r) => !r.error && !r.duplicate).map((r) => ({ line: r.line, outlet: r.outlet, url: r.url, kind: r.kind, tags: r.tags, country: r.country }));
      const r = await api<ImportResult>("/api/sources/import", { method: "POST", body: { rows } });
      setRes(r); onDone(r);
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
      <b>{countAr(p.total, W.source)} في الملف: {p.new} جديد{p.duplicates ? `، ${p.duplicates} مكرر` : ""}{p.errors ? `، ${p.errors} فيه خطأ` : ""}.</b>
      <div className="preview-table">
        <table>
          <thead><tr><th>السطر</th><th>الجهة</th><th>الرابط</th><th>النوع</th><th>الحالة</th></tr></thead>
          <tbody>{p.rows.map((r) => (
            <tr key={r.line} className={r.error ? "bad" : r.duplicate ? "dup" : ""}>
              <td>{r.line}</td><td>{r.outlet || "—"}</td><td><bdi>{r.url || r.input || "—"}</bdi></td><td>{r.kind_label || "—"}</td>
              <td>{r.error || r.duplicate || "جديد"}</td>
            </tr>))}
          </tbody>
        </table>
      </div>
      {res ? <ResultList r={res} /> : (
        <div className="dialog-actions" style={{ justifyContent: "flex-start" }}>
          <button type="button" className="btn pri" disabled={!p.new || busy} onClick={add}>
            {busy ? "تجري الإضافة…" : p.new ? `أضف ${countAr(p.new, W.source)}` : "لا مصادر جديدة للإضافة"}</button>
          {onCancel && <button type="button" className="btn" onClick={onCancel}>إلغاء</button>}
        </div>
      )}
    </div>
  );
}

export function ResultList({ r }: { r: ImportResult }) {
  const bad = (r.results ?? []).filter((x) => x.status === "error");
  return (
    <div className="smart" role="status">
      <div className={`msg ${r.added ? "ok" : "warn"}`}>
        {r.added ? `أُضيف ${countAr(r.added, W.source)}، ويبدأ رصدها في الدورة التالية.` : "لم يُضف أي مصدر."}
        {r.skipped ? ` ${countAr(r.skipped, W.source)} موجودة من قبل فلم تُكرَّر.` : ""}
        {r.errors.length ? ` ${r.errors.length} لم يُضف، والسبب بجانب كل واحد:` : ""}
      </div>
      {bad.length > 0 && <ul className="smart-results">{bad.map((x, i) => <li key={i}><span className="pill p-bad">لم يُضف</span><bdi>{x.url || `السطر ${x.line}`}</bdi><span>{x.reason}</span></li>)}</ul>}
    </div>
  );
}

// ---------- الإدخال الذكي ----------

type Action = { id: string; label: string; hint: string };
type Parsed = { clean: string; links: string[]; phones: string[]; dates: string[]; whatsapp: { sender: string; time: string | null; messages: number } | null; removed: string[]; first_seen: string | null };
type Detect = { kind: string; label: string; details: string[]; actions: Action[]; hidden: string[]; url?: string; urls?: string[]; text?: string; parsed?: Parsed;
  filename?: string; size?: number; table?: { links: number } };
type Similar = { id: number; text: string; score: number; verdict: string | null; link: string };
type Case = { id: number; title: string; access: string };

const SAMPLE = 6 * 1024 * 1024;
const sizeAr = (n: number) => n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} ك.ب` : `${(n / 1024 / 1024).toFixed(1)} م.ب`;
const ROLE_OF: Record<string, string> = { "تابع هذا الموقع": "المحرّر", "أضفها كلها مصادر": "المحرّر", "استورد مصادر": "المحرّر",
  "احفظ الصفحة الآن": "الصحفي", "تحقق من هذا الخبر": "الصحفي", "سجّله شائعة للتحقق": "الصحفي", "أضفه إلى تحقيق": "الصحفي" };

export function SmartInput() {
  const nav = useNavigate();
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [det, setDet] = useState<Detect | null>(null);
  const [detecting, setDetecting] = useState(false);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [force, setForce] = useState<(() => void) | null>(null);
  const [done, setDone] = useState<React.ReactNode>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [panel, setPanel] = useState<"" | "import" | "case" | "similar">("");
  const [similar, setSimilar] = useState<Similar[]>([]);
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
    const run = async () => {
      setDetecting(true);
      try {
        let d: Detect;
        if (file) {
          const f = new FormData();
          f.append("file", file.size > SAMPLE ? new File([file.slice(0, 1024 * 1024)], file.name) : file);
          f.append("size", String(file.size));
          d = await apiForm<Detect>("/api/intake/detect", f);
        } else d = await api<Detect>("/api/intake/detect", { method: "POST", body: { text } });
        if (n === seq.current) setDet(d);
      } catch (x) { if (n === seq.current) setErr(x); } finally { if (n === seq.current) setDetecting(false); }
    };
    const t = setTimeout(run, file ? 0 : 350);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, file]);

  const takeFile = (f: File | undefined | null) => { if (f) { setFile(f); setText(""); } };

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label); setErr(null); setForce(null); setDone(null); setResult(null);
    try { await fn(); } catch (x) { setErr(x); } finally { setBusy(""); }
  };

  const createClaim = async (body: string, skipSimilar = false) => {
    if (!skipSimilar) {
      const s = await api<{ similar: Similar[] }>(`/api/claims/similar?${new URLSearchParams({ text: body })}`);
      if (s.similar.length) { setSimilar(s.similar); setPanel("similar"); return; }
    }
    const c = await api<{ id: number }>("/api/claims", { method: "POST", body: { text: body } });
    nav(`/claims/${c.id}`);
  };

  const follow = async (url: string) => {
    try {
      const r = await apiDetail<{ source: { title: string }; also: unknown[] }>("/api/sources", { method: "POST", body: { url } });
      setDone(<>أصبح «{r.source.title}» مصدرًا متابعًا، وبدأ رصده الآن. <Link to="/sources">المصادر</Link></>);
    } catch (x) {
      if ((x as DetailError).data?.can_force) setForce(() => () => run("force", async () => {
        const r = await apiDetail<{ source: { title: string } }>("/api/sources/force", { method: "POST", body: { url } });
        setDone(<>أُضيف «{r.source.title}» دون فحص. سيحاول الرصد قراءته بانتظام، وتظهر حالته في <Link to="/sources">المصادر</Link>.</>);
      }));
      throw x;
    }
  };

  const toLab = async (lab: "media" | "audio", body: FormData) => {
    const m = await apiForm<{ id: number; kind: string }>("/api/labs/media", body);
    nav(m.kind === "audio" || lab === "audio" ? `/audio-lab/${m.id}` : `/media-lab/${m.id}`);
  };

  const act = (a: Action) => {
    if (!det) return;
    const url = det.url ?? "";
    switch (a.id) {
      case "follow": return run(a.id, () => follow(url));
      case "claim": return run(a.id, () => createClaim(url, true));
      case "snapshot": return run(a.id, async () => {
        const s = await api<{ id: number; status: string; error?: string; sha256?: string }>("/api/snapshots", { method: "POST", body: { url } });
        if (s.status === "ok") setDone(<>حُفظت نسخة من الصفحة ببصمتها. <Link to="/tools/archive">الأرشيف</Link></>);
        else throw new DetailError("لم نستطع حفظ الصفحة الآن. تأكد من الرابط ومن اتصال الإنترنت، ثم حاول ثانية.", 422, { details: s.error });
      });
      case "add_all": return run(a.id, async () => {
        const r = await api<ImportResult>("/api/sources/import", { method: "POST", body: { rows: (det.urls ?? []).map((u, i) => ({ url: u, line: i + 1 })) } });
        setResult(r);
      });
      case "media_lab": case "audio_lab": return run(a.id, async () => {
        const f = new FormData(); f.append("file", file as File);
        await toLab(a.id === "audio_lab" ? "audio" : "media", f);
      });
      case "media_url": return run(a.id, async () => { const f = new FormData(); f.append("url", url); await toLab("media", f); });
      case "import_sources": setPanel("import"); return;
      case "case": setPanel("case"); if (!cases) api<Case[]>("/api/cases").then((c) => { const w = c.filter((x) => x.access !== "view"); setCases(w); setCaseId(w[0] ? String(w[0].id) : ""); }).catch(setErr); return;
      case "rumor": return run(a.id, () => createClaim(det.text ?? text));
    }
  };

  const toCase = () => run("case", async () => {
    const f = new FormData(); f.append("files", file as File);
    const r = await apiForm<{ added: unknown[]; errors: { error: string }[] }>(`/api/cases/${caseId}/documents`, f);
    if (r.errors.length) throw new DetailError(r.errors[0].error, 422);
    nav(`/cases/${caseId}`);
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
      {det && det.kind !== "empty" && (
        <div className="smart-found" role="status" aria-live="polite">
          <span className="what">تعرّفنا عليه: <b>{det.label}</b></span>
          {det.kind === "url" && det.url && <bdi className="mu" dir="ltr">{det.url}</bdi>}
          {det.parsed && det.parsed.clean && det.kind === "text" && <>
            <span className="mu">سيُحفظ نص الادّعاء هكذا (والأصل محفوظ معه):</span>
            <p className="smart-clean">{det.parsed.clean}</p>
          </>}
          {det.details.length > 0 && <ul>{det.details.map((d, i) => <li key={i}>{d}</li>)}</ul>}
          {det.actions.length > 0 ? (
            <div className="smart-actions">
              {det.actions.map((a, i) => (
                <button key={a.id} type="button" className={`btn${i === 0 ? " pri" : ""}`} disabled={!!busy} onClick={() => act(a)}>
                  <span>{busy === a.id ? "لحظة…" : a.label}</span><small>{a.hint}</small>
                </button>))}
            </div>
          ) : !det.hidden.length && <span className="mu">لا خطوة متاحة لهذا النوع هنا.</span>}
          {det.hidden.length > 0 && <span className="mu">{det.hidden.map((h) => `«${h}»`).join("، ")}: يقوم بها {hiddenRoles.join(" أو ")}؛ اطلبها منه.</span>}
        </div>
      )}

      {panel === "similar" && (
        <div className="msg warn similar-warn" role="alert">
          <b>ادّعاء مشابه موجود: «{similar[0]?.text}»{similar[0]?.verdict ? ` (الحكم: ${similar[0].verdict})` : ""}</b>
          <div className="smart-actions">
            <Link className="btn pri" to={similar[0]?.link ?? "/rumors"}>افتحه</Link>
            <button type="button" className="btn" disabled={!!busy} onClick={() => run("rumor", () => createClaim(det?.text ?? text, true))}>سجّله رغم ذلك</button>
          </div>
          {similar.length > 1 && <span className="mu">وغيره: {similar.slice(1).map((s) => <Link key={s.id} to={s.link} style={{ marginInlineEnd: 8 }}>{s.text.slice(0, 60)}</Link>)}</span>}
        </div>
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
              <button type="button" className="btn pri" disabled={!caseId || !!busy} onClick={toCase}>{busy === "case" ? "يُرفع…" : "ارفعه إلى التحقيق"}</button>
            </div>
          ) : <span className="msg warn">لا تحقيقات تستطيع الإضافة إليها. <Link to="/cases">أنشئ تحقيقًا</Link> ثم عد إلى هنا.</span>
      )}
      {result && <ResultList r={result} />}
      {done && <div className="msg ok" role="status">{done}</div>}
      <ErrorBox err={err} onForce={force ?? undefined} />
    </section>
  );
}
