"""R07、R15–R20、R23：进程表逐行检查。"""

from __future__ import annotations

from app.enums import Category, Nature
from app.rules import check_plan
from tests.conftest import find, make_course, make_lib_course, make_plan, slot


# ---------------------------------------------------------------- R07


def test_R07_锁定课与课程库一致时不命中(db, org):
    lib = make_lib_course(db, semester_by_college={str(org["college"].id): 1})
    row = make_course(
        name="大学英语",
        category=Category.PUBLIC,
        credits=4,
        theory_hours=64,
        practice_hours=0,
        exam="考试",
        semester=1,
        locked=True,
        course_id=lib.id,
    )
    plan = make_plan(db, org, courses=[row])
    assert not find(check_plan(db, plan, persist=False), "R07")


def test_R07_锁定课学分被改命中(db, org):
    lib = make_lib_course(db, semester_by_college={str(org["college"].id): 1})
    row = make_course(
        name="大学英语",
        category=Category.PUBLIC,
        credits=6,  # 课程库是 4
        theory_hours=64,
        practice_hours=0,
        exam="考试",
        semester=1,
        locked=True,
        course_id=lib.id,
    )
    plan = make_plan(db, org, courses=[row])
    issues = find(check_plan(db, plan, persist=False), "R07")
    assert len(issues) == 1
    assert "学分 6/4" in issues[0].message
    assert issues[0].plan_course_id == row.id


def test_R07_开课学期按学院取(db, org):
    """同一门公共课在不同学院开课学期不同，要按本学院的来比。"""
    lib = make_lib_course(db, semester_by_college={str(org["college"].id): 3})
    row = make_course(
        name="大学英语",
        category=Category.PUBLIC,
        credits=4,
        theory_hours=64,
        practice_hours=0,
        exam="考试",
        semester=1,  # 本学院应为 3
        locked=True,
        course_id=lib.id,
    )
    plan = make_plan(db, org, courses=[row])
    assert len(find(check_plan(db, plan, persist=False), "R07")) == 1


def test_R07_未锁定的课不检查(db, org):
    lib = make_lib_course(db)
    row = make_course(name="大学英语", credits=99, locked=False, course_id=lib.id)
    plan = make_plan(db, org, courses=[row])
    assert not find(check_plan(db, plan, persist=False), "R07")


# ---------------------------------------------------------------- R15


def test_R15_周学时超限(db, org):
    courses = [
        make_course(name=f"课{i}", semester=2, weekly_hours=10) for i in range(3)
    ]  # 第 2 学期合计 30 > 28
    plan = make_plan(db, org, courses=courses)
    issues = find(check_plan(db, plan, persist=False), "R15")
    assert len(issues) == 1
    assert "最忙的一周有 30 周学时，超过 28" in issues[0].message


def test_R15_不重叠周段不相加(db, org):
    """真实方案里常见前后接力：2-10 周一门，11-19 周另一门。

    学生任何一周都不会同时上这两门，直接相加会误报。
    """
    courses = [
        make_course(name="固体废物监测", semester=2, weekly_hours=20,
                    start_week=2, end_week=10),
        make_course(name="物理性污染监测", semester=2, weekly_hours=20,
                    start_week=11, end_week=19),
    ]
    plan = make_plan(db, org, courses=courses)
    assert not find(check_plan(db, plan, persist=False), "R15")


def test_R15_选修不计入(db, org):
    """选修是列一堆让学生挑几门，全加进去等于按「全都选」算。"""
    from app.enums import Nature

    courses = [
        make_course(name=f"选修{i}", semester=1, weekly_hours=10, nature=Nature.ELECTIVE)
        for i in range(5)
    ]
    plan = make_plan(db, org, courses=courses)
    assert not find(check_plan(db, plan, persist=False), "R15")


def test_R15_恰好等于上限不命中(db, org):
    courses = [make_course(name="课A", semester=1, weekly_hours=28)]
    plan = make_plan(db, org, courses=courses)
    assert not find(check_plan(db, plan, persist=False), "R15")


def test_R15_跨学期的课在每个学期各计一次(db, org):
    """大学体育横跨四个学期，每学期都要计入该学期的周学时合计。"""
    courses = [
        make_course(name="大学体育", schedules=[slot(1, 20), slot(2, 20)]),
        make_course(name="其他课", semester=1, weekly_hours=10),
    ]
    plan = make_plan(db, org, courses=courses)
    issues = find(check_plan(db, plan, persist=False), "R15")
    # 第 1 学期 30 > 28 命中；第 2 学期 20 不命中
    assert len(issues) == 1
    assert "第 1 学期" in issues[0].message


