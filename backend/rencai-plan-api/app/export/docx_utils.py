"""直接操作 docx 的 XML 的小工具。

为什么不用 docxtpl：附表1 是 16 列、三行合并表头、课程类别纵向合并、
中间还夹着小计行。jinja 的行循环表达不了纵向合并，硬套只会得到一张
结构错位的表。这里改成**克隆模板里现成的行再改文字**——格式、边框、
字体、列宽全部原样保留，只有内容是新的。
"""

from __future__ import annotations

import copy
from typing import Iterable

from docx.oxml.ns import qn
from docx.oxml import OxmlElement
from docx.table import Table
from docx.text.paragraph import Paragraph

# --------------------------------------------------------------------------
# 行与单元格
# --------------------------------------------------------------------------


def row_cells(tr) -> list:
    """一行里真实存在的 `<w:tc>`。

    不要用 python-docx 的 `row.cells`——它会把合并单元格展开成重复项，
    索引对不上原始结构。
    """
    return tr.findall(qn("w:tc"))


def clone_row(tr):
    """深拷贝一行，连同格式。"""
    return copy.deepcopy(tr)


def append_row(table: Table, tr) -> None:
    table._tbl.append(tr)


def insert_row_after(anchor_tr, tr) -> None:
    anchor_tr.addnext(tr)


def drop_row(tr) -> None:
    parent = tr.getparent()
    if parent is not None:
        parent.remove(tr)


def drop_rows(trs: Iterable) -> None:
    for tr in list(trs):
        drop_row(tr)


# --------------------------------------------------------------------------
# 单元格文字
# --------------------------------------------------------------------------


def _first_paragraph(tc):
    paragraphs = tc.findall(qn("w:p"))
    if paragraphs:
        return paragraphs[0]
    para = OxmlElement("w:p")
    tc.append(para)
    return para


#: 中文公文的惯例：中文用宋体，数字和西文用 Times New Roman。
#: 模板里西文也设成了宋体，而宋体的数字是全角的——8 位课程编码会撑出格。
#: 学校填好的样本用的正是 Times New Roman，这里跟着它。
LATIN_FONT = "Times New Roman"


def _set_latin_font(run, font: str) -> None:
    rPr = run.find(qn("w:rPr"))
    if rPr is None:
        rPr = OxmlElement("w:rPr")
        run.insert(0, rPr)
    fonts = rPr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rPr.insert(0, fonts)
    fonts.set(qn("w:ascii"), font)
    fonts.set(qn("w:hAnsi"), font)
    # 中文字体不动，仍然走 eastAsia
    if fonts.get(qn("w:eastAsia")) is None:
        fonts.set(qn("w:eastAsia"), "宋体")


def set_tc_text(tc, text: str, *, latin_font: str | None = LATIN_FONT) -> None:
    """替换单元格文字，保留第一个 run 的字体设置。

    多段落的单元格只留第一段——附表里的数据格都是单行。
    `latin_font` 把西文和数字换成 Times New Roman，传 None 则不动。
    """
    text = "" if text is None else str(text)
    paragraphs = tc.findall(qn("w:p"))
    for extra in paragraphs[1:]:
        tc.remove(extra)

    para = _first_paragraph(tc)
    runs = para.findall(qn("w:r"))
    if not runs:
        run = OxmlElement("w:r")
        para.append(run)
        runs = [run]
    # 只留第一个 run，其余删掉（否则旧文字会残留）
    for extra in runs[1:]:
        para.remove(extra)

    run = runs[0]
    for node in run.findall(qn("w:t")):
        run.remove(node)
    for br in run.findall(qn("w:br")):
        run.remove(br)
    node = OxmlElement("w:t")
    node.set(qn("xml:space"), "preserve")
    node.text = text
    run.append(node)
    if latin_font:
        _set_latin_font(run, latin_font)


def get_tc_text(tc) -> str:
    return "".join(node.text or "" for node in tc.iter(qn("w:t"))).strip()


# --------------------------------------------------------------------------
# 合并
# --------------------------------------------------------------------------


def set_vmerge(tc, mode: str | None) -> None:
    """纵向合并。mode: 'restart' 起始行、'continue' 延续行、None 取消。"""
    tcPr = tc.find(qn("w:tcPr"))
    if tcPr is None:
        tcPr = OxmlElement("w:tcPr")
        tc.insert(0, tcPr)
    for old in tcPr.findall(qn("w:vMerge")):
        tcPr.remove(old)
    if mode is None:
        return
    node = OxmlElement("w:vMerge")
    if mode == "restart":
        node.set(qn("w:val"), "restart")
    tcPr.append(node)


def get_gridspan(tc) -> int:
    tcPr = tc.find(qn("w:tcPr"))
    if tcPr is None:
        return 1
    node = tcPr.find(qn("w:gridSpan"))
    return int(node.get(qn("w:val"))) if node is not None else 1


# --------------------------------------------------------------------------
# 段落文字
# --------------------------------------------------------------------------


def set_paragraph_text(paragraph: Paragraph, text: str) -> None:
    """替换段落文字，保留首个 run 的字体。"""
    runs = paragraph.runs
    if runs:
        runs[0].text = text
        for extra in runs[1:]:
            extra._element.getparent().remove(extra._element)
    else:
        paragraph.add_run(text)


def iter_paragraphs(doc) -> Iterable[Paragraph]:
    """正文段落 + 所有表格单元格里的段落。"""
    yield from doc.paragraphs
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs


def replace_everywhere(doc, mapping: dict[str, str]) -> int:
    """全文替换。按 run 逐个替换，跨 run 的文字先合并再替换。"""
    count = 0
    for paragraph in iter_paragraphs(doc):
        text = paragraph.text
        if not any(key in text for key in mapping):
            continue
        new_text = text
        for key, value in mapping.items():
            if key in new_text:
                new_text = new_text.replace(key, value)
                count += 1
        set_paragraph_text(paragraph, new_text)
    return count


def is_blue(run) -> bool:
    """模板里的说明文字是蓝色的，定稿要删掉。"""
    color = run.font.color
    if color is None or color.rgb is None:
        return False
    rgb = str(color.rgb).upper()
    # 蓝色系：蓝分量明显高于红
    return len(rgb) == 6 and int(rgb[4:6], 16) > int(rgb[0:2], 16) + 0x30


def drop_blue_notes(doc) -> int:
    """删掉模板里蓝色的备注说明（模板第 36 段要求定稿时删除）。"""
    removed = 0
    for paragraph in list(iter_paragraphs(doc)):
        runs = paragraph.runs
        if not runs:
            continue
        if all(is_blue(run) for run in runs if run.text.strip()):
            if paragraph.text.strip():
                element = paragraph._element
                parent = element.getparent()
                if parent is not None:
                    parent.remove(element)
                    removed += 1
    return removed
