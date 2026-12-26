// أشرطة الميدان والجهاز (K4): الجهاز دون إنترنت (شريط واحد لا تنبيه لكل مصدر)، «اتصال محدود»، ساعة الجهاز غير مضبوطة،
// العمل دون اتصال بالهوية المحفوظة، «توقيتك» حين يسافر الصحفي، ولمدير البرنامج في الرئيسية: إصدار جديد، ولا نسخة خارجية.
import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api } from "../api";
import { useSession } from "../session";
import { fmtDateTimeAr, tzAr } from "../lib/i18n";
import { setMeteredHint } from "../lib/netsave";
import { useVisibleInterval } from "../lib/visible";

export type OpsStatus = {
  offline: boolean; offline_since: string | null; metered: boolean; version: string; newsroom_tz: string; newsroom_tz_ar: string;
  clock: { skew_s: number | null; bad: boolean; text: string };
  update_available?: { version: string; notes?: string } | null; update_state?: string | null;
  backup_reminder?: { text: string; detail?: string } | null;
};

export function deviceZone(): string {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch { return ""; }
}

/** «(14:00 بتوقيت عمّان)» بجانب موعد، حين تختلف منطقة الجهاز عن غرفة الأخبار. */
export function newsroomSuffix(iso: string | null | undefined, newsroomTz: string, deviceTz = deviceZone()): string {
  if (!iso || !newsroomTz || !deviceTz || deviceTz === newsroomTz) return "";
  try {
    const t = new Intl.DateTimeFormat("ar", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: newsroomTz, numberingSystem: "latn" }).format(new Date(iso));
    return ` (${t} بتوقيت ${tzAr(newsroomTz)})`;
  } catch { return ""; }
}

export function OpsBanner() {
  const { me } = useSession();
  const loc = useLocation();
  const [s, setS] = useState<OpsStatus | null>(null);
  const offlineMode = !!me?.offline_identity;
  useVisibleInterval(() => {
    if (!me || offlineMode) return;
    api<OpsStatus>("/api/ops/status").then((x) => { setS(x); setMeteredHint(x.metered); }).catch(() => {});
  }, 5 * 60_000, [me?.id, offlineMode]);
  if (!me) return null;
  const devTz = deviceZone();
  const travelling = !!s && !!devTz && devTz !== s.newsroom_tz;
  const home = loc.pathname === "/";
  return (
    <>
      {offlineMode && (
        <div className="msg warn app-banner" role="region" aria-label="دون اتصال" data-banner="offline-mode">
          <span style={{ flex: 1 }}>دون اتصال: يعمل الآن «التقط من الميدان» والدليل فقط. اللقطات تبقى على جهازك وتُرفع وحدها حين يعود الاتصال.</span>
          <Link className="btn sm pri" to="/field">التقط من الميدان</Link>
        </div>
      )}
      {s?.offline && (
        <div className="msg warn app-banner" role="region" aria-label="الجهاز دون إنترنت" data-banner="device-offline">
          <span style={{ flex: 1 }}>الجهاز الذي يعمل عليه البرنامج دون إنترنت{s.offline_since ? ` منذ ${fmtDateTimeAr(s.offline_since)}` : ""}: الرصد متوقف، ولن تصل تنبيهات «توقف رصد المصدر» بسبب الانقطاع. يعود وحده حين يعود الاتصال.</span>
        </div>
      )}
      {s?.clock.bad && (
        <div className="msg err app-banner" role="region" aria-label="ساعة الجهاز" data-banner="clock">
          <span style={{ flex: 1 }}>{s.clock.text}</span>
        </div>
      )}
      {(s?.metered || travelling) && (
        <div className="row app-pills" style={{ gap: 6, justifyContent: "flex-start" }} data-banner="pills">
          {s?.metered && <span className="pill p-warn" title="إعادة فحص المواد للمرتبطة بشائعة فقط، والمصادر أبطأ، ولا تنزيل نماذج">اتصال محدود</span>}
          {travelling && <span className="pill p-n" title={`المواعيد في البرنامج بتوقيت ${s?.newsroom_tz_ar}`}>توقيتك: {tzAr(devTz) || devTz} · غرفة الأخبار: {s?.newsroom_tz_ar}</span>}
        </div>
      )}
      {home && s?.update_available && (
        <div className="msg app-banner app-chip" role="region" aria-label="إصدار جديد" data-banner="update">
          <span style={{ flex: 1 }}>إصدار جديد متاح: {s.update_available.version} (هذا {s.version}).</span>
          <Link className="btn sm" to="/admin/system/updates">التحديث</Link>
        </div>
      )}
      {home && s?.backup_reminder && (
        <div className="msg warn app-banner app-chip" role="region" aria-label="نسخة على قرص خارجي" data-banner="external-backup">
          <span style={{ flex: 1 }}>{s.backup_reminder.text}. {s.backup_reminder.detail ?? ""}</span>
          <Link className="btn sm" to="/admin/data/backup">النسخ الاحتياطي</Link>
        </div>
      )}
    </>
  );
}

/** صفحة لا تعمل دون اتصال (العمل بالهوية المحفوظة على الجهاز). */
export function NeedsConnection() {
  return (
    <section className="card" role="status" data-needs-connection style={{ maxWidth: 640 }}>
      <h2>هذه الصفحة تحتاج اتصالًا</h2>
      <span className="mu">لا اتصال بالخادم الآن. دون اتصال يعمل «التقط من الميدان» (تبقى اللقطات على جهازك وتُرفع حين يعود الاتصال) والدليل.</span>
      <div className="row" style={{ gap: 8 }}>
        <Link className="btn pri" to="/field">التقط من الميدان</Link>
        <Link className="btn" to="/help">الدليل</Link>
      </div>
    </section>
  );
}
