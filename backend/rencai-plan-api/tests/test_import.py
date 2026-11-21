"""Word 导入。

做法是两步：先解析成预览给人看，确认后再写库。解析难免有认不准的
地方，「上传即覆盖」会把人坑了。

不依赖真实样本——测试里现造一份结构相同的 Word。真实样本的往返对账
在 test_roundtrip.py。
"""

from __future__ import annotations

import io

import docx
import pytest
from docx.enum.text import WD_ALIGN_PARAGRAPH

from app.enums import Category, Nature
from app.importer import ImportError_, find_schedule_table, parse_upload
from tests.test_api import PASSWORD, api, admin_h, lead_h, new_plan, token  # noqa: F401

HEADER = [
    "课程类别", "课程性质", "课程编码", "课程名称", "学分",
    "总学时", "理论学时", "实践学时", "考核方式",
    "一学期", "二学期", "三学期", "四学期", "五学期", "六学期", "备注",
]


def build_docx(rows: list[list[str]], *, title: str = "教学进程安排表") -> bytes:
    """造一份带 16 列进程表的 Word。"""
    document = docx.Document()
    document.add_paragraph(title)
    table = document.add_table(rows=1, cols=16)
    for cell, text in zip(table.rows[0].cells, HEADER):
        cell.text = text
    # 教学周那几行
    for label in ("全部教学活动（周）", "课堂教学（周）"):
        cells = table.add_row().cells
        cells[0].text = label
        for i in range(9, 15):
            cells[i].text = "20"
    for row in rows:
        cells = table.add_row().cells
        for cell, text in zip(cells, row):
            cell.text = text
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def course_row(
    name: str, *, category="公共基础", nature="必修", code="",
    credits="2", total="32", theory="32", practice="0", exam="考试",
    semesters=("", "", "", "", "", ""), remark="",
) -> list[str]:
    return [category, nature, code, name, credits, total, theory, practice, exam,
            *semesters, remark]


# ==========================================================================
# 解析
# ==========================================================================


def test_解析一份标准进程表():
    payload = build_docx([
        course_row("思想道德与法治", code="010037", credits="3", total="48",
                   theory="40", practice="8",
                   semesters=("2（6-15）", "2（2-15）", "", "", "", "")),
        course_row("水环境监测", category="专业课程", nature="专业核心课（必修）",
                   code="10430106", credits="4.5", total="72", theory="36", practice="36",
                   semesters=("", "", "4（2-19）", "", "", "")),
    ])
    preview = parse_upload(payload, "方案.docx")
    assert len(preview.courses) == 2
    assert not preview.needs_review

    first = preview.courses[0]
    assert first.name == "思想道德与法治"
    assert first.category is Category.PUBLIC
    assert first.credits == 3.0
    assert [s.semester for s in first.schedules] == [1, 2]
    assert first.schedules[0].weekly_hours == 2.0

    second = preview.courses[1]
    assert second.category is Category.CORE


def test_小计合计行会被跳过():
    payload = build_docx([
        course_row("课A"),
        ["公共基础", "必修", "小计", "", "10", "160", "160", "0", "", *[""] * 6, ""],
        ["公共基础", "合计", "", "", "10", "160", "160", "0", "", *[""] * 6, ""],
        ["总计", "", "", "", "10", "160", "160", "0", "", *[""] * 6, ""],
        course_row("课B"),
    ])
    preview = parse_upload(payload, "方案.docx")
    assert [c.name for c in preview.courses] == ["课A", "课B"]


def test_限选能识别出来():
    payload = build_docx([
        course_row("美育", nature="选修（不少于8学分）", remark="限选"),
    ])
    preview = parse_upload(payload, "方案.docx")
    assert preview.courses[0].nature is Nature.RESTRICTED


def test_集中实践按课程名认():
    """集中实践那几行的「课程类别」是空的。"""
    payload = build_docx([
        course_row("岗位实习", category="", nature="必修", credits="24",
                   total="480", theory="0", practice="480",
                   semesters=("", "", "", "", "8", "16")),
    ])
    preview = parse_upload(payload, "方案.docx")
    item = preview.courses[0]
    assert item.category is Category.PRACTICE
    assert item.schedules[0].weeks == 8
    assert item.schedules[1].weeks == 16


def test_看不懂的排课标出来而不是猜():
    payload = build_docx([
        course_row("怪课", semesters=("随堂安排", "", "", "", "", "")),
    ])
    preview = parse_upload(payload, "方案.docx")
    assert preview.needs_review
    assert any("看不懂" in issue for issue in preview.courses[0].issues)


