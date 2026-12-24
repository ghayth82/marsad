"""أدوات المختبر الاختيارية. كلها مطفأة افتراضيًا، يفعّلها المدير، وتعمل دون أن يتعطل شيء إن غابت الأداة أو المكتبة:

- قائمة ثقة C2PA: القائمة الرسمية مضمَّنة (c2pa_trust_list.pem)، والمدير يضيف جهات أو يزيلها أو يحدّث القائمة من مصدرها.
- جلب فيديو من منصة (yt-dlp) لاستخراج لقطاته: إن كان yt-dlp مثبتًا، ولمنصات معروفة فقط، بحد للحجم والوقت.
- ختم زمني موثوق (RFC 3161) لبصمة نسخة صفحة أو ملف: المدير يضع رابط جهة الختم (مثل freetsa.org المجانية).
- تصدير نسخة الصفحة WACZ (WARC داخل حزمة) لتُفتح في ReplayWeb.page ويُستشهد بها.
- موصل كاشف توليد الصور: مفتاح يضيفه المدير (البرنامج لا يشتري شيئًا)، النتيجة «مؤشر»، وخلاف المحركات يُعرض على الصحفي.

كل اتصال خارجي يمر عبر monitor.fetch (لا عناوين داخلية، الاتصال بالعنوان المفحوص).
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import secrets
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

DEFAULT_TRUST = Path(__file__).with_name("c2pa_trust_list.pem")
TRUST_SOURCE = "https://raw.githubusercontent.com/c2pa-org/conformance-public/main/trust-list/C2PA-TRUST-LIST.pem"
SETTINGS_KEY = "labs.tools"
DEFAULTS = {"ytdlp": False, "tsa_url": "", "detectors": []}


class ExtraError(ValueError):
    pass


# ---------- الإعدادات ----------

def settings(db: Session) -> dict:
    from marsad.rbac.service import get_setting

    v = get_setting(db, SETTINGS_KEY, {}) or {}
    return {**DEFAULTS, **(v if isinstance(v, dict) else {})}


def public_settings(db: Session) -> dict:
    """ما تراه الواجهة: لا مفاتيح، فقط هل كل أداة مفعّلة ومتاحة."""
    s = settings(db)
    return {"ytdlp": bool(s["ytdlp"]), "ytdlp_installed": ytdlp_available(), "tsa": bool(s["tsa_url"]), "tsa_url": s["tsa_url"],
            "detectors": [{"id": d["id"], "name": d["name"], "url": d["url"], "has_key": bool(d.get("key"))} for d in s["detectors"]],
            "wacz": True, "mode": _mode()}


def _mode() -> str:
    from marsad.config import get_settings

    return get_settings().mode  # desktop | server: «يُحفظ على جهازك» أو «في أرشيف المرصد»


def save_settings(db: Session, user, body: dict) -> dict:
    from marsad.crypto import encrypt
    from marsad.monitor.discover import clean_url
    from marsad.rbac.service import set_setting

    s = settings(db)
    if "ytdlp" in body:
        s["ytdlp"] = bool(body["ytdlp"])
    if "tsa_url" in body:
        u = str(body["tsa_url"] or "").strip()
        if u:
            try:
                u = clean_url(u)
            except ValueError:
                raise ExtraError("رابط جهة الختم الزمني غير صحيح") from None
            if not u.startswith(("http://", "https://")):
                raise ExtraError("رابط جهة الختم الزمني غير صحيح")
        s["tsa_url"] = u[:500]
    if "detector" in body and isinstance(body["detector"], dict):
        d = body["detector"]
        name, url = str(d.get("name") or "").strip()[:60], str(d.get("url") or "").strip()
        if not name or not url.startswith("https://"):
            raise ExtraError("اسم الكاشف ورابطه (يبدأ بـ https) مطلوبان")
        item = {"id": d.get("id") or secrets.token_hex(4), "name": name, "url": url[:500],
                "field": str(d.get("field") or "").strip()[:60]}
        old = next((x for x in s["detectors"] if x["id"] == item["id"]), None)
        key = str(d.get("key") or "").strip()
        item["key"] = encrypt(key) if key else (old or {}).get("key", "")
        s["detectors"] = [x for x in s["detectors"] if x["id"] != item["id"]] + [item]
    if "remove_detector" in body:
        s["detectors"] = [x for x in s["detectors"] if x["id"] != body["remove_detector"]]
    set_setting(db, SETTINGS_KEY, s, user)
    db.flush()
    return public_settings(db)


# ---------- قائمة ثقة C2PA ----------

def _certs(pem: str) -> list[dict]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization

    out = []
    try:
        certs = x509.load_pem_x509_certificates(pem.encode())
    except ValueError:
        return []
    for c in certs:
        def attr(oid):
            v = c.subject.get_attributes_for_oid(oid)
            return v[0].value if v else ""

        from cryptography.x509.oid import NameOID

        out.append({"fingerprint": c.fingerprint(hashes.SHA256()).hex(), "name": attr(NameOID.COMMON_NAME) or c.subject.rfc4514_string()[:120],
                    "org": attr(NameOID.ORGANIZATION_NAME), "country": attr(NameOID.COUNTRY_NAME),
                    "expires": c.not_valid_after_utc.date().isoformat(),
                    "pem": c.public_bytes(serialization.Encoding.PEM).decode()})
    return out


def trust_state(db: Session) -> dict:
    from marsad.rbac.service import get_setting

    t = get_setting(db, "c2pa.trust", {}) or {}
    return {"default_pem": t.get("default_pem") or "", "added": t.get("added") or "", "removed": list(t.get("removed") or []),
            "updated_at": t.get("updated_at") or "", "use_default": t.get("use_default", True)}


def _save_trust(db: Session, user, st: dict) -> None:
    from marsad.rbac.service import set_setting

    set_setting(db, "c2pa.trust", st, user)
    db.flush()  # القراءة التالية في الطلب نفسه ترى التغيير


def default_pem(db: Session) -> str:
    st = trust_state(db)
    if st["default_pem"]:
        return st["default_pem"]
    try:
        return DEFAULT_TRUST.read_text(encoding="utf-8")
    except OSError:
        return ""


def trust_list(db: Session) -> dict:
    st = trust_state(db)
    removed = set(st["removed"])
    rows = [{**c, "source": "default", "active": st["use_default"] and c["fingerprint"] not in removed} for c in _certs(default_pem(db))]
    rows += [{**c, "source": "admin", "active": c["fingerprint"] not in removed} for c in _certs(st["added"])]
    for r in rows:
        r.pop("pem", None)
    return {"anchors": rows, "use_default": st["use_default"], "updated_at": st["updated_at"], "source_url": TRUST_SOURCE,
            "active": sum(1 for r in rows if r["active"])}


def effective_anchors(db: Session) -> str:
    """PEM الجهات الموثوقة الفعّالة: القائمة الرسمية (ما لم يُزل منها) + ما أضافه المدير + MARSAD_C2PA_TRUST_ANCHORS."""
    st = trust_state(db)
    removed = set(st["removed"])
    pems = []
    if st["use_default"]:
        pems += [c["pem"] for c in _certs(default_pem(db)) if c["fingerprint"] not in removed]
    pems += [c["pem"] for c in _certs(st["added"]) if c["fingerprint"] not in removed]
    from marsad.rbac.service import get_setting

    legacy = get_setting(db, "c2pa.trust_anchors", "") or os.environ.get("MARSAD_C2PA_TRUST_ANCHORS", "")
    if legacy:
        pems.append(legacy)
    return "".join(p if p.endswith("\n") else p + "\n" for p in pems)


def trust_add(db: Session, user, pem: str) -> dict:
    certs = _certs(pem or "")
    if not certs:
        raise ExtraError("لم نجد شهادة صالحة. الصق الشهادة بصيغة PEM (تبدأ بـ -----BEGIN CERTIFICATE-----).")
    st = trust_state(db)
    have = {c["fingerprint"] for c in _certs(st["added"])}
    st["added"] += "".join(c["pem"] for c in certs if c["fingerprint"] not in have)
    st["removed"] = [f for f in st["removed"] if f not in {c["fingerprint"] for c in certs}]
    _save_trust(db, user, st)
    return trust_list(db)


def trust_remove(db: Session, user, fingerprint: str) -> dict:
    st = trust_state(db)
    added = [c for c in _certs(st["added"]) if c["fingerprint"] != fingerprint]
    if len(added) != len(_certs(st["added"])):
        st["added"] = "".join(c["pem"] for c in added)
    elif fingerprint not in st["removed"]:
        st["removed"].append(fingerprint)
    _save_trust(db, user, st)
    return trust_list(db)


def trust_restore(db: Session, user, fingerprint: str) -> dict:
    st = trust_state(db)
    st["removed"] = [f for f in st["removed"] if f != fingerprint]
    _save_trust(db, user, st)
    return trust_list(db)


def trust_update(db: Session, user) -> dict:
    """يحدّث القائمة الرسمية من مصدرها (بضغطة من المدير، عبر الجلب الآمن)."""
    from marsad.monitor.fetch import FetchError, get

    try:
        r = get(TRUST_SOURCE, check_robots=False, max_bytes=2 * 1024 * 1024)
    except FetchError as e:
        raise ExtraError(f"تعذّر تنزيل القائمة الرسمية: {e}") from None
    pem = r.content.decode("utf-8", "replace")
    if len(_certs(pem)) < 3:
        raise ExtraError("الملف الذي وصل لا يبدو قائمة ثقة C2PA. لم يتغيّر شيء.")
    st = trust_state(db)
    st["default_pem"] = pem
    st["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _save_trust(db, user, st)
    return trust_list(db)


# ---------- جلب فيديو من منصة (yt-dlp) ----------

VIDEO_HOSTS = ("youtube.com", "youtu.be", "x.com", "twitter.com", "tiktok.com", "facebook.com", "fb.watch", "instagram.com",
               "t.me", "vimeo.com", "dailymotion.com", "reddit.com", "v.redd.it", "snapchat.com", "threads.net")
YTDLP_MAX = 200 * 1024 * 1024
YTDLP_TIMEOUT = 240


def ytdlp_available() -> bool:
    if shutil.which("yt-dlp"):
        return True
    try:
        import yt_dlp  # noqa: F401

        return True
    except ImportError:
        return False


def is_video_post(url: str) -> bool:
    from urllib.parse import urlsplit

    try:
        h = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return False
    return any(h == x or h.endswith("." + x) for x in VIDEO_HOSTS)


def fetch_video(db: Session, url: str, workdir: Path) -> Path:
    """ينزّل الفيديو إلى workdir ويعيد مساره. مطفأ ما لم يفعّله المدير؛ لمنصات معروفة فقط؛ لا عناوين داخلية."""
    from marsad.monitor.fetch import FetchError, check_address

    if not settings(db)["ytdlp"]:
        raise ExtraError("جلب الفيديو من المنصات غير مفعّل. يفعّله المدير من «الإدارة ← أدوات المختبر».")
    if not ytdlp_available():
        raise ExtraError("أداة جلب الفيديو (yt-dlp) غير مثبتة على هذا الجهاز. نزّل الفيديو يدويًا ثم ارفعه.")
    if not is_video_post(url):
        raise ExtraError("الجلب للمنصات المعروفة فقط (يوتيوب، X، تيك توك، فيسبوك، إنستغرام، تيليغرام…). لغيرها نزّل الفيديو وارفعه.")
    try:
        check_address(url)
    except FetchError as e:
        raise ExtraError(str(e)) from None
    out = workdir / "video.%(ext)s"
    cmd = [shutil.which("yt-dlp") or "yt-dlp"] if shutil.which("yt-dlp") else ["python", "-m", "yt_dlp"]
    cmd += ["--no-playlist", "--no-part", "--max-filesize", str(YTDLP_MAX), "-f", "best[filesize<200M]/best",
            "--socket-timeout", "30", "--retries", "2", "--no-warnings", "-o", str(out), url]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=YTDLP_TIMEOUT, cwd=str(workdir))
    except subprocess.TimeoutExpired:
        raise ExtraError("استغرق الجلب أكثر من 4 دقائق فأُوقف. نزّل الفيديو يدويًا ثم ارفعه.") from None
    files = [p for p in workdir.iterdir() if p.is_file() and p.name.startswith("video.")]
    if r.returncode != 0 or not files:
        tail = r.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] if r.stderr else []
        raise ExtraError("تعذّر جلب الفيديو من الرابط (قد يكون خاصًا أو محذوفًا أو تمنعه المنصة)."
                         + (f" التفاصيل: {tail[0][:200]}" if tail else ""))
    f = max(files, key=lambda p: p.stat().st_size)
    if f.stat().st_size > YTDLP_MAX:
        raise ExtraError("الفيديو أكبر من 200 ميغابايت. نزّله يدويًا وقصّه إلى الجزء المهم ثم ارفعه.")
    return f


# ---------- الختم الزمني الموثوق (RFC 3161) ----------

def _der(tag: int, body: bytes) -> bytes:
    n = len(body)
    if n < 0x80:
        ln = bytes([n])
    else:
        b = n.to_bytes((n.bit_length() + 7) // 8, "big")
        ln = bytes([0x80 | len(b)]) + b
    return bytes([tag]) + ln + body


def _int(v: int) -> bytes:
    b = v.to_bytes(max(1, (v.bit_length() + 8) // 8), "big", signed=False)
    return _der(0x02, b)


SHA256_OID = bytes.fromhex("0609608648016503040201")  # 2.16.840.1.101.3.4.2.1
TSTINFO_OID = bytes.fromhex("060b2a864886f70d0109100104")  # 1.2.840.113549.1.9.16.1.4


def tsa_request(digest: bytes, nonce: int) -> bytes:
    """TimeStampReq: الإصدار 1، بصمة SHA-256، رقم عشوائي، وطلب الشهادة."""
    alg = _der(0x30, SHA256_OID + b"\x05\x00")
    imprint = _der(0x30, alg + _der(0x04, digest))
    return _der(0x30, _int(1) + imprint + _int(nonce) + b"\x01\x01\xff")


def _tlv(buf: bytes, i: int) -> tuple[int, int, int]:
    """(الوسم، بداية القيمة، نهايتها) لعنصر DER يبدأ عند i."""
    tag = buf[i]
    ln = buf[i + 1]
    j = i + 2
    if ln & 0x80:
        k = ln & 0x7F
        ln = int.from_bytes(buf[j:j + k], "big")
        j += k
    return tag, j, j + ln


def tsa_parse(resp: bytes, digest: bytes) -> tuple[datetime, bytes]:
    """(وقت الختم، الرمز) من TimeStampResp. يتحقق أن الحالة «مُنح» وأن الرمز يخص البصمة نفسها."""
    try:
        tag, s, e = _tlv(resp, 0)
        t2, s2, e2 = _tlv(resp, s)  # PKIStatusInfo
        st_tag, ss, se = _tlv(resp, s2)
        status = int.from_bytes(resp[ss:se], "big")
        if status not in (0, 1):
            raise ExtraError(f"جهة الختم رفضت الطلب (الحالة {status}).")
        token = resp[e2:e]
    except (IndexError, ValueError):
        raise ExtraError("رد جهة الختم غير مفهوم.") from None
    k = token.find(TSTINFO_OID)
    if not token or k < 0 or digest not in token[k:]:
        raise ExtraError("رد جهة الختم لا يخص بصمة هذا الملف.")
    i = token.find(b"\x18", token.find(digest, k) + len(digest))  # أول GeneralizedTime بعد البصمة = genTime
    if i < 0:
        raise ExtraError("رد جهة الختم بلا وقت.")
    _, a, b = _tlv(token, i)
    raw = token[a:b].decode("ascii", "replace").rstrip("Z")
    for fmt in ("%Y%m%d%H%M%S.%f", "%Y%m%d%H%M%S"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc), token
        except ValueError:
            continue
    raise ExtraError("وقت الختم بصيغة غير معروفة.")


def stamp(db: Session, user, kind: str, ref_id: int, sha256: str):
    """يطلب ختمًا زمنيًا لبصمة الملف من الجهة التي وضعها المدير، ويحفظ الرمز ملفًا مع سجله."""
    from marsad.core import naming
    from marsad.models.labs import TrustedStamp
    from marsad.monitor.fetch import FetchError, post

    url = settings(db)["tsa_url"]
    if not url:
        raise ExtraError("الختم الزمني غير مفعّل. يضع المدير رابط جهة الختم (مثل https://freetsa.org/tsr) في «الإدارة ← أدوات المختبر».")
    if len(sha256 or "") != 64:
        raise ExtraError("لا بصمة لهذا الملف.")
    digest = bytes.fromhex(sha256)
    nonce = secrets.randbits(63)
    try:
        r = post(url, content=tsa_request(digest, nonce), headers={"Content-Type": "application/timestamp-query"}, max_bytes=256 * 1024)
    except FetchError as e:
        raise ExtraError(f"تعذّر الوصول إلى جهة الختم: {e}") from None
    when, token = tsa_parse(r.content, digest)
    rel = naming.save("tools", "الأختام الزمنية",
                      name=naming.file_name("ختم زمني", f"{kind} {ref_id}", sha256, when, ".tsr"), raw=r.content)
    s = TrustedStamp(kind=kind, ref_id=ref_id, sha256=sha256, tsa_url=url, token_path=rel, gen_time=when,
                     created_by=getattr(user, "id", None))
    db.add(s)
    db.flush()
    return s


def stamp_view(s) -> dict:
    from marsad.core.arabic import date_ar

    g = s.gen_time
    when = f"{date_ar(g)}، {g:%H:%M} (غرينتش)" if g else ""
    return {"id": s.id, "kind": s.kind, "ref_id": s.ref_id, "sha256": s.sha256, "tsa_url": s.tsa_url,
            "gen_time": g.isoformat() if g else None, "text": f"مختوم زمنيًا بتاريخ {when}" if when else "",
            "download": f"/api/labs/stamps/{s.id}/token"}


# ---------- WACZ ----------

def _warc_record(rtype: str, headers: dict, payload: bytes) -> bytes:
    import uuid

    h = {"WARC-Type": rtype, "WARC-Record-ID": f"<urn:uuid:{uuid.uuid4()}>", **headers, "Content-Length": str(len(payload))}
    head = "WARC/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in h.items()) + "\r\n"
    return gzip.compress(head.encode("utf-8") + payload + b"\r\n\r\n")


def wacz(snapshot, html: bytes, title: str = "") -> bytes:
    """حزمة WACZ لنسخة صفحة: WARC فيه الصفحة كما حُفظت (سجل resource ببصمتها)، وفهرس CDXJ، وقائمة الصفحات،
    وdatapackage.json ببصمة كل ملف. تُفتح في ReplayWeb.page."""
    when = snapshot.created_at.astimezone(timezone.utc) if snapshot.created_at else datetime.now(timezone.utc)
    ts = when.strftime("%Y-%m-%dT%H:%M:%SZ")
    url = snapshot.final_url or snapshot.url
    info = (f"software: Marsad\r\nformat: WARC File Format 1.1\r\nisPartOf: snapshot-{snapshot.id}\r\n").encode()
    warc = _warc_record("warcinfo", {"WARC-Date": ts, "WARC-Filename": "data.warc.gz", "Content-Type": "application/warc-fields"}, info)
    offset = len(warc)
    rec = _warc_record("resource", {"WARC-Target-URI": url, "WARC-Date": ts, "Content-Type": "text/html; charset=utf-8",
                                    "WARC-Payload-Digest": "sha256:" + hashlib.sha256(html).hexdigest(),
                                    "WARC-Block-Digest": "sha256:" + hashlib.sha256(html).hexdigest()}, html)
    warc += rec
    from urllib.parse import urlsplit

    p = urlsplit(url)
    surt = ",".join(reversed((p.hostname or "").split("."))) + ")" + (p.path or "/") + (f"?{p.query}" if p.query else "")
    cdx = f"{surt} {when:%Y%m%d%H%M%S} " + json.dumps({"url": url, "mime": "text/html", "status": "200",
                                                         "digest": "sha256:" + hashlib.sha256(html).hexdigest(),
                                                         "length": str(len(rec)), "offset": str(offset),
                                                         "filename": "data.warc.gz"}, ensure_ascii=False) + "\n"
    pages = json.dumps({"format": "json-pages-1.0", "id": "pages", "title": "All Pages"}) + "\n" + \
        json.dumps({"id": f"snapshot-{snapshot.id}", "url": url, "ts": ts, "title": title or snapshot.title or url}, ensure_ascii=False) + "\n"
    files = {"archive/data.warc.gz": warc, "indexes/index.cdx": cdx.encode(), "pages/pages.jsonl": pages.encode()}
    dp = {"profile": "data-package", "wacz_version": "1.1.1", "title": title or snapshot.title or url, "created": ts,
          "software": "Marsad", "mainPageUrl": url, "mainPageDate": ts,
          "resources": [{"name": Path(k).name, "path": k, "hash": "sha256:" + hashlib.sha256(v).hexdigest(), "bytes": len(v)}
                        for k, v in files.items()]}
    dpb = json.dumps(dp, ensure_ascii=False, indent=2).encode()
    digest = {"path": "datapackage.json", "hash": "sha256:" + hashlib.sha256(dpb).hexdigest()}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in files.items():
            z.writestr(zipfile.ZipInfo(k, date_time=when.timetuple()[:6]), v, compress_type=zipfile.ZIP_STORED)
        z.writestr("datapackage.json", dpb)
        z.writestr("datapackage-digest.json", json.dumps(digest))
    return buf.getvalue()


# ---------- موصل كاشف توليد الصور ----------

def _score(obj, field: str = "") -> float | None:
    """أول رقم بين 0 و1 (أو 0 و100) في الرد: الحقل الذي حدده المدير، أو أسماء شائعة."""
    if field:
        cur = obj
        for part in field.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
        if isinstance(cur, (int, float)):
            return float(cur) / (100 if cur > 1 else 1)
    names = ("ai_probability", "ai_generated", "probability", "score", "ai", "fake", "synthetic", "artificial")
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool) and k.lower() in names and 0 <= v <= 100:
                    return float(v) / (100 if v > 1 else 1)
                if isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(cur, list):
            stack.extend(cur)
    return None


def run_detectors(db: Session, path: Path, mime: str) -> dict:
    """يرسل الصورة إلى كل كاشف أضافه المدير (بضغطة من الصحفي فقط). كل نتيجة «مؤشر»، والخلاف بينها يُعرض."""
    from marsad.crypto import decrypt
    from marsad.monitor.fetch import FetchError, post

    dets = [d for d in settings(db)["detectors"] if d.get("key")]
    if not dets:
        raise ExtraError("لا كاشف توليد مضاف. يضيفه المدير بمفتاح خاص به من «الإدارة ← أدوات المختبر».")
    raw = path.read_bytes()
    out = []
    for d in dets:
        row = {"id": d["id"], "name": d["name"], "score": None, "error": ""}
        try:
            r = post(d["url"], files={"media": (path.name, raw, mime or "application/octet-stream")},
                     headers={"Authorization": f"Bearer {decrypt(d['key'])}"}, max_bytes=512 * 1024)
            row["score"] = _score(r.json(), d.get("field", ""))
            if row["score"] is None:
                row["error"] = "الرد لا يحتوي نسبة مفهومة"
        except FetchError as e:
            row["error"] = str(e)
        except Exception:  # noqa: BLE001 — رد غير JSON أو مفتاح تالف
            row["error"] = "تعذّرت قراءة رد الكاشف"
        out.append(row)
    scores = [r["score"] for r in out if r["score"] is not None]
    says = ["مولّدة" if s >= 0.5 else "غير مولّدة" for s in scores]
    disagree = len(set(says)) > 1 or (len(scores) > 1 and max(scores) - min(scores) >= 0.4)
    return {"results": out, "grade": "مؤشر", "disagree": disagree,
            "note": ("المحركات مختلفة في النتيجة؛ القرار لك بعد فحوص أخرى." if disagree else
                     "نتيجة كاشف التوليد مؤشر فقط، ولا تكفي وحدها للحكم.")}


def tmpdir() -> Path:
    from marsad.core.paths import ensure_storage

    return Path(tempfile.mkdtemp(prefix="lab-", dir=str(ensure_storage().tmp)))
