"""صور «الدليل الشامل»: لكل وحدة في الدليل (frontend/src/manual/s*.md) صورة الشاشة التي تعمل فيها،
ولكل خطوة تذكر زرًا أو خانة بين «» صورة تُبرز ذلك الزر في مكانه. تُلتقط من البرنامج نفسه بعد تحميل البيانات التجريبية،
فتبقى مطابقة للشاشات بعد كل تحديث.

    MARSAD_E2E_URL=http://127.0.0.1:8000 MARSAD_MANUAL_SHOTS=/tmp/manual python e2e/manual_shots.py [s3 s4 ...]

الخادم على قاعدة فارغة. يكتب الصور JPEG في <القسم>/<رقم الوحدة>-<رقم>.jpg ومعها manifest.json.
لا يضغط السكربت أي زر يغيّر البيانات: يُبرز الزر فقط. لا يُرسل شيء خارج الجهاز."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "frontend" / "src" / "manual"
BASE = os.environ.get("MARSAD_E2E_URL", "http://127.0.0.1:8000")
OUT = Path(os.environ.get("MARSAD_MANUAL_SHOTS", "/tmp/manual"))
H = {"X-Marsad": "1"}
ADMIN = {"email": "admin@example.com", "password": "correct-horse-1", "full_name": "سلمى"}
VIEW = {"width": 1280, "height": 800}
MAX_STEPS = 6  # صور الخطوات لكل وحدة: ما يكفي للمتابعة دون أن يثقل الدليل

# الشاشة الافتراضية لكل قسم، حين لا تذكر الوحدة صفحة بعينها. {claim} = أول شائعة في البيانات التجريبية.
SECTION_PATH = {
    "s0": "/help/start", "s1": "/", "s2": "/live", "s3": "/claims/{claim}", "s4": "/tools", "s5": "/cases",
    "s6": "/reports", "s7": "/engines", "s8": "/training", "s9": "/admin", "s10": "/", "s11": "/help/manual",
}

# وحدات لا يذكرها UNIT_FOR_PATH: مسارها باليد (العنوان كما في الدليل ← المسار)
EXTRA = {
    "أول تشغيل: إنشاء حساب المدير": "/",
    "الرئيسية: «ابدأ بما لديك» و«ماذا تريد أن تفعل؟»": "/",
    "«تفضيلاتي»: مظهر الواجهة": "/me",
    "«واجهة كبيرة وبسيطة»": "/me",
    "«تفضيلاتي»: التلميحات والعربية الميسّرة واللغة": "/me",
    "«تفضيلاتي»: لوحتي الرئيسية والتنبيهات والأمان": "/me",
    "البحث في كل شيء": "/search",
    "المساعدة: «؟» و«الدليل» و«دليل التدريب»": "/help/start",
    "البحث والتصفية في «الرصد»": "/live",
    "«الأجدر بالتحقق»": "/live",
    "«تحقق من هذا الخبر»": "/live",
    "صفحة القصة وتصحيح التجميع": "/stories",
    "«ابدأ بمصادرك»: أول المصادر بضغطة (للمحرّر والمدير)": "/sources",
    "عندما يتعذّر فحص الرابط أو يكون مضافًا": "/sources",
    "الاستيراد من Excel مع اختيار البلد (للمحرّر والمدير)": "/sources",
    "أنواع المصادر وحالاتها وإدارتها": "/sources",
    "«الشائعات»: القائمة والبحث والحالات": "/rumors",
    "البطاقة بجانب القائمة (الشاشة العريضة)": "/rumors",
    "تسجيل شائعة جديدة": "/rumors",
    "اعتماد الحكم بعينين (للمحرّر فقط)": "/claims/desk",
    "«الحملات المنسّقة»": "/campaigns",
    "الصور والفيديو: رفع ملف وقراءة النتيجة": "/media-lab",
    "تحقيقاتي: فتح تحقيق جديد": "/cases",
    "النشرة الأسبوعية: المسودة والتحرير": "/observatory",
    "الإحصاءات: الفلاتر والتبويبات": "/stats",
    "التفصيل خلف كل رقم": "/stats",
    "تقييم المواقع (داخلي فقط)": "/ratings",
    "الدروس والأسئلة": "/training/lessons",
    "الشهادات وملف الإنجاز": "/training/lessons",
    "إنشاء صف (للمدرّس)": "/training/classes",
    "الانضمام إلى صف برمز (للطالب)": "/training/classes",
    "حالات للتدريب ونسخ شائعة حقيقية (للمحرّر والمدرّس)": "/training/sandbox",
    "التمارين": "/training",
    "أول تحقق في 5 دقائق": "/first-check",
    "البحث في الإعدادات و«إعدادات مرتبطة»": "/admin",
    "سجل العمليات": "/admin/security/audit",
}


def unit_paths() -> dict[str, str]:
    """UNIT_FOR_PATH في topics.ts معكوسًا: عنوان الوحدة ← أطول مسار يدل عليها."""
    t = (MANUAL / "topics.ts").read_text(encoding="utf-8")
    out: dict[str, str] = {}
    for p, title in re.findall(r'\["(/[^"]*)", "([^"]+)"\]', t):
        if title not in out or len(p) > len(out[title]):
            out[title] = p
    out.update(EXTRA)
    return out


def units(section: str) -> list[dict]:
    """الوحدات (###) في ملف القسم: العنوان، والخطوات المرقّمة بما فيها من «تسميات»."""
    text = (MANUAL / f"{section}.md").read_text(encoding="utf-8")
    out, cur = [], None
    for line in text.splitlines():
        if line.startswith("### "):
            cur = {"title": line[4:].strip(), "steps": []}
            out.append(cur)
            continue
        if cur is None:
            continue
        m = re.match(r"^(\d+[أب]?)\. (.*)", line)
        if m:
            cur["steps"].append({"n": m.group(1), "labels": re.findall(r"«([^«»]{2,60})»", m.group(2))})
    return out


def settle(page) -> None:
    for t in ("جارٍ التحميل", "يُحمَّل…"):
        try:
            expect(page.get_by_text(t, exact=False)).to_have_count(0, timeout=12000)
        except AssertionError:
            pass
    page.wait_for_timeout(500)


MARK = "outline:3px solid #e8590c;outline-offset:3px;border-radius:6px;box-shadow:0 0 0 9999px rgba(0,0,0,.12)"


def find(page, label: str):
    """أول عنصر ظاهر يحمل التسمية: زر أو رابط أو تبويب، ثم خانة، ثم أي نص مطابق."""
    for loc in (page.get_by_role("button", name=label, exact=True), page.get_by_role("link", name=label, exact=True),
                page.get_by_role("tab", name=label, exact=True), page.get_by_label(label, exact=True),
                page.get_by_text(label, exact=True)):
        try:
            n = loc.count()
        except Exception:  # noqa: BLE001
            continue
        for i in range(min(n, 5)):
            el = loc.nth(i)
            try:
                if el.is_visible():
                    return el
            except Exception:  # noqa: BLE001
                continue
    return None


def shoot_unit(page, sec: str, idx: int, u: dict, path: str, manifest: list, seen: set, shown: set) -> None:
    d = OUT / sec
    d.mkdir(parents=True, exist_ok=True)
    rec = {"section": sec, "unit": u["title"], "path": path, "images": []}
    try:
        page.goto(BASE + path)
        settle(page)
        page.evaluate("window.scrollTo(0,0)")
        if path not in shown:  # صورة الشاشة مرة واحدة في القسم: الوحدات التالية على الشاشة نفسها تكتفي بخطواتها
            shown.add(path)
            name = f"{idx:02d}-00.jpg"
            page.screenshot(path=str(d / name), type="jpeg", quality=68)
            rec["images"].append({"file": f"{sec}/{name}", "step": None, "label": None})
        n = 0
        for st in u["steps"]:
            if n >= MAX_STEPS:
                break
            for label in st["labels"]:
                if (path, label) in seen:
                    continue
                el = find(page, label)
                if el is None:
                    continue
                seen.add((path, label))
                el.scroll_into_view_if_needed(timeout=3000)
                el.evaluate(f"e => {{ e.dataset.mOld = e.getAttribute('style') || ''; e.setAttribute('style', e.dataset.mOld + ';{MARK}'); }}")
                page.wait_for_timeout(150)
                n += 1
                name = f"{idx:02d}-{n:02d}.jpg"
                page.screenshot(path=str(d / name), type="jpeg", quality=68)
                el.evaluate("e => e.setAttribute('style', e.dataset.mOld)")
                rec["images"].append({"file": f"{sec}/{name}", "step": st["n"], "label": label})
                break
        print("✓", sec, idx, u["title"], len(rec["images"]))
    except Exception as e:  # noqa: BLE001 — وحدة واحدة لا توقف الدليل
        rec["error"] = str(e)[:300]
        print("✗", sec, idx, u["title"], e)
    manifest.append(rec)


def main(argv: list[str]) -> int:
    sections = argv or [f"s{i}" for i in range(12)]
    paths = unit_paths()
    manifest: list[dict] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport=VIEW, locale="ar")
        req = ctx.request
        if req.get(f"{BASE}/api/setup").json().get("needs_setup"):
            assert req.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert req.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        req.post(f"{BASE}/api/newsroom/sample", data={}, headers=H)  # المساحة التجريبية: صفحات فيها محتوى
        req.patch(f"{BASE}/api/me/preferences", data={"tour_done": True}, headers=H)
        claims = req.get(f"{BASE}/api/claims?limit=5").json()
        items = claims.get("items", claims) if isinstance(claims, dict) else claims
        claim = items[0]["id"] if items else 1
        page = ctx.new_page()
        page.goto(BASE)
        settle(page)
        for k in ("تخطَّ", "تخطّ الجولة", "لاحقًا"):  # الجولة التعريفية لا تغطي الشاشات
            try:
                b = page.get_by_role("button", name=k)
                if b.count() and b.first.is_visible():
                    b.first.click()
            except Exception:  # noqa: BLE001
                pass
        for sec in sections:
            seen: set = set()
            shown: set = set()
            for i, u in enumerate(units(sec), 1):
                path = paths.get(u["title"], SECTION_PATH[sec]).replace("{claim}", str(claim))
                shoot_unit(page, sec, i, u, path, manifest, seen, shown)
        browser.close()
    OUT.mkdir(parents=True, exist_ok=True)
    prev = OUT / "manifest.json"
    old = json.loads(prev.read_text(encoding="utf-8")) if prev.exists() else []
    keep = [r for r in old if r["section"] not in sections]
    prev.write_text(json.dumps(keep + manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    bad = [r for r in manifest if r.get("error")]
    print(f"{len(manifest)} وحدة، {sum(len(r['images']) for r in manifest)} صورة، {len(bad)} تعذّرت")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
