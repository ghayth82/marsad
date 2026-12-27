// البند 13 على بطاقة الادّعاء: التحقق السابق، الأرقام الرسمية، الأرشفة الفورية، وبطاقة النتيجة للنشر.
import { useEffect, useRef, useState } from "react";
import { OutHints, PrivacyGate, noteCopied, type PublicPrivacy } from "../../components/PublicOut";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { ExportMenu } from "../../components/ExportMenu";
import "../../styles/export.css";
import { fmtDateAr, fmtDateTimeAr } from "../../lib/i18n";
import { SIZE_AR, amberFor, cardDims, dataUrlBytes, drawWide, loadImage, overlay, pngWithText, type CardOpts, type CardSize } from "./cardExtras";
import { layoutFooter, safeZone } from "./cardLayout";
import { PublishPrompt } from "./DuplicatesPanels";

const CARD_KINDS = ["square", "story", "share"];

export type FactCheck = { checked_at: string; configured: boolean; error: string; note?: string;
  global: { claim: string; claimant: string; publisher: string; rating: string; date: string; url: string; title: string }[];
  local: { claim_id: number; text: string; label: string; score: number; link: string }[];
  archive?: { id: number; claim: string; outlet: string; rating: string; suggested: string; url: string; score: number; date: string | null;
    differs_ar?: string }[] } | null;

