// قارئ المادة الموحّد: لوحة جانبية تُوسَّع بالسحب، وملء الشاشة، وصفحة أو نافذة مستقلة.
// يُفتح من أي شاشة (الرصد، القصص، الكيانات) بإضافة ?item=رقم إلى العنوان، فزر الرجوع يغلقه.
import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, type Prefs } from "../api";
import { isNotFound, NotFound } from "../ui/LoadState";
import { publishedParts, type PubTz } from "../lib/time";
import { fmtDateTimeAr } from "../lib/i18n";
import { useCan, useSession } from "../session";
import { useMinWidth } from "../ui/SplitPane";
import { TranslatePanel } from "./Translate";
import { ItemImages } from "./ItemImages";
import { SimilarWarning, firstSimilar, type SimilarRow } from "./IntakeGuard";

/** العرض الذي يُثبَّت فيه القارئ بجانب قائمة الرصد بدل أن يغطيها. */
export const DOCK_WIDTH = 1200;

type Full = {
  id: number; url: string; title: string; text: string; source_title: string; author: string; status: string;
  media?: { type?: string; url?: string }[];
  published_at: string | null; published_date_only?: boolean; published_source?: string; captured_at: string; published_tz?: string; published_tz_label?: string; published_tz_assumed?: boolean; story_id: number | null;
  versions: { version: number; change: string; title: string; captured_at: string; archived: boolean; archive_sha256: string }[];
  diffs: { from: number; to: number; title_changed: boolean; title_before: string; title_after: string; text: { op: string; before: string; after: string }[] }[];
};

const CH: Record<string, string> = { new: "كما نُشر أول مرة", edit: "عدّله الموقع", delete: "حذفه الموقع", restore: "أعاده الموقع" };
const W_KEY = "marsad.reader.width";
const readW = () => { try { return Math.max(360, Number(localStorage.getItem(W_KEY)) || 560); } catch { return 560; } };

/** فتح مادة في القارئ من أي شاشة: يضيف ?item= إلى العنوان (خطوة في سجل الرجوع). */
export function useReader() {
  const [params, setParams] = useSearchParams();
  const loc = useLocation();
  const nav = useNavigate();
  const id = Number(params.get("item")) || null;
  const open = useCallback((itemId: number) => {
    const p = new URLSearchParams(params);
    p.set("item", String(itemId));
    // مادة أخرى والقارئ مفتوح: تُستبدل الخطوة، فالرجوع يعود للقائمة لا يمر بكل مادة
    setParams(p, { replace: !!id, state: { reader: true } });
  }, [params, setParams, id]);
  const close = useCallback(() => {
    if ((loc.state as { reader?: boolean } | null)?.reader) nav(-1);
    else { const p = new URLSearchParams(params); p.delete("item"); setParams(p, { replace: true }); }
  }, [loc.state, nav, params, setParams]);
  return { id, open, close };
}

/** نافذة مستقلة: في برنامج الجهاز نافذة جديدة منه، وفي المتصفح لسان جديد. */
export async function openItemWindow(id: number) {
  const url = `${location.origin}/item/${id}`;
  const tauri = (window as unknown as { __TAURI__?: { webviewWindow?: { WebviewWindow: new (label: string, o: object) => { once: (e: string, f: () => void) => void } } } }).__TAURI__;
  if (tauri?.webviewWindow) {
    try {
      const w = new tauri.webviewWindow.WebviewWindow(`item-${id}-${Date.now()}`, { url, title: "مرصد التحقق — خبر", width: 900, height: 900 });
      w.once("tauri://error", () => window.open(url, "_blank", "noopener"));
      return;
    } catch { /* يُفتح في لسان */ }
  }
  window.open(url, "_blank", "noopener");
}

/** أول خبر يفتحه المستخدم يشطب «اقرأ أول خبر» من «ابدأ من هنا» (علامة في تفضيلاته). */
function useMarkFirstRead(loaded: boolean) {
  const { me, savePrefs } = useSession();
  const done = (me?.preferences as (Prefs & { first_item_read?: boolean }) | undefined)?.first_item_read;
  useEffect(() => {
    if (loaded && me && !done) savePrefs({ first_item_read: true } as unknown as Partial<Prefs>).catch(() => {});
  }, [loaded, me, done, savePrefs]);
}

