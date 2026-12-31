"""Word helpers for the guides: really right-to-left documents with an embedded Arabic font.

Rules (Word shows `jc=right` on the LEFT of an RTL paragraph, so alignment is never set):
- <w:bidi/> in docDefaults/pPrDefault and in every sectPr; <w:bidiVisual/> in every table.
- no w:jc left/right anywhere; check_rtl() fails the build if one slips in.
- the Arabic font is embedded (obfuscated .odttf per ECMA-376 §17.8.1), body 11.5 pt.
"""

from __future__ import annotations

import re
import uuid
import zipfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

FONT = "Noto Naskh Arabic"
FONT_DIR = Path(__file__).resolve().parent / "fonts"
RED = RGBColor(0xD6, 0x26, 0x2F)


def _el(tag: str, **attrs) -> OxmlElement:
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(qn(k), v)
    return e


def new_document() -> Document:
    doc = Document()
    styles = doc.styles.element
    # docDefaults: RTL paragraphs and runs, Arabic font for every script, 11.5 pt
    dd = styles.find(qn("w:docDefaults"))
    rpr = dd.find(qn("w:rPrDefault")).find(qn("w:rPr"))
    for tag in ("w:rFonts", "w:sz", "w:szCs", "w:rtl", "w:lang"):
        for old in rpr.findall(qn(tag)):
            rpr.remove(old)
    rpr.append(_el("w:rFonts", **{"w:ascii": FONT, "w:hAnsi": FONT, "w:cs": FONT, "w:eastAsia": FONT}))
    rpr.append(_el("w:rtl"))
    rpr.append(_el("w:sz", **{"w:val": "23"}))
    rpr.append(_el("w:szCs", **{"w:val": "23"}))
    rpr.append(_el("w:lang", **{"w:val": "en-US", "w:bidi": "ar-JO"}))
    ppd = dd.find(qn("w:pPrDefault"))
    if ppd is None:
        ppd = _el("w:pPrDefault")
        dd.append(ppd)
    ppr = ppd.find(qn("w:pPr"))
    if ppr is None:
        ppr = _el("w:pPr")
        ppd.append(ppr)
    for old in ppr.findall(qn("w:spacing")) + ppr.findall(qn("w:bidi")):
        ppr.remove(old)
    ppr.insert(0, _el("w:bidi"))
    ppr.append(_el("w:spacing", **{"w:after": "120", "w:line": "300", "w:lineRule": "auto"}))
    # headings and Normal must not carry their own Latin font or left alignment
    for st in doc.styles:
        el = st.element
        for jc in el.iter(qn("w:jc")):
            jc.getparent().remove(jc)
        r = el.find(qn("w:rPr"))
        if r is not None:
            for f in r.findall(qn("w:rFonts")):
                r.remove(f)
            r.insert(0, _el("w:rFonts", **{"w:ascii": FONT, "w:hAnsi": FONT, "w:cs": FONT, "w:eastAsia": FONT}))
    for name, size, color in (("Heading 1", 20, "0F5E4F"), ("Heading 2", 15, "0F5E4F"), ("Heading 3", 12.5, "333333"), ("Title", 26, "0F5E4F")):
        st = doc.styles[name]
        st.font.size = Pt(size)
        st.font.color.rgb = RGBColor.from_string(color)
        st.font.bold = True
        r = st.element.get_or_add_rPr()
        for t in ("w:szCs", "w:bCs"):
            for o in r.findall(qn(t)):
                r.remove(o)
        r.append(_el("w:szCs", **{"w:val": str(int(size * 2))}))
        r.append(_el("w:bCs"))
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2)
    sec.top_margin = sec.bottom_margin = Cm(2)
    sec._sectPr.append(_el("w:bidi"))
    return doc


def para(doc, text: str = "", style: str | None = None, bold_all: bool = False, size: float | None = None, color=None):
    """A paragraph whose **bold** spans become bold runs (bold in Arabic too: w:bCs)."""
    p = doc.add_paragraph(style=style)
    for i, chunk in enumerate(re.split(r"\*\*", text)):
        if not chunk:
            continue
        run = p.add_run(chunk)
        b = bold_all or i % 2 == 1
        if b:
            run.bold = True
            run._r.get_or_add_rPr().append(_el("w:bCs"))
        if size:
            run.font.size = Pt(size)
            run._r.get_or_add_rPr().append(_el("w:szCs", **{"w:val": str(int(size * 2))}))
        if color is not None:
            run.font.color.rgb = color
    return p


def image(doc, path: Path, width_cm: float = 15.5, caption: str | None = None):
    p = doc.add_paragraph()
    p.paragraph_format.keep_with_next = bool(caption)
    p.add_run().add_picture(str(path), width=Cm(width_cm))
    if caption:
        para(doc, caption, size=9.5, color=RGBColor(0x66, 0x66, 0x66))
    return p


def table(doc, rows: list[list[str]], header: bool = True, widths_cm: list[float] | None = None):
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = "Table Grid"
    t._tbl.tblPr.append(_el("w:bidiVisual"))
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            c = t.cell(i, j)
            c.text = ""
            para_ = c.paragraphs[0]
            for k, chunk in enumerate(re.split(r"\*\*", str(val))):
                if chunk:
                    r = para_.add_run(chunk)
                    if (header and i == 0) or k % 2 == 1:
                        r.bold = True
                        r._r.get_or_add_rPr().append(_el("w:bCs"))
            if widths_cm:
                c.width = Cm(widths_cm[j])
    doc.add_paragraph()
    return t


