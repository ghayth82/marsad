"""مهلة انتظار أطول لكل فحوص المتصفح على جهاز مزدحم (CI، أو جهاز بطيء): Playwright ينتظر 5 ثوانٍ افتراضيًا، وإنشاء حساب
المدير وحده (argon2 وأدوار البداية) أخذ 2.2 ثانية على جهاز مشغول، فكان «مرحبًا بك» لا يظهر في وقته فيفشل الفحص بلا خطأ حقيقي.

يُحمَّل وحده حين يكون مجلد e2e في PYTHONPATH (كما في GitHub Actions): PYTHONPATH=e2e python e2e/test_foundation.py
المهلة بالمللي ثانية من MARSAD_E2E_TIMEOUT (الافتراضي 15000)."""

import os

try:
    from playwright.sync_api import expect

    expect.set_options(timeout=int(os.environ.get("MARSAD_E2E_TIMEOUT", "15000")))
except Exception:  # noqa: BLE001 — playwright غير مثبّت بعد (pip في الخطوة نفسها) أو عملية أخرى غير الفحص
    pass
