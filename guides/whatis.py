"""«ما هذا؟» for each lesson, from the app's own hints, so the guide says what the app says:
the screen in one line, each control the reader presses, and hard terms where they first appear."""

from __future__ import annotations

import json
import re
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "frontend" / "src" / "hints" / "data.ts"
_STR = r'"((?:[^"\\]|\\.)*)"'


def _unq(s: str) -> str:
    return json.loads(f'"{s}"')


def _block(text: str, name: str) -> str:
    i = text.index(f"export const {name}")
    j = text.index("\n};", i) if "\n};" in text[i:] else text.index("\n];", i)
    k = text.find("\n];", i)
    end = min(x for x in (j, k) if x != -1)
    return text[i:end]


@lru_cache(maxsize=1)
def data() -> dict:
    t = DATA.read_text(encoding="utf-8")
    intro = [(_unq(m[0]), _unq(m[1])) for m in re.findall(rf"\[\s*{_STR}\s*,\s*{_STR}\s*,\s*{_STR}\s*\]", _block(t, "PAGE_INTRO"))]
    hints = {_unq(k): _unq(v) for k, v in re.findall(rf"^\s*{_STR}\s*:\s*{_STR}", _block(t, "HINTS"), re.M)}
    prefix = [(_unq(k), _unq(v)) for k, v in re.findall(rf"\[\s*{_STR}\s*,\s*{_STR}\s*\]", _block(t, "HINT_PREFIX"))]
    gloss = {_unq(k): _unq(v) for k, v in re.findall(rf"^\s*{_STR}\s*:\s*{_STR}", _block(t, "GLOSSARY"), re.M)}
    return {"intro": intro, "hints": hints, "prefix": prefix, "gloss": gloss}


@lru_cache(maxsize=1)
def _paths() -> dict:
    sys.path.insert(0, str(ROOT / "e2e"))
    try:
        from manual_shots import unit_paths

        return unit_paths()
    except Exception:  # noqa: BLE001
        return {}


def start_path(title: str, file: str) -> str:
    sys.path.insert(0, str(ROOT / "e2e"))
    try:
        from guide_capture import start_path as sp

        return sp(title, file, _paths(), {})
    except Exception:  # noqa: BLE001
        return "/"


def screen_line(path: str) -> str:
    best = ""
    line = ""
    for p, text in data()["intro"]:
        if (path == p or path.startswith(p.rstrip("/") + "/") or path.startswith(p)) and len(p) > len(best):
            best, line = p, text
    return line


def control_hint(label: str) -> str:
    d = data()
    if label in d["hints"]:
        return d["hints"][label]
    for p, text in d["prefix"]:
        if label.startswith(p):
            return text
    return ""


def card_lines(title: str, file: str, body: str, controls: list[str], seen_terms: set[str]) -> list[str]:
    """Lines of the «ما هذا؟» card; seen_terms grows so a term is explained once, where it first appears."""
    out = []
    sl = screen_line(start_path(title, file))
    if sl:
        out.append(f"**الشاشة:** {sl}")
    shown = 0
    for c in dict.fromkeys(controls):
        h = control_hint(c)
        if h and shown < 6:
            out.append(f"**{c}:** {h}")
            shown += 1
    n = 0
    for term, text in data()["gloss"].items():
        if term in seen_terms or term not in body or n >= 4:
            continue
        seen_terms.add(term)
        out.append(f"**{term}** (مصطلح): {text}")
        n += 1
    return out