def page_break(doc):
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def _obfuscate(data: bytes, guid: uuid.UUID) -> bytes:
    key = bytes.fromhex(guid.hex)[::-1]  # GUID bytes, last to first (ECMA-376 §17.8.1)
    head = bytes(b ^ key[i % 16] for i, b in enumerate(data[:32]))
    return head + data[32:]


def embed_font_and_finish(src: Path, dst: Path) -> None:
    """Embed the Arabic font, drop ZIP folder entries, and write dst. Runs check_rtl() on the result."""
    fonts = {"embedRegular": FONT_DIR / "NotoNaskhArabic-Regular.ttf", "embedBold": FONT_DIR / "NotoNaskhArabic-Bold.ttf"}
    entries: dict[str, bytes] = {}
    with zipfile.ZipFile(src) as z:
        for it in z.infolist():
            if it.filename.endswith("/"):
                continue
            entries[it.filename] = z.read(it.filename)
    rels, ft = [], ""
    for i, (kind, path) in enumerate(fonts.items(), 1):
        g = uuid.uuid4()
        entries[f"word/fonts/font{i}.odttf"] = _obfuscate(path.read_bytes(), g)
        rels.append((f"rIdFont{i}", f"fonts/font{i}.odttf"))
        ft += f'<w:{kind} r:id="rIdFont{i}" w:fontKey="{{{str(g).upper()}}}"/>'
    font_xml = (f'<w:font w:name="{FONT}"><w:charset w:val="B2"/><w:family w:val="roman"/>'
                f'<w:pitch w:val="variable"/>{ft}</w:font>')
    table_xml = entries.get("word/fontTable.xml", b"").decode("utf-8")
    if "xmlns:r=" not in table_xml:
        table_xml = table_xml.replace("<w:fonts ", '<w:fonts xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ', 1)
    table_xml = re.sub(rf'<w:font w:name="{FONT}">.*?</w:font>', "", table_xml, flags=re.S)
    table_xml = table_xml.replace("</w:fonts>", font_xml + "</w:fonts>")
    entries["word/fontTable.xml"] = table_xml.encode("utf-8")
    rel_path = "word/_rels/fontTable.xml.rels"
    rel_body = "".join(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/font" Target="{t}"/>'
                       for rid, t in rels)
    entries[rel_path] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                         f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rel_body}</Relationships>').encode()
    ct = entries["[Content_Types].xml"].decode("utf-8")
    if 'Extension="odttf"' not in ct:
        ct = ct.replace("<Types ", "<Types ", 1).replace(
            "</Types>", '<Default Extension="odttf" ContentType="application/vnd.openxmlformats-officedocument.obfuscatedFont"/></Types>')
    entries["[Content_Types].xml"] = ct.encode("utf-8")
    settings = entries["word/settings.xml"].decode("utf-8")
    if "<w:embedTrueTypeFonts" not in settings:
        settings = re.sub(r"(<w:settings[^>]*>)", r'\1<w:embedTrueTypeFonts/><w:saveSubsetFonts/>', settings, count=1)
    entries["word/settings.xml"] = settings.encode("utf-8")
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        order = ["[Content_Types].xml"] + [k for k in entries if k != "[Content_Types].xml"]
        for k in order:
            z.writestr(k, entries[k])
    check_rtl(dst)


def check_rtl(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        doc = z.read("word/document.xml").decode("utf-8")
        styles = z.read("word/styles.xml").decode("utf-8")
        names = z.namelist()
    jc = len(re.findall(r'<w:jc w:val="(left|right)"', doc + styles))
    tables = doc.count("<w:tbl>")
    bidi_visual = doc.count("<w:bidiVisual/>")
    out = {"jc_left_right": jc, "tables": tables, "bidiVisual": bidi_visual,
           "sect_bidi": doc.count("<w:sectPr") == len(re.findall(r"<w:sectPr[^>]*>(?:(?!</w:sectPr>).)*<w:bidi/>", doc, re.S)),
           "default_bidi": "<w:bidi/>" in styles.split("</w:docDefaults>")[0], "folder_entries": sum(n.endswith("/") for n in names),
           "embedded_font": any(n.endswith(".odttf") for n in names)}
    bad = [k for k, ok in (("jc", jc == 0), ("tables", tables == bidi_visual), ("sect", out["sect_bidi"]),
                           ("defaults", out["default_bidi"]), ("folders", out["folder_entries"] == 0),
                           ("font", out["embedded_font"])) if not ok]
    if bad:
        raise SystemExit(f"{path.name}: RTL check failed {bad} {out}")
    return out


def card(doc, title: str, lines: list[str], fill: str = "E6F4F2"):
    """A shaded one-column box: a bold title row, then one paragraph per line (**bold** allowed)."""
    t = doc.add_table(rows=1, cols=1)
    t.style = "Table Grid"
    t._tbl.tblPr.append(_el("w:bidiVisual"))
    c = t.cell(0, 0)
    tcpr = c._tc.get_or_add_tcPr()
    tcpr.append(_el("w:shd", **{"w:val": "clear", "w:color": "auto", "w:fill": fill}))
    c.text = ""
    head = c.paragraphs[0].add_run(title)
    head.bold = True
    head._r.get_or_add_rPr().append(_el("w:bCs"))
    for line in lines:
        p = c.add_paragraph()
        for k, chunk in enumerate(re.split(r"\*\*", line)):
            if chunk:
                r = p.add_run(chunk)
                if k % 2 == 1:
                    r.bold = True
                    r._r.get_or_add_rPr().append(_el("w:bCs"))
    doc.add_paragraph()
    return t
