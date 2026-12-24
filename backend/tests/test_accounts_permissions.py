"""اختبارات انحدار لملاحظات الحسابات والصلاحيات والتحقق من المدخلات (الفريق ف8)."""

from datetime import datetime, timedelta

import pyotp

from tests.conftest import ADMIN, invite_user


def _db():
    from marsad.db import get_db

    return next(get_db())


def _audit(admin, action):
    return [a for a in admin.get("/api/admin/audit").json() if a["action"] == action]


def _share_token(c, name="متصفح المكتب"):
    r = c.post("/api/me/share-tokens", json={"name": name, "expires_days": 30})
    assert r.status_code == 200, r.text
    return r.json()


# ---------- 1) لا استيلاء على حساب مفعّل برابط دعوة؛ «إعادة تعيين كلمة المرور» صريحة ----------

def test_reinvite_refused_for_active_user_and_old_links_die(admin, make_client):
    r = admin.post("/api/admin/users", json={"email": "sara@example.com", "roles": [{"key": "journalist"}]})
    uid, first = r.json()["user"]["id"], r.json()["invite_token"]
    second = admin.post(f"/api/admin/users/{uid}/invite").json()["invite_token"]
    # رابط جديد يُبطل السابق
    assert make_client().post("/api/invite/accept", json={"token": first, "password": "sara-password-1"}).status_code == 400
    victim = make_client()
    assert victim.post("/api/invite/accept", json={"token": second, "password": "sara-password-1"}).status_code == 200
    # الحساب مفعّل: لا رابط دعوة جديد
    r = admin.post(f"/api/admin/users/{uid}/invite")
    assert r.status_code == 409 and "إعادة تعيين كلمة المرور" in r.json()["detail"]
    # ولا يعمل أي رابط قديم على حساب له كلمة مرور
    db = _db()
    from marsad.auth import service as auth
    from marsad.models import User

    u, a = db.get(User, uid), db.get(User, 1)
    import secrets

    from marsad.models import Invite

    tok = secrets.token_urlsafe(16)
    db.add(Invite(token_hash=auth._hash_token(tok), user_id=u.id, created_by=a.id, expires_at=datetime.now().astimezone() + timedelta(days=1)))
    db.commit()
    db.close()
    assert make_client().post("/api/invite/accept", json={"token": tok, "password": "attacker-pass-1"}).status_code == 400
    assert victim.get("/api/me").status_code == 200


def test_password_reset_ends_sessions_revokes_tokens_notifies_and_audits(admin, make_client):
    j, uid = invite_user(admin, make_client, "j@example.com", ["journalist"])
    tok = _share_token(j)
    assert admin.post("/api/admin/users/1/password-reset").status_code == 409  # المدير لا يعيد تعيين كلمته من هنا
    r = admin.post(f"/api/admin/users/{uid}/password-reset")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["share_tokens_revoked"] == 1 and out["user"]["has_password"] is False
    assert j.get("/api/me").status_code == 401  # الجلسة القديمة انتهت
    # الرمز ملغى نهائيًا
    db = _db()
    from marsad.models.org import ApiToken

    assert db.get(ApiToken, tok["id"]).revoked_at is not None
    db.close()
    # كلمة المرور القديمة لا تعمل
    assert make_client().post("/api/auth/login", json={"email": "j@example.com", "password": "user-password-1"}).status_code == 401
    # صاحب الحساب يختار كلمة جديدة ويجد التنبيه
    c = make_client()
    assert c.post("/api/invite/accept", json={"token": out["invite_token"], "password": "new-password-22"}).status_code == 200
    notes = c.get("/api/me/notifications").json()
    assert any("أعاد" in str(n) and "جلساتك" in str(n) for n in notes["items"]), notes
    row = _audit(admin, "user.password_reset")[0]
    assert "إعادة تعيين كلمة مرور" in row["action_ar"] and row["actor"] == ADMIN["full_name"]
    assert any(d["label"] == "رموز إرسال أُلغيت" for d in row["details"])


