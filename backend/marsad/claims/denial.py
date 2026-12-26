"""نفي رسمي لُصق في خانة الشائعة (قرار غيث E3، 26/12).

«نفت وزارة الصحة صحة ما يتم تداوله عن وفاة 3 أطفال…» ليس الشائعة: الشائعة ما يُتداول. نتعرّف على النفي الرسمي،
ونقترح ما يُتداول جملةً للشائعة، ونعرض «أضفه دليلًا للشائعة #N» إن كانت مسجّلة، وإلا يُحفظ النفي دليلًا «بيان رسمي»
مع الشائعة الجديدة. درجة الدليل لا سقف لها (يبقى النفي الرسمي وحده كافيًا لـ«قاطع» كما اليوم، بقرار غيث).
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.models import User
from marsad.models.claims import Claim, Evidence
from marsad.text import clean_input

# فعل نفي صريح (لا «تنويه» ولا «تحذر» وحدهما)
_VERB = r"(?:نفت|نفى|تنفي|ينفي|نفي|تنفيان|كذّبت|كذبت|كذّب|فنّدت|فندت)"
_PHRASE = r"(?:لا\s+صحة|غير\s+صحيح[ةه]?|عار[يٍ]?[ةه]?\s+عن\s+الصحة|عارية\s+عن\s+الصحة|لا\s+أساس\s+له[اـ]?\s+من\s+الصحة|عار\s+عن\s+الصحة)"
# جهة رسمية: وزارة، مديرية، الأمن العام، الحكومة، هيئة، دائرة، أمانة، بلدية، الناطق، القوات المسلحة، مؤسسة، سلطة، المركز الوطني…
_BODY = (r"(?:وزار[ةه]\s+[\w\u0600-\u06FF]+(?:\s+(?:و|ال)[\w\u0600-\u06FF]+)?|مديري[ةه]\s+[\w\u0600-\u06FF]+(?:\s+ال[\w\u0600-\u06FF]+)?|"
         r"الأمن\s+العام|الامن\s+العام|الحكوم[ةه](?:\s+ال[\w\u0600-\u06FF]+)?|هيئ[ةه]\s+[\w\u0600-\u06FF]+(?:\s+ال[\w\u0600-\u06FF]+)?|"
         r"دائر[ةه]\s+[\w\u0600-\u06FF]+(?:\s+ال[\w\u0600-\u06FF]+)?|أمان[ةه]\s+[\w\u0600-\u06FF]+|امان[ةه]\s+[\w\u0600-\u06FF]+|"
         r"بلدي[ةه]\s+[\w\u0600-\u06FF]+|الناطق\s+(?:الرسمي|الإعلامي|الاعلامي)(?:\s+ب[\w\u0600-\u06FF]+|\s+باسم\s+[\w\u0600-\u06FF]+(?:\s+ال[\w\u0600-\u06FF]+)?)?|"
         r"القوات\s+المسلحة|الجيش|مؤسس[ةه]\s+[\w\u0600-\u06FF]+(?:\s+ال[\w\u0600-\u06FF]+)?|سلط[ةه]\s+[\w\u0600-\u06FF]+(?:\s+ال[\w\u0600-\u06FF]+)?|"
         r"المركز\s+الوطني\s+[\w\u0600-\u06FF]+(?:\s+ال[\w\u0600-\u06FF]+)?|مصدر\s+رسمي|مصدر\s+مسؤول|جه[ةه]\s+رسمي[ةه]|"
         r"رئاس[ةه]\s+الوزراء|الديوان\s+الملكي|شرك[ةه]\s+[\w\u0600-\u06FF]+(?:\s+ال[\w\u0600-\u06FF]+)?)")
_CIRC = re.compile(r"(?:صح[ةه]\s+)?(?:ما\s+(?:يتم|تم|يجري|جرى)\s+تداوله|ما\s+(?:يُ?تداول|تداولته|يُ?تناقل|تناقلته|نُ?شر|يُ?نشر|يُ?شاع)|"
                   r"الأنباء|الانباء|الأخبار|الاخبار|المعلومات|الإشاعات|الاشاعات|الشائع[ةه]|الشائعات|الادعاءات|المنشورات)"
                   r"(?:\s+(?:المتداول[ةه]?|التي\s+(?:يتم\s+)?(?:تداولها|تتحدث|تفيد)|على\s+(?:مواقع|وسائل)\s+التواصل(?:\s+الاجتماعي)?))*"
                   r"\s*(?:عن|بشأن|حول|من|بأن|بان|أن|ان|بخصوص|حيال|التي\s+تفيد\s+(?:بأن|بان))\s+(.+)", re.S)
_DENY = re.compile(rf"(?:{_VERB}\s+(?P<body1>{_BODY})|(?P<body2>{_BODY})\s+(?:\S+\s+){{0,3}}?{_VERB}|{_PHRASE})")
_BODY_RX = re.compile(_BODY)


def detect(text: str) -> dict | None:
    """{"body": "وزارة الصحة", "circulating": "وفاة 3 أطفال بعد…", "word": "نفت"} إن بدا النص نفيًا رسميًا، وإلا None.
    لا يكفي «غير صحيح» وحده: يلزم اسم جهة رسمية معه (أو فعل نفي تليه الجهة)."""
    t = " ".join((text or "").split())
    if len(t) < 15:
        return None
    m = _DENY.search(t)
    if m is None:
        return None
    body = (m.group("body1") or m.group("body2") or "").strip()
    if not body:
        b = _BODY_RX.search(t)
        if b is None:
            return None
        body = b.group(0).strip()
    circ = ""
    # «لا صحة للأنباء عن…» و«لما يتم تداوله»: اللام جزء من التركيب لا من الكلمة
    t2 = re.sub(r"(?<!\S)لل(?=أنباء|انباء|أخبار|اخبار|معلومات|شائع|ادعاءات|منشورات|إشاعات|اشاعات)", "ال", t)
    t2 = re.sub(r"(?<!\S)لما(?=\s)", "ما", t2)
    c = _CIRC.search(t2, max(0, m.start() - 2))
    if c:
        circ = c.group(1)
        circ = re.split(r"(?<=[.!؟])\s|،\s*(?:مؤكد[ةه]?|مشير[ةه]?|موضح[ةه]?|داعي[ةه]?|وأكد|واكد|وأوضح|واوضح|وأشار|واشار|ودعت|ودعا)\b|\s+(?:وأكدت|واكدت|وأوضحت|واوضحت|وأشارت|واشارت|ودعت|داعية|مؤكدة|مشيرة)\b", circ)[0]
        circ = circ.strip(" .،:-–—«»\"")
    return {"body": body, "circulating": circ[:400], "word": m.group(0)[:60]}


def add_as_evidence(db: Session, user: User, c: Claim, text: str, body: str = "", url: str = "", grade: str = "") -> Evidence:
    """النفي الملصوق دليل «بيان رسمي» على الشائعة: نصه في الملاحظة، والجهة في العنوان. الدرجة يختارها الصحفي (بلا سقف)."""
    from marsad.claims.core import refresh_search
    from marsad.engines.prompts import EVIDENCE_GRADES

    t = clean_input(text or "", multiline=True)[:8000]
    title = f"بيان رسمي: {body}" if body else "بيان رسمي (نفي)"
    e = Evidence(claim_id=c.id, kind="official", title=title[:300], url=(url or "").strip()[:1000], note=t,
                 grade=grade if grade in EVIDENCE_GRADES else "", added_by=user.id,
                 data={"source_level": "primary", "from_intake": "denial", "body": body[:200]})
    db.add(e)
    db.flush()
    record(db, user, "evidence.add", "claim", str(c.id), None, {"evidence_id": e.id, "kind": "official", "from": "denial"})
    refresh_search(db, c)
    return e
