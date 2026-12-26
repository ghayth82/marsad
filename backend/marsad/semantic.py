"""المطابقة بالمعنى (اختيارية): الشائعة نفسها بلهجة أخرى أو بكلمات مختلفة.

- نموذج تضمين صغير مجاني يعمل على الجهاز (EmbeddingGemma أو BGE-M3، بـ llama-server --embedding)، يُنزَّل من
  «المساعد الذكي» مثل النماذج المحلية الأخرى ويُتحقق ببصمته. لا يخرج نص من الجهاز.
- على الخادم يمكن بدل ذلك تشغيل خدمة تضمين محلية مستقلة وتمرير عنوانها في MARSAD_EMBED_URL (واجهة /v1/embeddings).
- المدير يشغّل الميزة ويطفئها من «الإدارة ← التخزين والإعدادات» (semantic.config). مطفأة افتراضيًا.
- المتجهات: text_vectors (float32 بايتات) لكل ادّعاء ولكل حكم من مرصد شريك؛ المقارنة بـ numpy (جيب التمام).
- إن لم يتوفر النموذج أو كانت الميزة مطفأة: كل شيء يعمل بالمطابقة الحرفية كما كان (لا خطأ ولا انتظار).

يُستعمل في: «ادّعاءات مشابهة» (منع التكرار)، «شوهدت من قبل»، «عودة شائعة»، مطابقة البلاغات، ومرصد الشركاء.
نتيجة المعنى مؤشر يراه الصحفي («قريب بالمعنى»)، والقرار له دائمًا.
"""

from __future__ import annotations

import hashlib
import logging
import os
import socket
import subprocess
import threading
import time

import httpx
import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.engines import procs

log = logging.getLogger(__name__)

CONFIG = "semantic.config"
DEFAULT = {"enabled": False, "model": "embeddinggemma-300m", "threshold": 0.8}
FALLBACK_THRESHOLD = 0.8  # لنموذج لا يذكر حده في local_models.json
EXPLAIN = ("«المطابقة بالمعنى» تلتقط الشائعة نفسها حين تعود بلهجة أخرى أو بكلمات مختلفة (مثل «رفعوا سعر الخبز» و«الخبز صار أغلى»). "
           "تحتاج نموذجًا صغيرًا مجانيًا يعمل على هذا الجهاز وحده (نحو 300 ميغابايت)، يُنزَّل من «المساعد الذكي». "
           "حين تكون مطفأة أو لم يُنزَّل النموذج تبقى المطابقة بالكلمات كما هي. النتيجة اقتراح، والقرار للصحفي.")
BATCH = 32
MAX_CHARS = 2000


class SemanticUnavailable(RuntimeError):
    pass


# ---------- الإعداد ----------

def config(db: Session) -> dict:
    from marsad.rbac.service import get_setting

    return {**DEFAULT, **(get_setting(db, CONFIG, {}) or {})}


def save_config(db: Session, actor, changes: dict) -> dict:
    from marsad.rbac.service import set_setting

    cur = config(db)
    if "enabled" in changes:
        cur["enabled"] = bool(changes["enabled"])
    if changes.get("model"):
        from marsad.engines import local

        if changes["model"] not in {m["id"] for m in local.embedding_catalog()}:
            raise ValueError("نموذج المعنى غير موجود في القائمة")
        cur["model"] = changes["model"]
    if changes.get("threshold") is not None:
        t = float(changes["threshold"])
        if not 0.5 <= t <= 0.99:
            raise ValueError("حد التشابه بين 0.5 و0.99")
        cur["threshold"] = round(t, 2)
        cur["threshold_custom"] = True  # حد اختاره المدير (أو طبّقه من «احسب أفضل حد») يسبق حد النموذج
    if changes.get("threshold_reset"):
        cur.pop("threshold_custom", None)
        cur["threshold"] = model_threshold(cur["model"])
    set_setting(db, CONFIG, cur, actor)
    db.flush()
    return cur


def _model_info(mid: str) -> dict | None:
    from marsad.engines import local

    return next((m for m in local.embedding_catalog() if m["id"] == mid), None)


def model_threshold(mid: str) -> float:
    """حد التشابه المعايَر لهذا النموذج (local_models.json): نحو 0.75 لـ EmbeddingGemma ببادئتها، و0.68 لـ BGE-M3."""
    m = _model_info(mid) or {}
    return float(m.get("threshold") or FALLBACK_THRESHOLD)


