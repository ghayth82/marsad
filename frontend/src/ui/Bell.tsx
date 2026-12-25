// جرس التنبيهات في الشريط العلوي: تنبيهات هذا المستخدم وحده، كل واحد رابط يفتح مكانه، وعدد غير المقروء.
import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../api";
import { visibleInterval } from "../lib/visible";
import { countAr, fmtDateTimeAr, W } from "../lib/i18n";

type Note = { id: number; kind: string; text: string; link: string; external: boolean; read: boolean; created_at: string };
type Data = { unread: number; items: Note[] };

/** «تنبيه واحد غير مقروء»، «تنبيهان غير مقروءين»، «3 تنبيهات غير مقروءة»، «11 تنبيهًا غير مقروء». */
export function unreadText(n: number): string {
  const a = Math.abs(Math.trunc(n)), r = a % 100;
  const adj = a === 2 ? "غير مقروءين" : (a >= 3 && a <= 10) || (a > 100 && r >= 3 && r <= 10) ? "غير مقروءة" : "غير مقروء";
  return `${countAr(a, W.alert)} ${adj}`;
}

export function Bell({ en }: { en?: boolean }) {
  const [data, setData] = useState<Data | null>(null);
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const nav = useNavigate();
  const loc = useLocation();

  const load = useCallback(() => {
    api<Data>("/api/me/notifications").then((d) => { setData(d); setErr(""); })
      .catch(() => setErr("تعذّر تحميل التنبيهات. تحقّق من الاتصال ثم أعد فتح القائمة."));
  }, []);
  useEffect(() => visibleInterval(load, 60000), [load]);  // الصفحة مخفية: لا استطلاع، ومرة حين تعود
  useEffect(() => { setOpen(false); }, [loc.pathname]);
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    addEventListener("pointerdown", away);
    addEventListener("keydown", esc);
    return () => { removeEventListener("pointerdown", away); removeEventListener("keydown", esc); };
  }, [open]);

  const markRead = async (n: Note) => {
    if (!n.read) {
      setData((d) => d && { unread: Math.max(0, d.unread - 1), items: d.items.map((x) => (x.id === n.id ? { ...x, read: true } : x)) });
      api(`/api/me/notifications/${n.id}/read`, { method: "POST" }).catch(() => {});
    }
  };
  const go = (n: Note) => {
    markRead(n);
    setOpen(false);
    if (!n.link) return;
    if (n.external) window.open(n.link, "_blank", "noopener");
    else nav(n.link);
  };
  const readAll = async () => {
    await api("/api/me/notifications/read-all", { method: "POST" }).catch(() => {});
    load();
  };

  const unread = data?.unread ?? 0;
  const label = en ? "Notifications" : "التنبيهات";
  return (
    <div className="bell" ref={box}>
      <button className="mode-btn bell-btn" aria-label={unread ? `${label}: ${unreadText(unread)}` : label}
        aria-expanded={open} aria-haspopup="true" onClick={() => { setOpen(!open); if (!open) load(); }}
        data-hint={open ? undefined : "تنبيهاتك: ما أُسند إليك، وما يخص عملك من تعطّل المصادر أو عودة الشائعات."}>
        <svg className="ic" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M6 16V11a6 6 0 0112 0v5l2 2H4zM10 20a2 2 0 004 0" />
        </svg>
        {unread > 0 && <span className="bell-n" aria-hidden="true">{unread > 99 ? "99+" : unread}</span>}
      </button>
      {open && (
        <div className="bell-pop" role="region" aria-label={label}>
          <div className="bell-head">
            <b>{label}</b>
            <span className="mu">{unread ? unreadText(unread) : "لا جديد"}</span>
            <span style={{ flex: 1 }} />
            {unread > 0 && <button className="linkish" onClick={readAll}>علّمها كلها مقروءة</button>}
          </div>
          {err && <div className="msg err">{err}</div>}
          {data && !data.items.length && <p className="mu" style={{ margin: 0 }}>لا تنبيهات لك الآن. ستظهر هنا حين يُسند إليك عمل أو يحدث ما يخصك.</p>}
          <ul className="bell-list">
            {data?.items.map((n) => (
              <li key={n.id} className={n.read ? "read" : "unread"}>
                {n.link ? (
                  <a href={n.link} onClick={(e) => { e.preventDefault(); go(n); }} target={n.external ? "_blank" : undefined} rel={n.external ? "noreferrer noopener" : undefined}>
                    <span className="bell-tx">{n.text}</span>
                    <span className="mu bell-at">{fmtDateTimeAr(n.created_at)}</span>
                  </a>
                ) : (
                  <button className="linkish" onClick={() => markRead(n)}>
                    <span className="bell-tx">{n.text}</span>
                    <span className="mu bell-at">{fmtDateTimeAr(n.created_at)}</span>
                  </button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
