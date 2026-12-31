"""Draw the illustrative images for steps outside the app (Windows dialogs, the tray, a server terminal, the phone).

They are drawings, captioned «صورة توضيحية» in the guides, until real screenshots replace them.
    python guides/illustrations/make.py
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
FONT = (HERE.parent / "fonts" / "NotoNaskhArabic-Regular.ttf").as_uri()
FONTB = (HERE.parent / "fonts" / "NotoNaskhArabic-Bold.ttf").as_uri()

BASE = f"""<style>
@font-face{{font-family:N;src:url({FONT})}}@font-face{{font-family:N;font-weight:700;src:url({FONTB})}}
*{{box-sizing:border-box}}body{{margin:0;font-family:"Segoe UI",N,sans-serif;background:#dfe6ee}}
.stage{{width:900px;height:520px;position:relative;overflow:hidden;background:linear-gradient(135deg,#cfd9e4,#eef2f6)}}
.mark{{position:fixed;z-index:9;border:4px solid #D7261E;border-radius:8px}}
.num{{position:fixed;z-index:9;width:40px;height:40px;border-radius:50%;background:#D7261E;color:#fff;font:700 22px N;display:flex;align-items:center;justify-content:center}}
.term{{position:absolute;inset:40px 60px;background:#101418;border-radius:10px;color:#cfe3d4;font:16px/1.7 Consolas,monospace;padding:46px 22px 20px;direction:ltr;text-align:left;white-space:pre-wrap;unicode-bidi:plaintext}}
.term:before{{content:"";position:absolute;top:0;left:0;right:0;height:30px;background:#2a3038;border-radius:10px 10px 0 0}}
.phone{{position:absolute;top:22px;left:330px;width:240px;height:476px;border-radius:30px;background:#111;padding:12px}}
.scr{{width:100%;height:100%;border-radius:20px;background:#fff;overflow:hidden;position:relative;direction:rtl;font-family:N}}
</style>"""

SHOTS = {
    "smartscreen.jpg": """<div class="stage"><div style="position:absolute;left:150px;top:50px;width:600px;height:420px;background:#1f5fa8;color:#fff;padding:34px 40px;direction:ltr;font-family:'Segoe UI',sans-serif">
<div style="font-size:30px;font-weight:300;margin-bottom:18px">Windows protected your PC</div>
<div style="font-size:15px;line-height:1.6;opacity:.95">An unrecognized app was prevented from starting. Running this app might put your PC at risk.</div>
<div style="margin-top:12px"><span data-m="1" style="font-size:15px;text-decoration:underline">More info</span></div>
<div style="font-size:14px;margin-top:22px;opacity:.9">App: Marsad-Setup.exe<br>Publisher: Unknown publisher</div>
<div style="position:absolute;right:40px;bottom:30px;display:flex;gap:10px"><span data-m="2" data-left style="border:2px solid #fff;padding:6px 26px">Run anyway</span><span style="background:#fff;color:#1f5fa8;padding:8px 26px">Don't run</span></div></div></div>""",
    "autostart.jpg": """<div class="stage"><div style="position:absolute;left:210px;top:120px;width:480px;background:#fff;border-radius:10px;box-shadow:0 12px 40px rgba(0,0,0,.25);direction:rtl;font-family:N;padding:22px 26px">
<div style="font-weight:700;font-size:19px;margin-bottom:8px">مرصد التحقق</div>
<div style="font-size:17px;line-height:1.8">هل يبدأ مرصد التحقق مع تشغيل ويندوز؟</div>
<div style="display:flex;gap:10px;margin-top:22px"><span data-m="1" style="background:#0F766E;color:#fff;padding:6px 26px;border-radius:8px">موافق</span><span style="border:1px solid #ccd;padding:6px 26px;border-radius:8px">لا</span></div></div></div>""",
    "tray.jpg": """<div class="stage"><div style="position:absolute;left:0;right:0;bottom:0;height:48px;background:#1b2330"></div>
<div style="position:absolute;right:20px;bottom:10px;color:#fff;font:14px 'Segoe UI'">10:24</div>
<div data-m="1" style="position:absolute;right:86px;bottom:12px;width:24px;height:24px;border-radius:6px;background:#0F766E;color:#fff;font:700 14px N;display:flex;align-items:center;justify-content:center">م</div>
<div style="position:absolute;right:60px;bottom:58px;width:300px;background:#fff;border-radius:8px;box-shadow:0 8px 30px rgba(0,0,0,.3);direction:rtl;font-family:N;font-size:16px;padding:6px 0">
<div style="padding:8px 16px">افتح مرصد التحقق</div><div style="padding:8px 16px">التشغيل مع ويندوز ✓</div><div data-m="2" style="border-top:1px solid #e3e6ea;padding:8px 16px">إيقاف البرنامج والخروج</div></div></div>""",
    "server-install.jpg": """<div class="stage"><div class="term"><span data-m="1">$ curl -fsSL -o install.sh &lt;رابط ملف التثبيت من docs/SERVER.md&gt;
$ sudo bash install.sh</span>

<span data-m="2">? نطاق أم داخلي: نطاق
? اسم النطاق: marsad.example.org
? بريدك لشهادة الأمان: ghayth@example.org</span>
...</div></div>""",
    "server-done.jpg": """<div class="stage"><div class="term">...
✔ اكتمل التثبيت

<span data-m="1">رابط البرنامج:  https://marsad.example.org
رمز الإعداد:    XXXX-XXXX-XXXX</span>

احفظ رمز الإعداد؛ تحتاجه في أول دخول.
نسيته؟  sudo marsad setup-code</div></div>""",
    "share-sheet.jpg": """<div class="stage"><div class="phone"><div class="scr"><div style="background:#f2f4f6;height:270px;padding:14px;font-size:13px;color:#555">رسالة واتساب: «عاجل: …»</div>
<div style="position:absolute;bottom:0;left:0;right:0;background:#fff;border-radius:16px 16px 0 0;box-shadow:0 -6px 20px rgba(0,0,0,.15);padding:12px">
<div style="font-weight:700;font-size:14px;margin-bottom:10px">مشاركة</div>
<div style="display:flex;gap:12px;justify-content:space-around;font-size:11px;text-align:center">
<div><div data-m="1" style="width:44px;height:44px;border-radius:12px;background:#0F766E;color:#fff;font:700 20px N;display:flex;align-items:center;justify-content:center;margin:0 auto 4px">م</div>مرصد التحقق</div>
<div><div style="width:44px;height:44px;border-radius:12px;background:#ccd;margin:0 auto 4px"></div>تطبيق</div>
<div><div style="width:44px;height:44px;border-radius:12px;background:#ccd;margin:0 auto 4px"></div>تطبيق</div></div></div></div></div></div>""",
    "field-capture.jpg": """<div class="stage"><div class="phone"><div class="scr" style="padding:14px;font-size:13px">
<div style="font-weight:700;font-size:16px;margin-bottom:10px">التقط من الميدان</div>
<div style="border:1px solid #dde;border-radius:8px;padding:6px 8px;margin-bottom:8px">أرفقها بالشائعة: #12</div>
<div style="border:1px solid #dde;border-radius:8px;padding:6px 8px;height:60px;margin-bottom:8px;color:#888">ملاحظة (اختيارية)</div>
<div style="margin-bottom:12px">☐ أضف موقعي الآن</div>
<div data-m="1" style="background:#0F766E;color:#fff;border-radius:10px;text-align:center;padding:10px;font-weight:700">التقط صورة أو فيديو</div>
<div style="margin-top:16px;color:#666">على هاتفك تنتظر الرفع: 0</div></div></div></div>""",
    "extensions.jpg": """<div class="stage"><div style="position:absolute;inset:30px 40px;background:#fff;border-radius:10px;box-shadow:0 8px 30px rgba(0,0,0,.15);direction:ltr;font-family:'Segoe UI',sans-serif">
<div style="height:40px;background:#eef1f4;border-radius:10px 10px 0 0;padding:9px 16px;font-size:14px;color:#444">chrome://extensions</div>
<div style="display:flex;justify-content:space-between;align-items:center;padding:16px 24px;border-bottom:1px solid #e6e9ec"><b style="font-size:20px">Extensions</b><span data-m="1" style="font-size:15px">Developer mode <span style="display:inline-block;width:36px;height:18px;border-radius:9px;background:#1a73e8;vertical-align:middle"></span></span></div>
<div style="padding:14px 24px"><span data-m="2" style="border:1px solid #1a73e8;color:#1a73e8;border-radius:6px;padding:6px 14px;font-size:14px">Load unpacked</span></div></div></div>""",
    "context-menu.jpg": """<div class="stage"><div style="position:absolute;inset:30px 40px;background:#fff;border-radius:10px;box-shadow:0 8px 30px rgba(0,0,0,.15);padding:60px 40px;direction:rtl;font-family:N;font-size:17px;color:#333">صفحة خبر في المتصفح…</div>
<div style="position:absolute;left:300px;top:160px;width:330px;background:#fff;border:1px solid #d6dade;border-radius:6px;box-shadow:0 6px 20px rgba(0,0,0,.2);direction:rtl;font-family:N;font-size:15px;padding:6px 0">
<div style="padding:7px 16px;color:#777">رجوع</div><div style="padding:7px 16px;color:#777">إعادة تحميل</div>
<div data-m="1" style="padding:7px 16px;border-top:1px solid #eee">أرسل هذه الصفحة إلى المرصد</div><div style="padding:7px 16px">أرسل هذا الرابط إلى المرصد</div></div></div>""",
}

MARK = """(() => { for (const el of document.querySelectorAll('[data-m]')) {
  const rs = [...el.getClientRects()]; if (!rs.length) continue;
  const r = {left: Math.min(...rs.map(x => x.left)), top: Math.min(...rs.map(x => x.top)), right: Math.max(...rs.map(x => x.right)), bottom: Math.max(...rs.map(x => x.bottom))};
  const f = document.createElement('div'); f.className = 'mark';
  Object.assign(f.style, {left: r.left - 6 + 'px', top: r.top - 5 + 'px', width: r.right - r.left + 12 + 'px', height: r.bottom - r.top + 10 + 'px'});
  const n = document.createElement('div'); n.className = 'num'; n.textContent = el.dataset.m;
  const right = r.right + 54 < 900 && !el.closest('[data-left]'); n.style.left = (right ? r.right + 12 : r.left - 54) + 'px'; n.style.top = (r.top + r.bottom) / 2 - 20 + 'px';
  document.body.append(f, n); } })()"""


def main() -> None:
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 900, "height": 520})
        for name, body in SHOTS.items():
            pg.set_content(BASE + body)
            pg.wait_for_timeout(150)
            pg.evaluate(MARK)
            pg.screenshot(path=str(HERE / name), type="jpeg", quality=82, clip={"x": 0, "y": 0, "width": 900, "height": 520})
            print(name)
        b.close()


if __name__ == "__main__":
    main()
