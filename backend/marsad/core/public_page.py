"""صفحة «غير متاحة» لروابط الجمهور: رابط مُرسَل ثم سُحب أو أُوقف نشره يفتح صفحة عربية بسيطة لا نص JSON.

تُستعمل في كل مسار عام يُعيد HTML (النشرات، سجل التصحيحات، صفحات الأحكام). المسارات التي تُعيد JSON تبقى كما هي.
"""

from __future__ import annotations

from html import escape

from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

PUBLIC_CSP = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"}


def unavailable_html(db: Session) -> str:
    from marsad.core.branding import org_display_name
    from marsad.org import corrections

    org = org_display_name(db)
    try:
        corr = corrections.is_public(db)
    except Exception:  # noqa: BLE001 — الصفحة تُعرض ولو تعذّرت قراءة الإعداد
        corr = False
    link = '<p><a href="/public/corrections">سجل التصحيحات</a></p>' if corr else ""
    return f"""<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>الصفحة غير متاحة — {escape(org)}</title>
<style>body{{font-family:system-ui,'Noto Sans Arabic',sans-serif;max-width:640px;margin:48px auto;padding:0 16px;line-height:1.9;color:#18202a}}
h1{{font-size:22px}}.m{{color:#5b6673}}a{{color:#1d4ed8;text-decoration:underline}}</style>
<h1>هذه الصفحة غير متاحة الآن</h1>
<p class="m">ربما سُحبت أو صُحّحت أو أوقفت الجهة نشرها. الرابط الذي وصلك لم يعد يعرض شيئًا.</p>
<p>{escape(org)}</p>{link}</html>"""


def unavailable(db: Session) -> HTMLResponse:
    """استجابة 404 بصفحة عربية مقروءة على الهاتف."""
    return HTMLResponse(unavailable_html(db), status_code=404, headers=PUBLIC_CSP)
