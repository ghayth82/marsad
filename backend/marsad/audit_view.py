"""سجل العمليات بلغة يفهمها المدير: اسم العملية، من فعلها (اسمه لا رقمه)، على ماذا (بكلمات)، والتفاصيل مفتاحًا وقيمة.

سجل التدقيق نفسه (`marsad.audit`) لا يتغيّر؛ هذا عرضه فقط.
"""

from __future__ import annotations

import json
from datetime import datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.models import AuditLog, User

# مفتاح العملية ← اسمها بالعربية. مفتاح غير مذكور يُعرض بقاعدة البادئة (GROUPS) ثم كما هو.
ACTIONS: dict[str, str] = {
    "alerts.bot": "إعداد بوت التنبيهات",
    "feature.enable": "تشغيل ميزة من «المزايا»", "feature.disable": "إطفاء ميزة من «المزايا»",  # E5 (Q4)
    # قدرات 24 ديسمبر (H6)
    "tip.reply_match": "رد على بلاغ بحكم سابق", "live.start": "بدء جلسة مباشرة", "live.end": "إنهاء جلسة مباشرة",
    "live.claim": "تسجيل شائعة من جلسة مباشرة", "semantic.config": "إعداد المطابقة بالمعنى",
    "federation.outgoing": "موجز الأحكام للمراصد الشريكة", "federation.feed_add": "إضافة مرصد شريك",
    "federation.feed_remove": "حذف مرصد شريك", "federation.import": "استيراد أحكام مرصد شريك",
    "pdpl.request": "تسجيل طلب صاحب بيانات", "pdpl.request_update": "تحديث طلب صاحب بيانات", "pdpl.export": "تصدير بيانات شخص",
    "pdpl.retention_run": "تنفيذ مدة احتفاظ", "pdpl.breach": "تسجيل حادثة تسرّب", "pdpl.breach_step": "خطوة في خطة التسرّب",
    "pdpl.config": "إعداد حماية البيانات الشخصية",
    "campaign.scan": "فحص الحملات المنسّقة الآن", "campaign.status": "قرار على حملة منسّقة محتملة", "campaign.claim": "فتح شائعة من حملة منسّقة",
    "share.token.create": "إنشاء رمز «أرسل إلى المرصد»", "share.token.revoke": "إلغاء رمز «أرسل إلى المرصد»",
    "share.receive": "مادة وصلت عبر «أرسل إلى المرصد»",
    "api.claim.create": "شائعة وصلت من نظام خارجي", "api.token.create": "إنشاء رمز وصول لنظام خارجي",
    "api.token.revoke": "إلغاء رمز وصول", "api.webhook.create": "إضافة عنوان إشعارات خارجي", "api.webhook.disable": "إيقاف عنوان إشعارات خارجي",
    "backup.create": "نسخة احتياطية يدوية", "backup.run": "تشغيل باقة نسخ احتياطي الآن", "backup.scheduled": "نسخة احتياطية مجدولة", "backup.restore": "استعادة نسخة احتياطية",
    "backup.package_create": "إنشاء حزمة نسخ", "backup.package_update": "تعديل حزمة نسخ", "backup.package_delete": "حذف حزمة نسخ",
    "backup.passphrase_reveal": "عرض عبارة مرور باقة نسخ", "backup.test": "اختبار استرداد نسخة احتياطية",
    # K4: الميدان والأجهزة المتواضعة والتحديث
    "backup.relocated": "باقة نسخ وجدت قرصها الخارجي بحرف آخر", "net.metered": "تغيير «اتصال محدود»", "storage.snapshots_pruned": "إفراغ نسخ القاعدة من التحديثات السابقة",
    "maintenance.run": "تشغيل الصيانة الليلية الآن", "update.staged": "تجهيز تحديث من ملف", "update.rollback": "طلب الرجوع إلى الإصدار السابق",
    "recovery.sheet": "عرض ورقة الاسترداد", "offsite.token": "إنشاء رمز سحب نسخة الخادم", "offsite.revoke": "إلغاء رمز سحب نسخة الخادم",
    "offsite.pull_set": "ضبط سحب نسخة الخادم",
    "cases.create": "إنشاء تحقيق", "cases.member": "تغيير أعضاء تحقيق",
    "claim.create": "تسجيل شائعة", "claim.update": "تعديل شائعة", "claim.report": "إخراج تقرير شائعة",
    "correction.visibility": "إظهار سجل التصحيحات أو إخفاؤه",
    "bulletin.create": "إنشاء مسودة نشرة الشائعات", "bulletin.edit": "تحرير نشرة الشائعات", "bulletin.approve": "اعتماد نشرة الشائعات",
    "bulletin.unapprove": "إعادة نشرة الشائعات مسودة", "bulletin.delete": "حذف مسودة نشرة", "bulletin.export": "تصدير نشرة الشائعات",
    "claim.place": "تحديد محافظة الشائعة وموضوعها", "season.create": "إضافة قاعدة موسمية", "season.edit": "تعديل قاعدة موسمية",
    "season.delete": "حذف قاعدة موسمية", "howwe.edit": "تحرير «كيف تحققنا»", "howwe.approve": "اعتماد «كيف تحققنا»",
    "howwe.unapprove": "إعادة «كيف تحققنا» مسودة",
    "contacts.create": "إضافة مصدر بشري", "contacts.update": "تعديل مصدر بشري", "contacts.delete": "حذف مصدر بشري",
    "contacts.share": "مشاركة مصدر بشري مع زملاء", "contacts.link": "ربط مصدر بشري بشائعة أو شخص",
    "contacts.import": "استيراد مصادر بشرية", "contacts.export": "تصدير جهات الاتصال",
    "foi.create": "تسجيل طلب معلومات", "foi.update": "تعديل طلب معلومات", "foi.status": "تغيير حالة طلب معلومات",
    "foi.attach": "إرفاق رد على طلب معلومات", "foi.delete": "حذف طلب معلومات", "foi.export": "تصدير تقرير طلبات المعلومات",
    "prepublish.complete": "إكمال قائمة «قبل النشر»", "prepublish.override": "تجاوز قائمة «قبل النشر» بسبب",
    "prepublish.review_all": "«راجعتُها كلها» في قائمة «قبل النشر»",
    "prepublish.settings": "تعديل بنود قائمة «قبل النشر»",
    "translate.run": "طلب ترجمة بالمساعد الذكي", "translate.choose": "اختيار ترجمة أو تعديلها",
    "engine.create": "إضافة محرك", "engine.update": "تعديل محرك", "engine.delete": "حذف محرك",
    "engine.local_activate": "تشغيل نموذج على الجهاز", "engine.local_download": "تنزيل نموذج على الجهاز",
    "engine.local_remove": "حذف نموذج من الجهاز", "engine.quick_cloud": "ربط خدمة سحابية بالمفتاح",
    "engines.decision": "قرار على اقتراح المحركات", "engines.merge": "دمج أجوبة المحركات", "engines.run": "تشغيل المحركات",
    "engines.catalog_refresh": "تحديث قائمة أسعار النماذج", "engines.catalog_reset": "العودة إلى قائمة الأسعار المضمّنة",
    "glossary.propose": "اقتراح مصطلح في القاموس", "glossary.update": "تعديل مصطلح في القاموس",
    "glossary.approve": "اعتماد مصطلح في القاموس", "glossary.reject": "رفض مصطلح مقترح في القاموس",
    "glossary.delete": "حذف مصطلح من القاموس",
    "entity.merge": "دمج اسمين لشخص أو جهة", "entity.update": "تعديل شخص أو جهة",
    "evidence.add": "إرفاق دليل",
    "evidence.update": "تعديل سرية دليل أو درجته",
    "claim.note": "ملاحظة داخلية على شائعة", "claim.request_evidence": "طلب دليل إضافي على شائعة",
    "appeal.create": "تسجيل اعتراض على حكم", "appeal.decide": "قرار في اعتراض على حكم", "appeal.days": "مدة الرد على الاعتراضات",
    "figure.create": "إضافة رقم مرجعي", "figure.update": "تعديل رقم مرجعي", "figure.delete": "حذف رقم مرجعي", "figure.import": "استيراد أرقام مرجعية",
    "invite.create": "دعوة مستخدم", "invite.accepted": "قبول دعوة",
    "labs.attach": "إرفاق نتيجة فحص بشائعة", "labs.check": "فحص صورة أو تسجيل",
    "labs.found_earlier": "تسجيل منشور أقدم للصورة", "labs.tools": "تعديل أدوات المختبر الاختيارية",
    "labs.c2pa_trust_add": "إضافة جهة موثوقة لشهادة المصدر", "labs.c2pa_trust_remove": "إزالة جهة موثوقة لشهادة المصدر",
    "labs.c2pa_trust_update": "تحديث قائمة الثقة لشهادة المصدر", "labs.fetch": "جلب فيديو من منشور",
    "labs.ai_detect": "سؤال كاشف توليد الصور", "labs.stamp": "ختم زمني موثوق", "labs.wacz": "تصدير نسخة صفحة WACZ",
    "labs.place_time": "إرفاق حساب المكان والوقت بشائعة", "labs.keyframes": "استخراج لقطات من فيديو",
    "labs.keyframe_attach": "إرفاق لقطة من فيديو بشائعة",
    
    "outlet.create": "إضافة جهة إعلامية", "outlet.update": "تعديل جهة إعلامية",
    "promise.create": "تسجيل وعد", "promise.update": "تحديث وعد",
    "ratings.approve": "اعتماد تقييم موقع", "ratings.methodology": "تعديل منهجية التقييم", "ratings.publish_attempt": "محاولة نشر تقييم",
    "ratings.reply": "رد موقع على تقييمه", "ratings.reply_decision": "قرار على رد موقع", "ratings.snapshot": "حفظ لقطة تقييم",
    "ratings.transparency": "صفحة شفافية التقييم",
    "role.create": "إنشاء دور", "role.delete": "حذف دور", "role.permissions": "تعديل صلاحيات دور", "role.template": "دور من قالب",
    "sanctions.import": "استيراد قائمة عقوبات",
    "setting.change": "تغيير إعداد",
    "snapshot.create": "أرشفة صفحة",
    "social.provider": "إعداد منصة تواصل",
    "source.create": "إضافة مصدر", "source.update": "تعديل مصدر", "source.pause": "إيقاف مصدر مؤقتًا",
    "storage.request": "طلب نقل مكان البيانات", "storage.cancel": "إلغاء نقل مكان البيانات", "storage.case_encryption": "تشفير ملفات التحقيقات",
    "stories.approve": "اعتماد مسودة قصة", "story.merge": "دمج قصتين", "story.move_item": "نقل خبر بين القصص",
    "tip.claim": "بلاغ صار شائعة", "tip.reject": "رفض بلاغ",
    "tip.reply_sent": "إرسال الرد لصاحب البلاغ", "tip.reply_skip": "قرار عدم إرسال الرد لصاحب البلاغ",
    "tip.reply_mode": "تغيير طريقة الرد على المبلّغين",
    "partner.withheld": "حُجب حكم عن الشركاء", "api.token.limit": "تعديل الحد اليومي لرمز الواجهة البرمجية",
    "claim.triage": "فرز شائعة أرسلها شريك",
    # مقاومة الإساءة وأمن الشركاء (K2)
    "approval.request": "طلب موافقة شخص ثانٍ", "approval.decide": "قرار في طلب موافقة ثانية", "approval.used": "تنفيذ عملية بعد موافقة ثانية",
    "travel.prepare": "تجهيز رمز الرجوع للقفل السريع", "travel.lock": "القفل السريع", "travel.release": "رفع القفل السريع",
    "travel.release_failed": "محاولة خاطئة لرفع القفل السريع",
    "federation.token_add": "رمز موجز لمرصد شريك", "federation.token_revoke": "إلغاء رمز موجز لمرصد شريك",
    "federation.change_decide": "قرار في حكم غيّره مرصد شريك",
    "api.token.blocked_ip": "رمز وصول استُعمل من عنوان غير مسموح", "api.token.ips": "تعديل العناوين المسموحة لرمز وصول",
    "mcp.call": "استعلام من أداة ذكاء اصطناعي (MCP)", "mcp.blocked": "رفض رمز MCP (القفل السريع أو حساب موقوف)",
    "api.trace": "تتبّع موجز مسرَّب إلى رمزه", "privacy.cloud_unblock": "السماح بإرسال بيانات التحقيقات إلى خدمات سحابية",
    "export.large": "تصدير كبير", "vault.unlock_off_hours": "فتح دفتر المصادر خارج ساعات العمل",
    "tip.surge": "موجة بلاغات (إغراق محتمل)", "tip.blocked": "بلاغ مرفوض من النموذج العام",
    "official.verify": "توثيق جهة رسمية", "official.pending": "جهة رسمية بانتظار التوثيق",
    "sender.reveal_reason": "سبب إظهار رقم مرسل",
    "field.time_mismatch": "لقطة ميدانية بوقت هاتف أو موقع مختلف",
    "sender.reveal": "إظهار رقم مرسل رسالة واتساب", "sender.match": "بحث برقم بين مرسلي رسائل واتساب", "senders.config": "تغيير حفظ أرقام المرسلين أو من يراها",
    "senders.grant": "منح «رؤية أرقام المرسلين»", "senders.revoke": "سحب «رؤية أرقام المرسلين»",
    "public.copy": "نسخ رد عام أو تنزيل بطاقة نتيجة",
    "totp.enabled": "تفعيل التحقق الثنائي", "totp.disabled": "إيقاف التحقق الثنائي",
    "totp.rebound": "ربط التحقق بخطوتين بتطبيق جديد", "login.new_device": "دخول من جهاز جديد",
    "login.account_slowed": "إبطاء الدخول إلى حساب بعد محاولات خاطئة من أجهزة مختلفة",
    "session.ended": "إنهاء جلسة على جهاز", "session.ended_others": "إنهاء الجلسات على الأجهزة الأخرى",
    "vault.recovery_code": "إنشاء رمز استرداد دفتر المصادر", "vault.recovered": "فتح دفتر المصادر برمز الاسترداد",
    "vault.start_over": "بدء دفتر مصادر جديد (القديم مقفل)", "security.require_2fa": "سياسة التحقق بخطوتين الإلزامي",
    "setup.code_rejected": "رمز إعداد خاطئ عند أول تشغيل", "engines.cloud_personal": "إرسال نص من تحقيق إلى خدمة ذكاء اصطناعي سحابية (بسبب مكتوب)",
    "training.grade": "تصحيح تمرين",
    "training.copy": "نسخ حالة معتمدة إلى التدريب", "training.review": "مراجعة تمرين منسوخ ونشره",
    "class.create": "إنشاء صف دراسي", "class.code": "تغيير رمز انضمام صف", "class.invite": "دعوة طالب إلى صف",
    "class.invite_answer": "رد على دعوة إلى صف", "class.invite_admin": "قرار المدير في حساب متدرّب طلبه مدرّس",
    "class.member_role": "تغيير دور عضو في صف (متدرّب أو مراقب)", "assignment.release": "كشف دليل لطلاب واجب",
    "assignment.solution": "كشف الحل النموذجي لطلاب واجب", "onboarding.newsroom": "اسم غرفة الأخبار ورابطها من الإعداد الأول",
    "onboarding.ack": "خطوة من الإعداد الأول أو جاهزية غرفة الأخبار", "ui.default_pattern": "نمط الواجهة الافتراضي للمستخدمين",
    "claim.privacy": "علامة «يذكر أشخاصًا عاديين»", "claim.confidential": "علامة «سرية» على شائعة", "bulletin.privacy_replace": "استبدال اسم في النشرة حفاظًا على الخصوصية",
    "class.member_remove": "إخراج طالب من صف", "assignment.publish": "نشر واجب", "assignment.grade": "تصحيح واجب",
    "claim.bundle": "تنزيل حزمة الشائعة الكاملة",
    "public.privacy_replace": "استبدال اسم في المخارج العامة", "public.privacy_keep": "إبقاء اسم في المخارج العامة",
    "public.privacy_reviewed": "تأكيد «راجعتُ الخصوصية» للمخارج العامة", "claim.standards": "تعديل معايير الشائعة (الاختيار والتصحيح والمصادر)",
    "claimreview.author": "تعديل اسم الجهة الناشرة في ClaimReview", "statement.draft": "صياغة مسودة بيان",
    "statement.edit": "تعديل مسودة بيان", "statement.approve": "اعتماد بيان",
    # جودة التحليل العربي (K3)
    "quality.run": "تشغيل فحص جودة التحليل العربي", "quality.example_add": "إضافة مثال لفحص الجودة",
    "quality.example_delete": "حذف مثال من فحص الجودة", "quality.threshold": "تغيير حد المطابقة بالمعنى",
    "quality.desk_learning": "إعداد «تعلّم من قرارات المكتب»", "quality.dialect_add": "إضافة كلمة عامية إلى القاموس",
    "transparency.update": "تعديل صفحة الشفافية", "verdict.published_url": "إضافة رابط نشر الحكم",
    "transfer.export": "إخراج ملف نقل كامل",
    "transfer.import": "فتح ملف نقل (استُبدلت البيانات بما فيه)", "transfer.import_start": "بدء فتح ملف نقل",
    "backup.drill": "تجربة الاسترداد في نسخة مؤقتة", "search.rebuild": "إعادة بناء فهرس البحث",
    "system.diagnostics": "تنزيل ملف التشخيص", "ratings.recompute": "حساب تقييم كل الجهات الآن",
    "transfer.download": "تنزيل ملف النقل (وحذفه من الخادم)",
    "user.password_reset": "إعادة تعيين كلمة مرور مستخدم (أُنهيت جلساته وأُلغيت رموز الإرسال)",
    "user.rename": "تعديل الاسم الظاهر",
    "login.success": "دخول", "login.failed": "محاولة دخول خاطئة", "login.totp_failed": "رمز تحقق بخطوتين خاطئ عند الدخول",
    "login.lockout": "قفل الدخول مؤقتًا من جهاز بعد محاولات خاطئة", "login.locked": "محاولة دخول أثناء القفل",
    "login.ip_throttled": "إبطاء الدخول من جهاز بعد محاولات خاطئة كثيرة",
    "password.changed": "تغيير كلمة المرور",
    "user.activate": "تفعيل مستخدم", "user.deactivate": "إيقاف مستخدم", "user.permission": "صلاحية فردية لمستخدم",
    "user.role.assign": "إسناد دور", "user.role.remove": "سحب دور", "user.roles.set": "تغيير أدوار مستخدم", "user.unlock": "فتح حساب مقفل",
    "verdict.propose": "اقتراح حكم", "verdict.approve": "اعتماد حكم", "verdict.reject": "رفض حكم مقترح",
    "verdict.reopen": "إعادة حكم إلى المراجعة بعد تعديل النص", "verdict.supersede": "استبدال اقتراح حكم",
    "workflow.assign": "إسناد شائعة", "workflow.start": "بدء التحقق", "workflow.dismiss": "رفض شائعة لا تستحق التحقق",
    # أدوات المكتب (J5)
    "link.check": "فحص رابط وإرفاقه دليلًا", "weather.check": "إرفاق طقس ذلك اليوم دليلًا", "weather.config": "تغيير مصدر الطقس",
    "election.profile": "تعديل صفة متحدث ودائرته", "election.link": "ربط صاحب الادّعاء بمتحدث", "election.unlink": "فك ربط المتحدث",
    "election.iec": "إضافة الهيئة المستقلة للانتخاب إلى المصادر", "election.season": "ضبط الموسم الانتخابي",
    "field.capture": "لقطة من الميدان", "legal.add": "تسجيل خطر قانوني", "legal.update": "تعديل خطر قانوني أو الحفظ القانوني",
    "legal.file": "فتح وثيقة قانونية", "crisis.create": "فتح حدث جارٍ", "crisis.status": "تغيير حالة حدث جارٍ",
    "crisis.link": "ربط مادة بحدث جارٍ", "crisis.unlink": "فك ربط مادة من حدث جارٍ", "crisis.entry_approve": "اعتماد سطر للصفحة المتجددة",
    "crisis.entry_withdraw": "سحب سطر من الصفحة المتجددة", "crisis.public": "تشغيل أو إيقاف الصفحة المتجددة",
    "verdict_page.publish": "نشر صفحة «كيف تحققنا»", "verdict_page.revoke": "سحب صفحة «كيف تحققنا»",
    "public_pages.config": "تغيير الصفحات العامة", "tip.web": "بلاغ من النموذج العام",
    "public_pages.base_url": "تغيير عنوان الصفحات العامة", "public_pages.allowed_numbers": "تغيير الأرقام الرسمية المسموحة في النص العام",
    "crisis.summary_approve": "اعتماد «ما نعرفه» للصفحة المتجددة", "crisis.summary_withdraw": "سحب «ما نعرفه» من الصفحة المتجددة",
    # إدارة غرفة الأخبار (K5، 25 ديسمبر)
    "user.offboard": "نقل عمل موظف قبل إيقافه", "workflow.unassign": "إعادة شائعة إلى «جديد» دون إسناد",
    "shift.add": "إضافة مناوبة أو إجازة", "shift.remove": "حذف مناوبة أو إجازة", "handoff.create": "تسليم المناوبة",
    "handoff.receive": "استلام المناوبة", "training.staff": "خطوة في مسار تدريب الفريق", "project.save": "حفظ مشروع ممول",
    "project.tag": "وسم عمل بمشروع", "project.untag": "إزالة وسم مشروع", "desk.save": "حفظ مكتب", "desk.delete": "حذف مكتب",
    "desk.claim": "تحديد مكتب الشائعة", "country.apply": "إضافة حزمة بلد غرفة الأخبار", "coalition.share": "«نعمل عليها» مع شركاء",
    "coalition.unshare": "إيقاف «نعمل عليها»", "coalition.export": "تصدير ملف التحالف", "coalition.import": "استيراد ملف تحالف من شريك",
    "coalition.joint": "تسجيل موافقة الشركاء على حكم مشترك", "exit.export": "تصدير حزمة الخروج", "sample.load": "تحميل المساحة التجريبية",
    "sample.remove": "إزالة المساحة التجريبية", "graphic.flag": "تعليم ملف «محتوى قاسٍ»", "graphic.unflag": "إزالة علامة «محتوى قاسٍ»",
    "transparency.structured": "حفظ حقول الشفافية المنظمة",
}
GROUPS = {"login": "الدخول", "user": "المستخدمون", "role": "الأدوار", "verdict": "الأحكام", "claim": "الشائعات",
          "engine": "المحركات", "engines": "المحركات", "backup": "النسخ الاحتياطي", "source": "المصادر", "outlet": "المصادر",
          "ratings": "تقييم المواقع", "cases": "التحقيقات", "storage": "التخزين", "api": "الأنظمة الخارجية", "setting": "الإعدادات",
          "workflow": "سير العمل", "evidence": "الأدلة", "labs": "المختبرات", "figure": "الأرقام المرجعية", "story": "القصص",
          "stories": "القصص", "tip": "البلاغات", "promise": "الوعود", "invite": "المستخدمون", "totp": "الدخول",
          "password": "الدخول", "transfer": "التخزين", "snapshot": "الأرشفة", "entity": "الأشخاص والجهات",
          "contacts": "جهات الاتصال", "foi": "طلبات المعلومات", "prepublish": "قبل النشر", "translate": "الترجمة", "glossary": "قاموس المصطلحات",
          "share": "أرسل إلى المرصد", "class": "التدريب", "assignment": "التدريب", "training": "التدريب",
          "bulletin": "المرصد العام", "season": "المرصد العام", "howwe": "المرصد العام", "campaign": "الحملات المنسّقة",
          "link": "أدوات المكتب", "weather": "المختبرات", "election": "مكتب الانتخابات", "field": "من الميدان", "legal": "المخاطر القانونية",
          "crisis": "الحدث الجاري", "verdict_page": "الصفحات العامة", "public_pages": "الصفحات العامة"}

