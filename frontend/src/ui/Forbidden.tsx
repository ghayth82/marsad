// صفحة لا يملك المستخدم صلاحيتها: يُقال له ذلك بوضوح بدل أن يُعاد إلى الرئيسية بصمت.
import { Link } from "react-router-dom";

export function Forbidden({ what }: { what?: string }) {
  return (
    <section className="card" role="alert" aria-label="لا صلاحية" style={{ maxWidth: 560 }}>
      <h2>ليست لديك صلاحية لفتح هذه الصفحة</h2>
      <p className="mu" style={{ margin: 0 }}>{what ? `«${what}» ` : "هذه الصفحة "}تحتاج صلاحية لا يملكها حسابك. إن كنت تحتاجها في عملك، اطلبها من مدير البرنامج.</p>
      <div><Link className="btn sm" to="/">إلى الرئيسية</Link></div>
    </section>
  );
}
