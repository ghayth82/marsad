// قائمة «تصدير» الموحّدة: زر يفتح نافذة صغيرة، يختار فيها المستخدم الصيغة (والفترة والحالة حيث تنفع)، ثم ينزّل الملف برابط عادي.
// الرابط العادي <a download> يعمل في نسخة سطح المكتب وفي المتصفح، والطباعة تُفتح في لسان جديد وتظهر نافذة الطباعة.
import { useEffect, useId, useMemo, useRef, useState } from "react";
import "../styles/export.css";

export type ExportFormat = "xlsx" | "docx" | "print" | "csv" | "text" | "json";

const FMT: Record<ExportFormat, { name: string; hint: string; ext: string }> = {
  xlsx: { name: "Excel", hint: "الأنسب للجداول: فرز وتصفية وحساب", ext: "xlsx" },
  docx: { name: "Word", hint: "للتحرير والإضافة قبل الإرسال", ext: "docx" },
  print: { name: "PDF", hint: "للطباعة والإرسال: تُفتح صفحة الطباعة، فاختر «حفظ PDF»", ext: "pdf" },
  csv: { name: "CSV", hint: "لأنظمة وبرامج أخرى", ext: "csv" },
  text: { name: "نسخ كنص", hint: "لواتساب أو البريد: يُنسخ ملخص قصير", ext: "" },
  json: { name: "JSON", hint: "للمبرمجين والأنظمة", ext: "json" },
};

type DatasetInfo = { title: string; period: boolean; statuses: Record<string, string> };
let allowed: Promise<Record<string, DatasetInfo>> | null = null;
/** ما يحق للمستخدم تصديره، مرة واحدة لكل جلسة صفحة. */
export function exportDatasets(): Promise<Record<string, DatasetInfo>> {
  if (!allowed) {
    allowed = fetch("/api/export/datasets", { credentials: "same-origin", headers: { "X-Marsad": "1" } })
      .then((r) => (r.ok ? r.json() : {}))
      .catch(() => ({}));
  }
  return allowed;
}
/** للاختبارات ولتغيّر المستخدم. */
export function resetExportCache() { allowed = null; }

/** اسم الملف من ترويسة التنزيل (filename* بالعربية أولًا). */
export function fileNameFrom(cd: string | null, fallback: string): string {
  if (!cd) return fallback;
  const star = /filename\*=UTF-8''([^;]+)/i.exec(cd);
  if (star) { try { return decodeURIComponent(star[1].trim()); } catch { /* يُكمل */ } }
  const plain = /filename="?([^";]+)"?/i.exec(cd);
  return plain ? plain[1] : fallback;
}

/** «التقارير ← الاسم» من مسار النسخة المحفوظة نسبةً إلى جذر البيانات. */
export function savedLabel(rel: string | null): { folder: string; name: string; rel: string } | null {
  if (!rel) return null;
  let r = rel;
  try { r = decodeURIComponent(rel); } catch { /* كما هو */ }
  const parts = r.split("/").filter(Boolean);
  if (parts.length < 2) return null;
  return { folder: parts.slice(0, -1).join(" ← "), name: parts[parts.length - 1], rel: r };
}

/** رسالة الخطأ من رد غير ناجح، بالعربية دائمًا (لا يُحفظ نص الخطأ ملفًا). */
export async function exportError(r: Response): Promise<string> {
  if (r.status === 401) return "انتهت الجلسة. سجّل الدخول ثم أعد التصدير.";
  if (r.status === 403) return "لا تملك صلاحية تصدير هذه البيانات. اطلبها من المدير.";
  try {
    const j = await r.clone().json();
    const d = typeof j?.detail === "string" ? j.detail : "";
    if (d && /[\u0600-\u06FF]/.test(d)) return d;
  } catch { /* ليس JSON */ }
  if (r.status === 404) return "لم يُعثر على ما تريد تصديره؛ ربما حُذف. حدّث الصفحة.";
  return "تعذّر تجهيز الملف. أعد المحاولة بعد قليل، وإن تكرر فأخبر المدير.";
}

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** الرابط النهائي: يُبنى من المسار والصيغة والفلاتر، دون القيم الفارغة. */
export function exportUrl(base: string, fmt: ExportFormat, params: Record<string, string | number | undefined | null> = {}): string {
  const u = new URLSearchParams();
  u.set("fmt", fmt);
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && String(v) !== "") u.set(k, String(v));
  return `${base}${base.includes("?") ? "&" : "?"}${u.toString()}`;
}