TARGET = {"live_session": "جلسة مباشرة", "dsr": "طلب صاحب بيانات", "breach": "حادثة تسرّب", "partner_feed": "مرصد شريك",
          "retention": "مدة احتفاظ", "claim": "شائعة", "user": "مستخدم", "role": "دور", "setting": "إعداد", "case": "تحقيق", "source": "مصدر",
          "outlet": "جهة إعلامية", "engine": "محرك", "file": "ملف", "storage": "التخزين", "email": "بريد", "snapshot": "صفحة مؤرشفة",
          "story": "قصة", "entity": "شخص أو جهة", "backup": "نسخة احتياطية", "token": "رمز وصول", "webhook": "عنوان إشعارات",
          "figure": "رقم مرجعي", "promise": "وعد", "tip": "بلاغ", "draft": "مسودة", "sanctions": "قائمة عقوبات",
          "contact": "مصدر بشري", "foi": "طلب معلومات", "item": "مادة مرصودة", "evidence": "دليل",
          "api_token": "رمز وصول", "ip": "جهاز", "class": "صف دراسي", "assignment": "واجب", "submission": "إجابة طالب",
          "bulletin": "نشرة", "season": "قاعدة موسمية", "campaign": "حملة منسّقة", "media": "ملف وسائط",
          "legal_risk": "خطر قانوني", "crisis": "حدث جارٍ", "shift": "مناوبة", "handoff": "تسليم مناوبة", "project": "مشروع ممول",
          "desk": "مكتب", "partner": "مرصد شريك", "system": "النظام", "glossary": "مصطلح", "catalog": "قائمة الأسعار"}