def test_认不出类别时标出来并暂按专业拓展():
    payload = build_docx([
        course_row("说不清的课", category="???", nature="???"),
    ])
    preview = parse_upload(payload, "方案.docx")
    item = preview.courses[0]
    assert item.category is Category.EXTEND
    assert any("认不出课程类别" in issue for issue in item.issues)


def test_重名会标出来():
    payload = build_docx([course_row("分析化学"), course_row("分析化学")])
    preview = parse_upload(payload, "方案.docx")
    assert any("重名" in issue for issue in preview.courses[1].issues)


def test_找不到进程表要报错():
    document = docx.Document()
    document.add_paragraph("这是一份别的文档")
    table = document.add_table(rows=2, cols=3)
    table.rows[0].cells[0].text = "姓名"
    buffer = io.BytesIO()
    document.save(buffer)
    with pytest.raises(ImportError_, match="找不到教学进程表"):
        parse_upload(buffer.getvalue(), "别的.docx")


def test_只认doc和docx():
    with pytest.raises(ImportError_, match="只认"):
        parse_upload(b"whatever", "方案.pdf")


def test_坏文件要报错而不是崩():
    with pytest.raises(ImportError_):
        parse_upload(b"PK\x03\x04 garbage", "坏的.docx")


# ==========================================================================
# 对课程库
# ==========================================================================


def test_命中公共课会标记冲突但预览保留文件原值(api, lead_h):
    """预览必须显示文件里到底写了什么。

    取文件的值还是课程库的值，是 apply 时 keep_locked 决定的；预览阶段就
    改掉，人看到的就不是自己传的那份文件了，keep_locked=False 也救不回来。
    """
    from app.models import Course

    library = list(api["db"].query(Course).all())
    payload = build_docx([
        course_row("大学英语", code="PUB-05", credits="6", total="96",
                   theory="96", practice="0"),
    ])
    preview = parse_upload(payload, "方案.docx", library=library)
    item = preview.courses[0]
    assert item.locked is True
    # 文件原值原封不动
    assert item.credits == 6
    assert item.theory_hours == 96
    # 课程库的值另记一份
    assert item.library_values["credits"] == 8
    assert item.library_values["theory_hours"] == 128
    assert any("和课程库不一致" in issue for issue in item.issues)

    # 两种写法各自拿到该拿的值
    assert item.resolved(keep_locked=True)["credits"] == 8
    assert item.resolved(keep_locked=False)["credits"] == 6


def test_keep_locked_false_时按文件原值写库(api, lead_h):
    """导入历史方案做归档时，要的是文件里那份数，不是今年课程库的数。"""
    from app.importer import apply_preview, parse_upload
    from app.models import Course, Plan

    plan_id = new_plan(api, lead_h)
    plan = api["db"].get(Plan, plan_id)
    library = list(api["db"].query(Course).all())
    payload = build_docx([
        course_row("大学英语", code="PUB-05", credits="6", total="96",
                   theory="96", practice="0"),
    ])

    preview = parse_upload(payload, "方案.docx", library=library)
    apply_preview(api["db"], plan, preview, mode="replace", keep_locked=False)
    api["db"].commit()

    row = next(c for c in plan.courses if c.name == "大学英语")
    assert row.credits == 6
    assert row.theory_hours == 96
    # 按原值写进来的课不能再挂锁定，否则 R07 会拿课程库的值来比，必报不一致
    assert row.locked is False


# ==========================================================================
# 接口：预览 → 确认
# ==========================================================================


