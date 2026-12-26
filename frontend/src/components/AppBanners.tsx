// أشرطة تظهر في كل الشاشات لا في «تفضيلاتي» وحدها: التحقق بخطوتين الإلزامي، والإعداد الأول للمدير.
import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api } from "../api";
import { useSession } from "../session";
import { bannerHidden, hideBanner } from "../lib/introVisits";

export type Readiness = { checks: { key: string; ok: boolean; title: string; detail: string; fix: string; fix_label: string; ack?: string | null }[];
  done: number; total: number; wizard_open: boolean; state: Record<string, boolean>;
  steps?: { key: string; title: string; done: boolean }[]; steps_done?: number };

/** تغييرات «واجهة كبيرة وبسيطة»: خط 130٪، عربية ميسّرة، تباين عالٍ، أزرار 48 بكسل، واللوحات الثانوية مطوية. */
export function bigModeChanges(on: boolean) {
  return on ? { font_scale: 1.3, appearance: { big: true, easy: true, contrast: true } }
    : { font_scale: 1, appearance: { big: false, easy: false, contrast: false } };
}

export function AppBanners() {
  const { me } = useSession();
  const loc = useLocation();
  const [setup, setSetup] = useState<Readiness | null>(null);
  const [hideSetup, setHideSetup] = useState(() => bannerHidden("setup"));
  const isAdmin = !!me && ["users.manage", "system.manage"].some((p) => me.access.effective.includes(p));
  useEffect(() => {
    if (!isAdmin) return;
    api<Readiness>("/api/onboarding/readiness").then(setSetup).catch(() => setSetup(null));
  }, [isAdmin, loc.pathname === "/admin/setup"]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!me) return null;
  const need2fa = me.totp_required && !me.totp_enabled;
  const onHealth = loc.pathname.startsWith("/admin/setup");
  return (
    <>
      {need2fa && !loc.pathname.startsWith("/me") && (
        <div className="msg warn app-banner" role="region" aria-label="التحقق بخطوتين إلزامي" data-banner="2fa">
          <span style={{ flex: 1 }}>المدير جعل التحقق بخطوتين إلزاميًا لدورك. فعّله الآن؛ يأخذ دقيقة واحدة بتطبيق على هاتفك.</span>
          <Link className="btn sm pri" to="/me#security">فعّله الآن</Link>
        </div>
      )}
      {setup?.wizard_open && !onHealth && !hideSetup && (
        // سطر واحد قصير يُخفى حتى الجلسة القادمة (r2 P2-6)
        <div className="msg app-banner app-chip" role="region" aria-label="إعداد البرنامج" data-banner="setup">
          <button type="button" className="btn sm ghost chip-x" aria-label="أخفِ شريط الإعداد حتى الجلسة القادمة" title="أخفِه حتى الجلسة القادمة"
            onClick={() => { hideBanner("setup"); setHideSetup(true); }}>✕</button>
          <span style={{ flex: 1 }}>أكمل إعداد البرنامج لغرفة أخبارك: خطوات الإعداد {setup.steps_done ?? 0} من {setup.steps?.length ?? 7} · فحوص الجاهزية {setup.done} من {setup.total}. كلها اختيارية.</span>
          <Link className="btn sm pri" to="/admin/setup">أكمل الإعداد</Link>
        </div>
      )}
    </>
  );
}
