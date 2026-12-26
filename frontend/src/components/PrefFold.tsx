// قسم يُطوى في «تفضيلاتي» (r2 P3-7): عنوان وسطر يقول ما فيه، ويُفتح بضغطة. يُفتح وحده إن جاء الرابط إلى ما بداخله (#security…).
import { useEffect, useRef, useState, type ReactNode } from "react";

export function PrefFold({ k, title, hint, children, defaultOpen = false, hashes = [] }: {
  k: string; title: string; hint?: string; children: ReactNode; defaultOpen?: boolean; hashes?: string[];
}) {
  const hashOpen = typeof window !== "undefined" && hashes.includes(window.location.hash);
  const [open, setOpen] = useState(defaultOpen || hashOpen);
  const box = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const on = () => { if (hashes.includes(window.location.hash)) setOpen(true); };
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, [hashes.join("|")]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <details ref={box} className="pref-fold" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)} data-pref-fold={k}>
      <summary className="card pref-fold-head"><b>{title}</b>{hint && <span className="mu" style={{ fontSize: 13 }}>{hint}</span>}</summary>
      <div className="pref-fold-body">{children}</div>
    </details>
  );
}