SETTINGS = {"newsroom.probation": "فترة التجربة للصحفي الجديد", "newsroom.targets": "أهداف الأداء", "newsroom.transparency": "حقول الشفافية المنظمة",
            "newsroom.country": "بلد غرفة الأخبار", "newsroom.country_edits": "حزمة بلد غرفة الأخبار", "newsroom.sample": "المساحة التجريبية",
            "newsroom.monthly_report": "تقرير الإدارة الشهري", "newsroom.graphic": "قائمة المحتوى القاسي",
            "four_eyes": "قاعدة «المراجعة الثنائية»", "org.name": "اسم المؤسسة", "workflow.sla_hours": "مهل سير العمل",
            "cases.encrypt_files": "تشفير ملفات التحقيقات", "engines.settings": "إعدادات المساعد الذكي",
            "engines.model_catalog_url": "عنوان قائمة أسعار النماذج", "glossary.builtin_off": "قواعد القاموس المضمّنة الموقوفة",
            "backup.packages": "باقات النسخ الاحتياطي", "prepublish.settings": "قائمة «قبل النشر»", "foi.settings": "مهلة طلبات المعلومات", "rbac.known_permissions": "قائمة الصلاحيات المعروفة",
            "security.require_2fa_roles": "أدوار يلزمها التحقق بخطوتين", "privacy.cloud_case_data": "منع إرسال بيانات التحقيقات إلى خدمات سحابية",
            "mcp.settings": "قراءة أدوات الذكاء الاصطناعي من مرصد (MCP)", "mcp.owners": "أصحاب رموز MCP"}