def test_R15_半学时能正确合计(db, org):
    """0.5 周学时是真实存在的，合计不能被取整吃掉。"""
    courses = [make_course(name=f"课{i}", semester=1, weekly_hours=0.5) for i in range(59)]
    plan = make_plan(db, org, courses=courses)
    issues = find(check_plan(db, plan, persist=False), "R15")
    assert len(issues) == 1
    assert "29.5" in issues[0].message


# ---------------------------------------------------------------- R16


def test_R16_学时学分不匹配(db, org):
    row = make_course(name="分析化学", credits=2, theory_hours=80, practice_hours=0)
    plan = make_plan(db, org, courses=[row])
    issues = find(check_plan(db, plan, persist=False), "R16")
    assert len(issues) == 1
    assert "学时 80 与 2 学分不匹配" in issues[0].message


def test_R16_容差内不命中(db, org):
    # 2 学分 × 16 = 32，容差 30% → 23～42 都算匹配
    row = make_course(name="分析化学", credits=2, theory_hours=40, practice_hours=0)
    plan = make_plan(db, org, courses=[row])
    assert not find(check_plan(db, plan, persist=False), "R16")


def test_R16_公共课和综合实践不参与(db, org):
    courses = [
        make_course(name="体育", category=Category.PUBLIC, credits=6, theory_hours=0, practice_hours=108),
        make_course(name="岗位实习", category=Category.PRACTICE, credits=20, theory_hours=0, practice_hours=600),
    ]
    plan = make_plan(db, org, courses=courses)
    assert not find(check_plan(db, plan, persist=False), "R16")


# ---------------------------------------------------------------- R17 / R18 / R19


def test_R17_未填考核方式(db, org):
    plan = make_plan(db, org, courses=[make_course(name="分析化学", exam="  ")])
    issues = find(check_plan(db, plan, persist=False), "R17")
    assert len(issues) == 1
    assert "未填考核方式" in issues[0].message


def test_R18_学时为零(db, org):
    plan = make_plan(db, org, courses=[make_course(name="空课", theory_hours=0, practice_hours=0)])
    issues = find(check_plan(db, plan, persist=False), "R18")
    assert len(issues) == 1
    assert issues[0].level.value == "error"


def test_R19_非法标记(db, org):
    plan = make_plan(db, org, courses=[make_course(name="分析化学", marks="★")])
    issues = find(check_plan(db, plan, persist=False), "R19")
    assert len(issues) == 1


def test_R19_合法标记组合不命中(db, org):
    """※网络课程 △集中辅教 ◎校企课程，都是学校图例里的。"""
    plan = make_plan(db, org, courses=[make_course(name="分析化学", marks="※△◎")])
    assert not find(check_plan(db, plan, persist=False), "R19")


def test_R19_空标记不命中(db, org):
    plan = make_plan(db, org, courses=[make_course(name="分析化学", marks="")])
    assert not find(check_plan(db, plan, persist=False), "R19")


def test_R19_跨学期的符号都要检查(db, org):
    """一门课跨两个学期，第二学期用了非法符号也要查出来。"""
    row = make_course(
        name="大学体育",
        schedules=[slot(1, 2, marks="※"), slot(2, 2, marks="★")],
    )
    plan = make_plan(db, org, courses=[row])
    assert len(find(check_plan(db, plan, persist=False), "R19")) == 1


# ---------------------------------------------------------------- R20


def test_R20_课程重复(db, org):
    courses = [make_course(name="分析化学"), make_course(name="分析化学")]
    plan = make_plan(db, org, courses=courses)
    issues = find(check_plan(db, plan, persist=False), "R20")
    assert len(issues) == 1
    assert "重复" in issues[0].message


def test_R20_三次重复报两条(db, org):
    courses = [make_course(name="分析化学") for _ in range(3)]
    plan = make_plan(db, org, courses=courses)
    assert len(find(check_plan(db, plan, persist=False), "R20")) == 2


# ---------------------------------------------------------------- R23


def test_R23_岗位实习学时不足(db, org):
    row = make_course(
        name="岗位实习", category=Category.PRACTICE, theory_hours=0, practice_hours=240
    )
    plan = make_plan(db, org, courses=[row])
    issues = find(check_plan(db, plan, persist=False), "R23")
    assert len(issues) == 1
    assert "240，低于 480" in issues[0].message


def test_R23_顶岗实习同样计入(db, org):
    row = make_course(
        name="顶岗实习", category=Category.PRACTICE, theory_hours=0, practice_hours=600
    )
    plan = make_plan(db, org, courses=[row])
    assert not find(check_plan(db, plan, persist=False), "R23")


def test_R23_只算实践学时(db, org):
    """实习的理论学时不顶数。"""
    row = make_course(
        name="岗位实习", category=Category.PRACTICE, theory_hours=600, practice_hours=100
    )
    plan = make_plan(db, org, courses=[row])
    issues = find(check_plan(db, plan, persist=False), "R23")
    assert len(issues) == 1
    assert "100，低于 480" in issues[0].message
