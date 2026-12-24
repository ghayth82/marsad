// منطقة إسقاط الملفات: اسحب وأفلت، أو الصق من الحافظة، أو اختر من الجهاز.
import { useEffect, useRef, useState } from "react";
import "../styles/evidence.css";
import { sizeAr } from "../lib/i18n";
import { withoutShortcut } from "../lib/device";

type Props = {
  accept: string;
  onFiles: (files: File[]) => void;
  title?: string;
  /** حدود الحجم بكلمات واضحة: «الصور حتى 30 ميغابايت، الفيديو حتى 600 ميغابايت» */
  limits?: string;
  multiple?: boolean;
  busy?: boolean;
  /** فحص الحجم قبل الرفع: «lab» للصور والفيديو والصوت، «case» لملفات التحقيق. الأكبر يُرفض هنا برسالة فيها الحد والخطوة التالية. */
  sizeCheck?: "lab" | "case";
  /** يقبل اللصق (Ctrl+V) من أي مكان في الصفحة ما دامت المنطقة ظاهرة */
  pasteAnywhere?: boolean;
  inputLabel?: string;
  chosen?: string;
};

export const MEDIA_LIMITS = "الصور حتى 30 ميغابايت، والفيديو والتسجيلات حتى 600 ميغابايت";

const MB = 1024 * 1024;
/** الحد قبل الرفع، والخطوة التالية بكلمات بسيطة (الخادم يرفض الأكبر بالرسالة نفسها). */
export function tooBig(f: File, target: "lab" | "case"): string {
  if (target === "case") return f.size > 200 * MB ? `الملف ${sizeAr(f.size)}، والحد لملفات التحقيق 200 ميغابايت. قسّمه أو اضغطه ثم ارفعه.` : "";
  const image = f.type.startsWith("image/") || /\.(jpe?g|png|webp|gif|heic)$/i.test(f.name);
  if (image) return f.size > 30 * MB ? `الصورة ${sizeAr(f.size)}، والحد 30 ميغابايت. صغّر الصورة أو خذ لقطة شاشة منها ثم أعد المحاولة.` : "";
  return f.size > 600 * MB ? `الملف ${sizeAr(f.size)}، والحد 600 ميغابايت. قصّ الفيديو أو التسجيل إلى الجزء المهم ثم أعد المحاولة.` : "";
}


function accepts(accept: string, f: File): boolean {
  if (!accept) return true;
  const name = f.name.toLowerCase();
  return accept.split(",").map((x) => x.trim().toLowerCase()).some((a) =>
    a.endsWith("/*") ? f.type.startsWith(a.slice(0, -1)) : a.startsWith(".") ? name.endsWith(a) : f.type === a);
}

export function DropZone({ accept, onFiles, title = "اسحب الملف إلى هنا", limits, multiple = false, busy = false, pasteAnywhere = false,
  inputLabel = "الملف", chosen, sizeCheck }: Props) {
  const [over, setOver] = useState(false);
  const [err, setErr] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const take = (list: FileList | File[] | null | undefined) => {
    const files = Array.from(list ?? []);
    if (!files.length || busy) return;
    const typed = files.filter((f) => accepts(accept, f));
    const big = sizeCheck ? typed.map((f) => tooBig(f, sizeCheck)).filter(Boolean) : [];
    const ok = sizeCheck ? typed.filter((f) => !tooBig(f, sizeCheck)) : typed;
    setErr([typed.length < files.length ? "نوع الملف غير مقبول هنا." : "", ...big].filter(Boolean).join(" "));
    if (ok.length) onFiles(multiple ? ok : ok.slice(0, 1));
  };
  useEffect(() => {
    if (!pasteAnywhere) return;
    const h = (e: ClipboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return; // لصق نص في حقل: ليس لنا
      const files = Array.from(e.clipboardData?.files ?? []);
      if (files.length) { e.preventDefault(); take(files); }
    };
    document.addEventListener("paste", h);
    return () => document.removeEventListener("paste", h);
  });
  return (
    <div className={`dropzone${over ? " over" : ""}${busy ? " busy" : ""}`} tabIndex={0} role="group" aria-label={title} aria-busy={busy}
         onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
         onDrop={(e) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files); }}
         onPaste={(e) => { const f = Array.from(e.clipboardData.files); if (f.length) { e.preventDefault(); take(f); } }}
         onKeyDown={(e) => { if ((e.key === "Enter" || e.key === " ") && e.target === e.currentTarget) { e.preventDefault(); input.current?.click(); } }}
         onClick={(e) => { if (e.target === e.currentTarget) input.current?.click(); }}>
      <span className="dz-title">{busy ? "يجري الفحص…" : title}</span>
      <span className="dz-or">{withoutShortcut(`${multiple ? "أو الصقها" : "أو الصقه"} من الحافظة (Ctrl+V)، أو`)}</span>
      <label className="btn dz-btn" tabIndex={busy ? -1 : 0} role="button"
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); input.current?.click(); } }}>اختر ملفًا من جهازك
        <input ref={input} className="sr" type="file" tabIndex={-1} accept={accept} multiple={multiple} aria-label={inputLabel} disabled={busy}
               onChange={(e) => { take(e.target.files); e.target.value = ""; }} />
      </label>
      {chosen && <span className="mu">{chosen}</span>}
      {limits && <span className="limit">{limits}</span>}
      {err && <span className="msg err" role="alert">{err}</span>}
    </div>
  );
}
