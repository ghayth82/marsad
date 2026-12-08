// إضافات صف الدليل في بطاقة الادّعاء: «ابحث عن أصل الصورة» للصور ولقطات الفيديو، وحساب «المكان والوقت» كما أُرفق.
import { localFileUrl, ReverseSearch } from "./ReverseSearch";
import { mmss } from "../lib/visual";
import "../styles/visual.css";

type PT = { steps?: string[]; caution?: string; map?: string };
type Data = { media_kind?: string; image_sha?: string; keyframe_t?: number; place_time?: PT; page_url?: string };
type Ev = { title: string; url: string; sha256: string; data?: object };

const IMG_URL = /\.(jpe?g|png|webp|gif|bmp|avif|heic)(\?|#|$)/i;

export function EvidenceExtras({ e }: { e: Ev }) {
  const d = (e.data ?? {}) as Data;
  const pt = d.place_time;
  const imgSha = d.image_sha || (d.media_kind === "image" ? e.sha256 : "");
  // رابط يُرسل إلى محركات البحث العكسي: رابط صورة فقط، لا رابط المقال الذي جاءت منه (لا يُفهم صورةً ويكشف ما نبحث فيه)
  const imgUrl = IMG_URL.test(e.url || "") ? e.url : "";
  return (
    <>
      {(imgSha || imgUrl) && (
        <div className="ev-extra">
          {imgSha && <img className="ev-thumb" src={localFileUrl(imgSha)} alt={d.keyframe_t != null ? `لقطة عند ${mmss(d.keyframe_t)}` : "الصورة"} loading="lazy" />}
          <ReverseSearch url={imgUrl} sha={imgSha || null} name={e.title.slice(0, 60) || "صورة"} small />
        </div>
      )}
      {pt && (
        <details className="tech">
          <summary className="mu">كيف حُسب «المكان والوقت»؟</summary>
          <ol className="pt-steps">{pt.steps?.map((s) => <li key={s}>{s}</li>)}</ol>
          {pt.caution && <span className="mu" style={{ fontSize: 12 }}>{pt.caution}</span>}
          {pt.map && <> <a href={pt.map} target="_blank" rel="noreferrer noopener" style={{ fontSize: 12 }}>المكان في OpenStreetMap</a></>}
        </details>
      )}
    </>
  );
}