def threshold_of(cfg: dict) -> float:
    """الحد المستعمل: ما اختاره المدير صراحةً، وإلا حد النموذج المعايَر."""
    return float(cfg["threshold"]) if cfg.get("threshold_custom") else model_threshold(cfg["model"])


def query_prompt(mid: str) -> str:
    """بادئة مهمة التشابه التي يطلبها النموذج («task: sentence similarity | query: » لـ EmbeddingGemma)."""
    return str((_model_info(mid) or {}).get("query_prompt") or "")


def vector_key(cfg: dict) -> str:
    """اسم النموذج كما يُحفظ مع المتجه: النموذج وبادئته، فيُعاد الفهرس مرة واحدة حين تتغير البادئة."""
    return cfg["model"] + ("|sts" if query_prompt(cfg["model"]) else "")


def _external_url() -> str:
    return (os.environ.get("MARSAD_EMBED_URL") or "").rstrip("/")


def backend_ready(db: Session) -> tuple[bool, str]:
    """(جاهز؟، السبب بالعربية إن لم يكن)."""
    cfg = config(db)
    if not cfg["enabled"]:
        return False, "المطابقة بالمعنى مطفأة؛ المطابقة الآن بالكلمات"
    if _external_url():
        return True, ""
    from marsad.engines import local

    m = _model_info(cfg["model"])
    if m is None:
        return False, "نموذج المعنى المختار غير موجود في القائمة"
    if not local.installed(m):
        return False, f"نموذج المعنى «{m['name']}» غير منزَّل؛ نزّله من «المساعد الذكي ← خيارات متقدمة ← مكتبة المحركات»"
    if not local.server_binary():
        return False, "المحرك المحلي (llama.cpp) غير مضمّن في هذه النسخة"
    return True, ""


def status(db: Session) -> dict:
    from marsad.engines import local
    from marsad.models.capabilities import TextVector

    cfg = config(db)
    ok, why = backend_ready(db)
    counts = dict(db.execute(select(TextVector.kind, func.count()).where(TextVector.model == vector_key(cfg))
                             .group_by(TextVector.kind)).all())
    models = [{**m, "installed": local.installed(m), "download": local.download_state(m["id"])} for m in local.embedding_catalog()]
    return {**cfg, "threshold": threshold_of(cfg), "model_threshold": model_threshold(cfg["model"]),
            "threshold_custom": bool(cfg.get("threshold_custom")), "query_prompt": query_prompt(cfg["model"]),
            "ready": ok, "reason": why, "explain": EXPLAIN, "external": bool(_external_url()),
            "vectors": {"claim": counts.get("claim", 0), "partner": counts.get("partner", 0)}, "models": models}


# ---------- التضمين ----------

class EmbedRunner:
    """llama-server ثانٍ بوضع --embedding (صغير، لا يزاحم نموذج الدردشة المحمّل)."""

    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.current: str | None = None
        self.port = 0
        self.lock = threading.Lock()
        self.last_used = time.monotonic()
        self.reaper = procs.IdleReaper(self)  # يُفرَّغ النموذج بعد ربع ساعة دون طلبات

    def ensure(self, mid: str) -> str:
        from marsad.engines import local

        with self.lock:
            self.last_used = time.monotonic()
            self.reaper.start()
            if self.current == mid and self.proc and self.proc.poll() is None:
                return f"http://127.0.0.1:{self.port}"
            m = _model_info(mid)
            if m is None or not local.installed(m):
                raise SemanticUnavailable("نموذج المعنى غير منزَّل")
            exe = local.server_binary()
            if not exe:
                raise SemanticUnavailable("المحرك المحلي غير مضمّن")
            self.stop()
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                self.port = s.getsockname()[1]
            cmd = [exe, "-m", str(local.path_of(m)), "--host", "127.0.0.1", "--port", str(self.port), "--embedding",
                   "-c", str(min(m.get("context", 2048), procs.context_cap())), "-ngl", "0"]
            kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
            self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
            procs.register(self.proc.pid, "embed")  # تُوقف عند البدء التالي إن بقيت بعد خروج غير سليم
            self.current = mid
            deadline = time.time() + 120
            while time.time() < deadline:
                if self.proc.poll() is not None:
                    self.current = None
                    raise SemanticUnavailable("توقف نموذج المعنى أثناء التحميل")
                try:
                    if httpx.get(f"http://127.0.0.1:{self.port}/health", timeout=2).status_code == 200:
                        return f"http://127.0.0.1:{self.port}"
                except httpx.HTTPError:
                    pass
                time.sleep(0.5)
            self.stop()
            raise SemanticUnavailable("استغرق تحميل نموذج المعنى وقتًا طويلًا")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.proc:
            procs.unregister(self.proc.pid)
        self.proc, self.current = None, None