KEYS = {"label": "الحكم", "grade": "درجة الدليل", "evidence_grade": "درجة الدليل", "status": "الحالة", "note": "ملاحظة",
        "reason": "السبب", "verdict_id": "رقم الحكم", "text": "النص", "value": "القيمة", "enabled": "مفعّل", "on": "مفعّل",
        "assignee_id": "المُسند إليه", "priority": "الأولوية", "due_at": "المهلة", "speaker": "القائل", "tags": "الوسوم",
        "kind": "النوع", "url": "الرابط", "sha256": "البصمة", "fmt": "الصيغة", "user": "المستخدم", "access": "الصلاحية",
        "roles": "الأدوار", "role": "الدور", "permission": "الصلاحية", "effect": "الأثر", "permissions": "الصلاحيات",
        "name": "الاسم", "email": "البريد", "evidence_id": "رقم الدليل", "provider": "الخدمة", "model": "النموذج",
        "self_approved": "اعتمد عمله بنفسه", "device": "الجهاز", "by": "بواسطة", "converted": "ملفات حُوّلت", "tables": "الجداول", "files": "الملفات",
        "token": "الرمز", "entries": "العناصر", "wayback": "أرشيف الإنترنت", "official_item_id": "المصدر الرسمي",
        "count": "العدد", "expires_at": "ينتهي في", "users": "المستخدمون", "full_name": "الاسم",
        "sessions_ended": "أُنهيت جلساته", "share_tokens_revoked": "رموز إرسال أُلغيت", "two_step_kept": "بقي التحقق بخطوتين",
        "other_sessions_ended": "جلسات أخرى أُنهيت", "tool": "الأداة", "results": "عدد النتائج", "scopes": "الصلاحيات", "user_id": "المستخدم", "new_account": "حساب جديد"}
