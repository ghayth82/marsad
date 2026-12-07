// حقل تاريخ: منتقي المتصفح نفسه، والتاريخ المختار مكتوبًا بجانبه يوم/شهر/سنة،
// لأن بعض المتصفحات تعرض الحقل بترتيب شهر/يوم/سنة فيلتبس على المستخدم.
import { useId } from "react";
import { fmtDateAr } from "../lib/i18n";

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
  const shown = value ? fmtDateAr(new Date(`${value}T00:00:00`)) : "";
  return (
    <label className="fld date-field" htmlFor={id}>
      <span>{label}</span>
      <span className="date-row">
        <input id={id} className="inp" type="date" value={value} min={min} max={max} required={required}
          onChange={(e) => onChange(e.target.value)} aria-describedby={`${id}-ar`} />
        <span id={`${id}-ar`} className="date-ar" aria-live="polite">{shown ? `(${shown})` : hint ?? "يوم/شهر/سنة"}</span>
      </span>
    </label>
  );
}