RUNNER = EmbedRunner()


def _embed_raw(texts: list[str], model: str) -> list[list[float]]:
    """يستدعي خدمة التضمين المحلية. الاختبارات تستبدل هذه الدالة."""
    base = _external_url() or RUNNER.ensure(model)
    r = httpx.post(f"{base}/v1/embeddings", json={"input": texts, "model": model}, timeout=httpx.Timeout(120, connect=5))
    r.raise_for_status()
    data = sorted(r.json().get("data", []), key=lambda d: d.get("index", 0))
    return [d["embedding"] for d in data]


def embed(db: Session, texts: list[str]) -> np.ndarray | None:
    """متجهات مُطبّعة (طولها 1) أو None إن لم تتوفر المطابقة بالمعنى. لا يرفع خطأ: المطابقة الحرفية تكفي."""
    ok, _ = backend_ready(db)
    if not ok or not texts:
        return None
    model = config(db)["model"]
    prefix = query_prompt(model)  # مهمة التشابه: النص نفسه يُرسل ببادئة النموذج للطرفين (الفهرس والاستعلام)
    out: list[list[float]] = []
    try:
        for i in range(0, len(texts), BATCH):
            out += _embed_raw([prefix + t[:MAX_CHARS] for t in texts[i:i + BATCH]], model)
    except (SemanticUnavailable, httpx.HTTPError, ValueError, KeyError) as e:
        log.warning("المطابقة بالمعنى غير متاحة الآن: %s", e)
        return None
    a = np.asarray(out, dtype=np.float32)
    if a.ndim != 2 or len(a) != len(texts):
        return None
    n = np.linalg.norm(a, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return a / n


def _sha(text: str) -> str:
    return hashlib.sha256((text or "").encode()).hexdigest()


# ---------- الفهرسة ----------

def _texts(db: Session, kind: str, limit: int) -> list[tuple[int, str]]:
    from marsad.models.capabilities import PartnerVerdict, TextVector
    from marsad.models.claims import Claim

    model = vector_key(config(db))
    have = {r: s for r, s in db.execute(select(TextVector.ref_id, TextVector.text_sha)
                                        .where(TextVector.kind == kind, TextVector.model == model))}
    if kind == "claim":
        rows = db.execute(select(Claim.id, Claim.text).where(Claim.status != "archived").order_by(Claim.id.desc()).limit(20000)).all()
    else:
        rows = db.execute(select(PartnerVerdict.id, PartnerVerdict.claim_text).order_by(PartnerVerdict.id.desc()).limit(20000)).all()
    return [(i, t) for i, t in rows if have.get(i) != _sha(t)][:limit]


def index_pending(db: Session, limit: int = 256) -> int:
    """يحسب متجهات ما لم يُحسب (أو تغيّر نصه) من الادّعاءات وأحكام الشركاء. يُستدعى من العامل دوريًا."""
    from marsad.models.capabilities import TextVector

    ok, _ = backend_ready(db)
    if not ok:
        return 0
    model = vector_key(config(db))
    done = 0
    for kind in ("claim", "partner"):
        todo = _texts(db, kind, limit - done)
        if not todo:
            continue
        vecs = embed(db, [t for _, t in todo])
        if vecs is None:
            return done
        old = {v.ref_id: v for v in db.scalars(select(TextVector).where(TextVector.kind == kind, TextVector.model == model,
                                                                          TextVector.ref_id.in_([i for i, _ in todo])))}
        for (rid, text), v in zip(todo, vecs):
            row = old.get(rid) or TextVector(kind=kind, ref_id=rid, model=model)
            row.dim, row.vec, row.text_sha = int(v.shape[0]), v.astype(np.float32).tobytes(), _sha(text)
            db.add(row)
            done += 1
    db.flush()
    return done


def _matrix(db: Session, kind: str) -> tuple[list[int], np.ndarray | None]:
    from marsad.models.capabilities import TextVector

    model = vector_key(config(db))
    rows = db.execute(select(TextVector.ref_id, TextVector.vec).where(TextVector.kind == kind, TextVector.model == model)).all()
    if not rows:
        return [], None
    dims = {len(v) for _, v in rows}
    if len(dims) != 1:
        return [], None
    return [r for r, _ in rows], np.frombuffer(b"".join(v for _, v in rows), dtype=np.float32).reshape(len(rows), -1)


def neighbors(db: Session, text: str, kind: str = "claim", limit: int = 5, threshold: float | None = None,
              vec: np.ndarray | None = None) -> list[tuple[int, float]]:
    """[(المعرّف، التشابه)] الأقرب بالمعنى، فوق الحد. قائمة فارغة إن لم تتوفر الميزة."""
    if vec is None:
        e = embed(db, [text])
        if e is None:
            return []
        vec = e[0]
    ids, m = _matrix(db, kind)
    if m is None or m.shape[1] != vec.shape[0]:
        return []
    thr = threshold_of(config(db)) if threshold is None else threshold
    sims = m @ vec
    order = np.argsort(-sims)[:limit]
    return [(ids[i], round(float(sims[i]), 3)) for i in order if sims[i] >= thr]


def near_duplicate_pairs(db: Session, texts: list[str], threshold: float | None = None) -> list[tuple[int, int, float]]:
    """أزواج النصوص المتقاربة بالمعنى من قائمة (للحملات المنسّقة: منشورات بالفكرة نفسها بصياغات مختلفة).
    [(i، j، التشابه)] بفهارس القائمة. فارغة إن لم تتوفر الميزة: الحملات تبقى على «شبه النسخ» الحرفي."""
    if len(texts) < 2:
        return []
    e = embed(db, texts)
    if e is None:
        return []
    thr = threshold_of(config(db)) if threshold is None else threshold
    sims = e @ e.T
    out = []
    for i in range(len(texts)):
        for j in np.nonzero(sims[i, i + 1:] >= thr)[0]:
            out.append((i, int(i + 1 + j), round(float(sims[i, i + 1 + j]), 3)))
    return out


def calibrate(db: Session) -> dict:
    """«احسب أفضل حد لهذا النموذج»: يطابق عيّنة الفحص العربية (marsad/eval/gold: شائعات مسجلة وصياغاتها بلهجات،
    وشبيهات مختلفة) بالنموذج المثبّت، ويقترح أعلى حد يحفظ الدقة 90% فأكثر بأفضل استرجاع. لا يغيّر شيئًا وحده: المدير يطبّقه."""
    from marsad.eval import load_gold

    ok, why = backend_ready(db)
    if not ok:
        return {"ok": False, "reason": why}
    reg = load_gold("registry")
    qs = load_gold("match")
    e_reg = embed(db, [r["text"] for r in reg])
    e_q = embed(db, [q["text"] for q in qs])
    if e_reg is None or e_q is None:
        return {"ok": False, "reason": "تعذّر حساب المتجهات الآن"}
    ids = [r["id"] for r in reg]
    sims = e_q @ e_reg.T
    best = [(ids[int(np.argmax(row))], float(np.max(row))) for row in sims]
    grid = []
    for t in [round(0.5 + 0.01 * k, 2) for k in range(46)]:
        tp = sum(1 for q, (b, s) in zip(qs, best) if q["expected"] and s >= t and b == q["expected"])
        fp = sum(1 for q, (b, s) in zip(qs, best) if s >= t and (q["expected"] is None or b != q["expected"]))
        pos = sum(1 for q in qs if q["expected"])
        p = tp / (tp + fp) if tp + fp else 1.0
        r = tp / pos if pos else 0.0
        grid.append({"threshold": t, "P": round(100 * p, 1), "R": round(100 * r, 1)})
    good = [g for g in grid if g["P"] >= 90 and g["R"] > 0]
    pick = max(good, key=lambda g: (g["R"], g["threshold"])) if good else max(grid, key=lambda g: (g["P"] + g["R"]))
    cfg = config(db)
    return {"ok": True, "model": cfg["model"], "current": threshold_of(cfg), "proposed": pick["threshold"], "at": pick,
            "grid": grid[::5], "cases": len(qs)}
