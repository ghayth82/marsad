// لوحتان جنبًا إلى جنب يتغير حجمهما بسحب الفاصل أو بالأسهم، ويُحفظ الحجم لكل لوحة (id) على هذا الجهاز.
// يعمل من اليمين إلى اليسار: اللوحة الأولى على اليمين في الواجهة العربية. نقرتان على الفاصل تعيدان الحجم الافتراضي.
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

const KEY = (id: string) => `marsad.split.${id}`;
const clamp = (x: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, x));

function readSaved(id: string, fallback: number): number {
  try {
    const v = Number(localStorage.getItem(KEY(id)));
    return v > 0 && v < 1 ? v : fallback;
  } catch {
    return fallback;
  }
}

export type SplitPaneProps = {
  /** مفتاح حفظ الحجم */
  id: string;
  /** اللوحة الأولى (على اليمين في العربية) */
  first: ReactNode;
  /** اللوحة الثانية */
  second: ReactNode;
  /** نصيب اللوحة الأولى من العرض (0–1) */
  defaultRatio?: number;
  /** أقل عرض لكل لوحة بالبكسل */
  minFirst?: number;
  minSecond?: number;
  /** اسم الفاصل لقارئ الشاشة */
  label?: string;
  className?: string;
};

export function SplitPane({ id, first, second, defaultRatio = 0.5, minFirst = 320, minSecond = 360, label = "اسحب لتغيير عرض اللوحتين", className }: SplitPaneProps) {
  const box = useRef<HTMLDivElement>(null);
  const [ratio, setRatio] = useState(() => readSaved(id, defaultRatio));
  const [dragging, setDragging] = useState(false);

  const save = useCallback((r: number) => { try { localStorage.setItem(KEY(id), String(r)); } catch { /* التخزين ممنوع: الحجم لهذه الجلسة */ } }, [id]);

  /** المدى المسموح للنسبة بحيث تبقى كل لوحة فوق حدها الأدنى. */
  const range = useCallback((): [number, number] => {
    const w = box.current?.getBoundingClientRect().width ?? 0;
    if (!w) return [0.15, 0.85];
    return [Math.min(minFirst / w, 0.5), Math.max(1 - minSecond / w, 0.5)];
  }, [minFirst, minSecond]);
  const [bounds, setBounds] = useState<[number, number]>([0.15, 0.85]);
  /** يحصر النسبة بحيث تبقى كل لوحة فوق حدها الأدنى. */
  const fit = useCallback((r: number) => {
    const [lo, hi] = range();
    return clamp(r, lo, hi);
  }, [range]);

  useEffect(() => { setRatio((r) => fit(r)); setBounds(range()); }, [fit, range]);
  useEffect(() => {
    const on = () => { setRatio((r) => fit(r)); setBounds(range()); };
    addEventListener("resize", on);
    return () => removeEventListener("resize", on);
  }, [fit]);

  const rtl = () => (box.current ? getComputedStyle(box.current).direction === "rtl" : document.documentElement.dir === "rtl");

  const onPointerDown = (e: React.PointerEvent) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const rect = box.current!.getBoundingClientRect();
    const isRtl = rtl();
    setDragging(true);
    const move = (m: PointerEvent) => {
      const x = isRtl ? rect.right - m.clientX : m.clientX - rect.left;
      setRatio(fit(x / rect.width));
    };
    const up = () => {
      removeEventListener("pointermove", move);
      removeEventListener("pointerup", up);
      setDragging(false);
      setRatio((r) => { save(r); return r; });
    };
    addEventListener("pointermove", move);
    addEventListener("pointerup", up);
  };

  const onKey = (e: React.KeyboardEvent) => {
    const step = e.shiftKey ? 0.1 : 0.03;
    // السهم يحرّك الفاصل في اتجاهه على الشاشة: في العربية اللوحة الأولى يمينًا فيكبرها السهم الأيسر
    const grow = rtl() ? "ArrowLeft" : "ArrowRight";
    const shrink = rtl() ? "ArrowRight" : "ArrowLeft";
    let r: number | null = null;
    if (e.key === grow) r = ratio + step;
    else if (e.key === shrink) r = ratio - step;
    else if (e.key === "Home") r = 0;
    else if (e.key === "End") r = 1;
    else if (e.key === "Enter") r = defaultRatio;
    if (r === null) return;
    e.preventDefault();
    const v = fit(r);
    setRatio(v);
    save(v);
  };

  const reset = () => { const v = fit(defaultRatio); setRatio(v); save(v); };
  const pct = Math.round(ratio * 100);

  return (
    <div ref={box} className={`split${dragging ? " dragging" : ""}${className ? ` ${className}` : ""}`} data-split={id}>
      <div className="split-pane" style={{ flexBasis: `calc(${ratio * 100}% - 5px)` }}>{first}</div>
      <div className="split-grip" role="separator" aria-orientation="vertical" aria-label={label} tabIndex={0}
        aria-valuemin={Math.round(bounds[0] * 100)} aria-valuemax={Math.round(bounds[1] * 100)} aria-valuenow={pct}
        aria-valuetext={`اللوحة الأولى ${pct}٪ من العرض. انقر مرتين لإعادة الحجم`} aria-description="انقر مرتين لإعادة الحجم"
        title={`${label}. انقر مرتين لإعادة الحجم، والأسهم تحرّكه من لوحة المفاتيح.`}
        onPointerDown={onPointerDown} onDoubleClick={reset} onKeyDown={onKey} />
      <div className="split-pane" style={{ flex: "1 1 0" }}>{second}</div>
    </div>
  );
}

/** هل الشاشة أعرض من حد معيّن (ويتابع تغيّر حجم النافذة). */
export function useMinWidth(px: number): boolean {
  const q = `(min-width: ${px}px)`;
  const [on, setOn] = useState(() => typeof window !== "undefined" && !!window.matchMedia?.(q).matches);
  useEffect(() => {
    const mq = window.matchMedia?.(q);
    if (!mq) return;
    const f = () => setOn(mq.matches);
    f();
    mq.addEventListener("change", f);
    return () => mq.removeEventListener("change", f);
  }, [q]);
  return on;
}
