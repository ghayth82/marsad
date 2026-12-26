// «ابحث عن أصل الصورة»: يفتح الصورة في Google Lens وYandex وTinEye وBing بضغطة من الصحفي.
// صورة برابط عام: رابط البحث بالرابط مباشرة. صورة محلية: صفحة الرفع في كل محرك مع «انسخ الصورة» و«نزّل الصورة».
// لا يُرفع شيء من البرنامج نفسه: الصحفي يختار المحرك ويلصق الصورة فيه بيده.
import { useId, useState } from "react";
import { byUrlLinks, ENGINES } from "../lib/visual";
import "../styles/visual.css";
import { withoutShortcut } from "../lib/device";

type Props = {
  /** رابط الصورة الأصلي إن كان عامًا (خبر، منشور، رابط وضعه الصحفي). */
  url?: string | null;
  /** بصمة نسخة محفوظة عندنا تُعرض من /api/labs/files. */
  sha?: string | null;
  /** اسم الملف عند التنزيل. */
  name?: string;
  label?: string;
  small?: boolean;
};

export const localFileUrl = (sha: string) => `/api/labs/files/${sha}`;

async function toPng(blob: Blob): Promise<Blob> {
  if (blob.type === "image/png") return blob;
  const bmp = await createImageBitmap(blob);
  const c = document.createElement("canvas");
  c.width = bmp.width; c.height = bmp.height;
  c.getContext("2d")!.drawImage(bmp, 0, 0);
  return await new Promise<Blob>((ok, bad) => c.toBlob((b) => (b ? ok(b) : bad(new Error("png"))), "image/png"));
}

export function ReverseSearch({ url, sha, name = "صورة", label = "ابحث عن أصل الصورة", small }: Props) {
  const [open, setOpen] = useState(false);
  const [copy, setCopy] = useState<"" | "busy" | "ok" | "err">("");
  const id = useId();
  const links = byUrlLinks(url ?? "");
  const local = sha ? localFileUrl(sha) : "";
  if (!links.length && !local) return null;
  const doCopy = async () => {
    setCopy("busy");
    try {
      const r = await fetch(local, { credentials: "same-origin" });
      if (!r.ok) throw new Error(String(r.status));
      const png = await toPng(await r.blob());
      await navigator.clipboard.write([new ClipboardItem({ "image/png": png })]);
      setCopy("ok");
    } catch { setCopy("err"); }
  };
  const fileName = /\.[a-z0-9]{2,5}$/i.test(name) ? name : `${name}.jpg`;
  return (
    <div className="rev" data-reverse>
      <button type="button" className={`btn ${small ? "sm" : ""}`} aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
        {label}
      </button>
      {open && (
        <div id={id} className="rev-panel" role="region" aria-label="البحث العكسي عن أصل الصورة">
          {links.length > 0 ? (
            <>
              <span className="mu">اختر محرك البحث. يفتح في تبويب جديد ولا يرى إلا رابط الصورة.</span>
              <div className="rev-engines">
                {links.map((l) => <a key={l.key} className="btn sm" href={l.url} target="_blank" rel="noreferrer noopener" data-engine={l.key}>{l.name}</a>)}
              </div>
            </>
          ) : (
            <>
              <span className="mu">هذه الصورة على جهازك فقط، فلا رابط لها يفهمه محرك البحث. خطوتان:</span>
              <ol className="rev-steps">
                <li>
                  انسخ الصورة أو نزّلها:{" "}
                  <button type="button" className="btn sm" onClick={doCopy} disabled={copy === "busy"}>{copy === "busy" ? "يُنسخ…" : "انسخ الصورة"}</button>{" "}
                  <a className="btn sm" href={local} download={fileName}>نزّل الصورة</a>
                  {copy === "ok" && <span className="msg ok" role="status">{withoutShortcut("نُسخت. الصقها في محرك البحث بـ Ctrl+V.")}</span>}
                  {copy === "err" && <span className="msg warn" role="status">تعذّر النسخ في هذا المتصفح. نزّل الصورة ثم اسحبها إلى محرك البحث.</span>}
                </li>
                <li>افتح محرك البحث والصق الصورة فيه أو اسحبها إليه:</li>
              </ol>
              <div className="rev-engines-list">
                {ENGINES.map((e) => (
                  <div key={e.key} className="row">
                    <a className="btn sm" href={e.upload} target="_blank" rel="noreferrer noopener" data-engine={e.key}>{e.name}</a>
                    <span className="f mu">{withoutShortcut(e.howto)}</span>
                  </div>
                ))}
              </div>
              <span className="mu" style={{ fontSize: 12 }}>لا يرسل البرنامج الصورة لأي جهة. تُرفع فقط إلى محرك البحث الذي تلصقها فيه أنت.</span>
            </>
          )}
          {links.length > 0 && local && (
            <details>
              <summary className="mu">الرابط لا يعمل؟ ارفع النسخة المحفوظة</summary>
              <a className="btn sm" href={local} download={fileName}>نزّل الصورة</a>{" "}
              {ENGINES.map((e) => <a key={e.key} className="btn sm" href={e.upload} target="_blank" rel="noreferrer noopener" title={e.howto}>{e.name}</a>)}
            </details>
          )}
        </div>
      )}
    </div>
  );
}