/** نص الادّعاء من الخبر: العنوان، ويُكمَّل من النص إن كان العنوان أقصر من الحد الأدنى. */
/** نص الخبر دون العنوان مكررًا في أوله (القارئ يأخذ <h1> من الصفحة سطرًا أول): يُحذف السطر المطابق أو شبه المطابق. */
export function stripHeadline(title: string, text: string): string {
  const norm = (x: string) => x.replace(/[\u064B-\u065F\u0670\u0640]/g, "").replace(/[إأآٱ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه")
    .replace(/[^\p{L}\p{N}]+/gu, " ").trim().toLowerCase();
  const t = norm(title || "");
  if (!t || !text) return text;
  const body = text.replace(/^\s+/, "");
  const nl = body.indexOf("\n");
  const first = nl < 0 ? body : body.slice(0, nl);
  const f = norm(first);
  const near = f === t || (f.length >= 8 && (t.startsWith(f) || f.startsWith(t)) && Math.abs(f.length - t.length) <= Math.max(6, t.length * 0.15));
  if (near && nl >= 0) return body.slice(nl + 1).replace(/^\s+/, "");
  if (near) return "";
  if (body.startsWith(title.trim()) && body.length > title.trim().length + 20) return body.slice(title.trim().length).replace(/^[\s.:،\-–—]+/, "");
  return text;
}

export function claimTextFrom(title: string, text: string): string {
  const t = (title || "").trim();
  if (t.length >= 10) return t;
  const extra = (text || "").replace(/\s+/g, " ").trim().slice(0, 240);
  return [t, extra].filter(Boolean).join(" — ");
}

function ItemActions({ it }: { it: Full }) {
  const can = useCan();
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [sim, setSim] = useState<SimilarRow | null>(null);  // «تشبه شائعة موجودة» قبل التسجيل (E2)
  const verify = async (choice: "" | "independent" | "join" = "", checked = false) => {
    setBusy(true); setMsg(null);
    try {
      const text = claimTextFrom(it.title, it.text);
      if (!checked) {
        const { row } = await firstSimilar(text);
        if (row) { setSim(row); return; }
      }
      setSim(null);
      const c = await api<{ id: number; existing?: boolean; joined?: boolean; message?: string }>("/api/claims", { method: "POST", body: {
        text, item_id: it.id, ...(choice ? { on_similar: choice, similar_id: sim?.id, version_url: it.url } : {}) } });
      if (c.joined) { nav(`/claims/${c.id}`, { state: { notice: c.message } }); return; }
      // خبر مرتبط بادّعاء من قبل: يُفتح الادّعاء الموجود، وتقول البطاقة ذلك
      nav(`/claims/${c.id}`, c.existing ? { state: { notice: c.message } } : undefined);
    } catch (e) {
      setMsg({ ok: false, text: `لم تُسجَّل الشائعة: ${(e as Error).message}. جرّب مرة أخرى، أو سجّلها من «الشائعات».` });
    } finally { setBusy(false); }
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(it.url);
      setMsg({ ok: true, text: "نُسخ رابط الخبر الأصلي." });
    } catch {
      setMsg({ ok: false, text: "لم يسمح المتصفح بالنسخ. افتح «الرابط الأصلي» وانسخه من شريط العنوان." });
    }
    setTimeout(() => setMsg(null), 4000);
  };
  return (
    <div className="reader-actions">
      {can("claims.create") && (
        <button className="btn sm pri" onClick={() => verify()} disabled={busy}
          data-hint="يسجّل عنوان الخبر شائعة مرتبطة به، ويفتح بطاقتها لتجمع الأدلة وتقترح الحكم.">{busy ? "يُسجَّل…" : "تحقق من هذا الخبر"}</button>
      )}
      <button className="btn sm" onClick={copy}>انسخ الرابط</button>
      {sim && <SimilarWarning row={sim} busy={busy} onJoin={() => verify("join", true)} onIndependent={() => verify("independent", true)}
        onCancel={() => setSim(null)} />}
      {msg && <span className={`msg ${msg.ok ? "ok" : "err"}`} role="status">{msg.text}</span>}
    </div>
  );
}

export function ItemView({ id, compact }: { id: number; compact?: boolean }) {
  const [it, setIt] = useState<Full | null>(null);
  const [err, setErr] = useState("");
  const [missing, setMissing] = useState(false);
  useEffect(() => { setIt(null); setErr(""); setMissing(false); api<Full>(`/api/items/${id}`).then(setIt).catch((e) => { if (isNotFound(e)) setMissing(true); else setErr(e.message); }); }, [id]);
  useMarkFirstRead(!!it);
  if (missing) return <div className="msg warn" data-notfound>هذا الخبر غير موجود؛ ربما حُذف من الرصد أو أن الرابط غير صحيح.</div>;
  if (err) return <div className="msg err">تعذّر فتح هذا الخبر: {err}. ارجع إلى القائمة وجرّب مرة أخرى.</div>;
  if (!it) return <span className="mu">يُحمَّل…</span>;
  return (
    <article className="reader-body">
      <h2 className="reader-title" dir="auto">{it.title || "(دون عنوان)"}</h2>
      <ItemActions it={it} />
      <span className="mu">
        {it.source_title}{it.author ? ` · ${it.author}` : ""}
        {it.published_at ? <PublishedLine it={it} /> : " · وقت النشر غير معلن"}
        {" · "}رُصد {fmtDateTimeAr(it.captured_at)} ·{" "}
        <a href={it.url} target="_blank" rel="noreferrer noopener">الرابط الأصلي</a>
      </span>
      {it.status === "deleted" && <div className="msg err">حذف الموقع هذا الخبر. ما تراه آخر نسخة رصدناها قبل الحذف.</div>}
      {it.diffs.map((d) => (
        <div key={d.to} className="msg warn" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <b>عدّل الموقع الخبر بعد نشره (من النسخة {d.from} إلى {d.to})</b>
          {d.title_changed && <span>العنوان: <del>{d.title_before}</del> ← <ins>{d.title_after}</ins></span>}
          {d.text.map((x, k) => <span key={k}>{x.before && <del>{x.before}</del>}{x.before && x.after && " ← "}{x.after && <ins>{x.after}</ins>}</span>)}
        </div>
      ))}
      <div className="reader-text" dir="auto">{stripHeadline(it.title, it.text) || "لا نص محفوظ لهذا الخبر؛ افتح الرابط الأصلي."}</div>
      <TranslatePanel kind="item" id={it.id} />
      <ItemImages media={it.media} />
      <section className="reader-versions" aria-labelledby={`v-${it.id}`}>
        <h3 id={`v-${it.id}`}>تعديلات الخبر</h3>
        <span className="mu">يحفظ البرنامج الخبر كما نُشر، وكل تعديل يجريه الموقع عليه لاحقًا، فيبقى الأصل دليلًا حتى لو غُيّر أو حُذف.{!compact && " «النسخة المحفوظة» تفتح الصفحة كما كانت لحظة الرصد."}</span>
        {it.versions.map((v) => (
          <div key={v.version} className="row">
            <span className="f">النسخة {v.version}: {CH[v.change] ?? v.change} · {fmtDateTimeAr(v.captured_at)}</span>
            {v.archived && <a className="btn sm" href={`/api/items/${it.id}/archive/${v.version}`} target="_blank" rel="noreferrer" title={`بصمة SHA-256: ${v.archive_sha256}`}>النسخة المحفوظة</a>}
            {v.archived && <a className="btn sm" href={`/api/items/${it.id}/archive/${v.version}/download`} download
              data-hint="ملف الصفحة الأصلية (.html) كما وصلت، لتقدّمه دليلًا أو تفتحه خارج البرنامج. بصمته تطابق البصمة المسجّلة. يظهر نصها كاملًا، أما الصور والتنسيق فقد لا تظهر.">نزّل الصفحة الأصلية</a>}
          </div>
        ))}
      </section>
    </article>
  );
}

/** مصدر وقت النشر بلغة الصحفي: «وقت النشر كما يعلنه الموقع» بدل «(الوقت من: ما يعلنه الموقع أو المنصة)». */
/** «نُشر 24/11/2026، 9:45 م بتوقيت مصر ⓘ»: ما يوضّح الوقت (مصدره، ووقت جهازك، والبلد المفترض) في تلميح واحد بلا أقواس. */
function PublishedLine({ it }: { it: { published_at: string | null; published_date_only?: boolean; published_source?: string | null } & PubTz }) {
  const { main, notes } = publishedParts(it.published_at, it.published_date_only, it);
  const all = [...notes, ...(it.published_source ? [pubSourceText(it.published_source)] : [])];
  return (
    <>{" · "}نُشر {main}
      {all.length > 0 && <>{" "}<span className="info-tip" tabIndex={0} role="note" title={all.join(" · ")} aria-label={`عن وقت النشر: ${all.join("، ")}`}>ⓘ</span></>}
    </>
  );
}

export function pubSourceText(src: string): string {
  if (src.startsWith("ما يعلنه")) return "وقت النشر كما يعلنه الموقع";
  if (src === "وقت رصدنا") return "لم يُعلن وقت النشر؛ المعروض وقت رصدنا";
  return `وقت النشر من ${src}`;
}

/** أزرار القارئ ومحتواه: يُستعمل في اللوحة العائمة وفي اللوحة الملتصقة بجانب قائمة الرصد. */
function ReaderInner({ id, full, setFull, close }: { id: number; full: boolean; setFull: (v: boolean) => void; close: () => void }) {
  const scroller = useRef<HTMLDivElement>(null);
  useEffect(() => { scroller.current?.scrollTo({ top: 0 }); }, [id]);
  return (
    <div className="reader-scroll" ref={scroller}>
      <div className="reader-bar">
        <button className="btn sm reader-full" onClick={() => setFull(!full)} aria-pressed={full}>{full ? "تصغير" : "ملء الشاشة"}</button>
        <button className="btn sm" onClick={() => openItemWindow(id)} title="للقراءة الطويلة أو للمقارنة بجانب خبر آخر">افتح في تبويب جديد</button>
        <span style={{ flex: 1 }} />
        <button className="btn sm" onClick={close} aria-label="إغلاق (Esc)" title="إغلاق (Esc)">✕ إغلاق</button>
      </div>
      <ItemView id={id} />
    </div>
  );
}

function useEscape(on: boolean, close: () => void) {
  useEffect(() => {
    if (!on) return;
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    addEventListener("keydown", k);
    return () => removeEventListener("keydown", k);
  }, [on, close]);
}

/** هل يُثبَّت القارئ في هذه الشاشة بجانب القائمة (الرصد على شاشة عريضة). */
export function useDockedReader(): boolean {
  const wide = useMinWidth(DOCK_WIDTH);
  const loc = useLocation();
  return wide && loc.pathname === "/live";
}

/** القارئ الملتصق بجانب قائمة الرصد (داخل SplitPane). «ملء الشاشة» يجعله يغطي الصفحة كلها. */
export function DockedReader() {
  const { id, close } = useReader();
  const [full, setFull] = useState(false);
  useEscape(!!id, close);
  if (!id) return null;
  return (
    <aside className={full ? "reader-drawer full" : "reader-dock"} aria-label="قارئ الخبر">
      <ReaderInner id={id} full={full} setFull={setFull} close={close} />
    </aside>
  );
}

/** اللوحة العائمة: تُوسَّع بسحب حافتها، وزر ملء الشاشة، ونافذة مستقلة، وEsc يغلقها. */
export function ReaderDrawer() {
  const { id, close } = useReader();
  const docked = useDockedReader();
  const [w, setW] = useState(readW);
  const [full, setFull] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEscape(!!id && !docked, close);
  if (!id || docked) return null;
  const drag = (e: React.PointerEvent) => {
    e.preventDefault();
    const box = ref.current!.getBoundingClientRect();
    const fromLeft = box.left < innerWidth / 2;  // اللوحة على يسار الشاشة في الواجهة العربية
    const move = (m: PointerEvent) => setW(Math.min(innerWidth - 80, Math.max(360, fromLeft ? m.clientX - box.left : box.right - m.clientX)));
    const up = () => {
      removeEventListener("pointermove", move); removeEventListener("pointerup", up);
      setW((x) => { try { localStorage.setItem(W_KEY, String(x)); } catch { /* */ } return x; });
    };
    addEventListener("pointermove", move); addEventListener("pointerup", up);
  };
  const key = (e: React.KeyboardEvent) => {
    const rtl = document.documentElement.dir === "rtl";
    const d = e.key === "ArrowLeft" ? 1 : e.key === "ArrowRight" ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    setW((x) => { const v = Math.min(innerWidth - 80, Math.max(360, x + (rtl ? d : -d) * 40)); try { localStorage.setItem(W_KEY, String(v)); } catch { /* */ } return v; });
  };
  return (
    <aside ref={ref} className={`reader-drawer${full ? " full" : ""}`} style={full ? undefined : { width: w }} aria-label="قارئ الخبر">
      {!full && <div className="reader-grip" onPointerDown={drag} onKeyDown={key} onDoubleClick={() => { setW(560); try { localStorage.removeItem(W_KEY); } catch { /* */ } }}
        tabIndex={0} role="separator" aria-orientation="vertical" aria-label="اسحب لتغيير عرض اللوحة"
        aria-valuemin={360} aria-valuemax={Math.max(360, innerWidth - 80)} aria-valuenow={Math.round(w)} aria-valuetext={`عرض اللوحة ${Math.round(w)} نقطة. انقر مرتين لإعادة الحجم`}
        title="اسحب لتوسيع اللوحة أو تضييقها (أو الأسهم من لوحة المفاتيح). انقر مرتين لإعادة الحجم" />}
      <ReaderInner id={id} full={full} setFull={setFull} close={close} />
    </aside>
  );
}

/** صفحة مستقلة للمادة (للقراءة الطويلة، أو في نافذة ثانية للمقارنة). */
export function ItemPage() {
  const { id } = useParams();
  if (!/^\d+$/.test(id ?? "")) return <NotFound what="الخبر" back="/live" backLabel="إلى الرصد" />;
  return (
    <section className="card reader-page">
      <div className="reader-bar">
        <button className="btn sm" onClick={() => openItemWindow(Number(id))}>افتح في تبويب جديد</button>
      </div>
      <ItemView id={Number(id)} />
    </section>
  );
}