export function FactCheckPanel({ cid, fc, can, onDone }: { cid: number; fc: FactCheck; can: boolean; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const go = async () => { setBusy(true); setErr(""); try { await api(`/api/claims/${cid}/factcheck`, { method: "POST" }); onDone(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); } };
  return (
    <section className="card">
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <h2 style={{ flex: 1 }}>هل تحقق منها أحد قبلي؟</h2>
        {can && <button className="btn sm" disabled={busy} onClick={go}>{busy ? "يبحث…" : fc ? "ابحث مجددًا" : "ابحث الآن"}</button>}
      </div>
      {err && <div className="msg err">{err}</div>}
      {!fc ? <span className="mu">يبحث في قاعدة تحققات Google العالمية، وفي أرشيف منصات التحقق التي نرصدها (دون شبكة)، وفي سجل البرنامج.</span> : (<>
        {fc.note && <div className="msg warn">{fc.note}</div>}
        {fc.error && <div className="msg err">{fc.error}</div>}
        {fc.configured && !fc.error && !fc.global.length && <span className="mu">لا نتائج في قواعد التحقق العالمية.</span>}
        {fc.global.map((g) => (
          <div key={g.url} className="row">
            <span className="f"><a href={g.url} target="_blank" rel="noreferrer noopener">{g.title || g.claim}</a><br />
              <span className="mu">{g.publisher}{g.date ? ` · ${g.date}` : ""}{g.claimant ? ` · القائل: ${g.claimant}` : ""}</span></span>
            <span className="pill p-warn">{g.rating}</span>
          </div>
        ))}
        <h3>في أرشيف منصات التحقق (على هذا الجهاز)</h3>
        {!(fc.archive?.length) && <span className="mu">لا حكم مشابه في أرشيف منصات التحقق التي نرصدها.</span>}
        {(fc.archive ?? []).map((a) => (
          <div key={a.id} className="row" data-fc-archive>
            <span className="f"><a href={a.url} target="_blank" rel="noreferrer noopener">{a.claim}</a><br />
              <span className="mu">{a.outlet}{a.date ? ` · ${fmtDateAr(a.date)}` : ""}{a.suggested ? ` · أقرب أحكامنا: ${a.suggested} (اقتراح)` : ""}{a.differs_ar ? ` · ${a.differs_ar}` : ""}</span></span>
            {a.rating && <span className="pill p-warn">{a.rating}</span>}
          </div>
        ))}
        {(fc.archive?.length ?? 0) > 0 && <span className="mu" style={{ fontSize: 12 }}>حكم منصة تحقق أخرى مصدر ثانوي («مؤشر قوي» على الأكثر): ارجع إلى مصادرها الأولية. لا يُعاد نشره باسمنا.</span>}
        <h3>في سجل البرنامج</h3>
        {!fc.local.length && <span className="mu">لا شائعة مشابهة بحكم معتمد.</span>}
        {fc.local.map((l) => <div key={l.claim_id} className="row"><Link className="f" to={l.link}>{l.text}</Link><span className="pill p-ac">{l.label}</span></div>)}
        <span className="mu" style={{ fontSize: 11 }}>آخر بحث: {fmtDateTimeAr(fc.checked_at)}</span>
      </>)}
    </section>
  );
}

type Match = { figure_id: number; indicator: string; official: number; unit: string; as_of: string; agency: string; url: string;
  claimed: number; diff_pct: number | null; snippet: string; same: boolean; text?: string; diff_text?: string };

export function FiguresPanel({ cid }: { cid: number }) {
  const [m, setM] = useState<Match[] | null>(null);
  useEffect(() => { api<{ matches: Match[] }>(`/api/claims/${cid}/figures`).then((r) => setM(r.matches)).catch(() => setM([])); }, [cid]);
  if (!m || !m.length) return null;
  return (
    <section className="card">
      <h2>الأرقام الرسمية</h2>
      <span className="mu">مقارنة آلية بآخر قيمة في جدول الأرقام الرسمية. دليل يقرّه الصحفي، لا حكم.</span>
      {m.map((x) => (
        <div key={x.figure_id} className="row">
          <span className="f"><b>{x.indicator}</b>: {x.text ?? <>في الشائعة <b>{x.claimed}</b>، والرسمي <b>{x.official}{x.unit ? ` ${x.unit}` : ""}</b> ({x.as_of})</>}<br />
            <span className="mu">{x.agency}{x.url && <> · <a href={x.url} target="_blank" rel="noreferrer noopener">المصدر</a></>}</span></span>
          <span className={`pill ${x.same ? "p-ok" : "p-warn"}`}>{x.diff_text ?? (x.same ? "مطابق" : x.diff_pct == null ? "—" : `فرق ${x.diff_pct > 0 ? "+" : ""}${x.diff_pct}٪`)}</span>
        </div>
      ))}
    </section>
  );
}

export function ArchivePanel({ cid, onDone }: { cid: number; onDone: () => void }) {
  const [url, setUrl] = useState("");
  const [wb, setWb] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  return (
    <section className="card">
      <h2>أرشف رابطًا الآن</h2>
      <form style={{ display: "flex", flexDirection: "column", gap: 8 }} onSubmit={async (e) => {
        e.preventDefault(); setBusy(true); setMsg(null);
        try {
          const s = await api<{ status: string; error: string; sha256: string }>("/api/snapshots", { method: "POST", body: { url, wayback: wb, claim_id: cid } });
          setMsg(s.status === "ok" ? { k: "ok", t: "أُرشفت الصفحة كما هي الآن وأُضيفت دليلًا." } : { k: "err", t: s.error });
          if (s.status === "ok") { setUrl(""); onDone(); }
        } catch (x) { setMsg({ k: "err", t: (x as Error).message }); } finally { setBusy(false); }
      }}>
        <input className="inp" dir="ltr" placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} required aria-label="الرابط" />
        <label className="chk"><input type="checkbox" checked={wb} onChange={(e) => setWb(e.target.checked)} />احفظه في «أرشيف الإنترنت» العام أيضًا (يُرسل الرابط إلى جهة خارجية)</label>
        <button className="btn sm" disabled={busy}>{busy ? "يؤرشف…" : "أرشف"}</button>
      </form>
      {msg && <div className={`msg ${msg.k}`}>{msg.t}</div>}
    </section>
  );
}

export type CardData = { claim: string; claim_short?: string; truth?: string; label: string; grade: string; explanation: string; date: string; org: string;
  files?: { square: string; story: string }; how?: string; sublabel?: string; label_full?: string; correction?: string; link?: string; link_hint?: string;
  org_setup?: string; share?: string; privacy?: PublicPrivacy };

const GRADE_PLAIN: Record<string, string> = { "قاطع": "أدلة حاسمة", "مؤشر قوي": "أدلة قوية", "مؤشر": "أدلة أولية", "لا يكفي": "الأدلة لا تكفي بعد" };