STATUS = {"proposed": "مقترح", "approved": "معتمد", "rejected": "مرفوض", "superseded": "مستبدَل", "reopened": "أُعيد فتحه",
          "new": "جديد", "investigating": "قيد التحقق", "verdict": "محسوم", "dismissed": "مرفوض", "archived": "مؤرشف",
          "assigned": "مُسند", "open": "مفتوح", "closed": "مغلق", "urgent": "عاجل", "high": "مهم", "normal": "عادي",
          "owner": "مالك", "edit": "تعديل", "view": "اطلاع", "grant": "منح", "deny": "منع",
          "ok": "نجحت", "error": "فشلت", "running": "تعمل الآن"}


def action_ar(key: str) -> str:
    if key in ACTIONS:
        return ACTIONS[key]
    group = GROUPS.get(key.split(".")[0])
    return f"{group}: {key.split('.', 1)[-1]}" if group else key


_ROLES: dict[str, str] = {}
_PERMS: dict[str, str] = {}


def _val(v, users: dict[int, str], key: str = "") -> str:
    out = _val_raw(v, users, key)
    return out if len(out) <= 300 else out[:297] + "…"


def _val_raw(v, users: dict[int, str], key: str = "") -> str:
    if key in ("role", "roles") and isinstance(v, str):
        return _ROLES.get(v, v)
    if key in ("role", "roles") and isinstance(v, list):
        return "، ".join(_ROLES.get(x, str(x)) if isinstance(x, str) else _val_raw(x, users) for x in v) or "—"
    if key in ("permission", "permissions") and isinstance(v, str):
        return _PERMS.get(v, v)
    if key in ("permission", "permissions") and isinstance(v, list):
        return "، ".join(_PERMS.get(x, str(x)) for x in v) or "—"
    if v is None or v == "":
        return "—"
    if isinstance(v, bool):
        return "نعم" if v else "لا"
    if key == "user_id" and isinstance(v, int):
        return users.get(v, f"مستخدم {v}")
    if key == "users" and isinstance(v, list):
        return "، ".join(users.get(x, f"مستخدم {x}") if isinstance(x, int) else str(x) for x in v) or "—"
    if key.endswith("_id") and key in ("assignee_id", "by") and isinstance(v, int):
        return users.get(v, f"مستخدم {v}")
    if key in ("by",) and isinstance(v, int):
        return users.get(v, f"مستخدم {v}")
    if isinstance(v, str):
        if key in ("due_at",) or (len(v) >= 19 and v[4:5] == "-" and v[10:11] == "T"):
            try:
                d = datetime.fromisoformat(v)
                return f"{d.day}/{d.month}/{d.year} {d:%H:%M}"
            except ValueError:
                pass
        if v in STATUS:
            return STATUS[v]
        from marsad.desk.foi import STATUSES as _FOI

        return _FOI.get(v, v)
    if isinstance(v, list):
        return "، ".join(_val_raw(x, users) for x in v) or "—"
    if isinstance(v, dict):
        if "key" in v and key in ("role", "roles", ""):
            return _ROLES.get(v["key"], v["key"])
        return "، ".join(f"{KEYS.get(k, k)}: {_val_raw(x, users, k)}" for k, x in v.items())
    return json.dumps(v, ensure_ascii=False) if not isinstance(v, (int, float)) else f"{v:,}" if isinstance(v, int) else str(v)


