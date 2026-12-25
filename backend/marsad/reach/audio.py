"""«بث صوتي» (r1 N3): بودكاست (RSS بملف صوتي) أو بث إذاعي/مباشر (Icecast، أو YouTube مباشر عبر yt-dlp إن وُجد)،
يُفرَّغ على الجهاز بـ Whisper نفسه في «الجلسة المباشرة»، وتُرتَّب جمله بدرجة «الأجدر بالتحقق».

- البودكاست: تُنزَّل الحلقة الجديدة وتُفرَّغ ثم تُحذف (لا يُحفظ الصوت)، كقرار خصوصية الجلسة المباشرة.
- البث: في النوافذ المحددة فقط (مثل 07:00-10:00 للبرامج الصباحية) يسجّل ffmpeg قطعًا من 30 ثانية تُفرَّغ وتُحذف فورًا.
- الصحفي يحوّل أي جملة إلى شائعة بضغطة (كما في الجلسة المباشرة)، والقرار له.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models.reach import AudioSource

EPISODE_MAX = 200 * 1024 * 1024
CHUNK_SECONDS = 30
TICK_SECONDS = 570  # المهمة كل عشر دقائق: تسجيل متصل حتى قبيل المهمة التالية
WINDOW_RX = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*$")


class AudioError(ValueError):
    pass


def parse_windows(s: str) -> list[tuple[int, int]]:
    out = []
    for part in (s or "").replace("،", ",").split(","):
        if not part.strip():
            continue
        m = WINDOW_RX.match(part)
        if not m:
            raise AudioError("اكتب النوافذ مثل 07:00-10:00، وافصل بينها بفاصلة.")
        a, b = int(m.group(1)) * 60 + int(m.group(2)), int(m.group(3)) * 60 + int(m.group(4))
        if not (0 <= a < 1440 and 0 < b <= 1440 and a < b):
            raise AudioError("نافذة غير صحيحة: البداية قبل النهاية، بين 00:00 و24:00.")
        out.append((a, b))
    return out


def in_window(src: AudioSource, now_local: datetime) -> int:
    """ثوانٍ باقية في النافذة الحالية (0 خارجها)."""
    m = now_local.hour * 60 + now_local.minute
    for a, b in parse_windows(src.windows):
        if a <= m < b:
            return (b - m) * 60 - now_local.second
    return 0


def add(db: Session, user, title: str, url: str, kind: str, windows: str = "") -> AudioSource:
    from marsad.text import clean_input

    url = (url or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        raise AudioError("الرابط يبدأ بـ http أو https.")
    if kind not in ("podcast", "stream"):
        raise AudioError("النوع: بودكاست أو بث مباشر.")
    if kind == "stream":
        if not parse_windows(windows):
            raise AudioError("للبث المباشر حدّد نافذة تسجيل واحدة على الأقل، مثل 07:00-10:00.")
    s = AudioSource(title=clean_input(title)[:200] or url[:200], url=url[:1000], kind=kind, windows=windows.strip()[:100],
                    created_by=user.id, seen=[])
    db.add(s)
    db.flush()
    record(db, user, "audio_source.add", "audio_source", str(s.id), None, {"kind": kind})
    return s


def view(s: AudioSource) -> dict:
    return {"id": s.id, "title": s.title, "url": s.url, "kind": s.kind, "kind_ar": "بودكاست" if s.kind == "podcast" else "بث مباشر",
            "windows": s.windows, "active": s.active, "last_run": s.last_run.isoformat() if s.last_run else None,
            "last_error": s.last_error, "episodes": len(s.seen or [])}


# ---------- البودكاست ----------

def parse_rss(xml: bytes | str) -> list[dict]:
    """الحلقات: [{guid, title, url, date}] من RSS أو Atom (enclosure صوتي)."""
    try:
        root = ET.fromstring(xml if isinstance(xml, (bytes, str)) else b"")
    except ET.ParseError as e:
        raise AudioError("الرابط لا يعطي ملف RSS صالحًا للبودكاست.") from e
    out = []
    for it in root.iter():
        tag = it.tag.rsplit("}", 1)[-1]
        if tag not in ("item", "entry"):
            continue
        enc = None
        for ch in it:
            t = ch.tag.rsplit("}", 1)[-1]
            if t == "enclosure" and (ch.get("type", "").startswith("audio") or re.search(r"\.(mp3|m4a|ogg|opus|aac|wav)(\?|$)", ch.get("url", ""))):
                enc = ch.get("url")
            elif t == "link" and ch.get("rel") == "enclosure":
                enc = ch.get("href")
        if not enc:
            continue

        def txt(name: str) -> str:
            for ch in it:
                if ch.tag.rsplit("}", 1)[-1] == name:
                    return (ch.text or "").strip()
            return ""

        out.append({"guid": (txt("guid") or txt("id") or enc)[:300], "title": txt("title")[:300] or "حلقة",
                    "url": enc, "date": txt("pubDate") or txt("published") or txt("updated")})
    return out


def _tmpdir() -> Path:
    from marsad.core.paths import ensure_storage

    return Path(tempfile.mkdtemp(prefix="aud-", dir=str(ensure_storage().tmp)))


def _session(db: Session, src: AudioSource, title: str, url: str):
    from marsad.models.capabilities import LiveSession

    s = LiveSession(title=title[:300], source="podcast" if src.kind == "podcast" else "stream", url=url[:1000],
                    created_by=src.created_by, meta={"audio_source_id": src.id})
    db.add(s)
    db.flush()
    return s


def run_podcast(db: Session, src: AudioSource, limit: int = 1) -> dict:
    from marsad import livesession
    from marsad.monitor import fetch

    if not livesession.availability()["available"]:
        raise AudioError(livesession.availability()["reason"])
    feed = fetch.get(src.url, max_bytes=5 * 1024 * 1024)
    eps = [e for e in parse_rss(feed.content) if e["guid"] not in set(src.seen or [])]
    done = []
    for ep in eps[:limit]:
        d = _tmpdir()
        try:
            r = fetch.get(ep["url"], max_bytes=EPISODE_MAX, check_robots=False)
            p = d / ("ep" + (Path(ep["url"].split("?")[0]).suffix or ".mp3"))
            p.write_bytes(r.content)
            t = livesession.transcribe_file(p)
        finally:
            shutil.rmtree(d, ignore_errors=True)  # لا يُحفظ الصوت
        if not t.get("available"):
            raise AudioError(t.get("summary") or "تعذّر التفريغ")
        s = _session(db, src, f"{src.title}: {ep['title']}", ep["url"])
        rows = livesession.add_segments(db, s, t.get("segments", []))
        s.status, s.ended_at = "ended", utcnow()
        src.seen = [*(src.seen or []), ep["guid"]][-500:]
        done.append({"session_id": s.id, "title": ep["title"], "sentences": len(rows)})
    return {"episodes": done, "waiting": max(0, len(eps) - len(done))}


# ---------- البث المباشر ----------

def stream_url(url: str) -> str:
    """رابط YouTube المباشر يُحوَّل برابط الصوت عبر yt-dlp إن وُجد؛ غيره يُستعمل كما هو."""
    if re.search(r"(youtube\.com|youtu\.be)/", url):
        exe = shutil.which("yt-dlp")
        if not exe:
            raise AudioError("بث YouTube يحتاج برنامج yt-dlp الاختياري. استعمل رابط بث إذاعي (Icecast/MP3) بدلًا منه.")
        out = subprocess.run([exe, "-g", "-f", "bestaudio/best", url], capture_output=True, text=True, timeout=60)
        if out.returncode != 0 or not out.stdout.strip():
            raise AudioError("تعذّر الوصول إلى البث المباشر.")
        return out.stdout.strip().splitlines()[0]
    return url


def record_chunk(url: str, seconds: int, dest: Path) -> Path:
    from marsad.monitor.fetch import check_address

    check_address(url)
    out = dest / f"chunk-{int(time.time())}.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-t", str(seconds), "-i", url, "-vn", "-ac", "1", "-ar", "16000", str(out)],
                   check=True, timeout=seconds + 60)
    return out


def run_stream(db: Session, src: AudioSource, budget: int = TICK_SECONDS, now: datetime | None = None) -> dict:
    from marsad import livesession
    from marsad.core.exports import context
    from marsad.models.capabilities import LiveSession

    tz = context(db).tz
    local = (now or utcnow()).astimezone(tz)
    left = in_window(src, local)
    if left <= 0:
        return {"recorded": 0, "reason": "خارج نافذة التسجيل"}
    if not livesession.availability()["available"]:
        raise AudioError(livesession.availability()["reason"])
    day = local.strftime("%Y-%m-%d")
    s = next((x for x in db.scalars(select(LiveSession).where(LiveSession.source == "stream", LiveSession.status == "live")
                                     .order_by(LiveSession.id.desc()).limit(50))
              if (x.meta or {}).get("audio_source_id") == src.id and (x.meta or {}).get("day") == day), None)
    if s is None:
        s = _session(db, src, f"{src.title}: {local.day}/{local.month}/{local.year}", src.url)
        s.meta = {**(s.meta or {}), "day": day}
    url = stream_url(src.url)
    start = time.time()
    recorded = 0
    d = _tmpdir()
    try:
        while time.time() - start < min(budget, left) - CHUNK_SECONDS:
            offset = (utcnow() - (s.created_at if s.created_at.tzinfo else s.created_at.replace(tzinfo=utcnow().tzinfo))).total_seconds()
            p = record_chunk(url, CHUNK_SECONDS, d)
            t = livesession.transcribe_file(p)
            p.unlink(missing_ok=True)  # لا يُحفظ الصوت
            if t.get("available"):
                livesession.add_segments(db, s, t.get("segments", []), offset)
                db.commit()
            recorded += 1
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return {"recorded": recorded, "session_id": s.id}


def tick(db: Session, now: datetime | None = None) -> dict:
    out = {"podcasts": 0, "streams": 0, "errors": 0}
    for src in db.scalars(select(AudioSource).where(AudioSource.active.is_(True))):
        try:
            if src.kind == "podcast":
                if src.last_run and utcnow() - (src.last_run if src.last_run.tzinfo else src.last_run.replace(tzinfo=utcnow().tzinfo)) < timedelta(hours=1):
                    continue
                out["podcasts"] += len(run_podcast(db, src)["episodes"])
            else:
                out["streams"] += run_stream(db, src, now=now)["recorded"]
            src.last_error = ""
        except Exception as e:  # noqa: BLE001 — مصدر يفشل لا يوقف البقية، والسبب يظهر للصحفي
            src.last_error = str(e)[:300]
            out["errors"] += 1
        src.last_run = utcnow()
        db.commit()
    return out
