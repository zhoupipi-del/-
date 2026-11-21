"""进度看板、版本对比、批量打包、材料模板。"""

from __future__ import annotations

import io
import zipfile

import pytest

from app.enums import PlanStatus
from app.models import Plan
from tests.test_api import PASSWORD, api, admin_h, lead_h, new_plan, token  # noqa: F401


def _publish(api, plan_id, admin_h):
    """强行推到已发布，省得在测试里走完整流程。"""
    plan = api["db"].get(Plan, plan_id)
    plan.status = PlanStatus.PUBLISHED
    api["db"].commit()


# ==========================================================================
# 看板
# ==========================================================================


def test_没建方案的专业也要露出来(api, admin_h):
    """教务处最想知道的就是谁还没动手。"""
    data = api["client"].get("/board", headers=admin_h).json()
    assert data["scope"] == "全校"
    statuses = {r["major_name"]: r["status"] for r in data["rows"]}
    assert statuses["环境监测技术"] == "none"
    assert statuses["食品质量与安全"] == "none"
    assert data["totals"]["not_started"] == 2


def test_建了方案后状态变草稿(api, admin_h, lead_h):
    new_plan(api, lead_h)
    data = api["client"].get("/board", headers=admin_h).json()
    row = next(r for r in data["rows"] if r["major_name"] == "环境监测技术")
    assert row["status"] == "draft"
    assert row["status_label"] == "草稿"
    assert data["totals"]["draft"] == 1
    assert data["totals"]["not_started"] == 1


def test_看板按角色收窄(api, admin_h, lead_h):
    new_plan(api, lead_h)
    new_plan(api, admin_h, major_id=api["other_major"].id)

    admin_view = api["client"].get("/board", headers=admin_h).json()
    assert admin_view["totals"]["majors"] == 2

    college_view = api["client"].get("/board", headers=token(api, "linke")).json()
    assert college_view["scope"] == "本学院"
    assert {r["major_name"] for r in college_view["rows"]} == {"环境监测技术"}

    major_view = api["client"].get("/board", headers=lead_h).json()
    assert major_view["scope"] == "本专业"
    assert {r["major_name"] for r in major_view["rows"]} == {"环境监测技术"}


def test_看板显示拦截项数量(api, admin_h, lead_h):
    plan_id = new_plan(api, lead_h)
    data = api["client"].get("/board?recheck=true", headers=admin_h).json()
    row = next(r for r in data["rows"] if r["plan_id"] == plan_id)
    assert row["checked"] is True
    assert row["blocking"] > 0
    assert data["totals"]["with_blocking"] == 1


def test_没查过的方案标记为未查(api, admin_h, lead_h):
    plan_id = new_plan(api, lead_h)
    data = api["client"].get("/board", headers=admin_h).json()
    row = next(r for r in data["rows"] if r["plan_id"] == plan_id)
    assert row["checked"] is False
    assert row["blocking"] is None


def test_看板列出缺什么材料(api, admin_h, lead_h):
    plan_id = new_plan(api, lead_h)
    api["client"].post(
        f"/plans/{plan_id}/courses",
        json={"name": "水环境监测", "category": "专业核心", "nature": "必修"},
        headers=lead_h,
    )
    data = api["client"].get("/board", headers=admin_h).json()
    row = next(r for r in data["rows"] if r["plan_id"] == plan_id)
    assert "编制说明" in row["missing_materials"]
    assert "调研报告" in row["missing_materials"]
    assert "课程标准·水环境监测" in row["missing_materials"]


def test_看板按年级筛选(api, admin_h, lead_h):
    new_plan(api, lead_h, year="2026")
    data = api["client"].get("/board?grade_year=2025", headers=admin_h).json()
    assert all(r["status"] == "none" for r in data["rows"])


def test_已归档的方案不上看板(api, admin_h, lead_h):
    plan_id = new_plan(api, lead_h)
    api["db"].get(Plan, plan_id).status = PlanStatus.ARCHIVED
    api["db"].commit()
    data = api["client"].get("/board", headers=admin_h).json()
    row = next(r for r in data["rows"] if r["major_name"] == "环境监测技术")
    assert row["status"] == "none"


# ==========================================================================
# 版本对比
# ==========================================================================


@pytest.fixture()
def changed_pair(api, lead_h, admin_h):
    """造一对有差异的版本：发布后发起变更，再改几处。"""
    from app import chapters as ch

    plan_id = new_plan(api, lead_h)
    api["client"].put(
        f"/plans/{plan_id}/chapters",
        json={"chapters": {ch.GOAL: "原来的培养目标，写得足够长可以通过长度检查。"}},
        headers=lead_h,
    )
    for name, credits in (("分析化学", 4), ("仪器分析", 3), ("要删掉的课", 2)):
        api["client"].post(
            f"/plans/{plan_id}/courses",
            json={"name": name, "category": "专业基础", "nature": "必修",
                  "credits": credits, "theory_hours": 32, "practice_hours": 32},
            headers=lead_h,
        )
    _publish(api, plan_id, admin_h)

    new_id = api["client"].post(
        f"/plans/{plan_id}/change", json={"reason": "按新标准调整"}, headers=lead_h
    ).json()["id"]

    detail = api["client"].get(f"/plans/{new_id}", headers=lead_h).json()
    by_name = {c["name"]: c["id"] for c in detail["courses"]}
    # 改学分、删一门、加一门、改章节
    api["client"].patch(
        f"/plans/{new_id}/courses/{by_name['分析化学']}",
        json={"credits": 5}, headers=lead_h,
    )
    api["client"].delete(f"/plans/{new_id}/courses/{by_name['要删掉的课']}", headers=lead_h)
    api["client"].post(
        f"/plans/{new_id}/courses",
        json={"name": "新增的课", "category": "专业核心", "nature": "必修",
              "credits": 4, "theory_hours": 32, "practice_hours": 32},
        headers=lead_h,
    )
    api["client"].put(
        f"/plans/{new_id}/chapters",
        json={"chapters": {ch.GOAL: "修订后的培养目标，同样写得足够长通过检查。"}},
        headers=lead_h,
    )
    return plan_id, new_id


