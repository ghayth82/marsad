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
};

export function DateField({ label, value, onChange, min, max, required, hint }: DateFieldProps) {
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
    <div className="fld date-field">
      <label htmlFor={id}>{label}</label>
      <span className="date-row">
        <input id={id} className="inp" type="text" inputMode="numeric" dir="ltr" placeholder="يوم/شهر/سنة" value={text} required={required}
          autoComplete="off" aria-invalid={bad || undefined} aria-describedby={`${id}-h`}
          onChange={(e) => type(e.target.value)} onBlur={() => { const iso = parseDateAr(text); if (iso) setText(toDmy(iso)); }} />
        <button type="button" className="btn sm date-pick" onClick={open} aria-label={`افتح التقويم: ${label}`} title="افتح التقويم">📅</button>
        <input ref={picker} type="date" className="date-native" tabIndex={-1} aria-hidden="true" aria-label={`${label} (التقويم)`} title={label} value={value} min={min} max={max}
          onChange={(e) => { onChange(e.target.value); setText(toDmy(e.target.value)); setBad(false); }} />
      </span>
      <span id={`${id}-h`} className={bad ? "date-ar err" : "date-ar"}>{bad ? "تاريخ غير صحيح. اكتبه يوم/شهر/سنة مثل 15/12/2026" : hint ?? "يوم/شهر/سنة"}</span>
    </div>
  );
}
