// «ما الجديد» في الرئيسية (r2 P3-5): بطاقة صغيرة مرة واحدة لكل إصدار، بثلاثة روابط على الأكثر بحسب ما يستطيعه المستخدم.
// تُغلق بـ«فهمت» ولا تعود حتى الإصدار التالي. الجولة («جديد في البرنامج») تذكر الشيء نفسه.
import { useState } from "react";
import { Link } from "react-router-dom";
import { useCan, useSession } from "../session";

/** يتغيّر مع كل دفعة مزايا تستحق التعريف. */
export const WHATS_NEW_RELEASE = "2026-12-27";

type Item = { text: string; to: string; perm: string[] };
export const WHATS_NEW: Item[] = [
  { text: "صندوق واحد في أعلى بطاقة الشائعة: «اقترح الحكم» ثم «بانتظار اعتمادك» ثم «شارك الحكم»", to: "/rumors", perm: ["claims.create", "verdicts.propose"] },
  { text: "الاعتماد بضغطتين: «راجعتُها كلها» ثم «اعتماد»، ومعه «ما سيُنشر» (البطاقة والرد و«كيف تحققنا»)", to: "/claims/desk", perm: ["verdicts.approve"] },
  { text: "«خطة تحقق» على بطاقة الشائعة: خطوات مرتبة، كل خطوة أداة في البرنامج", to: "/rumors", perm: ["claims.create"] },
  { text: "«وكلاء التحقق» و«مصطلحات الترجمة» وقراءة الأحكام من أدوات الذكاء الاصطناعي (MCP)", to: "/admin", perm: ["engines.manage", "system.manage"] },
];

export function whatsNewFor(can: (p: string) => boolean): Item[] {
  return WHATS_NEW.filter((i) => i.perm.some((p) => can(p))).slice(0, 3);
}

const key = (uid: number) => `marsad.whatsnew:${uid}`;

export function WhatsNew() {
  const { me } = useSession();
  const can = useCan();
  const [gone, setGone] = useState(() => { try { return !!me && localStorage.getItem(key(me.id)) === WHATS_NEW_RELEASE; } catch { return false; } });
  if (!me || gone) return null;
  const items = whatsNewFor(can);
  if (!items.length) return null;
  const close = () => { try { localStorage.setItem(key(me.id), WHATS_NEW_RELEASE); } catch { /* لا تخزين */ } setGone(true); };
  return (
    <section className="card" aria-label="ما الجديد" data-whats-new>
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <h2 style={{ flex: 1 }}>ما الجديد</h2>
        <button type="button" className="btn sm" onClick={close}>فهمت</button>
      </div>
      <ul style={{ margin: 0, paddingInlineStart: 20 }}>
        {items.map((i) => <li key={i.text}><Link to={i.to}>{i.text}</Link></li>)}
      </ul>
    </section>
  );
}
