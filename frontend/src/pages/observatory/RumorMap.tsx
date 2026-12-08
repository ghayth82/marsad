// خريطة الشائعات: عدد الادّعاءات في كل محافظة (لون واحد بدرجات، ومفتاح، ونافذة عند المرور)، وجدول بديل، وتصدير.
// المحافظة والموضوع يُقترحان من نص الادّعاء ويغيّرهما الصحفي من بطاقة الادّعاء.
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { ExportMenu } from "../../components/ExportMenu";
import { countAr, W } from "../../lib/i18n";
import { DateField } from "../../ui/DateField";
import { LoadState, useLoad } from "../../ui/LoadState";
import { GOVS, VIEW, bins, centroid, labelAt, level, pathOf, shade } from "./jordanMap";

type MapT = { governorates: { name: string; n: number; ids: number[]; claims: { id: number; text: string }[] }[]; unknown: { n: number; ids: number[] };
  topics: { name: string; n: number }[]; total: number; all_topics: string[] };
type Tip = { x: number; y: number; text: string } | null;

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export function RumorMap() {
  const [from, setFrom] = useState(() => iso(new Date(Date.now() - 30 * 864e5)));
  const [to, setTo] = useState("");
  const [topic, setTopic] = useState("");
  const [pick, setPick] = useState<string | null>(null);
  const [tip, setTip] = useState<Tip>(null);
  const bad = !!(from && to && to < from);
  const q = new URLSearchParams({ ...(from ? { from } : {}), ...(to ? { to } : {}), ...(topic ? { topic } : {}) }).toString();
  const l = useLoad(() => (bad ? Promise.reject(new Error("تاريخ النهاية قبل البداية")) : api<MapT>(`/api/observatory/map?${q}`)), [q], { keep: true });
  const d = l.data;
  const by = useMemo(() => new Map((d?.governorates ?? []).map((g) => [g.name, g])), [d]);
  const max = Math.max(0, ...(d?.governorates ?? []).map((g) => g.n));
  const b = bins(max);
  const chosen = pick ? by.get(pick) : null;
  return (
    <div className="cols">
      <div className="grow">
        <section className="card" aria-labelledby="mp-h">
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <h2 id="mp-h" style={{ flex: 1 }}>خريطة الشائعات حسب المحافظة</h2>
            <ExportMenu href="/api/observatory/map/export" title="تصدير الخريطة (جدول المحافظات)" formats={["xlsx", "print", "csv", "text"]}
              params={{ from, to, topic }} />
          </div>
          <div className="ob-filters">
            <DateField label="من" value={from} max={to || undefined} onChange={setFrom} />
            <DateField label="إلى" value={to} min={from || undefined} onChange={setTo} hint="حتى اليوم" />
            <label className="fld">الموضوع
              <select className="inp" value={topic} onChange={(e) => { setTopic(e.target.value); setPick(null); }}>
                <option value="">كل الموضوعات</option>
                {(d?.all_topics ?? []).map((t) => <option key={t}>{t}</option>)}
              </select></label>
          </div>
          {bad && <div className="msg err">تاريخ النهاية قبل البداية.</div>}
          {!d ? <LoadState l={l} what="الخريطة" /> : (
            <>
              {l.error && <LoadState l={l} what="الخريطة" />}
              <div className="ob-map" onMouseLeave={() => setTip(null)}>
                <svg viewBox={`0 0 ${VIEW.w} ${VIEW.h}`} role="img" aria-labelledby="mp-h mp-desc">
                  <desc id="mp-desc">خريطة مبسّطة لمحافظات الأردن، كل محافظة ملوّنة بعدد الادّعاءات فيها. الجدول أدناه يعرض الأرقام نفسها.</desc>
                  {GOVS.map((g) => {
                    const n = by.get(g.name)?.n ?? 0;
                    const on = pick === g.name;
                    return (
                      <path key={g.name} d={pathOf(g)} fill={shade(level(n, b), b.length)} stroke={on ? "var(--tx)" : "var(--mu)"}
                        strokeWidth={on ? 2.5 : 0.8} strokeLinejoin="round" tabIndex={0} role="button" data-gov={g.name}
                        aria-label={`${g.name}: ${countAr(n, W.claim)}`} aria-pressed={on} style={{ cursor: "pointer", outline: "none" }}
                        onMouseMove={(e) => setTip({ x: e.clientX, y: e.clientY, text: `${g.name}\n${countAr(n, W.claim)}` })}
                        onFocus={(e) => { const r = (e.target as SVGPathElement).getBoundingClientRect(); setTip({ x: r.left + r.width / 2, y: r.top + r.height / 2, text: `${g.name}\n${countAr(n, W.claim)}` }); }}
                        onBlur={() => setTip(null)}
                        onClick={() => setPick(on ? null : g.name)}
                        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setPick(on ? null : g.name); } }} />
                    );
                  })}
                  {GOVS.filter((g) => g.leader).map((g) => {
                    const [x, y] = labelAt(g), [cx, cy] = centroid(g);
                    return <line key={`l${g.name}`} x1={x + 27} y1={y - 3} x2={cx} y2={cy} stroke="var(--mu)" strokeWidth={0.8} pointerEvents="none" />;
                  })}
                  {GOVS.map((g) => {
                    const [x, y] = labelAt(g);
                    const n = by.get(g.name)?.n ?? 0;
                    const dark = !g.leader && level(n, b) >= Math.max(2, b.length - 1);
                    if (g.leader) {  // عمود الأسماء الصغيرة: سطر واحد «الاسم العدد» خارج الحدود
                      return <text key={g.name} x={x} y={y} textAnchor="middle" fontSize={11} fill="var(--tx)" pointerEvents="none"
                        style={{ fontWeight: 600 }}>{`${g.name} ${n}`}</text>;
                    }
                    return (
                      <text key={g.name} x={x} y={y} textAnchor="middle" fontSize={11}
                        fill={dark ? "var(--onac)" : "var(--tx)"} pointerEvents="none" style={{ fontWeight: 600 }}>
                        <tspan x={x}>{g.name}</tspan><tspan x={x} dy="1.2em">{n}</tspan>
                      </text>
                    );
                  })}
                </svg>
                {tip && <div role="status" className="ob-tip" style={{ left: tip.x + 12, top: tip.y + 12 }}>{tip.text}</div>}
              </div>
              <div className="ob-legend" aria-label="مفتاح الألوان">
                <span><i style={{ background: shade(0, b.length) }} />لا ادّعاءات</span>
                {b.map((x, i) => <span key={i}><i style={{ background: shade(i + 1, b.length) }} />{x.from === x.to ? x.from : `${x.from}–${x.to}`}</span>)}
              </div>
              <span className="mu">الأشكال مبسّطة وتقريبية للتوضيح، وليست حدودًا رسمية. {countAr(d.unknown.n, W.claim)} بلا محافظة محددة.</span>
            </>
          )}
        </section>
        {d && (
          <section className="card" aria-labelledby="mp-t">
            <h2 id="mp-t">الأرقام في جدول</h2>
            <div className="tw"><table>
              <caption className="sr-only">عدد الادّعاءات في كل محافظة</caption>
              <thead><tr><th scope="col">المحافظة</th><th scope="col">عدد الادّعاءات</th><th scope="col">النسبة</th></tr></thead>
              <tbody>
                {[...d.governorates].sort((a, z) => z.n - a.n).map((g) => (
                  <tr key={g.name}><th scope="row" style={{ fontWeight: 400, color: "var(--tx)" }}>
                    <button type="button" className="linkish" onClick={() => setPick(g.name)} disabled={!g.n}>{g.name}</button></th>
                    <td>{g.n}</td><td>{d.total ? `${Math.round((100 * g.n) / d.total)}%` : "—"}</td></tr>
                ))}
                <tr><th scope="row" style={{ fontWeight: 400, color: "var(--mu)" }}>غير محددة</th><td>{d.unknown.n}</td>
                  <td>{d.total ? `${Math.round((100 * d.unknown.n) / d.total)}%` : "—"}</td></tr>
              </tbody>
            </table></div>
          </section>
        )}
      </div>
      <div className="side">
        <section className="card" aria-labelledby="mp-s">
          <h2 id="mp-s">{chosen ? chosen.name : "اختر محافظة"}</h2>
          {!chosen && <span className="mu">انقر محافظة على الخريطة أو في الجدول لترى ادّعاءاتها.</span>}
          {chosen && !chosen.n && <span className="mu">لا ادّعاءات في هذه الفترة.</span>}
          {chosen && chosen.claims.map((c) => <div key={c.id} className="row"><Link className="f" to={`/claims/${c.id}`}>{c.text}</Link></div>)}
          {chosen && chosen.n > chosen.claims.length && <span className="mu">وغيرها {countAr(chosen.n - chosen.claims.length, W.claim)}.</span>}
        </section>
        {d && (
          <section className="card" aria-labelledby="mp-tp">
            <h2 id="mp-tp">حسب الموضوع</h2>
            {d.topics.filter((t) => t.n).length === 0 && <span className="mu">لا ادّعاءات في هذه الفترة.</span>}
            {d.topics.filter((t) => t.n).sort((a, z) => z.n - a.n).map((t) => (
              <button key={t.name} type="button" className={`ob-topic${topic === t.name ? " on" : ""}`} onClick={() => setTopic(topic === t.name ? "" : t.name)} aria-pressed={topic === t.name}>
                <span>{t.name}</span>
                <span className="ob-bar"><span style={{ width: `${(100 * t.n) / Math.max(1, ...d.topics.map((x) => x.n))}%` }} /></span>
                <b>{t.n}</b>
              </button>
            ))}
            <span className="mu">المحافظة والموضوع يُقترحان من نص الادّعاء، ويغيّرهما الصحفي من بطاقة الادّعاء.</span>
          </section>
        )}
      </div>
    </div>
  );
}