/** لون الحكم بمعناه، ثابت في كل الأنماط: الكاذب أحمر، الصحيح أخضر، وما بينهما كهرماني. */
export function verdictColor(label: string): { bg: string; fg: string; tone: "bad" | "ok" | "mid" } {
  const l = label.replace(/[\u064B-\u0652]/g, "");
  if (/مفبرك|خطأ|خاطئ|كاذب|مضلل|زائف|ملفق/.test(l)) return { bg: l.includes("مضلل") ? "#C2410C" : "#B42318", fg: "#FFFFFF", tone: "bad" };
  if (/جزئي|غير مثبت|غير مؤكد|ناقص|يحتاج سياق/.test(l)) return { bg: "#B45309", fg: "#FFFFFF", tone: "mid" };
  if (/صحيح/.test(l)) return { bg: "#15803D", fg: "#FFFFFF", tone: "ok" };
  return { bg: "#475569", fg: "#FFFFFF", tone: "mid" };
}

/** نص المشاركة: من القالب الواحد في الخادم (الحقيقة أولًا، ثم «يُتداول:»، ثم التصحيح والجهة والرابط). */
export function shareText(d: CardData, link: string): string {
  if (d.share) return link && !d.share.includes(link) ? `${d.share}\n${link}` : d.share;
  const mark = { bad: "🔴", ok: "🟢", mid: "🟠" }[verdictColor(d.label).tone];
  const lines = [`${mark} *${d.label_full || d.label}*${d.truth ? `: ${d.truth}` : ""}`, `يُتداول: «${d.claim_short || d.claim}»`];
  if (d.correction) lines.push(d.correction);
  lines.push(`${d.org} · ${d.date}`);
  if (link) lines.push(link);
  return lines.join("\n");
}

function wrap(ctx: CanvasRenderingContext2D, text: string, max: number): string[] {
  const out: string[] = [];
  let line = "";
  for (const w of text.split(/\s+/)) {
    const t = line ? `${line} ${w}` : w;
    if (ctx.measureText(t).width > max && line) { out.push(line); line = w; } else line = t;
  }
  if (line) out.push(line);
  return out;
}

function clip(lines: string[], n: number): string[] {
  if (lines.length <= n) return lines;
  const out = lines.slice(0, n);
  out[n - 1] = `${out[n - 1].replace(/\s+\S*$/, "")}…`;
  return out;
}

/** البطاقة بترتيب «الحقيقة أولًا» (شطيرة الحقيقة): الحكم وسطر الحقيقة بأكبر خط، ثم «يُتداول:» بخط أصغر باهت ومشطوب،
 * ثم «كيف تحققنا» (في العمودية)، ثم التصحيح، ثم اسم الجهة ورابط المقال. styleEl: أحد الأنماط الثلاثة. */
