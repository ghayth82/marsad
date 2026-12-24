// في الدليل: تنزيل إضافة المتصفح وتثبيتها، وتثبيت البرنامج على الهاتف.
import { Link } from "react-router-dom";
import { installApp, useInstallable } from "../lib/install";

export const EXTENSION_ZIP = "/downloads/marsad-extension.zip";

export function SendToMarsadHelp() {
  const installable = useInstallable();
  return (
    <div className="send-help" data-send-help>
      <h3 style={{ fontSize: 15, margin: "10px 0 4px" }}>إضافة المتصفح (Chrome وEdge)</h3>
      <a className="btn pri" href={EXTENSION_ZIP} download="marsad-extension.zip">نزّل الإضافة</a>
      <ol className="hp-steps">
        <li>فكّ ضغط الملف في مجلد تحتفظ به (لا تحذفه بعد التثبيت).</li>
        <li>افتح صفحة الإضافات: في Chrome اكتب <bdi dir="ltr">chrome://extensions</bdi>، وفي Edge <bdi dir="ltr">edge://extensions</bdi> في شريط العنوان.</li>
        <li>شغّل «وضع المطوّر»، ثم «تحميل إضافة غير مضغوطة» (Load unpacked) واختر المجلد.</li>
        <li>من <Link to="/me">تفضيلاتي</Link> ← «أرسل إلى المرصد» أنشئ رمزًا وانسخه، ثم الصقه في إعدادات الإضافة مع عنوان المرصد: <bdi dir="ltr">{location.origin}</bdi>.</li>
        <li>انقر بالزر الأيمن على صفحة أو رابط أو صورة أو نص محدد، واختر من القائمة «أرسل هذه الصفحة إلى المرصد» أو «أرسل هذا الرابط…» أو «أرسل هذه الصورة…» أو «أرسل النص المحدد…». تصل شائعة جديدة باسمك، والأصل محفوظ معها.</li>
      </ol>
      <h3 style={{ fontSize: 15, margin: "10px 0 4px" }}>على الهاتف</h3>
      {installable && <button type="button" className="btn pri" style={{ alignSelf: "flex-start" }} onClick={() => installApp()}>ثبّت التطبيق على هذا الجهاز</button>}
      <ol className="hp-steps">
        <li>افتح المرصد في متصفح الهاتف (Chrome على أندرويد)، ثم من قائمة المتصفح اختر «تثبيت التطبيق» أو «إضافة إلى الشاشة الرئيسية».</li>
        <li>من أي تطبيق (واتساب، المتصفح، الصور): «مشاركة» ← «المرصد». يُفتح الإدخال الذكي جاهزًا بما شاركته، فتختار ما تفعله به.</li>
        <li>على آيفون يمكن تثبيته من Safari («مشاركة» ← «إضافة إلى الشاشة الرئيسية»)، لكن آيفون لا يضيفه إلى قائمة المشاركة؛ انسخ والصق في الخانة.</li>
      </ol>
    </div>
  );
}
