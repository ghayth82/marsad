// على الهاتف: شريط صغير ثابت بالخطوة الحالية وفعل واحد («أضف دليلًا» ← «اقترح الحكم» ← «أكمل القائمة» ← «اعتمد»)،
// فلا يضيع الصحفي في بطاقة طولها أربعة آلاف بكسل. الشاشة العريضة لا تعرضه.
import { openPrepublish } from "../../components/Prepublish";
import { STEP_STATE_AR, type Step } from "./Standards";

const go = (sel: string) => {
  const el = document.querySelector<HTMLElement>(sel);
  el?.scrollIntoView?.({ block: "start", behavior: "smooth" });
  el?.querySelector<HTMLElement>("input, select, textarea, button, [tabindex]")?.focus({ preventScroll: true });
};

export function ClaimMiniBar({ list, cid, canApprove }: { list: Step[]; cid: number; canApprove: boolean }) {
  const now = list.find((s) => s.state === "now");
  if (!now) return null;
  const act: [string, () => void] | null =
    now.n === 1 ? ["أضف دليلًا", () => go('section[aria-label="الأدلة"]')]
      : now.n === 2 ? ["اقترح الحكم", () => go('section[aria-label="قرار الصحفي"]')]
        : now.n === 3 ? ["أكمل القائمة", () => openPrepublish("claim", cid)]
          : canApprove ? null : null;  // الاعتماد: شريط المحرّر الموجود يتولاه
  if (!act) return null;
  return (
    <div className="claim-mini" role="region" aria-label="الخطوة الحالية" data-claim-mini>
      <span><b>الخطوة {now.n}: {now.label}</b><span className="sr-only"> — {STEP_STATE_AR[now.state]}</span></span>
      <button type="button" className="btn sm pri" onClick={act[1]}>{act[0]}</button>
    </div>
  );
}
