// البحث العام: نتائج من كل الأنواع مجمّعة، كل نوع بعنوانه وعدده، وكل نتيجة رابط يفتح مكانها.
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { countAr, fmtDateAr, W } from "../lib/i18n";
import { labelPill } from "./claims/Rumors";

type Hit = { id: number; title: string; sub: string; at: string | null; link: string; count?: number;
  verdict?: { label: string; sublabel: string; proposed: boolean } | null };
type Group = { key: string; label: string; items: Hit[]; total: number; more: string | null;
  answer?: { claim_id: number; label: string; date: string; link: string; text: string; title: string } };
type Res = { q: string; groups: Group[]; total: number };

export function Search() {
  const [params, setParams] = useSearchParams();
  const q = (params.get("q") ?? "").trim();
  const [text, setText] = useState(q);
  const [res, setRes] = useState<Res | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { setText(q); }, [q]);
  useEffect(() => {
    if (!q) { setRes(null); return; }
    let live = true;
    setBusy(true); setErr("");
    api<Res>(`/api/search/all?q=${encodeURIComponent(q)}`)
      .then((r) => { if (live) setRes(r); })
      .catch((e) => { if (live) setErr(`تعذّر البحث: ${(e as Error).message}. تحقّق من الاتصال وجرّب مرة أخرى.`); })
      .finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
  }, [q]);

  return (
    <div className="search-page">
      <form className="card" role="search" onSubmit={(e) => { e.preventDefault(); if (text.trim()) setParams({ q: text.trim() }); }}
        style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center" }}>
        <input className="inp" style={{ flex: "1 1 280px" }} type="search" value={text} onChange={(e) => setText(e.target.value)}
          placeholder="اكتب كلمة: اسم، مكان، رقم، جملة من خبر…" aria-label="ابحث في كل شيء" autoFocus={!q} />
        <button className="btn pri" disabled={!text.trim()}>ابحث</button>
        {res && res.groups.length > 0 && <span className="mu" aria-live="polite">{countAr(res.total, W.result)}</span>}
      </form>
      {!q && <p className="mu">ابحث في الأخبار والشائعات والتحقيقات والمصادر والأشخاص والجهات والقصص والملفات المفحوصة معًا. البحث يتجاهل الهمزات والتشكيل و«ال» وما يلتصق بالكلمة: «المدارس» تجد «للمدارس» و«بالمدارس».</p>}
      {busy && <span className="mu">يُبحث…</span>}
      {err && <div className="msg err">{err}</div>}
      {res && !busy && res.groups.length === 0 && (
        <section className="card empty">
          <span>لا نتائج لـ«{q}». جرّب كلمة أخرى.</span>
          <span className="mu">نصيحة: كلمة واحدة مميزة (اسم أو مكان) تعطي نتائج أكثر من جملة كاملة.</span>
        </section>
      )}
      {/* «هل تحققنا من هذا؟» أولًا: سطر الجواب من أقرب شائعة محسومة (r2 P2-15) */}
      {res?.groups.find((g) => g.answer)?.answer && (() => { const a = res.groups.find((g) => g.answer)!.answer!; return (
        <Link to={a.link} className="msg ok" data-search-answer style={{ textDecoration: "none" }}>
          <b>{a.text}</b> <span className="mu">«{a.title.slice(0, 120)}»</span></Link>); })()}
      <div className="search-groups">
        {res?.groups.map((g) => (
          <section key={g.key} className="card" aria-labelledby={`sg-${g.key}`}>
            <div className="search-head">
              <h2 id={`sg-${g.key}`}>{g.label}</h2>
              <span className="pill p-n">{countAr(g.total, W.result)}</span>
              <span style={{ flex: 1 }} />
              {g.more && g.total > g.items.length && <Link className="btn sm" to={g.more}>عرض الكل</Link>}
            </div>
            {g.items.map((h) => (
              <div key={`${g.key}-${h.id}`} className="row">
                <span className="f">
                  <Link to={h.link} className="clamp2">{h.title}</Link>
                  {(h.sub || h.at) && <span className="mu">{[h.sub, h.at ? fmtDateAr(h.at) : ""].filter(Boolean).join(" · ")}</span>}
                </span>
                {h.verdict && <span className={`pill ${h.verdict.proposed ? "p-n" : labelPill(h.verdict.label)}`} data-verdict
                  title={h.verdict.sublabel || undefined}>{h.verdict.label} · {h.verdict.proposed ? "حكم مقترح" : "حكم معتمد"}</span>}
                {g.key === "claims" && !h.verdict && <span className="pill p-n" data-verdict>بلا حكم بعد</span>}
              </div>
            ))}
          </section>
        ))}
      </div>
    </div>
  );
}
