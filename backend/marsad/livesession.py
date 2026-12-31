"""«جلسة مباشرة»: الصحفي يتابع مؤتمرًا أو بثًا، والكلام يُفرَّغ قطعًا، وكل جملة بدرجة «جدارة التحقق» وأسبابها،
ومعها «سجّلها شائعة» بتوقيتها.

المصادر: الميكروفون في المتصفح (قطع MediaRecorder كل بضع ثوانٍ)، أو تسجيل في مختبر الصوت (مرفوع أو مجلوب برابط
مسموح هناك)، أو نص يكتبه الصحفي أو يلصقه حين لا يتوفر التفريغ.
التفريغ: محركات «صوتي» إن وُصلت (MARSAD_SAWTI_URL)، وإلا whisper.cpp على الجهاز إن نُزّل نموذج Whisper من
«المساعد الذكي» ووُجد البرنامج (whisper-cli). إن لم يتوفر أي منهما يُقال ذلك بوضوح، وتبقى الكتابة اليدوية.
لا شيء يُرسل خارج الجهاز إلا إلى خدمة «صوتي» التي يحددها المدير.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad import worthiness
from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.capabilities import LiveSegment, LiveSession

MAX_CHUNK = 25 * 1024 * 1024
MIN_SCORE = 0.3  # ما فوقها يُبرز «يستحق التحقق»
HARM_FLAG = 0.4  # «خطر محتمل» بهذا القدر يُبرز الجملة حتى لو قلّت علامات الفحص (صحة، مال، تحريض…)


class LiveError(Exception):
    pass


# ---------- التفريغ ----------

def whisper_binary() -> str | None:
    return os.environ.get("MARSAD_WHISPER_CLI") or shutil.which("whisper-cli") or shutil.which("whisper-cpp")


def _whisper_model() -> Path | None:
    from marsad.engines import local

    for m in reversed(local.speech_catalog()):  # الأدق أولًا إن نُزّل
        if local.installed(m):
            return local.path_of(m)
    return None


def availability() -> dict:
    if os.environ.get("MARSAD_SAWTI_URL"):
        return {"available": True, "engine": "صوتي", "reason": ""}
    if whisper_binary() and _whisper_model():
        return {"available": True, "engine": "Whisper على الجهاز", "reason": ""}
    if not whisper_binary() and not _whisper_model():
        why = "التفريغ غير متاح: لم تُوصل محركات «صوتي»، ولم يُنزَّل نموذج Whisper من «المساعد الذكي». اكتب ما يُقال أو الصقه، وتُرتَّب الجمل كما هي."
    elif not _whisper_model():
        why = "نزّل نموذج Whisper من «المساعد الذكي» ليعمل التفريغ على الجهاز. حتى ذلك الحين: اكتب ما يُقال أو الصقه."
    else:
        why = "برنامج whisper.cpp غير مضمّن في هذه النسخة. اكتب ما يُقال أو الصقه."
    return {"available": False, "engine": "", "reason": why}


def _to_wav(src: Path) -> Path:
    out = Path(tempfile.mkdtemp(dir=_tmp())) / "chunk.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", str(out)],
                   check=True, timeout=300)
    return out


def _tmp() -> Path:
    from marsad.core.paths import ensure_storage

    return ensure_storage().tmp


def transcribe_file(path: Path) -> dict:
    """{available، segments: [{start، end، text}]، summary}."""
    if os.environ.get("MARSAD_SAWTI_URL"):
        from marsad.labs import sawti

        return sawti.transcribe(path)
    exe, model = whisper_binary(), _whisper_model()
    if not (exe and model):
        return {"available": False, "summary": availability()["reason"], "segments": []}
    try:
        wav = _to_wav(path)
        base = wav.with_suffix("")
        subprocess.run([exe, "-m", str(model), "-f", str(wav), "-l", "ar", "-oj", "-of", str(base), "-np"],
                       check=True, timeout=900, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        d = json.loads(base.with_suffix(".json").read_text(encoding="utf-8"))
    except (subprocess.SubprocessError, OSError, ValueError) as e:
        return {"available": False, "summary": f"تعذّر التفريغ على الجهاز: {e.__class__.__name__}", "segments": []}
    segs = []
    for s in d.get("transcription", []):
        off = s.get("offsets") or {}
        segs.append({"start": (off.get("from") or 0) / 1000, "end": (off.get("to") or 0) / 1000, "text": (s.get("text") or "").strip()})
    return {"available": True, "summary": f"تفريغ {len(segs)} جملة", "segments": segs}


# ---------- الجلسة ----------

def create(db: Session, user: User, title: str = "", source: str = "mic", media_id: int | None = None) -> LiveSession:
    if source not in ("mic", "file", "text"):
        raise LiveError("مصدر غير معروف")
    s = LiveSession(title=" ".join((title or "").split())[:300] or "جلسة مباشرة", source=source, created_by=user.id,
                    meta={"media_id": media_id} if media_id else {})
    db.add(s)
    db.flush()
    record(db, user, "live.start", "live_session", str(s.id), None, {"source": source})
    return s


def _next_seq(db: Session, s: LiveSession) -> int:
    return (db.scalar(select(func.max(LiveSegment.seq)).where(LiveSegment.session_id == s.id)) or 0) + 1


def add_segments(db: Session, s: LiveSession, segs: list[dict], offset: float = 0.0) -> list[LiveSegment]:
    """كل جملة سطر بدرجتها وأسبابها. الجمل الطويلة تُقسَّم عند النقاط."""
    if s.status != "live":
        raise LiveError("انتهت هذه الجلسة")
    seq = _next_seq(db, s)
    out = []
    for g in segs:
        parts = worthiness.split_sentences(g.get("text", "")) or ([g["text"].strip()] if (g.get("text") or "").strip() else [])
        for p in parts:
            sc = worthiness.score(p)
            row = LiveSegment(session_id=s.id, seq=seq, start=float(g.get("start") or 0) + offset, end=float(g.get("end") or 0) + offset,
                              text=p[:4000], reasons=sc["reasons"], score=sc["score"])
            db.add(row)
            out.append(row)
            seq += 1
    db.flush()
    return out


def add_text(db: Session, s: LiveSession, text: str, at: float | None = None) -> list[LiveSegment]:
    t = (text or "").strip()
    if len(t) < 3:
        raise LiveError("اكتب جملة على الأقل")
    if at is None:
        st = s.created_at if s.created_at.tzinfo else s.created_at.replace(tzinfo=utcnow().tzinfo)
        at = max(0.0, (utcnow() - st).total_seconds())
    return add_segments(db, s, [{"start": at, "end": at, "text": t[:20000]}])


def add_chunk(db: Session, s: LiveSession, raw: bytes, filename: str, offset: float) -> dict:
    """قطعة صوت من الميكروفون: تُفرَّغ وتُحذف من المجلد المؤقت فورًا (لا يُحفظ الصوت)."""
    if len(raw) > MAX_CHUNK:
        raise LiveError("القطعة أكبر من المسموح")
    if not availability()["available"]:
        return {"available": False, "reason": availability()["reason"], "segments": []}
    d = Path(tempfile.mkdtemp(dir=_tmp()))
    src = d / ("chunk" + (Path(filename).suffix or ".webm"))
    try:
        src.write_bytes(raw)
        t = transcribe_file(src)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    if not t.get("available"):
        return {"available": False, "reason": t.get("summary", ""), "segments": []}
    rows = add_segments(db, s, t.get("segments", []), offset)
    return {"available": True, "reason": "", "segments": [seg_view(r) for r in rows]}


def from_media(db: Session, user: User, s: LiveSession, media_id: int) -> dict:
    """تسجيل من مختبر الصوت (رفع أو رابط مسموح هناك): يُفرَّغ مرة واحدة (أو يُستعمل تفريغه السابق)."""
    from marsad.models.labs import MediaFile
    from marsad.tools import transcripts

    m = db.get(MediaFile, media_id)
    if m is None or m.kind not in ("audio", "video"):
        raise LiveError("اختر تسجيلًا صوتيًا أو فيديو من مختبر الصوت")
    chk = transcripts.transcribe(db, m)
    res = chk.result or {}
    if not res.get("available"):
        loc = availability()
        if loc["available"] and not os.environ.get("MARSAD_SAWTI_URL"):
            from marsad.labs import media as lab

            path = lab.abs_path(m)
            res = transcribe_file(path)
        if not res.get("available"):
            return {"available": False, "reason": res.get("summary") or loc["reason"], "segments": []}
    rows = add_segments(db, s, res.get("segments", []))
    s.meta = {**(s.meta or {}), "media_id": m.id}
    return {"available": True, "reason": "", "segments": [seg_view(r) for r in rows]}


def end(db: Session, user: User, s: LiveSession) -> LiveSession:
    s.status, s.ended_at = "ended", utcnow()
    record(db, user, "live.end", "live_session", str(s.id), None, {"segments": len(segments(db, s))})
    return s


def segments(db: Session, s: LiveSession) -> list[LiveSegment]:
    return list(db.scalars(select(LiveSegment).where(LiveSegment.session_id == s.id).order_by(LiveSegment.seq)))


def to_claim(db: Session, user: User, s: LiveSession, seg: LiveSegment, text: str = "", speaker: str = ""):
    from marsad.claims.core import create_claim
    from marsad.models.claims import Evidence

    if seg.claim_id:
        raise LiveError("سُجّلت هذه الجملة شائعة من قبل")
    speaker = speaker or (s.meta or {}).get("speaker", "")  # قالب «مناظرة/مؤتمر»: المتحدث مسجّل في الجلسة
    c = create_claim(db, user, text or seg.text, speaker=speaker, origin="manual")
    from marsad.deskx.election import after_live_claim

    after_live_claim(db, user, s, c)
    c.meta = {**(c.meta or {}), "live": {"session_id": s.id, "segment": seg.id, "start": seg.start}}
    db.add(Evidence(claim_id=c.id, kind="check", title=f"الجلسة المباشرة «{s.title}» عند {_ts(seg.start)}",
                    note=f"«{seg.text}»", added_by=user.id,
                    data={"live_session": s.id, "start": seg.start, **({"media_id": s.meta.get("media_id")} if (s.meta or {}).get("media_id") else {})}))
    seg.claim_id = c.id
    db.flush()
    return c


def _ts(sec) -> str:
    sec = int(sec or 0)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


from marsad import estimates  # noqa: E402


def seg_view(r: LiveSegment) -> dict:
    hz = worthiness.harm(r.text)  # «خطر محتمل» يُحسب من النص عند العرض (قواعد ظاهرة، دون حفظ)
    return {"id": r.id, "seq": r.seq, "start": r.start, "end": r.end, "at": _ts(r.start), "text": r.text, "reasons": r.reasons,
            "why": worthiness.explain(r.reasons), "score": r.score, "worthy": r.score >= MIN_SCORE or hz["harm"] >= HARM_FLAG,
            "harm": hz["harm"], "harm_reasons": hz["reasons"], "claim_id": r.claim_id,
            "estimate": estimates.worthiness(r.score or 0.0, r.reasons or []), "harm_estimate": estimates.harm(hz["harm"], hz["reasons"])}


def view(db: Session, s: LiveSession, with_segments: bool = True) -> dict:
    segs = segments(db, s) if with_segments else []
    return {"id": s.id, "title": s.title, "source": s.source, "status": s.status, "created_at": s.created_at.isoformat(),
            "ended_at": s.ended_at.isoformat() if s.ended_at else None, "media_id": (s.meta or {}).get("media_id"),
            "segments": [seg_view(r) for r in segs],
            "worthy": sum(1 for r in segs if r.score >= MIN_SCORE or worthiness.harm(r.text)["harm"] >= HARM_FLAG),
            "transcription": availability()}
