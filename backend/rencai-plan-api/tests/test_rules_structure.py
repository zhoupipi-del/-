"""R01–R06：总量与结构。"""

from __future__ import annotations

from app.enums import Category, Nature
from app.rules import check_plan
from tests.conftest import core_course, find, make_course, make_plan


def _compliant_courses() -> list:
    """一份数字上合规的进程表：总学分 150、总学时 2800、实践 50%、公共课 25%、选修 10%、核心课 6 门。"""
    courses: list = []
    # 公共基础 700 学时（占 25%），理论 350 / 实践 350
    courses.append(
        make_course(
            name="公共基础合集",
            category=Category.PUBLIC,
            credits=40,
            theory_hours=350,
            practice_hours=350,
            weekly_hours=4,
            exam="考试",
        )
    )
    # 选修 280 学时（占 10%）
    courses.append(
        make_course(
            name="专业拓展选修",
            category=Category.EXTEND,
            nature=Nature.ELECTIVE,
            credits=17,
            theory_hours=140,
            practice_hours=140,
            weekly_hours=4,
            exam="考查",
        )
    )
    # 6 门核心课，每门 160 学时（理论 80 / 实践 80），共 960
    for index in range(6):
        courses.append(
            core_course(
                f"核心课{index + 1}",
                credits=10,
                theory_hours=80,
                practice_hours=80,
                weekly_hours=3,
                exam="考试",
            )
        )
    # 岗位实习 860 学时全实践
    courses.append(
        make_course(
            name="岗位实习",
            category=Category.PRACTICE,
            credits=33,
            theory_hours=0,
            practice_hours=860,
            weekly_hours=0,
            exam="考查",
        )
    )
    return courses


def test_合规方案不触发结构类规则(db, org):
    from tests.conftest import all_materials

    courses = _compliant_courses()
    plan = make_plan(
        db,
        org,
        courses=courses,
        files=all_materials([f"核心课{i + 1}" for i in range(6)]),
    )
    issues = check_plan(db, plan, persist=False)
    for code in ("R01", "R02", "R03", "R04", "R05", "R06"):
        assert not find(issues, code), f"{code} 不该命中：{[i.message for i in find(issues, code)]}"


def test_R01_总学分不足(db, org):
    plan = make_plan(db, org, courses=[make_course(name="一门课", credits=10)])
    issues = find(check_plan(db, plan, persist=False), "R01")
    assert len(issues) == 1
    assert "总学分 10 低于 140" in issues[0].message


def test_R02_总学时不足(db, org):
    plan = make_plan(db, org, courses=[make_course(name="一门课", theory_hours=10, practice_hours=0)])
    issues = find(check_plan(db, plan, persist=False), "R02")
    assert len(issues) == 1
    assert "低于 2500" in issues[0].message


def test_R03_实践占比不足(db, org):
    plan = make_plan(
        db,
        org,
        courses=[make_course(name="纯理论课", theory_hours=100, practice_hours=0)],
    )
    issues = find(check_plan(db, plan, persist=False), "R03")
    assert len(issues) == 1
    assert "实践学时占比 0.0%" in issues[0].message


def test_R04_公共基础课占比不足(db, org):
    plan = make_plan(
        db,
        org,
        courses=[
            make_course(name="专业课", category=Category.BASIC, theory_hours=100, practice_hours=0),
            make_course(name="公共课", category=Category.PUBLIC, theory_hours=10, practice_hours=0),
        ],
    )
    issues = find(check_plan(db, plan, persist=False), "R04")
    assert len(issues) == 1


def test_R05_选修占比把限选算进去(db, org):
    """限选也是选修——这是前端那版漏掉、本次移植修正的一条。"""
    courses = [
        make_course(name="限选课", nature=Nature.RESTRICTED, theory_hours=32, practice_hours=0),
        make_course(name="必修课", nature=Nature.REQUIRED, theory_hours=68, practice_hours=0),
    ]
    plan = make_plan(db, org, courses=courses)
    # 限选 32 / 总 100 = 32%，高于 10%，不该命中
    assert not find(check_plan(db, plan, persist=False), "R05")


def test_R05_选修确实不足时命中(db, org):
    courses = [
        make_course(name="限选课", nature=Nature.RESTRICTED, theory_hours=5, practice_hours=0),
        make_course(name="必修课", nature=Nature.REQUIRED, theory_hours=95, practice_hours=0),
    ]
    plan = make_plan(db, org, courses=courses)
    issues = find(check_plan(db, plan, persist=False), "R05")
    assert len(issues) == 1
    assert "含限选" in issues[0].message


def test_R06_核心课门数不足(db, org):
    courses = [core_course("核心课1"), core_course("核心课2")]
    plan = make_plan(db, org, courses=courses)
    issues = find(check_plan(db, plan, persist=False), "R06")
    assert len(issues) == 1
    assert "2 门，少于 6 门" in issues[0].message


def test_空进程表不会除零(db, org):
    """没有课时占比类规则应当安静地判为 0，而不是抛异常。"""
    plan = make_plan(db, org, courses=[])
    issues = check_plan(db, plan, persist=False)
    assert not [i for i in issues if i.location == "系统"]
