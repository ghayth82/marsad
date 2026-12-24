// نافذة تأكيد من البرنامج نفسه بدل نافذة المتصفح: عربية، بخط الواجهة وحجمه المختار، أزرارها باسم الفعل،
// والتركيز على الخيار الآمن («تراجع») أولًا. تُستدعى من أي مكان: await askConfirm({...}).
import { useEffect, useState } from "react";
import { useDialog } from "./useDialog";

export type ConfirmOpts = {
  title?: string;
  message: string;
  /** نص زر التنفيذ: «احذف»، «أعد التعيين»، «أوقف»… */
  ok: string;
  cancel?: string;
  danger?: boolean;
  /** كلمة يكتبها المستخدم قبل التنفيذ (لما لا يُتراجع عنه) */
  typeToConfirm?: string;
};
type Pending = ConfirmOpts & { resolve: (v: boolean) => void };

let show: ((p: Pending) => void) | null = null;
const queue: Pending[] = [];

/** يفتح النافذة ويعيد true إن اختار المستخدم التنفيذ. دون مضيف (اختبارات): يعيد false دائمًا، فلا يُنفَّذ شيء خطأً. */
export function askConfirm(o: ConfirmOpts): Promise<boolean> {
  return new Promise((resolve) => {
    const p = { ...o, resolve };
    if (show) show(p); else { queue.push(p); if (queue.length > 20) queue.shift()?.resolve(false); }
  });
}

/** يوضع مرة واحدة في هيكل الصفحة. */
export function ConfirmHost() {
  const [cur, setCur] = useState<Pending | null>(null);
  useEffect(() => {
    show = (p) => setCur((c) => { if (c) { queue.push(p); return c; } return p; });
    if (queue.length) setCur(queue.shift() ?? null);
    return () => { show = null; };
  }, []);
  if (!cur) return null;
  const done = (v: boolean) => { cur.resolve(v); setCur(queue.shift() ?? null); };
  return <ConfirmBox key={cur.message + cur.ok} o={cur} onDone={done} />;
}

function ConfirmBox({ o, onDone }: { o: ConfirmOpts; onDone: (v: boolean) => void }) {
  const ref = useDialog<HTMLDivElement>(() => onDone(false));
  const [typed, setTyped] = useState("");
  const blocked = !!o.typeToConfirm && typed.trim() !== o.typeToConfirm;
  return (
    <div className="cf-back" onClick={(e) => { if (e.target === e.currentTarget) onDone(false); }}>
      <div ref={ref} className="cf-box" role="alertdialog" aria-modal="true" aria-labelledby="cf-t" aria-describedby="cf-m" dir="rtl" data-confirm>
        <h2 id="cf-t">{o.title ?? "تأكيد"}</h2>
        <p id="cf-m">{o.message}</p>
        {o.typeToConfirm && <label className="fld">اكتب «{o.typeToConfirm}» للتأكيد
          <input className="inp" value={typed} onChange={(e) => setTyped(e.target.value)} aria-label={`اكتب ${o.typeToConfirm} للتأكيد`} /></label>}
        <div className="cf-acts">
          {/* الخيار الآمن أولًا ويأخذ التركيز */}
          <button type="button" className="btn" autoFocus onClick={() => onDone(false)} data-cf-cancel>{o.cancel ?? "تراجع"}</button>
          <button type="button" className={`btn ${o.danger ? "danger" : "pri"}`} disabled={blocked} onClick={() => onDone(true)} data-cf-ok>{o.ok}</button>
        </div>
      </div>
    </div>
  );
}