export function draw(cv: HTMLCanvasElement, d: CardData, link: string, tall: boolean, styleEl?: Element, opts: CardOpts = {}) {
  const size: CardSize = opts.size ?? (tall ? "story" : "square");
  tall = size === "story";
  const [W, H] = cardDims(size);
  const css = getComputedStyle(styleEl || document.querySelector(".app") || document.body);
  const v = (k: string, f: string) => css.getPropertyValue(k).trim() || f;
  const bg = v("--sf", "#ffffff"), tx = v("--tx", "#18202a"), mu = v("--mu", "#5b6673");
  const vc = verdictColor(d.label);
  if (size === "wide") {  // معاينة الرابط 1200×630 (Open Graph)
    drawWide(cv, d, { bg, tx, mu, band: vc.bg, fg: vc.fg });
    overlay(cv.getContext("2d")!, W, H, { ...opts, stamp: null }, mu, vc.bg, d.label);
    return;
  }
  cv.width = W; cv.height = H;
  const ctx = cv.getContext("2d")!;
  const font = (w: number, s: number) => `${w} ${s}px "Noto Sans Arabic", "IBM Plex Sans Arabic", sans-serif`;
  ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
  ctx.fillStyle = vc.bg; ctx.fillRect(0, 0, W, 18);
  ctx.direction = "rtl"; ctx.textAlign = "right";
  const R = W - 80, max = W - 160;
  // التذييل يُقاس أولًا (r5 B5): الجهة والتاريخ ثم الرابط كلٌّ في سطره، داخل المنطقة الآمنة في العمودية (B6)
  const foot = layoutFooter(ctx, `${d.org} · ${d.date}`, link || d.link || "", max, H, tall, font);
  let y = tall ? safeZone(H, true).top + 60 : 120;
  ctx.fillStyle = mu; ctx.font = font(600, 38); ctx.fillText("نتيجة التحقق", R, y);
  y += 120;
  ctx.font = font(700, 76);
  const lw = ctx.measureText(d.label).width + 90;
  ctx.fillStyle = vc.bg;
  ctx.beginPath(); ctx.roundRect(R - lw, y - 82, lw, 116, 58); ctx.fill();
  ctx.fillStyle = vc.fg; ctx.fillText(d.label, R - 45, y + 4);
  if (d.sublabel) { ctx.fillStyle = tx; ctx.font = font(600, 38); ctx.fillText(d.sublabel, R - lw - 24, y - 4); }
  const truth = d.truth || d.explanation;
  if (truth) {
    y += 70; ctx.fillStyle = tx; ctx.font = font(700, tall ? 58 : 50);
    for (const l of clip(wrap(ctx, truth, max), tall ? 6 : 4)) { y += tall ? 82 : 70; ctx.fillText(l, R, y); }
  }
  const grade = GRADE_PLAIN[d.grade] || "";
  if (grade && (tall || H > W)) {  // في العمودية والطولية: «قوة الأدلة» بدل فراغ في الوسط (r5 B6)
    y += tall ? 80 : 64; ctx.fillStyle = mu; ctx.font = font(600, tall ? 36 : 32); ctx.fillText(`قوة الأدلة: ${grade}`, R, y);
  }
  // ما يُتداول: أصغر وباهت ومشطوب، بعد الحقيقة
  y += tall ? 110 : 80;
  ctx.fillStyle = mu; ctx.font = font(700, 32); ctx.fillText("يُتداول:", R, y);
  ctx.font = font(400, tall ? 38 : 34);
  for (const l of clip(wrap(ctx, `«${d.claim_short || d.claim}»`, max), tall ? 3 : 2)) {
    y += tall ? 56 : 50; ctx.fillStyle = mu; ctx.fillText(l, R, y);
    const w = ctx.measureText(l).width; ctx.fillStyle = mu; ctx.fillRect(R - w, y - 12, w, 3);
  }
  const corrLines = d.correction ? (ctx.font = font(600, 30), clip(wrap(ctx, d.correction, max), 2)) : [];
  const corrTop = foot.top - corrLines.length * 40 - (corrLines.length ? 8 : 0);
  const bottom = corrTop - 20;
  if (d.how && tall && y + 160 < bottom) {
    y += 110;
    ctx.fillStyle = vc.bg; ctx.fillRect(R - 8, y - 34, 8, 44);
    ctx.fillStyle = tx; ctx.font = font(700, 42); ctx.fillText("كيف تحققنا", R - 24, y);
    ctx.font = font(400, 36);
    const room = Math.max(0, Math.floor((bottom - y) / 54));
    for (const l of clip(wrap(ctx, d.how, W - 180), room)) { y += 54; ctx.fillText(l, R - 24, y); }
  }
  if (opts.stamp) overlay(ctx, W, H, { stamp: opts.stamp, stampNote: opts.stampNote }, mu, vc.bg, d.label, { top: y + 40, bottom: bottom - 20 });
  if (corrLines.length) {  // سطران، وبكهرماني فاتح على الخلفية الداكنة (التباين ≈ 8:1)، فوق التذييل مباشرة
    ctx.fillStyle = amberFor(bg); ctx.font = font(600, 30);
    corrLines.forEach((l, i) => ctx.fillText(l, R, corrTop + 30 + i * 40));
  }
  ctx.fillStyle = mu; ctx.font = font(600, foot.org.size);
  for (const l of foot.org.lines) ctx.fillText(l.text, R, l.y);
  if (foot.url) { ctx.direction = "ltr"; ctx.font = font(600, 28); ctx.fillText(foot.url.text, R, foot.url.y); ctx.direction = "rtl"; }
  overlay(ctx, W, H, { code: opts.code, logo: opts.logo }, mu, vc.bg, d.label);
}

/** البطاقتان المربعة والعمودية صورتين (للحزمة الجاهزة للنشر)، بالنمط المختار. */
export async function cardImages(d: CardData, link: string, styleEl?: Element, opts: CardOpts = {}): Promise<{ square: Blob | null; story: Blob | null }> {
  await document.fonts.ready;
  const one = (tall: boolean) => new Promise<Blob | null>((res) => { const cv = document.createElement("canvas"); draw(cv, d, link, tall, styleEl, opts); cv.toBlob(res, "image/png"); });
  return { square: await one(false), story: await one(true) };
}