type Props = {
  /** جدول من /api/export/{dataset}: claims, items, sources, entities, stories, ratings, impact, cases */
  dataset?: string;
  /** أو مسار تصدير مباشر: /api/export/claim/12، /api/export/case/3، /api/reports/... */
  href?: string;
  /** عنوان النافذة؛ الافتراضي عنوان الجدول */
  title?: string;
  formats?: ExportFormat[];
  /** معاملات ثابتة تُضاف إلى الرابط (البحث الحالي مثلًا: { q }) */
  params?: Record<string, string | number | undefined | null>;
  /** الفترة والحالة الابتدائيتان */
  from?: string;
  to?: string;
  status?: string;
  /** نص الزر */
  label?: string;
  small?: boolean;
};

const DEFAULT_TABLE: ExportFormat[] = ["xlsx", "docx", "print", "csv", "text"];
const DEFAULT_DOC: ExportFormat[] = ["docx", "print", "text"];

export function ExportMenu({ dataset, href, title, formats, params, from: from0 = "", to: to0 = "", status: status0 = "", label = "تصدير", small = true }: Props) {
  const [info, setInfo] = useState<DatasetInfo | null | undefined>(dataset ? undefined : null);
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  const fmts = formats ?? (dataset ? DEFAULT_TABLE : DEFAULT_DOC);
  const [fmt, setFmt] = useState<ExportFormat>(fmts[0]);
  const [from, setFrom] = useState(from0);
  const [to, setTo] = useState(to0);
  const [status, setStatus] = useState(status0);
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<{ folder: string; name: string; rel: string } | null>(null);
  const [root, setRoot] = useState("");

  useEffect(() => {
    if (!dataset) return;
    let live = true;
    exportDatasets().then((d) => { if (live) setInfo(d[dataset] ?? null); });
    return () => { live = false; };
  }, [dataset]);

  const base = href ?? `/api/export/${dataset}`;
  const q = useMemo(() => ({
    ...(params ?? {}),
    ...(info?.period ? { from, to } : {}),
    ...(info && Object.keys(info.statuses).length ? { status } : {}),
  }), [params, info, from, to, status]);

  if (dataset && !info) return null; // لا صلاحية تصدير لهذا الجدول، أو لم تُعرف بعد
  const heading = title ?? info?.title ?? "";

  const open = () => { setMsg(null); setCopied(null); setSaved(null); ref.current?.showModal(); };
  const close = () => ref.current?.close();
  const quick = (days: number | null) => {
    if (days === null) { setFrom(""); setTo(""); return; }
    const t = new Date();
    const f = new Date(); f.setDate(t.getDate() - (days - 1));
    setFrom(iso(f)); setTo(iso(t));
  };
  const copy = async () => {
    setMsg(null);
    try {
      const r = await fetch(exportUrl(base, "text", q), { credentials: "same-origin", headers: { "X-Marsad": "1" } });
      if (!r.ok) throw new Error();
      const text = await r.text();
      try { await navigator.clipboard.writeText(text); setMsg({ k: "ok", t: "نُسخ النص. الصقه في واتساب أو البريد." }); setCopied(null); }
      catch { setCopied(text); setMsg({ k: "warn", t: "لم يسمح المتصفح بالنسخ التلقائي. حدّد النص أدناه وانسخه." }); }
    } catch { setMsg({ k: "err", t: "تعذّر تجهيز النص. أعد المحاولة بعد قليل." }); }
  };
  const badRange = !!(from && to && to < from);
  const url = exportUrl(base, fmt, fmt === "print" ? { ...q, auto: 1 } : q);
  /** التنزيل عبر fetch: الرد غير الناجح رسالة عربية لا ملف؛ والناجح يُحفظ باسمه ويُقال أين حُفظت نسخته. */
  const download = async () => {
    if (busy || badRange) return;
    setBusy(true); setMsg(null); setSaved(null);
    try {
      const r = await fetch(url, { credentials: "same-origin", headers: { "X-Marsad": "1" } });
      if (!r.ok) { setMsg({ k: "err", t: await exportError(r) }); return; }
      const blob = await r.blob();
      const name = fileNameFrom(r.headers.get("Content-Disposition"), `marsad.${FMT[fmt].ext}`);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      const s = savedLabel(r.headers.get("X-Marsad-Saved"));
      setSaved(s);
      setMsg({ k: "ok", t: s ? `نُزّل الملف «${name}».` : `نُزّل الملف «${name}» في مجلد التنزيلات.` });
      if (s && !root) fetch("/api/storage/where", { credentials: "same-origin", headers: { "X-Marsad": "1" } })
        .then((x) => (x.ok ? x.json() : null)).then((j) => j?.root && setRoot(j.root)).catch(() => {});
    } catch {
      setMsg({ k: "err", t: "تعذّر الاتصال بالبرنامج. تأكد من الاتصال ثم أعد المحاولة." });
    } finally { setBusy(false); }
  };
  const copyPath = async () => {
    if (!saved) return;
    const sep = root.includes("\\") ? "\\" : "/";
    const full = root ? `${root}${sep}${saved.rel.split("/").join(sep)}` : saved.rel;
    try { await navigator.clipboard.writeText(full); setMsg({ k: "ok", t: "نُسخ مسار الملف." }); }
    catch { setCopied(full); }
  };

  return (
    <>
      <button type="button" className={`btn${small ? " sm" : ""} exp-btn`} onClick={open} aria-haspopup="dialog">
        <span aria-hidden="true">⤓</span>{label}
      </button>
      <dialog ref={ref} className="exp-dlg" aria-labelledby={`${id}-h`} onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
        <div className="exp-in">
          <div className="exp-top">
            <h2 id={`${id}-h`}>تصدير{heading ? `: ${heading}` : ""}</h2>
            <button type="button" className="exp-x" onClick={close} aria-label="إغلاق">×</button>
          </div>
          <fieldset className="exp-fmts">
            <legend>الصيغة</legend>
            {fmts.map((f) => (
              <label key={f} className={`exp-fmt${fmt === f ? " on" : ""}`}>
                <input type="radio" name={`${id}-fmt`} value={f} checked={fmt === f} onChange={() => { setFmt(f); setMsg(null); }} />
                <b>{FMT[f].name}</b><span>{FMT[f].hint}</span>
              </label>
            ))}
          </fieldset>
          {info?.period && (
            <fieldset className="exp-range">
              <legend>الفترة (اختياري)</legend>
              <div className="exp-row">
                <label>من<input className="inp" type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} aria-label="من تاريخ" /></label>
                <label>إلى<input className="inp" type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} aria-label="إلى تاريخ" /></label>
              </div>
              <div className="exp-quick">
                <button type="button" className="btn sm" onClick={() => quick(7)}>آخر 7 أيام</button>
                <button type="button" className="btn sm" onClick={() => quick(30)}>آخر 30 يومًا</button>
                <button type="button" className="btn sm" onClick={() => quick(null)}>الكل</button>
              </div>
              {badRange && <div className="msg err">تاريخ النهاية قبل تاريخ البداية.</div>}
            </fieldset>
          )}
          {info && Object.keys(info.statuses).length > 0 && (
            <label className="fld exp-status">{dataset === "entities" ? "النوع" : dataset === "ratings" ? "نوع الجهة" : "الحالة"}
              <select className="inp" value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="">{dataset === "ratings" ? "المواقع الإخبارية" : "الكل"}</option>
                {Object.entries(info.statuses).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
          )}
          {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
          {saved && (
            <div className="exp-saved" role="status">
              <span>حُفظت نسخة في: <b>{saved.folder}</b> ← <bdi>{saved.name}</bdi></span>
              <span className="exp-saved-act">
                <button type="button" className="btn sm" onClick={copyPath}>انسخ المسار</button>
                <a className="btn sm" href="/me#files">أين ملفاتي؟</a>
              </span>
            </div>
          )}
          {copied !== null && <textarea className="inp exp-copy" readOnly value={copied} aria-label="النص للنسخ" onFocus={(e) => e.currentTarget.select()} />}
          <div className="exp-act">
            {fmt === "text" ? (
              <button type="button" className="btn pri" onClick={copy}>انسخ النص</button>
            ) : fmt === "print" ? (
              <a className={`btn pri${badRange ? " off" : ""}`} href={url} target="_blank" rel="noopener" aria-disabled={badRange}
                 onClick={(e) => { if (badRange) e.preventDefault(); else setMsg({ k: "ok", t: "فُتحت صفحة الطباعة في لسان جديد. اختر «حفظ بتنسيق PDF» لحفظها ملفًا." }); }}>
                افتح للطباعة أو PDF
              </a>
            ) : (
              <a className={`btn pri${badRange || busy ? " off" : ""}`} href={url} download aria-disabled={badRange || busy}
                 onClick={(e) => { e.preventDefault(); download(); }}>
                {busy ? "يُجهَّز الملف…" : `نزّل ملف ${FMT[fmt].name}`}
              </a>
            )}
            <button type="button" className="btn" onClick={close}>إغلاق</button>
          </div>
        </div>
      </dialog>
    </>
  );
}
