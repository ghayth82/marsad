"""خزنة دفتر المصادر: تشفير خاص بكل مستخدم لا يفتحه المدير ولا من يملك النسخ الاحتياطية.

كيف يعمل:
- لكل مستخدم زوج مفاتيح (X25519). العام محفوظ كما هو؛ الخاص مغلّف مرتين: بمفتاح من كلمة مروره (scrypt)،
  وبمفتاح من «رمز الاسترداد» الذي يُعرض له مرة واحدة.
- لكل مصدر مفتاح عشوائي (AES-256-GCM) يشفّر بياناته وملاحظات تواصله وروابطه. هذا المفتاح مغلّف بالمفتاح العام
  لصاحب المصدر ولكل زميل شاركه معه (contact_keys).
- عند الدخول تُفتح الخزنة بكلمة المرور، ويُحفظ المفتاح الخاص في جلسة الدخول مغلّفًا بمفتاح من رمز الجلسة
  (الرمز في متصفح المستخدم وحده، والقاعدة فيها بصمته فقط). بانتهاء الجلسة لا يبقى ما يفتح الدفتر في القاعدة.

ما لا يُفتح دون المستخدم: الاسم والصفة والجهة والمجال وطرق التواصل والموثوقية والملاحظات، وملاحظات التواصل والروابط.
ما يبقى ظاهرًا لمن يدير الخادم أو يملك النسخ (بيانات وصفية): عدد المصادر لكل مستخدم، تواريخ الإضافة والتعديل والتواصل،
وسيلة كل تواصل (مكالمة، لقاء…)، مع من شوركَ كل مصدر، وأي ادّعاء أو شخص رُبط به.

الانتقال من التشفير السابق (بسر البرنامج): المصادر القديمة تبقى مقروءة كما هي، وتُنقل إلى التشفير الخاص تلقائيًا
حين يكون لصاحبها ولكل من شوركَها مفتاح (أي بعد أول دخول لكل منهم). لا يُحذف شيء ولا يضيع شيء في الانتقال.

النسيان: من نسي كلمة مروره وأعاد المدير تعيينها، يفتح دفتره برمز الاسترداد. من فقد الاثنين لا يستعيد مصادره
المنقولة (ولا المدير)؛ هذا ثمن ألا يقرأها أحد غيره، ويُقال له ذلك صراحةً قبل أن يحدث.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.models import SessionToken, User

PREFIX = "u1:"  # بيانات مشفّرة بمفتاح المصدر (لا بسر البرنامج)
RAW = serialization.Encoding.Raw


class VaultLocked(Exception):
    """الخزنة غير مفتوحة في هذه الجلسة: الرسالة تقول للمستخدم ماذا يفعل."""


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _unb64(s: str) -> bytes:
    return base64.b64decode(s.encode())


# ---------- أدوات التشفير ----------

def _seal(key: bytes, plain: bytes, aad: bytes = b"") -> str:
    n = os.urandom(12)
    return _b64(n + AESGCM(key).encrypt(n, plain, aad))


def _open(key: bytes, token: str, aad: bytes = b"") -> bytes:
    raw = _unb64(token)
    return AESGCM(key).decrypt(raw[:12], raw[12:], aad)


def _kdf(secret: str, salt: bytes) -> bytes:
    """الصيغة الأولى «s1»: scrypt بذاكرة 16 ميغابايت (أضعف من تجزئة كلمة الدخول)؛ تُقرأ ولا يُغلَّف بها جديد."""
    return hashlib.scrypt(secret.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def _kdf2(secret: str, salt: bytes) -> bytes:
    """«s2»: argon2id بالكلفة نفسها التي تُجزَّأ بها كلمة الدخول (64 ميغابايت، 3 مرات)، فلا يكون الدفتر الهدف الأرخص
    لمن نسخ القاعدة ويحاول تخمين كلمة السر."""
    from argon2 import PasswordHasher
    from argon2.low_level import Type, hash_secret_raw

    ph = PasswordHasher()
    return hash_secret_raw(secret.encode(), salt, time_cost=ph.time_cost, memory_cost=ph.memory_cost,
                           parallelism=ph.parallelism, hash_len=32, type=Type.ID)


def _wrap_priv(priv: bytes, secret: str) -> str:
    salt = os.urandom(16)
    return "s2:" + _b64(salt) + ":" + _seal(_kdf2(secret, salt), priv, b"marsad-vault-priv")


def needs_rewrap(blob: str | None) -> bool:
    """مغلّف بالصيغة الأولى: يُعاد تغليفه بالأقوى عند أول فتح بكلمة السر (أو برمز الاسترداد)، دون أن يلاحظ أحد."""
    return bool(blob) and blob.startswith("s1:")


def _unwrap_priv(blob: str | None, secret: str) -> bytes | None:
    if not blob or not blob.startswith(("s1:", "s2:")):
        return None
    ver, salt, tok = blob.split(":", 2)
    kdf = _kdf if ver == "s1" else _kdf2
    try:
        return _open(kdf(secret, _unb64(salt)), tok, b"marsad-vault-priv")
    except (InvalidTag, ValueError):
        return None


def _session_key(token: str) -> bytes:
    # رمز الجلسة عشوائي (32 بايت)، فاشتقاق سريع يكفي؛ والقاعدة تحفظ sha256 للرمز لا هذا المفتاح
    return hashlib.sha256(b"marsad-session-vault:" + token.encode()).digest()


def _wrap_for(pub_b64: str, dek: bytes) -> str:
    eph = X25519PrivateKey.generate()
    shared = eph.exchange(X25519PublicKey.from_public_bytes(_unb64(pub_b64)))
    k = HKDF(hashes.SHA256(), 32, None, b"marsad-contact-key").derive(shared)
    return _b64(eph.public_key().public_bytes(RAW, serialization.PublicFormat.Raw)) + ":" + _seal(k, dek)


def _unwrap_dek(priv: bytes, wrapped: str) -> bytes | None:
    try:
        epub, tok = wrapped.split(":", 1)
        shared = X25519PrivateKey.from_private_bytes(priv).exchange(X25519PublicKey.from_public_bytes(_unb64(epub)))
        k = HKDF(hashes.SHA256(), 32, None, b"marsad-contact-key").derive(shared)
        return _open(k, tok)
    except (InvalidTag, ValueError):
        return None


def recovery_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # دون الحروف الملتبسة (O و0، I و1)
    raw = "".join(secrets.choice(alphabet) for _ in range(24))
    return "-".join(raw[i:i + 4] for i in range(0, 24, 4))


def _norm_code(code: str) -> str:
    c = "".join(ch for ch in (code or "").upper() if ch.isalnum())
    return "-".join(c[i:i + 4] for i in range(0, len(c), 4))


# ---------- مفاتيح المستخدم ----------

def _new_keypair(user: User, password: str) -> bytes:
    priv = X25519PrivateKey.generate()
    raw = priv.private_bytes(RAW, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    user.contacts_pub = _b64(priv.public_key().public_bytes(RAW, serialization.PublicFormat.Raw))
    user.contacts_priv_pw = _wrap_priv(raw, password)
    user.contacts_priv_rc = None
    return raw


def _store_in_session(db: Session, token: str | None, priv: bytes) -> None:
    if not token:
        return
    db.flush()  # الجلسة أُضيفت للتو (القاعدة لا تُفرَّغ تلقائيًا)
    st = db.scalar(select(SessionToken).where(SessionToken.token_hash == hashlib.sha256(token.encode()).hexdigest()))
    if st is not None:
        st.contacts_key = _seal(_session_key(token), priv, b"marsad-session")


def on_password(db: Session, user: User, password: str, token: str | None) -> str:
    """بعد دخول أو قبول دعوة أو إعداد (كلمة المرور معروفة الآن): يفتح الخزنة في الجلسة، وينشئ المفتاح أول مرة،
    وينقل ما يمكن نقله من المصادر القديمة. يُرجع الحالة: ready | needs_recovery | locked."""
    from marsad.auth.travel import vault_locked

    if vault_locked(db, user):  # «القفل السريع»: لا يفتح الدخول بكلمة المرور الدفتر حتى يُرفع القفل برمز الرجوع
        return "locked"
    priv = None
    if user.contacts_pub:
        priv = _unwrap_priv(user.contacts_priv_pw, password)
        if priv is None:
            return "needs_recovery"  # تغيّرت كلمة المرور بإعادة تعيين من المدير: يفتحها رمز الاسترداد
        if needs_rewrap(user.contacts_priv_pw):
            user.contacts_priv_pw = _wrap_priv(priv, password)  # تغليف أقوى، والمفتاح نفسه (المصادر لا تُمس)
    else:
        priv = _new_keypair(user, password)
    _store_in_session(db, token, priv)
    db.flush()
    migrate_legacy(db)
    return "ready"


def change_password(user: User, old: str, new: str) -> None:
    """تغيير كلمة المرور يعيد تغليف المفتاح الخاص بالجديدة (المصادر نفسها لا تُمس)."""
    if not user.contacts_pub:
        return
    priv = _unwrap_priv(user.contacts_priv_pw, old)
    if priv is not None:
        user.contacts_priv_pw = _wrap_priv(priv, new)


def session_priv(db: Session, user: User, token: str | None) -> bytes | None:
    if not token or not user.contacts_pub:
        return None
    st = db.scalar(select(SessionToken).where(SessionToken.token_hash == hashlib.sha256(token.encode()).hexdigest()))
    if st is None or st.user_id != user.id or not st.contacts_key:
        return None
    try:
        return _open(_session_key(token), st.contacts_key, b"marsad-session")
    except (InvalidTag, ValueError):
        return None


def state(db: Session, user: User, token: str | None) -> dict:
    """ما تعرضه الواجهة: هل الدفتر مفتوح، وهل أنشأ المستخدم رمز الاسترداد."""
    if not user.contacts_pub:
        st = "new"
    elif session_priv(db, user, token) is not None:
        st = "ready"
    else:
        st = "locked"
    return {"state": st, "has_recovery_code": bool(user.contacts_priv_rc), "legacy": legacy_count(db, user)}


def unlock(db: Session, user: User, password: str, token: str | None) -> str:
    """يفتح الدفتر في هذه الجلسة بكلمة المرور (جلسة بدأت قبل الترقية، أو بعد إعادة تشغيل). يُرجع الحالة."""
    from argon2 import PasswordHasher
    from argon2.exceptions import InvalidHashError, VerifyMismatchError

    try:
        PasswordHasher().verify(user.password_hash or "", password)
    except (VerifyMismatchError, InvalidHashError):
        raise VaultLocked("كلمة المرور غير صحيحة") from None
    from marsad.auth.travel import vault_locked

    if vault_locked(db, user):
        raise VaultLocked("«القفل السريع» مفعّل: ارفعه أولًا برمز الرجوع من «تفضيلاتي ← الجلسات والأجهزة»")
    return on_password(db, user, password, token)


def make_recovery_code(db: Session, user: User, token: str | None) -> str:
    """رمز استرداد جديد (يُبطل السابق). يحتاج الدفتر مفتوحًا في هذه الجلسة. يُعرض مرة واحدة ولا يُحفظ نصه."""
    priv = session_priv(db, user, token)
    if priv is None:
        raise VaultLocked("افتح دفترك بكلمة مرورك أولًا")
    code = recovery_code()
    user.contacts_priv_rc = _wrap_priv(priv, code)
    return code


def recover(db: Session, user: User, code: str, password: str, token: str | None) -> None:
    """بعد إعادة تعيين كلمة المرور: رمز الاسترداد يفتح المفتاح القديم، فيُغلَّف بكلمة المرور الحالية."""
    from argon2 import PasswordHasher
    from argon2.exceptions import InvalidHashError, VerifyMismatchError

    try:
        PasswordHasher().verify(user.password_hash or "", password)
    except (VerifyMismatchError, InvalidHashError):
        raise VaultLocked("كلمة المرور الحالية غير صحيحة") from None
    priv = _unwrap_priv(user.contacts_priv_rc, _norm_code(code))
    if priv is not None and needs_rewrap(user.contacts_priv_rc):
        user.contacts_priv_rc = _wrap_priv(priv, _norm_code(code))
    if priv is None:
        raise VaultLocked("رمز الاسترداد غير صحيح")
    user.contacts_priv_pw = _wrap_priv(priv, password)
    _store_in_session(db, token, priv)


def start_over(db: Session, user: User, password: str, token: str | None) -> int:
    """«ابدأ دفترًا جديدًا» لمن فقد كلمة مروره ورمز الاسترداد: مفتاح جديد. المصادر المنقولة السابقة لا تُحذف،
    وتبقى مقفلة. المفتاح السابق مغلّفًا برمز الاسترداد يُحفظ جانبًا (vault.retired.<id>)، فلو وُجد الرمز لاحقًا
    تُفتح به من جديد (recover_retired). يُرجع عدد المصادر التي بقيت مقفلة."""
    from argon2 import PasswordHasher
    from argon2.exceptions import InvalidHashError, VerifyMismatchError
    from sqlalchemy import func

    from marsad.models import SystemSetting
    from marsad.models.desk import ContactKey

    try:
        PasswordHasher().verify(user.password_hash or "", password)
    except (VerifyMismatchError, InvalidHashError):
        raise VaultLocked("كلمة المرور غير صحيحة") from None
    locked = db.scalar(select(func.count(ContactKey.id)).where(ContactKey.user_id == user.id)) or 0
    if user.contacts_priv_rc:  # مفتاح لا يفتحه إلا رمز صاحبه: لا معنى لتسجيله في سجل العمليات
        row = db.get(SystemSetting, f"vault.retired.{user.id}")
        kept = list(row.value or []) if row else []
        val = (kept + [{"pub": user.contacts_pub, "rc": user.contacts_priv_rc}])[-5:]
        if row is None:
            db.add(SystemSetting(key=f"vault.retired.{user.id}", value=val))
        else:
            row.value = val
    priv = _new_keypair(user, password)
    _store_in_session(db, token, priv)
    return locked


def recover_retired(db: Session, user: User, code: str, token: str | None) -> int:
    """رمز استرداد قديم وُجد بعد «ابدأ دفترًا جديدًا»: يفتح المفتاح القديم، ويُعاد تغليف مفاتيح مصادره بالمفتاح الحالي."""
    from marsad.models.desk import ContactKey
    from marsad.rbac.service import get_setting

    cur = session_priv(db, user, token)
    if cur is None:
        raise VaultLocked("افتح دفترك بكلمة مرورك أولًا")
    n = 0
    for old in get_setting(db, f"vault.retired.{user.id}", []) or []:
        priv = _unwrap_priv(old.get("rc"), _norm_code(code))
        if priv is None:
            continue
        for row in db.scalars(select(ContactKey).where(ContactKey.user_id == user.id)):
            if _unwrap_dek(cur, row.wrapped) is None:
                dek = _unwrap_dek(priv, row.wrapped)
                if dek is not None:
                    row.wrapped = _wrap_for(user.contacts_pub, dek)
                    n += 1
    if not n:
        raise VaultLocked("رمز الاسترداد لا يفتح أي مصدر مقفل")
    return n


# ---------- المفاتيح لكل مصدر ----------

class Keyring:
    """مفاتيح المصادر التي يحق لهذا المستخدم قراءتها، في هذا الطلب."""

    def __init__(self, db: Session, user: User, priv: bytes | None):
        self.db, self.user, self.priv = db, user, priv
        self._cache: dict[int, bytes | None] = {}

    @property
    def ready(self) -> bool:
        return self.priv is not None

    def dek(self, contact_id: int) -> bytes | None:
        if contact_id in self._cache:
            return self._cache[contact_id]
        from marsad.models.desk import ContactKey

        k = None
        if self.priv is not None:
            row = self.db.scalar(select(ContactKey).where(ContactKey.contact_id == contact_id, ContactKey.user_id == self.user.id))
            k = _unwrap_dek(self.priv, row.wrapped) if row else None
        self._cache[contact_id] = k
        return k

    def preload(self, ids: list[int]) -> None:
        from marsad.models.desk import ContactKey

        todo = [i for i in ids if i not in self._cache]
        if self.priv is None or not todo:
            return
        for k in range(0, len(todo), 500):
            for row in self.db.scalars(select(ContactKey).where(ContactKey.user_id == self.user.id,
                                                                ContactKey.contact_id.in_(todo[k:k + 500]))):
                self._cache[row.contact_id] = _unwrap_dek(self.priv, row.wrapped)
        for i in todo:
            self._cache.setdefault(i, None)

    def new_contact_key(self) -> bytes:
        if self.priv is None:
            raise VaultLocked("دفتر مصادرك مقفل في هذه الجلسة. افتحه بكلمة مرورك ثم أعد المحاولة.")
        return AESGCM.generate_key(256)

    def grant(self, contact_id: int, dek: bytes, user: User) -> None:
        """يغلّف مفتاح المصدر لمستخدم (صاحبه أو زميل شوركه)."""
        from marsad.models.desk import ContactKey

        if not user.contacts_pub:
            raise VaultLocked(f"لم يدخل «{user.full_name or user.email.split('@')[0]}» البرنامج منذ تفعيل تشفير الدفتر، "
                              "فلا مفتاح له بعد. تُتاح المشاركة معه بعد أول دخول له.")
        row = self.db.scalar(select(ContactKey).where(ContactKey.contact_id == contact_id, ContactKey.user_id == user.id))
        w = _wrap_for(user.contacts_pub, dek)
        if row is None:
            self.db.add(ContactKey(contact_id=contact_id, user_id=user.id, wrapped=w))
        else:
            row.wrapped = w
        if user.id == self.user.id:
            self._cache[contact_id] = dek


def enc_with(dek: bytes, obj) -> str:
    return PREFIX + _seal(dek, json.dumps(obj, ensure_ascii=False).encode())


def dec_with(dek: bytes | None, token: str):
    if dek is None:
        raise ValueError("locked")
    return json.loads(_open(dek, token[len(PREFIX):]))


# ---------- نقل المصادر القديمة ----------

def legacy_count(db: Session, user: User) -> int:
    from sqlalchemy import func

    from marsad.models.desk import Contact

    return db.scalar(select(func.count(Contact.id)).where(Contact.owner_id == user.id, ~Contact.data_enc.startswith(PREFIX))) or 0


def migrate_legacy(db: Session, limit: int = 500) -> int:
    """ينقل المصادر المشفّرة بسر البرنامج إلى التشفير الخاص، حين يكون لصاحبها ولكل من شوركها مفتاح.
    يفك التشفير القديم ويعيد التشفير بمفتاح جديد للمصدر في معاملة الطلب نفسها؛ إن فشل فك أي جزء يبقى المصدر كما هو."""
    from marsad import crypto
    from marsad.models.desk import Contact, ContactKey, ContactLink, ContactLog, ContactShare

    rows = list(db.scalars(select(Contact).join(User, User.id == Contact.owner_id)
                           .where(~Contact.data_enc.startswith(PREFIX), User.contacts_pub.is_not(None))
                           .order_by(Contact.id).limit(limit)))
    if not rows:
        return 0
    ids = [c.id for c in rows]
    shares: dict[int, list[int]] = {}
    for s in db.scalars(select(ContactShare).where(ContactShare.contact_id.in_(ids))):
        shares.setdefault(s.contact_id, []).append(s.user_id)
    uids = {c.owner_id for c in rows} | {u for v in shares.values() for u in v}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(uids)))}
    n = 0
    for c in rows:
        who = [c.owner_id] + shares.get(c.id, [])
        if any(not (users.get(u) and users[u].contacts_pub) for u in who):
            continue  # ينتظر أول دخول لصاحبه أو لزميل شوركه
        try:
            data = json.loads(crypto.decrypt(c.data_enc)) if c.data_enc else {}
            logs = list(db.scalars(select(ContactLog).where(ContactLog.contact_id == c.id)))
            links = list(db.scalars(select(ContactLink).where(ContactLink.contact_id == c.id)))
            log_plain = [(x, json.loads(crypto.decrypt(x.note_enc)) if x.note_enc and not x.note_enc.startswith(PREFIX) else None)
                         for x in logs]
            link_plain = [(x, json.loads(crypto.decrypt(x.note_enc)) if x.note_enc and not x.note_enc.startswith(PREFIX) else None)
                          for x in links]
        except (ValueError, TypeError):
            continue
        dek = AESGCM.generate_key(256)
        c.data_enc = enc_with(dek, data)
        for x, p in log_plain + link_plain:
            if p is not None:
                x.note_enc = enc_with(dek, p)
        for u in dict.fromkeys(who):
            db.add(ContactKey(contact_id=c.id, user_id=u, wrapped=_wrap_for(users[u].contacts_pub, dek)))
        n += 1
    db.flush()
    return n