type CardReach = { alt: string; has_logo?: boolean; media?: { id: number; url: string; note?: string } | null; stamp_blocked?: string };

const STYLES = [{ k: "c", ar: "التحقيق" }, { k: "b", ar: "التحريري" }, { k: "a", ar: "الليلي" }] as const;

export function ResultCard({ cid, extra }: { cid: number; extra?: (d: CardData, link: string, styleEl?: Element) => React.ReactNode }) {
  const [d, setD] = useState<CardData | null>(null);
  const [size, setSize] = useState<CardSize>("square");
  const tall = size === "story";
  const [rx, setRx] = useState<CardReach | null>(null);
  const [stampOn, setStampOn] = useState(false);
  const [imgs, setImgs] = useState<{ logo: HTMLImageElement | null; stamp: HTMLImageElement | null }>({ logo: null, stamp: null });
  const [link, setLink] = useState("");
  const [style, setStyle] = useState<"a" | "b" | "c">("c");
  const [copied, setCopied] = useState<"" | "ok" | "manual" | "alt" | "alt-manual">("");
  const ref = useRef<HTMLCanvasElement>(null);
  const probe = useRef<HTMLDivElement>(null);
  const load = () => api<CardData>(`/api/claims/${cid}/card`).then(setD).catch(() => setD(null));
  useEffect(() => { load(); }, [cid]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    api<CardReach>(`/api/reach/claims/${cid}`).then(async (r) => {
      setRx(r);
      const logo = r.has_logo ? await loadImage("/api/reach/logo") : null;
      const stamp = r.media && !r.stamp_blocked ? await loadImage(r.media.url) : null;
      setImgs({ logo, stamp });
    }).catch(() => setRx(null));
  }, [cid]);
  const opts = (code = ""): CardOpts => ({ size, code, logo: imgs.logo, stamp: stampOn && size !== "square" ? imgs.stamp : null, stampNote: rx?.media?.note });
  useEffect(() => {
    if (!d || !ref.current) return;
    const cv = ref.current, el = probe.current ?? undefined;
    document.fonts.ready.then(() => draw(cv, d, link, tall, el, opts("•••-•••")));
  }, [d, size, link, style, imgs, stampOn]);  // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return null;
  const blocked = !!d.privacy?.needs_review;
  return (
    <section className="card" data-result-card>
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <h2 style={{ flex: 1 }}>بطاقة النتيجة للنشر</h2>
      </div>
      <span className="mu">الحكم والحقيقة أولًا بأكبر خط، ثم ما يُتداول صغيرًا ومشطوبًا، فلا تُقرأ البطاقة إن قُصّت كأنها الشائعة نفسها.</span>
      {d.privacy && <PrivacyGate cid={cid} p={d.privacy} onChange={() => load()} />}
      <OutHints orgSetup={d.org_setup} linkHint={d.link ? "" : d.link_hint} />
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <div className="seg" role="group" aria-label="المقاس">
          {(["square", "feed", "story"] as const).map((k) => <button key={k} className={size === k ? "on" : ""} aria-pressed={size === k} onClick={() => setSize(k)}>{SIZE_AR[k]}</button>)}
        </div>
        <div className="seg" role="group" aria-label="نمط البطاقة">
          {STYLES.map((s) => <button key={s.k} className={style === s.k ? "on" : ""} aria-pressed={style === s.k} onClick={() => setStyle(s.k)}>{s.ar}</button>)}
        </div>
      </div>
      <div ref={probe} className="app" data-pattern={style} data-dark={style === "a" ? "1" : "0"} aria-hidden="true" style={{ display: "none" }} />
      {!d.link && <input className="inp" dir="ltr" placeholder="رابط مختصر لما نشرته (اختياري)" value={link} onChange={(e) => setLink(e.target.value.slice(0, 60))} aria-label="الرابط على البطاقة" />}
      {rx?.media && (rx.stamp_blocked ? <span className="mu" data-stamp-blocked>{rx.stamp_blocked}</span>
        : <label className="chk" data-stamp><input type="checkbox" checked={stampOn} onChange={(e) => setStampOn(e.target.checked)} />أضف صورة الشائعة مختومة (الطولية والعمودية، نسخة دون بيانات الموقع)</label>)}
      <canvas ref={ref} role="img" aria-label={rx?.alt || `بطاقة: ${d.label_full || d.label}. ${d.truth ?? ""}`} style={{ width: "100%", maxWidth: tall ? 240 : size === "feed" ? 300 : 360, border: "1px solid var(--bd)", borderRadius: 8, alignSelf: "center" }} />
      <button className="btn sm pri" disabled={blocked} onClick={async () => {
        // رمز التحقق يُطبع على البطاقة المنزّلة، والنص البديل يُكتب داخل الملف
        let code = "";
        try { code = (await api<{ code: string }>(`/api/reach/claims/${cid}/card-code`, { method: "POST", body: { size } })).code; } catch { code = ""; }
        const cv = ref.current!;
        await document.fonts.ready; draw(cv, d, link, tall, probe.current ?? undefined, opts(code));
        const bytes = pngWithText(dataUrlBytes(cv.toDataURL("image/png")), rx?.alt || "");
        const a = document.createElement("a");
        a.download = (size === "story" ? d.files?.story : size === "square" ? d.files?.square : undefined) ?? `بطاقة نتيجة ${SIZE_AR[size]} - ادعاء ${cid}.png`;
        a.href = URL.createObjectURL(new Blob([bytes as BlobPart], { type: "image/png" })); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
        noteCopied(cid, size === "story" ? "story" : "square");
        draw(cv, d, link, tall, probe.current ?? undefined, opts("•••-•••"));
      }}>نزّل البطاقة ({SIZE_AR[size]}، النمط {STYLES.find((s) => s.k === style)?.ar})</button>
      {rx?.alt && <button className="btn sm" disabled={blocked} data-alt-copy onClick={async () => {
        try { await navigator.clipboard.writeText(rx.alt); setCopied("alt"); } catch { setCopied("alt-manual"); }
      }}>انسخ النص البديل</button>}
      {copied === "alt" && <div className="msg ok" role="status">نُسخ النص البديل. الصقه في خانة «النص البديل» عند نشر الصورة على إكس أو فيسبوك أو إنستغرام.</div>}
      {copied === "alt-manual" && <div className="share-text" aria-label="النص البديل">{rx?.alt}</div>}
      <button className="btn sm" disabled={blocked} onClick={async () => {
        try { await navigator.clipboard.writeText(shareText(d, link)); setCopied("ok"); } catch { setCopied("manual"); }
        noteCopied(cid, "share");
      }}>انسخ النص للمشاركة</button>
      {blocked && <span className="mu" data-copy-blocked>النسخ والتنزيل بعد «راجعتُ الخصوصية».</span>}
      {copied === "ok" && <div className="msg ok" role="status">نُسخ النص. الصقه في واتساب أو أي محادثة.</div>}
      {copied === "manual" && <div className="share-text" aria-label="نص المشاركة">{shareText(d, link)}</div>}
      <PublishPrompt cid={cid} kinds={CARD_KINDS} />
      {!blocked && extra?.(d, link, probe.current ?? undefined)}
      <span className="mu">لون الحكم بمعناه: الأحمر للخطأ والمفبرك والمضلل، الأخضر للصحيح، والكهرماني لما بينهما. لأحكام الشائعات المعتمدة فقط.</span>
    </section>
  );
}

