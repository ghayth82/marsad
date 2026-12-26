// صفحة لا يملك المستخدم صلاحيتها: يُقال له ذلك بوضوح بدل أن يُعاد إلى الرئيسية بصمت.
// وإن كانت الصفحة لميزة أطفأها المدير («الإدارة ← المزايا») يُقال ذلك لا «لا صلاحية».
import { Link, useLocation } from "react-router-dom";
import { useSession } from "../session";

export function Forbidden({ what }: { what?: string }) {
  const loc = useLocation();
  const { me } = useSession();
  const off = (me?.access.features_hidden ?? []).find((p) => loc.pathname === p || loc.pathname.startsWith(p + "/"));
  if (off) {
    const admin = !!me && ["users.manage", "system.manage"].some((p) => me.access.effective.includes(p));
    return (
      <section className="card" role="status" aria-label="ميزة مطفأة" style={{ maxWidth: 560 }} data-feature-off>
        <h2>هذه الميزة مطفأة في البرنامج</h2>
        <p className="mu" style={{ margin: 0 }}>أطفأها المدير من «الإدارة ← المزايا» لأن غرفة الأخبار لا تستعملها الآن. بياناتها محفوظة كما هي، وتعود متى أُعيد تشغيلها.</p>
        <div style={{ display: "flex", gap: 8 }}>
          {admin && <Link className="btn sm pri" to="/admin/features">المزايا</Link>}
          <Link className="btn sm" to="/">إلى الرئيسية</Link>
        </div>
      </section>
    );
  }
  return (
    <section className="card" role="alert" aria-label="لا صلاحية" style={{ maxWidth: 560 }}>
      <h2>ليست لديك صلاحية لفتح هذه الصفحة</h2>
      <p className="mu" style={{ margin: 0 }}>{what ? `«${what}» ` : "هذه الصفحة "}تحتاج صلاحية لا يملكها حسابك. إن كنت تحتاجها في عملك، اطلبها من مدير البرنامج.</p>
      <div><Link className="btn sm" to="/">إلى الرئيسية</Link></div>
    </section>
  );
}