def test_password_reset_keeps_two_step(admin, make_client):
    j, uid = invite_user(admin, make_client, "j@example.com", ["journalist"])
    secret = pyotp.parse_uri(j.post("/api/me/totp/start").json()["otpauth_uri"]).secret
    assert j.post("/api/me/totp/confirm", json={"code": pyotp.TOTP(secret).now()}).status_code == 200
    out = admin.post(f"/api/admin/users/{uid}/password-reset").json()
    assert out["two_step_kept"] is True
    c = make_client()
    r = c.post("/api/invite/accept", json={"token": out["invite_token"], "password": "new-password-22"})
    assert r.status_code == 400 and "رمز التحقق" in r.json()["detail"]
    r = c.post("/api/invite/accept", json={"token": out["invite_token"], "password": "new-password-22",
                                           "totp": pyotp.TOTP(secret).now()})
    assert r.status_code == 200


# ---------- 2) تغيير كلمة المرور ينهي الجلسات الأخرى ----------

def test_password_change_ends_other_sessions(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    other = make_client()
    assert other.post("/api/auth/login", json={"email": "j@example.com", "password": "user-password-1"}).status_code == 200
    r = j.post("/api/me/password", json={"old": "user-password-1", "new": "brand-new-pass-1"})
    assert r.status_code == 200 and r.json()["other_sessions_ended"] == 1
    assert j.get("/api/me").status_code == 200
    assert other.get("/api/me").status_code == 401


def test_accepting_invite_ends_old_sessions(admin, make_client):
    j, uid = invite_user(admin, make_client, "j@example.com", ["journalist"])
    tok = admin.post(f"/api/admin/users/{uid}/password-reset").json()["invite_token"]
    db = _db()
    from marsad.models import SessionToken

    assert db.query(SessionToken).filter(SessionToken.user_id == uid).count() == 0
    db.close()
    c = make_client()
    assert c.post("/api/invite/accept", json={"token": tok, "password": "new-password-22"}).status_code == 200


# ---------- 3) الحضور لمن يستطيع فتح الصفحة فقط ----------

def test_presence_requires_access(admin, make_client):
    from marsad.api import presence

    presence.reset()
    j1, _ = invite_user(admin, make_client, "j1@example.com", ["journalist"])
    j2, u2 = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    tr, _ = invite_user(admin, make_client, "t@example.com", ["trainee"])
    case_id = j1.post("/api/cases", json={"title": "تحقيق سري"}).json()["id"]
    assert j1.post("/api/presence", json={"path": f"/cases/{case_id}"}).status_code == 200
    r = j2.post("/api/presence", json={"path": f"/cases/{case_id}"})
    assert r.status_code == 404
    assert j2.post("/api/presence", json={"path": "/cases/99999"}).status_code == 404  # الرد نفسه لغير الموجود
    assert admin.post("/api/presence", json={"path": f"/cases/{case_id}"}).status_code == 404  # ولو كان مديرًا
    # بعد إضافته عضوًا يظهر ويرى
    j1.post(f"/api/cases/{case_id}/members", json={"user_id": u2, "access": "view"})
    assert j2.post("/api/presence", json={"path": f"/cases/{case_id}"}).status_code == 200
    cid = j1.post("/api/claims", json={"text": "ادّعاء للتجربة عن الحضور في الصفحة"}).json()["id"]
    assert j2.post("/api/presence", json={"path": f"/claims/{cid}"}).status_code == 200
    assert tr.post("/api/presence", json={"path": f"/claims/{cid}"}).status_code == 404
    assert j1.post("/api/presence", json={"path": "/story-builder/12345"}).status_code == 404
    presence.reset()


# ---------- 4، 5) طلبات المعلومات ----------

def test_foi_export_saves_no_file_and_shared_edit_owner_only(admin, make_client):
    from marsad.core import paths

    j1, _ = invite_user(admin, make_client, "j1@example.com", ["journalist"])
    j2, _ = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    rid = j1.post("/api/foi", json={"authority": "وزارة\x00 المالية", "subject": "عقود\x07 2025", "details": "سطر\x00\nثان",
                                    "shared": True}).json()["id"]
    v = j1.get(f"/api/foi/{rid}").json()
    assert v["authority"] == "وزارة المالية" and "\x07" not in v["subject"] and "\x00" not in v["details"]
    root = paths.ensure_storage().root
    before = {p for p in root.rglob("*") if p.is_file()}
    r = j1.get("/api/foi/export?fmt=xlsx")
    assert r.status_code == 200
    assert not ({p for p in root.rglob("*") if p.is_file()} - before)  # لا نسخة في المجلد المشترك
    # الزميل في طلب مشترك: الحالة نعم، البيانات والمشاركة والقضية لا
    assert j2.put(f"/api/foi/{rid}", json={"authority": "x", "subject": "y", "shared": False}).status_code == 403
    assert j2.put(f"/api/foi/{rid}", json={"authority": "وزارة المالية", "subject": "عقود", "case_id": None}).status_code == 403
    assert j2.post(f"/api/foi/{rid}/status", json={"status": "waiting"}).status_code == 200
    assert j1.post("/api/foi", json={"authority": "x", "subject": "y", "submitted_at": "0001-01-01"}).status_code == 422
    # سجل العمليات بحالات عربية
    row = _audit(admin, "foi.status")[0]
    assert row["details"][0]["before"] == "مُقدَّم" and row["details"][0]["after"] == "قيد الانتظار"


# ---------- 7) قواعد التصدير الصريحة ----------

def test_export_rules_explicit(admin, make_client):
    from marsad.api.exports import EXPORT_RULES, rule_allows

    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    perms = set(j.get("/api/me").json()["access"]["effective"])
    assert "data.export" not in perms
    # البيانات الشخصية تُنقل لصاحبها دون «تصدير البيانات»
    assert rule_allows("foi", perms) and rule_allows("contacts", perms)
    assert j.get("/api/foi/export?fmt=csv").status_code == 200
    assert j.get("/api/contacts/export?fmt=csv").status_code == 200
    assert not EXPORT_RULES["foi"]["saved"] and not EXPORT_RULES["contacts"]["saved"]
    # سجل العمليات يحتاج التصدير
    assert not rule_allows("audit", perms) and rule_allows("audit", {"audit.view", "data.export"})
    # النشرة: المسودة لمن يحرّرها، والمعتمدة لمن يرى المرصد
    assert not rule_allows("bulletin_draft", {"monitor.view"}) and rule_allows("bulletin_approved", {"monitor.view"})
    # جدول الدرجات: مدرّس الصف وحده (أو المدير)
    t1, _ = invite_user(admin, make_client, "t1@example.com", ["teacher"])
    t2, _ = invite_user(admin, make_client, "t2@example.com", ["teacher"])
    c = t1.post("/api/classroom/classes", json={"name": "صف"}).json()
    assert t1.get(f"/api/classroom/classes/{c['id']}/gradebook/export?fmt=csv").status_code == 200
    assert t2.get(f"/api/classroom/classes/{c['id']}/gradebook/export?fmt=csv").status_code == 403


# ---------- 8) تشغيل النسخ الاحتياطي لا يغرق السجل ----------

def test_backup_run_audited_once_without_setting_noise(admin, tmp_path):
    from marsad import backups

    p = admin.post("/api/admin/backup/packages", json={"name": "تجربة", "items": ["db:claims"], "dest": str(tmp_path / "bk")}).json()
    n_settings = len(_audit(admin, "setting.change"))
    db = _db()
    r = backups.run_package(db, p["id"])
    db.close()
    assert r["ok"], r
    assert len(_audit(admin, "setting.change")) == n_settings  # لا «تغيير إعداد» من حالة التشغيل
    pkg = next(x for x in admin.get("/api/admin/backup/packages").json() if x["id"] == p["id"])
    assert pkg["last_status"] == "ok"
    # التشغيل اليدوي يُسجَّل مرة باسم المدير وباسم الباقة
    assert admin.post(f"/api/admin/backup/packages/{p['id']}/run").status_code == 200
    rows = _audit(admin, "backup.run")
    assert len(rows) == 1 and rows[0]["actor"] == ADMIN["full_name"] and "تجربة" in rows[0]["target"]


# ---------- 9) تسميات السجل ----------

def test_audit_labels_readable(admin, make_client):
    j, uid = invite_user(admin, make_client, "j@example.com", ["journalist"])
    _share_token(j, "هاتفي")
    row = _audit(admin, "share.token.create")[0]
    assert row["target"] == "رمز إرسال «هاتفي»"
    assert {d["label"] for d in row["details"]} >= {"الاسم", "ينتهي في"}
    assert "T" not in next(d for d in row["details"] if d["label"] == "ينتهي في")["after"]
    meta = admin.get("/api/admin/audit/meta").json()
    assert any(g["label"] == "أرسل إلى المرصد" for g in meta["groups"])
    from marsad.audit_view import _val

    assert _val([uid], {uid: "سارة"}, "users") == "سارة"


def test_name_change_is_audited(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.put("/api/me/name", json={"full_name": "سارة\x00 أحمد"}).json()["full_name"] == "سارة أحمد"
    row = _audit(admin, "user.rename")[0]
    assert row["action_ar"] == "تعديل الاسم الظاهر" and row["details"][0]["after"] == "سارة أحمد"


# ---------- 10) الإيقاف يلغي رموز الإرسال نهائيًا ----------

def test_deactivation_revokes_share_tokens_permanently(admin, make_client):
    j, uid = invite_user(admin, make_client, "j@example.com", ["journalist"])
    tok = _share_token(j)
    admin.put(f"/api/admin/users/{uid}/active", json={"active": False})
    admin.put(f"/api/admin/users/{uid}/active", json={"active": True})
    c = make_client()
    r = c.get("/api/share/ping", headers={"Authorization": f"Bearer {tok['token']}"})
    assert r.status_code == 401


# ---------- 11) إبطاء الدخول دون قفل حساب الآخرين ----------

def test_lockout_is_per_device_and_uniform(admin, make_client):
    from marsad.auth import service as auth
    from marsad.auth import throttle

    db = _db()
    for _ in range(5):
        try:
            auth.authenticate(db, ADMIN["email"], "wrong-pass-xx", ip="10.0.0.9")
        except auth.AuthError:
            pass
    try:
        auth.authenticate(db, ADMIN["email"], ADMIN["password"], ip="10.0.0.9")
        raise AssertionError("كان يجب أن يُقفل")
    except auth.AuthError as e:
        locked_msg = str(e)
    assert "مقفل" in locked_msg
    # المدير نفسه من جهاز آخر يدخل
    assert auth.authenticate(db, ADMIN["email"], ADMIN["password"], ip="10.0.0.1").email == ADMIN["email"]
    db.commit()
    # بريد غير موجود: الرسالة والقفل نفسهما (لا يُعرف وجود الحساب)
    msgs = []
    for _ in range(6):
        try:
            auth.authenticate(db, "nobody@example.com", "wrong-pass-xx", ip="10.0.0.9")
        except auth.AuthError as e:
            msgs.append(str(e))
    assert msgs[0] == "البريد أو كلمة المرور غير صحيحة" and msgs[-1].split("حاول")[0] == locked_msg.split("حاول")[0]
    # المدير يفتح القفل
    uid = 1
    assert admin.get("/api/admin/users").json()[0]["locked"] is True
    admin.post(f"/api/admin/users/{uid}/unlock")
    assert not throttle.locked(ADMIN["email"])
    db.close()


def test_ip_throttle_after_many_failures(admin):
    from marsad.auth import service as auth
    from marsad.auth import throttle

    db = _db()
    last = ""
    for i in range(throttle.IP_LIMIT + 2):
        try:
            auth.authenticate(db, f"u{i}@example.com", "wrong-pass-xx", ip="10.9.9.9")
        except auth.AuthError as e:
            last = str(e)
    assert "من هذا الجهاز" in last and "انتظر" in last
    # الجهاز الآخر غير متأثر
    assert auth.authenticate(db, ADMIN["email"], ADMIN["password"], ip="10.9.9.8")
    db.commit()
    from marsad.models import AuditLog

    assert any(a.action == "login.ip_throttled" for a in db.query(AuditLog))
    db.close()


# ---------- 14) المدير يطّلع على صف غيره ----------

def test_admin_viewing_class(admin, make_client):
    t, _ = invite_user(admin, make_client, "t@example.com", ["teacher"])
    c = t.post("/api/classroom/classes", json={"name": "صف\x00 الصباح"}).json()
    assert c["name"] == "صف الصباح" and c["join_code"] and c["as_admin"] is False
    d = admin.get(f"/api/classroom/classes/{c['id']}").json()
    assert d["is_teacher"] and d["as_admin"] and "join_code" not in d
    listed = admin.get("/api/classroom/classes").json()["teaching"]
    assert all("join_code" not in x for x in listed if x["as_admin"])


# ---------- 16، 20) قبل النشر ----------

def test_prepublish_override_restricted_and_editors_edit_items(admin, make_client):
    j1, _ = invite_user(admin, make_client, "j1@example.com", ["journalist"])
    j2, _ = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = j1.post("/api/claims", json={"text": "ادّعاء زميل عن إغلاق المدارس غدًا"}).json()["id"]
    v = j2.get(f"/api/prepublish/claim/{cid}").json()
    assert v["can_override"] is False and v["can_edit_items"] is False
    r = j2.post(f"/api/prepublish/claim/{cid}/override", json={"reason": "سبب كافٍ للتجاوز"})
    assert r.status_code == 403
    assert j2.post(f"/api/prepublish/claim/{cid}/tick", json={"key": "privacy", "done": True}).status_code == 200
    assert j1.get(f"/api/prepublish/claim/{cid}").json()["can_override"] is True
    r = j1.post(f"/api/prepublish/claim/{cid}/override", json={"reason": "عاجل\x00 وراجعه المحرر"})
    assert r.status_code == 200 and "\x00" not in r.json()["reason"]
    assert ed.get(f"/api/prepublish/claim/{cid}").json()["can_override"] is True
    # المحرّر يعدّل البنود؛ الحد 30 ولا تكرار
    assert ed.put("/api/prepublish/settings", json={"items": [{"label": "الخصوصية"}, {"label": "موافقة رئيس التحرير"}],
                                                    "mode": "confirm"}).status_code == 200
    r = ed.put("/api/prepublish/settings", json={"items": [{"label": f"بند {i}"} for i in range(31)], "mode": "confirm"})
    assert r.status_code == 422 and "30" in r.json()["detail"]
    r = ed.put("/api/prepublish/settings", json={"items": [{"label": "الأرقام"}, {"label": "الارقام"}], "mode": "confirm"})
    assert r.status_code == 422 and "مكرر" in r.json()["detail"]
    assert j2.put("/api/prepublish/settings", json={"items": [{"label": "x"}], "mode": "warn"}).status_code == 403
    assert ed.post("/api/prepublish/settings/reset").status_code == 200


def test_prepublish_hints_urls_names_and_human_fields(admin):
    from marsad.desk.prepublish import name_candidates, numbers

    assert [v for _, v in numbers("الخبر في https://site.com/news/2024555 وفيه 45 محطة")] == [45.0]
    assert "أحمد خالد" in name_candidates("قال الناطق أحمد خالد إن المدارس مغلقة")
    assert "محمد العلي" in name_candidates("وصرّح محمد العلي بأن القرار نهائي")
    assert name_candidates("قال مصدر مطلع إن 45 محطة أغلقت") == []
    cid = admin.post("/api/claims", json={"text": "قال الناطق أحمد خالد إن 3456 أسرة تضررت، انظر https://x.com/s/987654"}).json()["id"]
    from marsad.models.claims import Evidence

    db = _db()
    db.add(Evidence(claim_id=cid, kind="file", title="صورة", data={"media_id": 3456, "lat": 31.9}, added_by=1))
    db.commit()
    db.close()
    v = admin.get(f"/api/prepublish/claim/{cid}").json()
    by = {i["key"]: i for i in v["items"]}
    assert by["numbers"]["hints"] and by["numbers"]["hints"][0]["values"] == ["3456"]  # رقم الملف الداخلي لا يُعدّ مصدرًا
    assert "أحمد خالد" in by["names"]["hints"][0]["values"]


# ---------- 19) «أين ملفاتي؟» من SUBDIRS ----------

def test_storage_folders_from_subdirs(admin):
    keys = {f["key"] for f in admin.get("/api/admin/storage/folders").json()["folders"]}
    assert {"training", "foi", "claims", "cases"} <= keys and "tmp" not in keys and "logs" not in keys


# ---------- 20) اسم الجهة المحظور بكل صيغه ----------

def test_blocked_org_variants(admin):
    from marsad.core.branding import clean_org, org_display_name
    from marsad.rbac.service import set_setting

    for name in ["معهد الاعلام الاردني", "المعهد الأردني للإعلام", "Jordan Media Inst.", "JMI", "جامعة موته", "Mu'tah University"]:
        assert clean_org(name) == "", name
    assert clean_org("مرصد الإعلام المستقل") == "مرصد الإعلام المستقل"
    db = _db()
    set_setting(db, "org.name", "المعهد الأردني للإعلام")
    db.commit()
    assert org_display_name(db) == "مرصد التحقق"
    db.close()


# ---------- ط6: التدريب والمختبر والترجمة ----------

def test_join_code_brute_force_throttled(admin, make_client):
    st, _ = invite_user(admin, make_client, "s@example.com", ["trainee"])
    codes = [st.post("/api/classroom/join", json={"code": f"ZZZZ{i:02d}"}).status_code for i in range(11)]
    assert codes[:10] == [422] * 10 and codes[10] == 429
    r = st.post("/api/classroom/join", json={"code": "ZZZZ99"})
    assert r.status_code == 429 and "انتظر" in r.json()["detail"]


def test_naive_due_at_normalized(admin, make_client):
    t, _ = invite_user(admin, make_client, "t@example.com", ["teacher"])
    c = t.post("/api/classroom/classes", json={"name": "صف"}).json()
    ids = [e["id"] for e in t.get("/api/classroom/exercises").json()][:1]
    a = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "و\x001", "exercise_ids": ids}).json()
    assert a["title"] == "و1"
    r = t.put(f"/api/classroom/assignments/{a['id']}", json={"title": "و1", "exercise_ids": ids, "due_at": "2030-01-01T10:00:00"})
    assert r.status_code == 200, r.text
    assert r.json()["overdue"] is False and r.json()["due_at"].endswith(("+03:00", "+02:00"))
    r = t.put(f"/api/classroom/assignments/{a['id']}", json={"title": "و1", "exercise_ids": ids, "due_at": "2001-01-01T10:00:00"})
    assert r.json()["overdue"] is True