/** «تقرير الادّعاء»: النص وأول ظهور والظهورات والأدلة بدرجاتها وروابطها والحكم وشرحه، بصيغة Word أو PDF. */
export function ClaimReport({ cid, label = "تقرير الشائعة" }: { cid: number; label?: string }) {
  return <ExportMenu href={`/api/export/claim/${cid}`} title="تقرير الشائعة" label={label} formats={["docx", "print", "text"]} />;
}

// ---------- سير العمل التحريري (البند 14) ----------

const PRI: Record<string, string> = { urgent: "عاجل", high: "مهم", normal: "عادي" };

/** ما يقال عن المراجعة يتبع الإعداد الفعلي، لا افتراضًا. */
export function reviewRule(r: { four_eyes: boolean; approvers: number }, assigned: boolean): string {
  const sole = r.approvers <= 1 ? " ولأن معتمِدًا واحدًا فقط في البرنامج الآن، يُسمح له باعتماد عمله مع تنبيه صريح." : "";
  if (r.four_eyes) return `قاعدة «المراجعة الثنائية» مفعّلة: من كتب الحكم لا يعتمده؛ يعتمده محرّر آخر.${sole}`;
  if (assigned) return `الشائعة في سير العمل: يعتمد حكمها مراجع ثانٍ غير كاتب الحكم.${sole}`;
  return "قاعدة «المراجعة الثنائية» متوقفة: يستطيع كاتب الحكم اعتماده بنفسه. يفعّلها المدير من «الإدارة ← التخزين والإعدادات».";
}