def details(a: AuditLog, users: dict[int, str]) -> list[dict]:
    """قائمة «المفتاح: قبل ← بعد» مقروءة."""
    before, after = a.before or {}, a.after or {}
    if not isinstance(before, dict):
        before = {"value": before}
    if not isinstance(after, dict):
        after = {"value": after}
    out = []
    for k in dict.fromkeys([*before, *after]):
        b, f = before.get(k), after.get(k)
        out.append({"key": k, "label": KEYS.get(k, k), "before": _val(b, users, k) if k in before else None,
                    "after": _val(f, users, k) if k in after else None})
    return out


def _targets(db: Session, rows: list[AuditLog]) -> dict[tuple[str, str], str]:
    """أسماء الأهداف دفعة واحدة. التحقيق يبقى برقمه: عنوانه سرّ لأعضائه حتى عن المدير."""
    from marsad.models import Role
    from marsad.models.claims import Claim
    from marsad.models.monitoring import Outlet, Source

    names: dict[tuple[str, str], str] = {}
    want: dict[str, set[int]] = {}
    for a in rows:
        if a.target_id.isdigit():
            want.setdefault(a.target_type, set()).add(int(a.target_id))
    models = {"claim": (Claim, lambda x: f"«{' '.join(x.text.split())[:80]}»"), "user": (User, lambda x: x.full_name or x.email),
              "source": (Source, lambda x: x.title or x.url), "outlet": (Outlet, lambda x: x.name)}
    try:
        from marsad.models.engines import Engine

        models["engine"] = (Engine, lambda x: x.name)
    except ImportError:
        pass
    for t, ids in want.items():
        if t not in models:
            continue
        model, fn = models[t]
        for x in db.scalars(select(model).where(model.id.in_(ids))):
            try:
                names[(t, str(x.id))] = fn(x)
            except AttributeError:
                continue
    if want.get("api_token"):
        from marsad.models.org import ApiToken

        for t in db.scalars(select(ApiToken).where(ApiToken.id.in_(want["api_token"]))):
            kind = "رمز إرسال" if "share.send" in (t.scopes or []) else "رمز وصول"
            names[("api_token", str(t.id))] = f"{kind} «{t.name}»"
    roles = {r.key: r.name_ar for r in db.scalars(select(Role))}
    for a in rows:
        if a.target_type == "role" and a.target_id in roles:
            names[("role", a.target_id)] = f"«{roles[a.target_id]}»"
    return names


