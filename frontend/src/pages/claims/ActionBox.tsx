// صندوق العمل الواحد في بطاقة الشائعة (E4): يتغيّر بحالة الشائعة، والباقي مطويّ تحت «المزيد».
//   اقترح الحكم ← بانتظار اعتمادك (ومعه «قبل النشر» و«ما سيُنشر») ← شارك الحكم (الرد الجاهز والبطاقة).
// الاعتماد صار ضغطتين: «راجعتُها كلها» ثم «اعتماد» (كان تسع ضغطات: فتح القائمة وخمس خانات و«أكملتُ القائمة» و«اعتماد»).
import { useState } from "react";
import { api } from "../../api";
import { openPrepublish, PREPUBLISH_STATE, type Check } from "../../components/Prepublish";

export type BoxState = "propose" | "approve" | "waiting" | "share" | "view";

export const BOX_TITLE: Record<BoxState, string> = {
  propose: "اقترح الحكم",
  approve: "بانتظار اعتمادك",
  waiting: "بانتظار الاعتماد",
  share: "شارك الحكم",
  view: "الحكم",
};

/** حالة الصندوق من حالة الشائعة وصلاحيات المستخدم. */
export function boxState(s: { pending: boolean; approved: boolean; correcting: boolean; canApprove: boolean; canPropose: boolean }): BoxState {
  if (s.correcting && s.canPropose) return "propose";
  if (s.pending) return s.canApprove ? "approve" : "waiting";
  if (s.approved) return "share";
  return s.canPropose ? "propose" : "view";
}

/** «المزيد ← النشر» يُفتح من صندوق العمل («بطاقة النتيجة وبقية النشر»). */
export const MORE_EVT = "marsad:claim-more";

/** عدد ضغطات اعتماد حكم واحد (للفحص والتوثيق): قبل الصندوق وبعده. */
export const APPROVE_CLICKS = { before: { desk: 9, card: 8 }, after: { desk: 2, card: 2 } } as const;

/** «راجعتُها كلها»: خانة واحدة تعلّم بنود «قبل النشر» التي تنطبق وتُكملها باسمك (البنود تبقى ظاهرة تحتها). */
export function ChecklistToggle({ cid, ready, onDone }: { cid: number; ready: boolean | null; onDone?: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  if (ready === null) return null;
  const go = async () => {
    setBusy(true); setErr("");
    try {
      const x = await api<Check>(`/api/prepublish/claim/${cid}/review-all`, { method: "POST" });
      dispatchEvent(new CustomEvent(PREPUBLISH_STATE, { detail: { kind: "claim", id: cid, ready: x.ready } }));
      onDone?.();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="ab-check" data-checklist-toggle={ready ? "done" : "todo"}>
      <label className="chk">
        <input type="checkbox" checked={!!ready} disabled={busy || !!ready} onChange={(e) => { if (e.target.checked) void go(); }} data-review-all />
        <span>راجعتُها كلها</span>
      </label>
      <span className="mu" style={{ fontSize: 13 }}>
        {ready ? "اكتملت قائمة «قبل النشر» وسُجّل اسمك." : "قائمة «قبل النشر»: علّمها كلها بضغطة بعد أن تراجعها، أو افتح البنود واحدًا واحدًا."}
        {!ready && <> <button type="button" className="btn sm" onClick={() => openPrepublish("claim", cid)}>افتح البنود</button></>}
      </span>
      {err && <div className="msg err" role="alert">{err}</div>}
    </div>
  );
}