def test_预览不写库(api, lead_h):
    plan_id = new_plan(api, lead_h)
    payload = build_docx([course_row("分析化学"), course_row("仪器分析")])
    res = api["client"].post(
        f"/plans/{plan_id}/import/preview",
        files={"file": ("旧方案.docx", payload, "application/octet-stream")},
        headers=lead_h,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 2
    assert body["token"]
    # 这会儿方案里还是空的
    detail = api["client"].get(f"/plans/{plan_id}", headers=lead_h).json()
    assert detail["courses"] == []


def test_确认后才写入(api, lead_h):
    plan_id = new_plan(api, lead_h)
    payload = build_docx([course_row("分析化学"), course_row("仪器分析")])
    token_ = api["client"].post(
        f"/plans/{plan_id}/import/preview",
        files={"file": ("旧方案.docx", payload, "application/octet-stream")},
        headers=lead_h,
    ).json()["token"]

    res = api["client"].post(
        f"/plans/{plan_id}/import/apply?token={token_}", headers=lead_h
    )
    assert res.status_code == 200
    assert res.json()["added"] == 2

    detail = api["client"].get(f"/plans/{plan_id}", headers=lead_h).json()
    assert {c["name"] for c in detail["courses"]} == {"分析化学", "仪器分析"}


def test_token用过就作废(api, lead_h):
    plan_id = new_plan(api, lead_h)
    payload = build_docx([course_row("分析化学")])
    token_ = api["client"].post(
        f"/plans/{plan_id}/import/preview",
        files={"file": ("旧方案.docx", payload, "application/octet-stream")},
        headers=lead_h,
    ).json()["token"]
    api["client"].post(f"/plans/{plan_id}/import/apply?token={token_}", headers=lead_h)
    again = api["client"].post(f"/plans/{plan_id}/import/apply?token={token_}", headers=lead_h)
    assert again.status_code == 404


def test_别的方案的token用不了(api, lead_h):
    first = new_plan(api, lead_h)
    second = new_plan(api, lead_h, year="2027")
    payload = build_docx([course_row("分析化学")])
    token_ = api["client"].post(
        f"/plans/{first}/import/preview",
        files={"file": ("x.docx", payload, "application/octet-stream")},
        headers=lead_h,
    ).json()["token"]
    res = api["client"].post(f"/plans/{second}/import/apply?token={token_}", headers=lead_h)
    assert res.status_code == 404


def test_导入默认保留锁定的公共课(api, lead_h):
    """旧方案里公共课名称常对不上，replace 直接覆盖会让锁定失效。"""
    plan_id = new_plan(api, lead_h)
    api["client"].post(
        f"/plans/{plan_id}/courses/from-library",
        json={"course_id": api["english"].id},
        headers=lead_h,
    )
    payload = build_docx([course_row("分析化学")])
    token_ = api["client"].post(
        f"/plans/{plan_id}/import/preview",
        files={"file": ("旧方案.docx", payload, "application/octet-stream")},
        headers=lead_h,
    ).json()["token"]
    res = api["client"].post(
        f"/plans/{plan_id}/import/apply?token={token_}&mode=replace", headers=lead_h
    ).json()
    assert res["kept_locked"] == 1

    detail = api["client"].get(f"/plans/{plan_id}", headers=lead_h).json()
    names = {c["name"] for c in detail["courses"]}
    assert names == {"大学英语", "分析化学"}


def test_append模式不删原有课程(api, lead_h):
    plan_id = new_plan(api, lead_h)
    api["client"].post(
        f"/plans/{plan_id}/courses",
        json={"name": "已有的课", "category": "专业基础", "nature": "必修"},
        headers=lead_h,
    )
    payload = build_docx([course_row("新来的课")])
    token_ = api["client"].post(
        f"/plans/{plan_id}/import/preview",
        files={"file": ("x.docx", payload, "application/octet-stream")},
        headers=lead_h,
    ).json()["token"]
    api["client"].post(
        f"/plans/{plan_id}/import/apply?token={token_}&mode=append", headers=lead_h
    )
    detail = api["client"].get(f"/plans/{plan_id}", headers=lead_h).json()
    assert {c["name"] for c in detail["courses"]} == {"已有的课", "新来的课"}


def test_重名的课跳过不重复加(api, lead_h):
    plan_id = new_plan(api, lead_h)
    api["client"].post(
        f"/plans/{plan_id}/courses",
        json={"name": "分析化学", "category": "专业基础", "nature": "必修"},
        headers=lead_h,
    )
    payload = build_docx([course_row("分析化学"), course_row("仪器分析")])
    token_ = api["client"].post(
        f"/plans/{plan_id}/import/preview",
        files={"file": ("x.docx", payload, "application/octet-stream")},
        headers=lead_h,
    ).json()["token"]
    res = api["client"].post(
        f"/plans/{plan_id}/import/apply?token={token_}&mode=append", headers=lead_h
    ).json()
    assert res["added"] == 1
    assert res["skipped"] == 1


def test_已提交的方案不能导入(api, lead_h):
    from app.enums import PlanStatus
    from app.models import Plan

    plan_id = new_plan(api, lead_h)
    api["db"].get(Plan, plan_id).status = PlanStatus.SUBMITTED
    api["db"].commit()
    payload = build_docx([course_row("分析化学")])
    res = api["client"].post(
        f"/plans/{plan_id}/import/preview",
        files={"file": ("x.docx", payload, "application/octet-stream")},
        headers=lead_h,
    )
    assert res.status_code == 409


def test_别人的方案不能导入(api, lead_h):
    plan_id = new_plan(api, lead_h)
    payload = build_docx([course_row("分析化学")])
    res = api["client"].post(
        f"/plans/{plan_id}/import/preview",
        files={"file": ("x.docx", payload, "application/octet-stream")},
        headers=token(api, "suwan"),
    )
    assert res.status_code == 404


def test_空文件要拒绝(api, lead_h):
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/import/preview",
        files={"file": ("空.docx", b"", "application/octet-stream")},
        headers=lead_h,
    )
    assert res.status_code == 422
