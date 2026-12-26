// «الإدارة ← الإعداد الأول» (E5، r2 P2-7): صفحة وحدها للخطوات السبع وفحوص الجاهزية العشرة، لا وسط «صحة النظام» التقنية.
import { Link } from "react-router-dom";
import { ReadinessPanel } from "./Readiness";

export function SetupPage() {
  return (
    <div className="cols">
      <div className="grow">
        <ReadinessPanel always />
      </div>
      <div className="side">
        <section className="card" aria-labelledby="try-h">
          <h2 id="try-h">جرّب على بيانات تجريبية</h2>
          <span className="mu">قبل أن تبدأ بعملكم الحقيقي: 40 شائعة مخترعة في كل المراحل، يظهر معها شريط «مساحة تجريبية». تُزال بضغطة.</span>
          <div><Link className="btn sm" to="/admin/data/sample">البيانات التجريبية</Link></div>
        </section>
        <section className="card" aria-labelledby="ft2-h">
          <h2 id="ft2-h">ما لا تحتاجه غرفة أخبارك</h2>
          <span className="mu">تحقيقات، صفوف تدريب، شركاء، MCP… أطفئ ما لا تستعمله فتقصر القائمة على الجميع. لا يُحذف شيء.</span>
          <div><Link className="btn sm" to="/admin/features">المزايا</Link></div>
        </section>
      </div>
    </div>
  );
}