def target_text(a: AuditLog, names: dict) -> str:
    t = TARGET.get(a.target_type, a.target_type)
    if not a.target_type:
        return ""
    if a.target_type == "setting":
        if a.target_id.endswith("_rev"):
            return "ترقية داخلية للبيانات (تلقائية)"
        return SETTINGS.get(a.target_id, f"إعداد {a.target_id}")
    if a.target_type == "case":
        return f"تحقيق رقم {a.target_id}"
    if a.target_type == "feature" and isinstance(a.after, dict) and a.after.get("name"):
        return f"ميزة «{a.after['name']}»"
    if a.target_type == "backup" and isinstance(a.after, dict) and a.after.get("name"):
        return f"باقة النسخ «{a.after['name']}»"
    n = names.get((a.target_type, a.target_id))
    if n and a.target_type == "api_token":
        return n
    if n:
        return f"{t} {n}"
    if a.target_type == "api_token" and a.action.startswith("share."):
        return f"رمز إرسال {a.target_id}"
    return f"{t} {a.target_id}".strip()


def view(db: Session, rows: list[AuditLog]) -> list[dict]:
    from marsad.models import Role
    from marsad.rbac.permissions import PERMISSIONS

    _ROLES.update({r.key: r.name_ar for r in db.scalars(select(Role))})
    _PERMS.update({k: v.get("ar", k) for k, v in PERMISSIONS.items()})
    users = {u.id: u.full_name or u.email for u in db.scalars(select(User))}
    names = _targets(db, rows)
    return [{"id": a.id, "at": a.at.isoformat(), "actor_id": a.actor_id, "actor": users.get(a.actor_id, "البرنامج") if a.actor_id else "البرنامج",
             "action": a.action, "action_ar": action_ar(a.action), "target_type": a.target_type, "target_id": a.target_id,
             "target": target_text(a, names), "before": a.before, "after": a.after, "details": details(a, users), "ip": a.ip}
            for a in rows]


def query(db: Session, *, actor_id: int | None = None, action: str | None = None, start: str | None = None,
          end: str | None = None, limit: int = 200, tz=None):
    """تصفية بالشخص ونوع العملية (مفتاح كامل أو مجموعة مثل «verdict») والفترة؛ «إلى» تشمل يومها كله بتوقيت البرنامج."""
    from zoneinfo import ZoneInfo

    from datetime import timezone

    zone = (ZoneInfo(tz) if isinstance(tz, str) else tz) if tz else timezone.utc
    stmt = select(AuditLog).order_by(AuditLog.id.desc())
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if action:
        from sqlalchemy import or_

        if "." in action:
            stmt = stmt.where(AuditLog.action == action)
        else:
            stmt = stmt.where(or_(*[AuditLog.action.startswith(p + ".", autoescape=True) for p in action.split(",") if p]))

    def day(s: str, end_: bool):
        try:
            d = datetime.fromisoformat(s.strip()[:10]).date()
            if not 1900 <= d.year <= 2100:
                raise ValueError
            return datetime.combine(d + timedelta(days=1) if end_ else d, time.min, zone)
        except (ValueError, OverflowError):
            raise ValueError("اكتب التاريخ بصيغة 2026-12-01، بين سنة 1900 وسنة 2100.") from None

    s = day(start, False) if start else None
    e = day(end, True) if end else None
    if s and e and s >= e:
        raise ValueError("بداية الفترة بعد نهايتها؛ بدّل التاريخين")
    if s:
        stmt = stmt.where(AuditLog.at >= s)
    if e:
        stmt = stmt.where(AuditLog.at < e)
    return list(db.scalars(stmt.limit(max(1, min(limit, 5000)))))


def meta(db: Session) -> dict:
    used = sorted({a for a in db.scalars(select(AuditLog.action).distinct())})
    groups: dict[str, list[str]] = {}  # الاسم ← البادئات (المحركات: engine وengines)
    for a in used:
        g = a.split(".")[0]
        lst = groups.setdefault(GROUPS.get(g, g), [])
        if g not in lst:
            lst.append(g)
    return {"actions": [{"key": a, "label": action_ar(a)} for a in used],
            "groups": [{"key": ",".join(v), "label": k} for k, v in sorted(groups.items())],
            "people": [{"id": u.id, "name": u.full_name or u.email} for u in db.scalars(select(User).order_by(User.full_name))]}


