// حقل تاريخ يُكتب ويُعرض يوم/شهر/سنة دائمًا (لا شهر/يوم كما يعرضه منتقي بعض المتصفحات)،
// وزر التقويم يفتح منتقي المتصفح نفسه للاختيار بالنقر. القيمة الخارجة yyyy-mm-dd أو فارغة.
import { useEffect, useId, useRef, useState } from "react";
import { parseDateAr, toDmy } from "../lib/dates";

export type DateFieldProps = {
  label: string;
  /** القيمة بصيغة yyyy-mm-dd أو فارغة */
  value: string;
  onChange: (v: string) => void;
  min?: string;
  max?: string;
  required?: boolean;
  hint?: string;
  disabled?: boolean;
  /** الاسم لقارئ الشاشة فقط (في صف مرشحات ضيق) */
  hideLabel?: boolean;
  /** دون سطر «يوم/شهر/سنة» تحت الحقل (يظهر الخطأ وحده) */
  compact?: boolean;
  style?: React.CSSProperties;
};

export function DateField({ label, value, onChange, min, max, required, hint, disabled, hideLabel, compact, style }: DateFieldProps) {
  const id = useId();
  const [text, setText] = useState(toDmy(value));
  const [bad, setBad] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  // قيمة جاءت من الخارج (مسح الفلاتر، تحميل) تُكتب في الحقل بالصيغة نفسها
  useEffect(() => { if (parseDateAr(text) !== value) { setText(toDmy(value)); setBad(false); } }, [value]); // eslint-disable-line react-hooks/exhaustive-deps
  const type = (t: string) => {
    setText(t);
    if (!t.trim()) { setBad(false); onChange(""); return; }
    const iso = parseDateAr(t);
    const out = !iso || (min && iso < min) || (max && iso > max);
    setBad(!!out && t.replace(/\D/g, "").length >= 6);
    if (iso && !out) onChange(iso);
  };
  const open = () => {
    const el = picker.current;
    if (!el) return;
    try { el.showPicker(); } catch { el.focus(); el.click(); }
  };
  return (
    <div className="fld date-field" style={style}>
      <label htmlFor={id} className={hideLabel ? "sr-only" : undefined}>{label}</label>
      <span className="date-row">
        <input id={id} className="inp" type="text" inputMode="numeric" dir="ltr" placeholder="يوم/شهر/سنة" value={text} required={required} disabled={disabled}
          autoComplete="off" aria-invalid={bad || undefined} aria-describedby={`${id}-h`}
          onChange={(e) => type(e.target.value)} onBlur={() => { const iso = parseDateAr(text); if (iso) setText(toDmy(iso)); }} />
        <button type="button" className="btn sm date-pick" onClick={open} disabled={disabled} aria-label="افتح التقويم" title="افتح التقويم">📅</button>
        <input ref={picker} type="date" className="date-native" tabIndex={-1} aria-hidden="true" aria-label="منتقي التاريخ" value={value} min={min} max={max}
          onChange={(e) => { onChange(e.target.value); setText(toDmy(e.target.value)); setBad(false); }} />
      </span>
      <span id={`${id}-h`} className={bad ? "date-ar err" : compact ? "sr-only" : "date-ar"}>{bad ? "تاريخ غير صحيح. اكتبه يوم/شهر/سنة مثل 15/12/2026" : hint ?? "يوم/شهر/سنة"}</span>
    </div>
  );
}

/** «س:د» بنظام 24 ساعة: «14:30» أو «2:30» أو «1430». يُعيد HH:MM أو فارغًا. */
export function parseTimeAr(t: string): string {
  const s = (t || "").replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d))).trim();
  const m = s.match(/^(\d{1,2})[:.٫]?(\d{2})?$/);
  if (!m) return "";
  const h = Number(m[1]); const mi = Number(m[2] ?? "0");
  if (h > 23 || mi > 59) return "";
  return `${String(h).padStart(2, "0")}:${String(mi).padStart(2, "0")}`;
}

/** تاريخ يوم/شهر/سنة ووقت س:د (بتوقيت عمّان). القيمة الخارجة yyyy-mm-ddTHH:MM أو فارغة. */
export function DateTimeField({ label, value, onChange, hint }: { label: string; value: string; onChange: (v: string) => void; hint?: string }) {
  const [d, t0] = (value || "").split("T");
  const [time, setTime] = useState((t0 ?? "").slice(0, 5));
  const id = useId();
  const emit = (day: string, tm: string) => onChange(day ? `${day}T${parseTimeAr(tm) || "00:00"}` : "");
  return (
    <div className="fld" style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
      <DateField label={label} value={d ?? ""} onChange={(v) => emit(v, time)} hint={hint} style={{ flex: "1 1 180px" }} />
      <span className="fld" style={{ flex: "0 0 110px" }}>
        <label htmlFor={id}>الساعة (اختياري)</label>
        <input id={id} className="inp" dir="ltr" inputMode="numeric" placeholder="س:د" value={time}
          onChange={(e) => { setTime(e.target.value); if (d) emit(d, e.target.value); }} aria-describedby={`${id}-h`} />
        <span id={`${id}-h`} className="date-ar">بتوقيت عمّان، 24 ساعة</span>
      </span>
    </div>
  );
}