def test_版本对比列出增删改(api, lead_h, changed_pair):
    old_id, new_id = changed_pair
    diff = api["client"].get(f"/plans/{new_id}/diff", headers=lead_h).json()
    assert diff["from"]["plan_id"] == old_id
    assert diff["to"]["plan_id"] == new_id

    assert [c["name"] for c in diff["courses"]["added"]] == ["新增的课"]
    assert [c["name"] for c in diff["courses"]["removed"]] == ["要删掉的课"]
    changed = {c["name"]: c for c in diff["courses"]["changed"]}
    assert "分析化学" in changed
    fields = {f["field"]: (f["before"], f["after"]) for f in changed["分析化学"]["fields"]}
    assert fields["学分"] == (4, 5)


def test_版本对比列出章节变化(api, lead_h, changed_pair):
    _, new_id = changed_pair
    diff = api["client"].get(f"/plans/{new_id}/diff", headers=lead_h).json()
    goals = [c for c in diff["chapters"] if c["label"] == "培养目标"]
    assert goals and goals[0]["change"] == "修改"


def test_版本对比给出汇总差异(api, lead_h, changed_pair):
    _, new_id = changed_pair
    diff = api["client"].get(f"/plans/{new_id}/diff", headers=lead_h).json()
    credits = next(s for s in diff["summary"] if s["field"] == "总学分")
    # 原来 4+3+2=9，改成 5+3+4=12
    assert credits["before"] == 9
    assert credits["after"] == 12
    assert credits["delta"] == 3


def test_版本对比给出文字摘要(api, lead_h, changed_pair):
    """变更登记表要填的就是这段。"""
    _, new_id = changed_pair
    diff = api["client"].get(f"/plans/{new_id}/diff", headers=lead_h).json()
    assert "新增「新增的课」" in diff["text"]
    assert "删除「要删掉的课」" in diff["text"]


def test_没有上一版本时报404(api, lead_h):
    plan_id = new_plan(api, lead_h)
    assert api["client"].get(f"/plans/{plan_id}/diff", headers=lead_h).status_code == 404


def test_不能和别的专业的版本比(api, lead_h, admin_h, changed_pair):
    _, new_id = changed_pair
    other = new_plan(api, admin_h, major_id=api["other_major"].id)
    res = api["client"].get(f"/plans/{new_id}/diff?against={other}", headers=lead_h)
    assert res.status_code == 404


# ==========================================================================
# 批量打包
# ==========================================================================


def test_批量导出已发布方案(api, admin_h, lead_h):
    plan_id = new_plan(api, lead_h)
    api["client"].post(
        f"/plans/{plan_id}/courses",
        json={"name": "水环境监测", "category": "专业核心", "nature": "必修",
              "credits": 4, "theory_hours": 32, "practice_hours": 32},
        headers=lead_h,
    )
    _publish(api, plan_id, admin_h)

    res = api["client"].get("/plans/export/batch", headers=admin_h)
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/zip"

    bundle = zipfile.ZipFile(io.BytesIO(res.content))
    names = bundle.namelist()
    assert len(names) == 1
    # 按学院分文件夹
    assert names[0].startswith("环境监测学院/")
    assert names[0].endswith(".docx")
    assert bundle.read(names[0])[:2] == b"PK"


def test_没有已发布方案时报404(api, admin_h):
    assert api["client"].get("/plans/export/batch", headers=admin_h).status_code == 404


def test_批量导出按角色收窄(api, admin_h, lead_h):
    plan_id = new_plan(api, lead_h)
    _publish(api, plan_id, admin_h)
    other = new_plan(api, admin_h, major_id=api["other_major"].id)
    _publish(api, other, admin_h)

    all_zip = zipfile.ZipFile(
        io.BytesIO(api["client"].get("/plans/export/batch", headers=admin_h).content)
    )
    assert len(all_zip.namelist()) == 2

    mine = zipfile.ZipFile(
        io.BytesIO(api["client"].get("/plans/export/batch", headers=lead_h).content)
    )
    assert len(mine.namelist()) == 1


def test_批量导出可按学院筛选(api, admin_h, lead_h):
    plan_id = new_plan(api, lead_h)
    _publish(api, plan_id, admin_h)
    other = new_plan(api, admin_h, major_id=api["other_major"].id)
    _publish(api, other, admin_h)

    res = api["client"].get(
        f"/plans/export/batch?college_id={api['food'].id}", headers=admin_h
    )
    bundle = zipfile.ZipFile(io.BytesIO(res.content))
    assert all(n.startswith("食品与化工学院/") for n in bundle.namelist())


# ==========================================================================
# 材料模板
# ==========================================================================


def test_模板清单(api, lead_h):
    data = api["client"].get("/templates", headers=lead_h).json()
    keys = {t["key"] for t in data}
    assert {"编制说明", "调研报告", "课程标准"} <= keys
    assert all(t["available"] for t in data), "模板文件没打进包里"


def test_下载课程标准模板(api, lead_h):
    res = api["client"].get("/templates/课程标准", headers=lead_h)
    assert res.status_code == 200
    assert res.content[:2] == b"PK"
    assert "filename*=UTF-8" in res.headers["content-disposition"]


def test_下载不存在的模板(api, lead_h):
    assert api["client"].get("/templates/不存在", headers=lead_h).status_code == 404
