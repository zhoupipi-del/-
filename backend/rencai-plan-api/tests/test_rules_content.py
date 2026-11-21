"""R08–R14、R21、R22、R24、R25：材料、章节、能力链、课程描述、证书置换。"""

from __future__ import annotations

from app import chapters as ch
from app.enums import MaterialKind
from app.models import PlanAbility, PlanCert
from app.rules import check_plan
from tests.conftest import (
    all_materials,
    core_course,
    find,
    full_chapters,
    make_certificate,
    make_course,
    make_plan,
    material,
)


# ---------------------------------------------------------------- R08–R10


def test_R08_核心课缺课程标准(db, org):
    plan = make_plan(
        db,
        org,
        courses=[core_course("分析化学"), core_course("环境监测技术")],
        files=[material(MaterialKind.NOTE), material(MaterialKind.RESEARCH),
               material(MaterialKind.STANDARD, "分析化学")],
    )
    issues = find(check_plan(db, plan, persist=False), "R08")
    assert len(issues) == 1
    assert "环境监测技术" in issues[0].message


def test_R08_材料齐全不命中(db, org):
    plan = make_plan(
        db,
        org,
        courses=[core_course("分析化学")],
        files=all_materials(["分析化学"]),
    )
    assert not find(check_plan(db, plan, persist=False), "R08")


def test_R09_缺编制说明(db, org):
    plan = make_plan(db, org, files=[material(MaterialKind.RESEARCH)])
    assert len(find(check_plan(db, plan, persist=False), "R09")) == 1


def test_R10_缺调研报告(db, org):
    plan = make_plan(db, org, files=[material(MaterialKind.NOTE)])
    assert len(find(check_plan(db, plan, persist=False), "R10")) == 1


def test_空文件不算已上传(db, org):
    """上传个 0 字节的文件不能糊弄过去。"""
    plan = make_plan(
        db,
        org,
        files=[material(MaterialKind.NOTE, size=0), material(MaterialKind.RESEARCH, size=0)],
    )
    issues = check_plan(db, plan, persist=False)
    assert len(find(issues, "R09")) == 1
    assert len(find(issues, "R10")) == 1


# ---------------------------------------------------------------- R11–R13、R21、R22


def test_R11_培养目标过短(db, org):
    text = full_chapters()
    text[ch.GOAL] = "培养人才。"
    plan = make_plan(db, org, chapters=text)
    assert len(find(check_plan(db, plan, persist=False), "R11")) == 1


def test_R11_恰好二十字不命中(db, org):
    text = full_chapters()
    text[ch.GOAL] = "培" * 20
    plan = make_plan(db, org, chapters=text)
    assert not find(check_plan(db, plan, persist=False), "R11")


def test_R12_培养规格缺一项(db, org):
    text = full_chapters()
    text[ch.SPEC_ABILITY] = ""
    plan = make_plan(db, org, chapters=text)
    assert len(find(check_plan(db, plan, persist=False), "R12")) == 1


def test_R13_职业面向未填(db, org):
    text = full_chapters()
    text[ch.POSTS] = "   "
    plan = make_plan(db, org, chapters=text)
    assert len(find(check_plan(db, plan, persist=False), "R13")) == 1


def test_R21_毕业要求未填(db, org):
    text = full_chapters()
    text[ch.GRADUATION] = ""
    plan = make_plan(db, org, chapters=text)
    assert len(find(check_plan(db, plan, persist=False), "R21")) == 1


def test_R22_实施保障缺项并列出缺哪些(db, org):
    text = full_chapters()
    text[ch.FACULTY] = ""
    text[ch.QA] = ""
    plan = make_plan(db, org, chapters=text)
    issues = find(check_plan(db, plan, persist=False), "R22")
    assert len(issues) == 1
    assert "师资队伍" in issues[0].message and "质量保障" in issues[0].message
    assert "教学设施" not in issues[0].message


def test_R22_四项齐全不命中(db, org):
    plan = make_plan(db, org, chapters=full_chapters())
    assert not find(check_plan(db, plan, persist=False), "R22")


# ---------------------------------------------------------------- R14


def test_R14_能力链未关联课程(db, org):
    abilities = [
        PlanAbility(post="监测采样岗", task="现场采样", ability="按规范采样", spec="规格1", course_names=[]),
        PlanAbility(post="分析岗", task="样品分析", ability="完成检测", spec="规格2", course_names=["分析化学"]),
    ]
    plan = make_plan(db, org, abilities=abilities)
    issues = find(check_plan(db, plan, persist=False), "R14")
    assert len(issues) == 1
    assert "现场采样" in issues[0].message


# ---------------------------------------------------------------- R24


def test_R24_描述为空时命中(db, org):
    row = core_course("分析化学", goal="", content="", requirement="")
    plan = make_plan(db, org, courses=[row])
    issues = find(check_plan(db, plan, persist=False), "R24")
    assert len(issues) == 1
    assert "尚未填写" in issues[0].message


def test_R24_模板套话不算已填写(db, org):
    """填满了但来源是模板——这正是前端那版被绕过的场景。"""
    row = core_course("分析化学", authored=False)
    assert row.goal and row.content and row.requirement  # 字段确实非空
    plan = make_plan(db, org, courses=[row])
    issues = find(check_plan(db, plan, persist=False), "R24")
    assert len(issues) == 1
    assert "模板生成" in issues[0].message


def test_R24_老师改写过才通过(db, org):
    row = core_course("分析化学", authored=True)
    plan = make_plan(db, org, courses=[row])
    assert not find(check_plan(db, plan, persist=False), "R24")


def test_R24_只管核心课(db, org):
    row = make_course(name="专业基础课", goal="", content="", requirement="")
    plan = make_plan(db, org, courses=[row])
    assert not find(check_plan(db, plan, persist=False), "R24")


# ---------------------------------------------------------------- R25


def test_R25_免修课程不在进程表(db, org):
    cert = make_certificate(db)
    plan = make_plan(
        db,
        org,
        courses=[make_course(name="分析化学", credits=4)],
        certs=[PlanCert(certificate_id=cert.id, credits=2, exempt="分析化学、仪器分析")],
    )
    issues = find(check_plan(db, plan, persist=False), "R25")
    assert len(issues) == 1
    assert "仪器分析" in issues[0].message


def test_R25_转换学分超出可免修学分(db, org):
    cert = make_certificate(db)
    plan = make_plan(
        db,
        org,
        courses=[make_course(name="分析化学", credits=2)],
        certs=[PlanCert(certificate_id=cert.id, credits=5, exempt="分析化学")],
    )
    issues = find(check_plan(db, plan, persist=False), "R25")
    assert len(issues) == 1
    assert "超过可免修课程学分" in issues[0].message


def test_R25_合规不命中(db, org):
    cert = make_certificate(db)
    plan = make_plan(
        db,
        org,
        courses=[make_course(name="分析化学", credits=4), make_course(name="仪器分析", credits=3)],
        certs=[PlanCert(certificate_id=cert.id, credits=5, exempt="分析化学，仪器分析")],
    )
    assert not find(check_plan(db, plan, persist=False), "R25")


def test_R25_中英文逗号和顿号都能分隔(db, org):
    cert = make_certificate(db)
    plan = make_plan(
        db,
        org,
        courses=[make_course(name="A", credits=2), make_course(name="B", credits=2), make_course(name="C", credits=2)],
        certs=[PlanCert(certificate_id=cert.id, credits=6, exempt="A、B，C")],
    )
    assert not find(check_plan(db, plan, persist=False), "R25")