export function WorkflowPanel({ c, onDone }: { c: { id: number; status: string; assignee_id: number | null; priority: string; due_at: string | null }; onDone: () => void }) {
  const [people, setPeople] = useState<{ id: number; name: string }[] | null>(null);
  const [rule, setRule] = useState<{ four_eyes: boolean; approvers: number } | null>(null);
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [reason, setReason] = useState("");
  const [me, setMe] = useState<{ id: number; perms: string[] } | null>(null);
  useEffect(() => {
    api<{ people: { id: number; name: string }[]; four_eyes: boolean; approvers: number }>("/api/workflow/people")
      .then((r) => { setPeople(r.people); setRule({ four_eyes: r.four_eyes, approvers: r.approvers }); }).catch(() => setPeople(null));
    api<{ id: number; access: { effective: string[] } }>("/api/me").then((m) => setMe({ id: m.id, perms: m.access.effective }));
  }, []);
  if (!people || !me) return null;
  const editor = me.perms.includes("verdicts.approve");
  const open = ["new", "assigned", "investigating", "proposed"].includes(c.status);
  const act = async (fn: () => Promise<unknown>, ok: string) => { setMsg(null); try { await fn(); setMsg({ k: "ok", t: ok }); onDone(); } catch (e) { setMsg({ k: "err", t: (e as Error).message }); } };
  const put = (body: object) => act(() => api(`/api/claims/${c.id}/workflow`, { method: "PUT", body }), "حُفظ.");
  const overdue = c.due_at && open && new Date(c.due_at) <= new Date();
  return (
    <section className="card" aria-label="سير العمل">
      <h2>سير العمل</h2>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        <label className="fld" style={{ flex: "1 1 160px" }}>المُسند إليه
          <select className="inp" value={c.assignee_id ?? ""} disabled={!open} onChange={(e) => e.target.value && put({ assignee_id: Number(e.target.value) })}>
            <option value="">— غير مُسند —</option>
            {people.filter((p) => editor || p.id === me.id || p.id === c.assignee_id).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select></label>
        <label className="fld" style={{ flex: "1 1 110px" }}>الأولوية
          <select className="inp" value={c.priority} disabled={!open} onChange={(e) => put({ priority: e.target.value })}>
            {Object.entries(PRI).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      </div>
      {c.due_at && <span className={overdue ? "msg err" : "mu"}>المهلة: {fmtDateTimeAr(c.due_at)}{overdue ? " — تجاوزها" : ""}</span>}
      {rule && <details className="mu"><summary>من يعتمد الحكم؟</summary>{reviewRule(rule, !!c.assignee_id)}</details>}
      {["new", "assigned"].includes(c.status) && <button className="btn sm" onClick={() => act(() => api(`/api/claims/${c.id}/workflow/start`, { method: "POST" }), "بدأ التحقق.")}>ابدأ التحقق</button>}
      {editor && open && (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          <input className="inp" style={{ flex: "1 1 140px" }} placeholder="لماذا لا تستحق التحقق؟" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="لماذا لا تستحق الشائعة التحقق" />
          <button className="btn sm danger" style={{ whiteSpace: "nowrap" }} disabled={reason.trim().length < 3} onClick={() => act(() => api(`/api/claims/${c.id}/workflow/dismiss`, { method: "POST", body: { reason } }), "أُغلقت الشائعة: لا تستحق التحقق.")}>أغلق الشائعة: لا تستحق التحقق</button>
        </div>
      )}
      {msg && <div className={`msg ${msg.k}`}>{msg.t}</div>}
    </section>
  );
}
