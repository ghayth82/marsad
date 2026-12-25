// «الإدارة ← الصفحات العامة والطقس»: صفحة «كيف تحققنا» العامة ونموذج البلاغات (متوقفان افتراضيًا)، ومصدر «طقس ذلك اليوم».
import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { api } from "../../api";
import { INTERNAL_WARNING, internalHost, loadPublicBase, publicUrl } from "../../lib/publicUrl";
import { useLoad, useSubmit } from "../../ui/LoadState";
import { LoadState } from "../../ui/LoadState";
import { ReachAdmin } from "../reach/Reach";

type Pages = { verdict_pages: boolean; tip_form: boolean; public_base?: string; public_base_warning?: string; allowed_numbers?: string[]; builtin_numbers?: string[] };
type Src = { name: string; terms: string; url: string; needs_key: boolean };
type W = { source: string; sources: Record<string, Src>; era5_key: boolean; era5_masked: string };
type M = { k: "ok" | "err"; t: string } | null;

export function DeskAdmin() {
  const p = useLoad(() => api<Pages>("/api/admin/public-pages"), []);
  const w = useLoad(() => api<W>("/api/admin/weather"), []);
  const [pages, setPages] = useState<Pages | null>(null);
  const [src, setSrc] = useState("");
  const [key, setKey] = useState("");
  const [qr, setQr] = useState("");
  const [m, setM] = useState<M>(null);
  const [busy, submit] = useSubmit();
  const [base, setBase] = useState("");
  const [nums, setNums] = useState("");
  useEffect(() => { if (p.data) { setPages(p.data); setBase(p.data.public_base || ""); setNums((p.data.allowed_numbers || []).join("\n")); } }, [p.data]);
  useEffect(() => { if (w.data) setSrc(w.data.source); }, [w.data]);
  const tipUrl = publicUrl("/public/tip", pages?.public_base || "");
  const saveAddress = () => submit(async () => {
    try {
      const r = await api<Pages>("/api/admin/public-pages", { method: "PUT", body: { public_base: base.trim(), allowed_numbers: nums.split(/\n|،|,/).map((x) => x.trim()).filter(Boolean) } });
      setPages(r); setBase(r.public_base || ""); loadPublicBase(true);
      setM({ k: "ok", t: r.public_base_warning ? `حُفظ. ${r.public_base_warning}` : "حُفظ العنوان العام والأرقام الرسمية." });
    } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  useEffect(() => { if (pages?.tip_form) QRCode.toDataURL(tipUrl, { margin: 1, width: 280 }).then(setQr).catch(() => setQr("")); }, [pages?.tip_form, tipUrl]);
  const savePages = (key: keyof Pages, on: boolean) => {
    setPages((cur) => (cur ? { ...cur, [key]: on } : cur));  // يظهر الاختيار فورًا، ويُعاد إن رفضه الخادم
    api<Pages>("/api/admin/public-pages", { method: "PUT", body: { [key]: on } }).then(() => setM({ k: "ok", t: "حُفظ." }),
      (x) => { setPages((cur) => (cur ? { ...cur, [key]: !on } : cur)); setM({ k: "err", t: (x as Error).message }); });
  };
  const saveWeather = () => submit(async () => {
    try { await api("/api/admin/weather", { method: "PUT", body: { source: src, ...(key.trim() ? { era5_key: key.trim() } : {}) } }); setKey(""); setM({ k: "ok", t: "حُفظ مصدر الطقس." }); w.reload(); }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14, maxWidth: 820 }} data-desk-admin>
      <section className="card">
        <h2>الصفحات العامة</h2>
        <LoadState l={p} what="الإعدادات" />
        {pages && <>
          <label className="row" style={{ gap: 6 }}><input type="checkbox" checked={pages.verdict_pages} onChange={(e) => savePages("verdict_pages", e.target.checked)} />
            صفحة «كيف تحققنا» لكل حكم منشور، والصفحة المتجددة للحدث الجاري</label>
          <span className="mu" style={{ fontSize: 13 }}>لا تُنشأ صفحة إلا حين يضغط المحرّر «انشر صفحة الحكم» على بطاقة الشائعة، برابط لا يُخمَّن، بعد فحص الخصوصية. لا تُنشر الشائعات المرتبطة بتحقيق سري.</span>
          <label className="row" style={{ gap: 6 }}><input type="checkbox" checked={pages.tip_form} onChange={(e) => savePages("tip_form", e.target.checked)} />
            نموذج البلاغات العام (بديل مجاني حتى يجهز حساب واتساب للأعمال)</label>
          <span className="mu" style={{ fontSize: 13 }}>نص ورابط وصورة واحدة. حد للمحاولات من كل جهاز، وحقل خفي يصطاد البرامج الآلية، ولا ملفات تعريف ولا تتبّع. البلاغات تصل «أدوات التحقق ← البلاغات».</span>
          <label style={{ fontWeight: 600, marginTop: 8 }} htmlFor="pub-base">عنوان الصفحات العامة</label>
          <span className="mu" style={{ fontSize: 13 }}>العنوان الذي يفتحه الجمهور (موقعكم أو نطاق الصفحات العامة)، مثل https://fact.example.org. منه تُبنى رموز QR والروابط في الردود والبطاقات.</span>
          <input id="pub-base" className="inp" dir="ltr" placeholder="https://fact.example.org" value={base} onChange={(e) => setBase(e.target.value)} />
          {pages.public_base_warning && <div className="msg warn" role="note">{pages.public_base_warning}</div>}
          <label style={{ fontWeight: 600, marginTop: 8 }} htmlFor="pub-nums">أرقام رسمية مسموحة في النص العام</label>
          <span className="mu" style={{ fontSize: 13 }}>كل الهواتف تُحذف من الصفحات العامة تلقائيًا، إلا هذه: خطوط الطوارئ والجهات الرسمية التي يحتاجها الناس في أزمة (رقم في كل سطر). {(pages.builtin_numbers || []).join("، ")} مسموح دائمًا.</span>
          <textarea id="pub-nums" className="inp" dir="ltr" rows={3} placeholder="06 5600600" value={nums} onChange={(e) => setNums(e.target.value)} />
          <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={saveAddress}>احفظ العنوان والأرقام</button>
          {pages.tip_form && <div className="row" style={{ gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <a href={tipUrl} target="_blank" rel="noreferrer noopener" dir="ltr">{tipUrl}</a>
            {internalHost(tipUrl) && <div className="msg warn" role="note" style={{ flexBasis: "100%" }}>{INTERNAL_WARNING}</div>}
            {qr && <><img src={qr} alt="رمز QR لنموذج البلاغات" width={120} height={120} /><a className="btn sm" href={qr} download="رمز QR - نموذج البلاغات.png">نزّل رمز QR</a></>}
            <span className="mu" style={{ fontSize: 12 }}>ضع الرابط في موقعكم أو في وصف حسابكم على إنستغرام.</span>
          </div>}
        </>}
      </section>
      <section className="card">
        <h2>طقس ذلك اليوم: المصدر</h2>
        <LoadState l={w} what="مصدر الطقس" />
        {w.data && <>
          {Object.entries(w.data.sources).map(([k, s]) => (
            <label key={k} className="row" style={{ gap: 6, alignItems: "flex-start" }}>
              <input type="radio" name="wsrc" checked={src === k} onChange={() => setSrc(k)} />
              <span><b>{s.name}</b>{k === "open-meteo" ? " (الافتراضي، دون مفتاح)" : ""}<br /><span className="mu" style={{ fontSize: 13 }}>{s.terms} <a href={s.url} target="_blank" rel="noreferrer noopener">التفاصيل</a></span></span>
            </label>
          ))}
          {src === "era5" && <label className="fld">مفتاح Copernicus (من صفحة حسابك المجاني في Climate Data Store)
            <input className="inp" dir="ltr" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={w.data.era5_key ? `محفوظ: ${w.data.era5_masked}` : "الصق المفتاح هنا"} />
            <span className="mu" style={{ fontSize: 12 }}>يُحفظ مشفّرًا مثل باقي المفاتيح، ولا يظهر بعد حفظه.</span></label>}
          <button className="btn sm pri" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={saveWeather}>احفظ المصدر</button>
        </>}
        {m && <div className={`msg ${m.k}`}>{m.t}</div>}
      </section>
      <ReachAdmin />
    </div>
  );
}
