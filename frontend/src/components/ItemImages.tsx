// صور الخبر في القارئ، ولكل صورة «ابحث عن أصل الصورة» (برابطها العام في المحركات).
// الصور لا تُحمَّل من موقع الخبر إلا حين يطلب الصحفي عرضها، فلا يعرف الموقع أن أحدًا يقرأ الخبر.
import { useState } from "react";
import { apiForm } from "../api";
import { useCan } from "../session";
import { ReverseSearch } from "./ReverseSearch";
import { SeenBefore, type SeenMatch } from "./SeenBefore";
import { isPublicUrl } from "../lib/visual";
import { countAr } from "../lib/i18n";
import "../styles/visual.css";

type M = { type?: string; url?: string };
const IMAGES = { one: "صورة", two: "صورتان", few: "صور", many: "صورة" };

/** «هل رأيناها من قبل؟»: تُجلب الصورة (بضغطة الصحفي فقط، بقواعد الحماية) وتُقارن ببصمات أدلة الشائعات، ولا تُحفظ. */
function SeenCheck({ url }: { url: string }) {
  const [st, setSt] = useState<"" | "busy" | "none" | "err">("");
  const [hits, setHits] = useState<SeenMatch[]>([]);
  const [err, setErr] = useState("");
  const go = async () => {
    setSt("busy"); setErr("");
    const f = new FormData(); f.append("url", url);
    try { const r = await apiForm<{ matches: SeenMatch[] }>("/api/labs/seen-before", f); setHits(r.matches); setSt(r.matches.length ? "" : "none"); }
    catch (x) { setErr((x as Error).message); setSt("err"); }
  };
  return (
    <>
      {!hits.length && <button type="button" className="btn sm" disabled={st === "busy"} onClick={go} data-seen-check>
        {st === "busy" ? "نقارنها…" : "هل رأيناها من قبل؟"}</button>}
      {st === "none" && <span className="mu" style={{ fontSize: 12 }}>لم نجدها ولا صورة شبيهة جدًا بها في أدلة الشائعات.</span>}
      {st === "err" && <span className="msg err" style={{ fontSize: 12 }}>{err}</span>}
      <SeenBefore matches={hits} compact />
    </>
  );
}

export function ItemImages({ media }: { media?: M[] | null }) {
  const [show, setShow] = useState(false);
  const can = useCan();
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
            {can("labs.use") && <SeenCheck url={m.url!} />}
          </span>
        </div>
      ))}
    </section>
  );
}
