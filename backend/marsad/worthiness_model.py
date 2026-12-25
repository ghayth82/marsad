"""«تعلّم من قرارات المكتب» (اختياري): نموذج صغير محلي يقترح أولوية الفحص من قرارات المكتب نفسه.

- الأمثلة: كل خبر صار شائعة (ظهور أول أو ظهور في شائعة) مثال موجب؛ وأخبار الفترة نفسها التي مرّ عليها 3 أيام دون أن
  تصير شائعة، أو كانت في حملة استبعدها المكتب، أمثلة سالبة.
- النموذج: أوزان كلمات (لوغاريتم نسبة الاحتمال بتنعيم) — بلا شبكة ولا بطاقة رسوم، يُحسب في ثوانٍ.
- لا يعمل إلا إذا شغّله المدير وكان عنده 300 مثال موجب وسالب على الأقل. يُخلط بالقواعد (30%)، وتظهر أقوى كلماته سببًا.
- يُحفظ في system_settings («desk_learning»): أوزان كلمات وأعداد فقط، دون نصوص الأخبار. يُمسح بزر «ابدأ من جديد».
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.text import dialect_norm

KEY = "desk_learning"
MIN_LABELS = 300
TOP_WORDS = 400
_STOP = set(dialect_norm("في من على الى عن مع ان قد لا لم لن ما هذا هذه ذلك التي الذي هو هي كان كانت كل بعد قبل عند او ثم و").split())


def _words(text: str) -> set[str]:
    return {w for w in dialect_norm(text or "").split() if len(w) >= 3 and w not in _STOP and not w.isdigit()}


def labels(db: Session, limit: int = 6000) -> tuple[list[str], list[str]]:
    """(نصوص موجبة، نصوص سالبة) من قرارات المكتب. لا تُحفظ النصوص؛ تُستعمل لحساب الأوزان فقط."""
    from marsad.models import Campaign, ClaimItem, Item

    pos_ids = set(db.scalars(select(ClaimItem.item_id).order_by(ClaimItem.id.desc()).limit(limit)))
    dismissed: set[int] = set()
    for ids in db.scalars(select(Campaign.item_ids).where(Campaign.status == "dismissed").limit(500)):
        dismissed |= set(ids or [])
    old = utcnow() - timedelta(days=3)
    pos, neg = [], []
    rows = db.execute(select(Item.id, Item.title, Item.text, Item.captured_at).order_by(Item.id.desc()).limit(limit * 3)).all()
    for iid, title, text, at in rows:
        t = f"{title or ''}. {(text or '')[:600]}"
        if iid in pos_ids:
            pos.append(t)
        elif iid in dismissed or (at is not None and (at if at.tzinfo else at.replace(tzinfo=old.tzinfo)) < old):
            neg.append(t)
    if len(neg) > 3 * max(1, len(pos)):
        neg = neg[: 3 * max(1, len(pos))]
    return pos, neg


def train(db: Session) -> dict:
    pos, neg = labels(db)
    cp, cn = Counter(), Counter()
    for t in pos:
        cp.update(_words(t))
    for t in neg:
        cn.update(_words(t))
    vocab = set(cp) | set(cn)
    npos, nneg = max(1, len(pos)), max(1, len(neg))
    weights = {}
    for w in vocab:
        if cp[w] + cn[w] < 3:
            continue
        weights[w] = math.log((cp[w] + 1) / (npos + 2)) - math.log((cn[w] + 1) / (nneg + 2))
    top = dict(sorted(weights.items(), key=lambda kv: -abs(kv[1]))[:TOP_WORDS])
    return {"words": {k: round(v, 3) for k, v in top.items()}, "bias": round(math.log(npos / nneg), 3),
            "positives": len(pos), "negatives": len(neg), "trained_at": utcnow().isoformat()}


def state(db: Session) -> dict:
    from marsad.rbac.service import get_setting

    s = get_setting(db, KEY, {}) or {}
    model = s.get("model") or {}
    n = int(model.get("positives", 0)) + int(model.get("negatives", 0))
    return {"on": bool(s.get("on")), "trained": bool(model.get("words")), "labels": n, "min_labels": MIN_LABELS,
            "positives": model.get("positives", 0), "negatives": model.get("negatives", 0), "trained_at": model.get("trained_at"),
            "ready": bool(s.get("on")) and n >= MIN_LABELS and bool(model.get("words")),
            "top_words": sorted(((k, v) for k, v in (model.get("words") or {}).items() if v > 0), key=lambda kv: -kv[1])[:15]}


def save(db: Session, actor, on: bool | None = None, model: dict | None = None, reset: bool = False) -> dict:
    from marsad.rbac.service import get_setting, set_setting

    s = dict(get_setting(db, KEY, {}) or {})
    if reset:
        s = {"on": s.get("on", False)}
    if on is not None:
        s["on"] = bool(on)
    if model is not None:
        s["model"] = model
    set_setting(db, KEY, s, actor)
    db.flush()
    return state(db)


def load(db: Session) -> dict | None:
    """النموذج إن كان مشغّلًا وجاهزًا، وإلا None (الترتيب بالقواعد وحدها)."""
    from marsad.rbac.service import get_setting

    s = get_setting(db, KEY, {}) or {}
    model = s.get("model") or {}
    n = int(model.get("positives", 0)) + int(model.get("negatives", 0))
    if not s.get("on") or n < MIN_LABELS or not model.get("words"):
        return None
    return model


def predict(model: dict, text: str) -> dict:
    """{p: احتمال أن يصير الخبر شائعة عند المكتب، words: أقوى الكلمات الدافعة}."""
    ws = model.get("words") or {}
    hits = [(w, ws[w]) for w in _words(text) if w in ws]
    z = float(model.get("bias", 0.0)) + sum(v for _, v in hits)
    z = max(-30.0, min(30.0, z))
    p = 1.0 / (1.0 + math.exp(-z))
    return {"p": round(p, 3), "words": [w for w, v in sorted(hits, key=lambda kv: -kv[1]) if v > 0][:5]}