# الوصول والتفاعل وقدرات التحقق الجديدة (K6، 25 ديسمبر)
ACTIONS.update({
    "reach.config": "تغيير إعدادات الوصول والتفاعل", "card.code": "إصدار «رمز التحقق» لبطاقة نتيجة",
    "card.logo": "رفع شعار الجهة للبطاقات", "card.logo_removed": "إزالة شعار الجهة من البطاقات",
    "card.og": "حفظ صورة معاينة المشاركة لصفحة الحكم", "public.voice": "إنشاء رد صوتي (تجريبي)",
    "prebunk.draft": "كتابة «تنبيه مسبق»", "prebunk.edit": "تعديل «تنبيه مسبق»", "prebunk.approve": "اعتماد «تنبيه مسبق» ونشر صفحته",
    "prebunk.withdraw": "سحب «تنبيه مسبق»", "public.static_export": "تصدير الصفحات العامة ملفات ثابتة",
    "public.static_uploaded": "تأكيد «رفعتها» للصفحات العامة المصدّرة", "public.republish_kit": "تنزيل حزمة إعادة النشر للشركاء",
    "reach.networks_scan": "فحص معرّفات المواقع (مواقع يديرها الطرف نفسه؟)", "audio_source.add": "إضافة بث صوتي",
    "audio_source.update": "تعديل بث صوتي أو إيقافه", "labs.compare": "مقارنة صورتين", "labs.forensics": "فحوص إضافية للصورة",
    "labs.ai_local": "الكاشف المحلي للصور المولّدة", "reach.landmarks_import": "استيراد مستخرج OpenStreetMap للمعالم",
    "labs.location_view": "إظهار موقع التقاط صورة من بلاغ عام",
})
GROUPS.update({"reach": "الوصول والتفاعل", "card": "الوصول والتفاعل", "prebunk": "التنبيه المسبق", "audio_source": "البث الصوتي"})
TARGET.update({"prebunk": "تنبيه مسبق", "audio_source": "بث صوتي"})

# ما يُسمح للمساعد الذكي، ووكلاء التحقق، وخطط التحقق (O2، 26 ديسمبر)
ACTIONS.update({
    "assistant.rules": "تغيير ما يُسمح للمساعد الذكي", "assistant.permission_once": "سمح للمساعد «مرة واحدة»",
    "assistant.permission_always": "سمح للمساعد «دائمًا لهذا» (قاعدة شخصية)", "assistant.permission_reject": "رفض طلبًا من المساعد",
    "assistant.personal_remove": "حذف قاعدة شخصية للمساعد",
    "agent.create": "إنشاء وكيل تحقق", "agent.update": "تعديل وكيل تحقق أو تشغيله", "agent.delete": "حذف وكيل تحقق",
    "agent.import": "استيراد ملف وكيل تحقق",
    "plan.propose": "طلب «خطة تحقق»", "plan.choose": "اختيار «خطة تحقق»", "plan.step_run": "تنفيذ خطوة من خطة التحقق",
    "plan.step_skip": "تخطّي خطوة من خطة التحقق", "plan.step_edit": "تعديل خطوة من خطة التحقق",
    "plan.step_accept": "قبول دليل مقترح من خطة التحقق", "plan.close": "إغلاق «خطة تحقق»",
})
GROUPS.update({"assistant": "المساعد الذكي", "agent": "وكلاء التحقق", "plan": "خطط التحقق"})
TARGET.update({"agent": "وكيل تحقق"})
SETTINGS.update({"assistant.rules": "ما يُسمح للمساعد الذكي", "agents.plans": "إعدادات خطط التحقق",
                 "agents.builtin_seeded": "أمثلة وكلاء التحقق"})

# الشائعات المكررة والدمج، والنفي الرسمي، وسجل النشر، وقواعد «حدث جارٍ» (Q2، الجولة الرابعة)
ACTIONS.update({
    "claim.similar_mark": "تعليم شائعة «تشبه» أخرى", "claim.similar_clear": "إزالة علامة «تشبه»",
    "claim.version_add": "«ضمّها الآن»: رواية أخرى لشائعة موجودة", "claim.merge": "دمج شائعتين", "claim.unmerge": "فكّ دمج شائعتين",
    "publication.add": "تسجيل نشر الحكم", "publication.remove": "حذف سطر من سجل النشر",
    "crisis.rules": "تغيير قواعد الجمع في «حدث جارٍ»", "crisis.kind": "تغيير نوع «حدث جارٍ»",
    "workflow.unassign": "إلغاء إسناد شائعة",
})
GROUPS.update({"publication": "النشر"})
STATUS.update({"merged": "مدموجة", "dismissed": "أُغلقت (لا تستحق)"})

# محرّر الدروس والمحذوفات (31 ديسمبر)
ACTIONS.update({
    "lesson.create": "إضافة درس", "lesson.edit": "تعديل درس", "lesson.hide": "إخفاء درس عن الطلاب",
    "lesson.show": "إظهار درس للطلاب", "lesson.reset": "إرجاع درس إلى نسخته الأصلية", "lesson.delete": "حذف درس إلى المحذوفات",
    "class.delete": "حذف صف إلى المحذوفات", "assignment.delete": "حذف واجب إلى المحذوفات", "exercise.delete": "حذف تمرين إلى المحذوفات",
    "class.restore": "استرجاع صف من المحذوفات", "assignment.restore": "استرجاع واجب من المحذوفات",
    "exercise.restore": "استرجاع تمرين من المحذوفات", "lesson.restore": "استرجاع درس من المحذوفات",
})
