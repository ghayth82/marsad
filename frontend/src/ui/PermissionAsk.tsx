// بطاقة «المساعد يطلب»: حين تقول قواعد «اسمح / اسأل / امنع» «اسأل»، يرد الخادم بطلب إذن (409 permission_request)،
// فتظهر هذه البطاقة بثلاثة أجوبة: «مرة واحدة» / «دائمًا لهذا» (قاعدة شخصية تظهر في «تفضيلاتي») / «ارفض».
// الجواب يُرسل إلى الخادم ويُسجَّل، ثم يعيد api() الطلب نفسه مرة واحدة إن وافق الصحفي.
import { useEffect, useState } from "react";
import { useDialog } from "./useDialog";

export type PermissionRequest = {
  action: string; action_name: string; resource: string; resource_label: string; hint: string; message: string;
  can_always: boolean; agent: string; context: Record<string, string | number>;
};
export type PermissionReply = "once" | "always" | "reject";
type Pending = { req: PermissionRequest; resolve: (v: PermissionReply | null) => void };

let show: ((p: Pending) => void) | null = null;
let send: ((req: PermissionRequest, reply: PermissionReply) => Promise<void>) | null = null;

/** يُستدعى من api(): يعرض البطاقة ويعيد الجواب بعد حفظه في الخادم. دون مضيف (اختبارات، صفحات عامة): null فلا يُعاد الطلب. */
export function askPermission(req: PermissionRequest): Promise<PermissionReply | null> {
  return new Promise((resolve) => { if (show) show({ req, resolve }); else resolve(null); });
}

/** sender: يرسل الجواب إلى الخادم (يُمرَّر من api.ts تجنّبًا لاستيراد دائري). */
export function setPermissionSender(fn: (req: PermissionRequest, reply: PermissionReply) => Promise<void>) { send = fn; }

/** يوضع مرة واحدة في هيكل الصفحة. */
export function PermissionHost() {
  const [cur, setCur] = useState<Pending | null>(null);
  useEffect(() => {
    show = (p) => setCur((c) => { if (c) { p.resolve(null); return c; } return p; });
    return () => { show = null; };
  }, []);
  if (!cur) return null;
  return <PermissionCard key={cur.req.action + cur.req.resource} p={cur} onDone={() => setCur(null)} />;
}

function PermissionCard({ p, onDone }: { p: Pending; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const answer = async (reply: PermissionReply) => {
    setBusy(true); setErr("");
    try {
      if (send) await send(p.req, reply);
      p.resolve(reply); onDone();
    } catch (x) { setErr((x as Error).message); setBusy(false); }
  };
  const ref = useDialog<HTMLDivElement>(() => { if (!busy) answer("reject"); });
  const r = p.req;
  return (
    <div className="cf-back">
      <div ref={ref} className="cf-box" role="alertdialog" aria-modal="true" aria-labelledby="pa-t" aria-describedby="pa-m" dir="rtl" data-permission-ask>
        <h2 id="pa-t">{r.agent ? `الوكيل «${r.agent}» يطلب إذنك` : "المساعد الذكي يطلب إذنك"}</h2>
        <p id="pa-m" style={{ margin: "4px 0" }}><b>{r.action_name}</b>: «{r.resource_label}»</p>
        {typeof r.context?.url === "string" && r.context.url && (
          // الرابط كاملًا وطريقة فتحه (r3 #5): لا اسم الموقع وحده، فيرى الصحفي ما سيُرسل فعلًا
          <div data-pa-url style={{ margin: "4px 0" }}>
            <span className="mu" style={{ fontSize: 13 }}>الرابط كاملًا{r.context.via ? ` (تحويل من «${r.context.via}»)` : ""}:</span>
            <code dir="ltr" style={{ display: "block", overflowWrap: "anywhere", fontSize: 12, padding: "4px 6px", background: "var(--bg2, #f4f4f4)", borderRadius: 4 }}>{r.context.url}</code>
            {r.context.mode_ar && <span className="mu" style={{ fontSize: 13 }}>الطريقة: {r.context.mode_ar}</span>}
          </div>
        )}
        {typeof r.context?.warning === "string" && r.context.warning && <p className="msg warn" role="note" data-pa-warning style={{ margin: "4px 0" }}>{r.context.warning}</p>}
        {r.hint && <p className="mu" style={{ fontSize: 13, margin: 0 }}>{r.hint}</p>}
        <p className="mu" style={{ fontSize: 13 }}>
          {r.can_always ? "«دائمًا لهذا» يحفظ قاعدة لك وحدك تراها وتحذفها من «تفضيلاتي ← ما سمحت به للمساعد». " : "هذه القاعدة يقفلها المدير أو تخص إضافة دليل: الموافقة مرة واحدة فقط. "}
          كل جواب يُسجَّل في سجل العمليات.
        </p>
        {err && <p className="msg err" role="alert">{err}</p>}
        <div className="cf-acts">
          <button type="button" className="btn" autoFocus disabled={busy} onClick={() => answer("reject")} data-pa-reject>ارفض</button>
          {r.can_always && <button type="button" className="btn" disabled={busy} onClick={() => answer("always")} data-pa-always>دائمًا لهذا</button>}
          <button type="button" className="btn pri" disabled={busy} onClick={() => answer("once")} data-pa-once>مرة واحدة</button>
        </div>
      </div>
    </div>
  );
}
