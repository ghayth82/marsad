// صور الخبر في القارئ، ولكل صورة «ابحث عن أصل الصورة» (برابطها العام في المحركات).
// الصور لا تُحمَّل من موقع الخبر إلا حين يطلب الصحفي عرضها، فلا يعرف الموقع أن أحدًا يقرأ الخبر.
import { useState } from "react";
import { ReverseSearch } from "./ReverseSearch";
import { isPublicUrl } from "../lib/visual";
import { countAr } from "../lib/i18n";
import "../styles/visual.css";

type M = { type?: string; url?: string };
const IMAGES = { one: "صورة", two: "صورتان", few: "صور", many: "صورة" };

export function ItemImages({ media }: { media?: M[] | null }) {
  const [show, setShow] = useState(false);
  const imgs = (media ?? []).filter((m) => (m.type ?? "image") === "image" && isPublicUrl(m.url)).slice(0, 12);
  if (!imgs.length) return null;
  return (
    <section className="item-imgs" aria-label="صور الخبر">
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <b>في الخبر {countAr(imgs.length, IMAGES)}</b>
        <button type="button" className="btn sm" onClick={() => setShow(!show)}>{show ? "أخفِ الصور" : "اعرض الصور"}</button>
      </div>
      {imgs.map((m, k) => (
        <div key={m.url} className="row" data-item-image={k}>
          {show && <img src={m.url} alt={`صورة ${k + 1} من الخبر`} loading="lazy" referrerPolicy="no-referrer" />}
          <span className="f" style={{ display: "flex", flexDirection: "column", gap: 6, minWidth: 0 }}>
            <a href={m.url} target="_blank" rel="noreferrer noopener" dir="ltr" className="mu" style={{ fontSize: 12, overflowWrap: "anywhere" }}>{m.url}</a>
            <ReverseSearch url={m.url} name={`صورة ${k + 1}`} small />
          </span>
        </div>
      ))}
    </section>
  );
}
