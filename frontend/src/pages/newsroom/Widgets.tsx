// قطع صغيرة تُركَّب في هيكل البرنامج (K5): شريط المساحة التجريبية، تسليم المناوبة في الرئيسية، والمحتوى القاسي.
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { fmtDateTimeAr } from "../../lib/i18n";
import { useSession } from "../../session";

/** «مساحة تجريبية — لا شيء هنا حقيقي»: شريط دائم ما دامت البيانات التجريبية محمّلة. */
export function SampleBand() {
  const { me } = useSession();
  const [band, setBand] = useState<{ band: string; can_remove?: boolean }>({ band: "" });
  useEffect(() => { if (me) api<{ band: string; can_remove?: boolean }>("/api/newsroom/band").then(setBand).catch(() => setBand({ band: "" })); }, [me]);
  if (!band.band) return null;
  // رابط الإزالة لمن يملكها وحده (r1 #7، r2 P2-1)؛ غيره يرى أن مدير البرنامج يزيلها
  return <div className="msg warn" role="status" data-sample-band style={{ borderRadius: 0, textAlign: "center", fontWeight: 700 }}>
    {band.band} · {band.can_remove ? <Link to="/admin/data/sample">أزلها وعُد إلى البرنامج الحقيقي</Link> : <span>يزيلها مدير البرنامج</span>}</div>;
}

type H = { id: number; author: string; note: string; lines: string[]; created_at: string; to: string };

/** تسليمات المناوبة التي تنتظر «استلمتُ» (الرئيسية). تبقى حتى يضغطها المستلِم. */
export function PendingHandoffs() {
  const [rows, setRows] = useState<H[]>([]);
  const load = () => api<{ pending: H[] }>("/api/newsroom/handoffs").then((r) => setRows(r.pending)).catch(() => setRows([]));
  useEffect(() => { void load(); }, []);
  if (!rows.length) return null;
  return (
    <section className="card" aria-label="تسليم المناوبة" data-pending-handoff>
      <h2>تسليم المناوبة</h2>
      {rows.map((h) => (
        <div key={h.id} style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <span className="mu">من {h.author} · {fmtDateTimeAr(h.created_at)}</span>
          {h.lines.length ? <ul style={{ margin: 0 }}>{h.lines.map((x, i) => <li key={i}>{x}</li>)}</ul> : <span className="mu">لا شيء مفتوح باسمه.</span>}
          {h.note && <p dir="auto" style={{ margin: 0 }}><b>ملاحظة:</b> {h.note}</p>}
          <button className="btn sm pri" style={{ alignSelf: "flex-start" }} onClick={() => api(`/api/newsroom/handoffs/${h.id}/receive`, { method: "POST" }).then(load)}>استلمتُ</button>
        </div>
      ))}
    </section>
  );
}

let graphicSet: Promise<Set<string>> | null = null;
export function graphicHashes(refresh = false): Promise<Set<string>> {
  if (!graphicSet || refresh) graphicSet = api<{ hashes: string[] }>("/api/newsroom/graphic").then((r) => new Set(r.hashes)).catch(() => new Set<string>());
  return graphicSet;
}

/** صورة أو فيديو قد يكون قاسيًا: مموّه ورمادي وصوته مكتوم حتى يُضغط، إن عُلّم «محتوى قاسٍ» وكان التفضيل مفعّلًا. */
export function GraphicGuard({ sha256, children, compact }: { sha256: string; children: ReactNode; compact?: boolean }) {
  const { me } = useSession();
  const [flagged, setFlagged] = useState(false);
  const [shown, setShown] = useState(false);
  const [rest, setRest] = useState(false);
  useEffect(() => { graphicHashes().then((s) => setFlagged(s.has(sha256.toLowerCase()))); }, [sha256]);
  const ap = me?.preferences.appearance;
  const blur = flagged && ap?.blur_graphic !== false && !shown;
  useEffect(() => {
    const mins = ap?.break_minutes ?? 0;
    if (!flagged || !shown || !mins) return;
    const t = setTimeout(() => setRest(true), mins * 60_000);
    return () => clearTimeout(t);
  }, [flagged, shown, ap?.break_minutes]);
  return (
    <div style={{ position: "relative" }} data-graphic={flagged ? "1" : "0"}>
      <div style={blur ? { filter: "blur(18px) grayscale(1)", pointerEvents: "none" } : undefined} aria-hidden={blur || undefined}>{children}</div>
      {blur && <button type="button" className="btn sm" onClick={() => setShown(true)}
        style={{ position: "absolute", inset: compact ? 0 : "40% 20% auto", margin: "auto", height: "auto", whiteSpace: "normal" }}>
        محتوى قاسٍ — اضغط للعرض</button>}
      {rest && <div className="msg" role="status">مضى وقت مع محتوى قاسٍ. خذ استراحة قصيرة إن استطعت.</div>}
    </div>
  );
}

/** زر «محتوى قاسٍ» لمن يفحص الملف. */
export function GraphicToggle({ sha256 }: { sha256: string }) {
  const [on, setOn] = useState<boolean | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { graphicHashes().then((s) => setOn(s.has(sha256.toLowerCase()))); }, [sha256]);
  if (on === null) return null;
  return (
    <span style={{ display: "inline-flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
      <label className="chk" title="يُموَّه ويُكتم صوته أينما ظهر، ويُنبَّه من تُرسله إليه"><input type="checkbox" checked={on} onChange={async (e) => {
        setErr("");
        try { await api("/api/newsroom/graphic", { method: "PUT", body: { sha256, on: e.target.checked } }); setOn(e.target.checked); await graphicHashes(true); }
        catch (x) { setErr((x as Error).message); }
      }} />محتوى قاسٍ</label>
      {on && <span className="mu" style={{ fontSize: 12 }}>نبّه زميلك قبل أن ترسله إليه.</span>}
      {err && <span className="msg err">{err}</span>}
    </span>
  );
}