def test_place_time_year_range(admin):
    r = admin.post("/api/labs/place-time", json={"lat": 31.95, "lon": 35.9, "date": "0001-01-01"})
    assert r.status_code == 422 and "1900" in r.json()["detail"]
    r = admin.post("/api/labs/place-time", json={"lat": 31.95, "lon": 35.9, "date": "2026-06-01", "claimed": "0001-01-01T10:00"})
    assert r.status_code == 422


def test_translate_message_grammar():
    from marsad.api.translate import lang_in

    assert lang_in("العربية") == "بالعربية"


# ---------- الصحفي يتعلّم ----------

def test_journalist_can_do_lessons(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert "training.participate" in j.get("/api/me").json()["access"]["effective"]
    assert j.get("/api/classroom/lessons").status_code == 200


def test_migration_gives_existing_journalists_training(app_env):
    import importlib.util
    from pathlib import Path

    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext
    from sqlalchemy import delete, select

    from marsad.db import get_db, init_engine
    from marsad.migrate import upgrade
    from marsad.models import Role, RolePermission
    from marsad.rbac.service import seed_builtin_roles

    engine = init_engine()
    upgrade(engine)
    db = next(get_db())
    seed_builtin_roles(db)
    db.commit()
    jid = db.scalar(select(Role.id).where(Role.key == "journalist"))
    db.execute(delete(RolePermission).where(RolePermission.role_id == jid, RolePermission.permission == "training.participate"))
    db.commit()
    db.close()
    f = Path(__file__).parents[1] / "marsad" / "migrations" / "versions" / "0021_journalist_training.py"
    spec = importlib.util.spec_from_file_location("m0021", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            mod.upgrade()
            mod.upgrade()  # مرتين لا يكرر
    db = next(get_db())
    perms = [p for p in db.scalars(select(RolePermission.permission).where(RolePermission.role_id == jid))]
    assert perms.count("training.participate") == 1
    db.close()
