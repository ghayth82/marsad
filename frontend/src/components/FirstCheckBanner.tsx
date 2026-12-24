// للطالب والمتدرّب في أول دخول: «أول تحقق في 5 دقائق» قبل الدروس. يختفي حين يكملها أو يضغط «لاحقًا».
import { Link } from "react-router-dom";
import { useSession } from "../session";

export function FirstCheckBanner() {
  const { me, savePrefs } = useSession();
  if (!me || me.preferences.first_check_done) return null;
  return (
    <section className="card" aria-labelledby="fc-h" data-first-check-banner style={{ borderInlineStart: "4px solid var(--ac)" }}>
      <h2 id="fc-h">ابدأ بأول تحقق في 5 دقائق</h2>
      <span className="mu">مثال جاهز يمرّ بك على بطاقة الادّعاء كلها: الادّعاء، الدليل، «شوهدت من قبل»، الحكم، والرد الجاهز. تجربة لا تُحفظ.</span>
      <div className="row" style={{ gap: 8 }}>
        <Link className="btn pri" to="/first-check">ابدأ الآن</Link>
        <button className="btn sm" onClick={() => void savePrefs({ first_check_done: true })}>لاحقًا</button>
      </div>
    </section>
  );
}
