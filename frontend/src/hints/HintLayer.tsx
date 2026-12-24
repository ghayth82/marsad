// طبقة التلميحات: فقاعة تشرح وظيفة العنصر عند الوقوف عليه أو التركيز عليه أو لمسه.
// تعمل على كل الشاشات من قاموس واحد (hints/data.ts) دون تعديل كل صفحة، وتُطفأ وتُشغَّل من زر «التلميحات».
import { useEffect, useRef, useState } from "react";
import { GLOSSARY, HINT_PREFIX, HINTS, WHY_DISABLED, WHY_GENERIC } from "./data";

const SELECTOR = "button, a.btn, .tabs a, nav.nav a, .subtabs a, h2, h3, label.fld, label.chk, .pill, th, dt, summary > b, .seg button, [data-hint], .term";
// علامة ⓘ تظهر فقط بجانب عنوان أو حقل كُتب له شرح صريح (data-hint)، لا بجانب كل عنوان
const MARKED = "h2[data-hint], h3[data-hint], label.fld[data-hint]";
const TIP_H = 96; // ارتفاع تقريبي للفقاعة: لا تُرسم فوق العنصر إن كانت ستغطي الشريط العلوي أو التبويبات

/** النص الظاهر للعنصر نفسه (دون نص الحقول والعناصر التي بداخله). */
function ownText(el: Element): string {
  let t = "";
  el.childNodes.forEach((n) => { if (n.nodeType === Node.TEXT_NODE) t += n.textContent; });
  t = t.replace(/\s+/g, " ").trim();
  if (!t && el.children.length <= 2 && !el.querySelector("input,select,textarea")) t = (el.textContent ?? "").replace(/\s+/g, " ").trim();
  return t.replace(/[:：]$/, "").trim();
}

export function hintFor(el: Element): string {
  const explicit = el.getAttribute("data-hint");
  if (explicit) return explicit;
  if (el.classList.contains("term")) return GLOSSARY[el.getAttribute("data-term") ?? ownText(el)] ?? "";
  const t = ownText(el);
  if (!t || t.length > 70) return "";
  if (el instanceof HTMLButtonElement && el.disabled) return el.getAttribute("data-why") ?? WHY_DISABLED[t] ?? WHY_GENERIC;
  if (HINTS[t]) return HINTS[t];
  const p = HINT_PREFIX.find(([k]) => t.startsWith(k));
  return p ? p[1] : "";
}

/** «العربية الميسّرة»: التلميح جملته الأولى فقط. */
export function shortHint(text: string): string {
  const m = text.match(/^.*?[.؟!:](?=\s|$)/);
  return m && m[0].length >= 12 ? m[0].replace(/:$/, ".") : text;
}
const easyOn = () => !!document.querySelector('.app[data-easy="1"]');

type Tip = { text: string; x: number; y: number; below: boolean };

export function HintLayer({ on }: { on: boolean }) {
  const [tip, setTip] = useState<Tip | null>(null);
  const cur = useRef<Element | null>(null);

  // علامة ⓘ بجانب العناوين والحقول التي لها تلميح
  useEffect(() => {
    if (!on) { document.querySelectorAll("[data-h]").forEach((e) => e.removeAttribute("data-h")); setTip(null); return; }
    let timer = 0;
    const mark = () => {
      document.querySelectorAll("[data-h]").forEach((e) => { if (!e.matches(MARKED)) e.removeAttribute("data-h"); });
      document.querySelectorAll(MARKED).forEach((e) => { if (!e.hasAttribute("data-h")) e.setAttribute("data-h", ""); });
    };
    const obs = new MutationObserver(() => { clearTimeout(timer); timer = window.setTimeout(mark, 150); });
    obs.observe(document.body, { childList: true, subtree: true, characterData: true });
    mark();
    return () => { obs.disconnect(); clearTimeout(timer); };
  }, [on]);

  useEffect(() => {
    if (!on) return;
    const show = (target: EventTarget | null) => {
      const el = target instanceof Element ? target.closest(SELECTOR) : null;
      if (!el || el === cur.current) { if (!el) hide(); return; }
      const full = hintFor(el);
      if (!full) { hide(); return; }
      const text = easyOn() ? shortHint(full) : full;
      cur.current = el;
      const r = el.getBoundingClientRect();
      // فوق العنصر عادةً؛ وتحته إن كان في الشريط العلوي أو التبويبات، أو كانت ستغطيها
      const guard = Math.max(0, ...[".subtabs", ".top", ".tabs"].map((q) => {
        const g = document.querySelector(q)?.getBoundingClientRect();
        return g && g.bottom > 0 && g.top < r.top ? g.bottom : 0;
      }));
      const inBar = !!el.closest(".top, .subtabs, .tabs, nav.nav");
      const below = (inBar && r.top < innerHeight / 2) || r.top - TIP_H < guard;
      setTip({ text, x: Math.min(Math.max(r.left + r.width / 2, 150), innerWidth - 150), y: below ? r.bottom + 8 : r.top - 8, below });
    };
    const hide = () => { cur.current = null; setTip(null); };
    const over = (e: Event) => show(e.target);
    const out = (e: PointerEvent) => { if (cur.current && !(e.relatedTarget instanceof Node && cur.current.contains(e.relatedTarget))) hide(); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") hide(); };
    document.addEventListener("pointerover", over, true);
    document.addEventListener("pointerout", out, true);
    document.addEventListener("focusin", over, true);
    document.addEventListener("focusout", hide, true);
    document.addEventListener("keydown", key, true);
    document.addEventListener("click", hide, true);  // الضغط يفتح شيئًا (قائمة التنبيهات مثلًا): التلميح لا يغطيه
    addEventListener("scroll", hide, true);
    return () => {
      document.removeEventListener("pointerover", over, true);
      document.removeEventListener("pointerout", out, true);
      document.removeEventListener("focusin", over, true);
      document.removeEventListener("focusout", hide, true);
      document.removeEventListener("keydown", key, true);
      document.removeEventListener("click", hide, true);
      removeEventListener("scroll", hide, true);
    };
  }, [on]);

  if (!on || !tip) return null;
  return (
    <div className="hint-bubble" role="tooltip" style={{ left: tip.x, top: tip.y, transform: `translate(-50%, ${tip.below ? "0" : "-100%"})` }}>
      {tip.text}
    </div>
  );
}

/** مصطلح تقني مشروح: خط منقّط تحته، والوقوف عليه يشرحه. */
export function Term({ k, children }: { k: string; children?: React.ReactNode }) {
  return <span className="term" data-term={k} tabIndex={0}>{children ?? k}</span>;
}
