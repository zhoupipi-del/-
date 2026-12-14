"""基础数据维护：组织结构、账号、课程库、证书库。

重点同样是权限——课程库的维护权限按落地方案分三档，
公共课只有教务处能动，群课归对应学院，专业负责人一律只读。
"""

from __future__ import annotations

import pytest

from app.enums import Category, Nature, Role
from app.models import Course, MajorGroup, User
from tests.test_api import PASSWORD, api, admin_h, lead_h, new_plan, token  # noqa: F401


# ==========================================================================
# 组织结构
# ==========================================================================


def test_学院列表带专业群和专业(api, admin_h):
    data = api["client"].get("/base/colleges", headers=admin_h).json()
    assert len(data) == 2
    eco = next(c for c in data if c["name"] == "环境监测学院")
    assert eco["groups"][0]["majors"][0]["name"] == "环境监测技术"
    assert eco["groups"][0]["majors"][0]["lead_name"] == "李灵"


def test_学院管理员只看得到本学院(api):
    data = api["client"].get("/base/colleges", headers=token(api, "linke")).json()
    names = {c["name"] for c in data}
    assert names == {"环境监测学院"}


def test_新增与修改学院(api, admin_h):
    created = api["client"].post(
        "/base/colleges", json={"name": "信息工程学院", "code": "IT"}, headers=admin_h
    )
    assert created.status_code == 201
    cid = created.json()["id"]
    patched = api["client"].patch(
        f"/base/colleges/{cid}", json={"name": "智能工程学院", "code": "AI"}, headers=admin_h
    )
    assert patched.json()["name"] == "智能工程学院"


def test_学院重名要拒绝(api, admin_h):
    body = {"name": "环境监测学院", "code": "X"}
    assert api["client"].post("/base/colleges", json=body, headers=admin_h).status_code == 409


def test_学院下面有专业群时不能删(api, admin_h):
    cid = api["eco"].id
    res = api["client"].delete(f"/base/colleges/{cid}", headers=admin_h)
    assert res.status_code == 409
    assert "专业群" in res.json()["detail"]


def test_有方案的专业不能删(api, admin_h, lead_h):
    new_plan(api, lead_h)
    res = api["client"].delete(f"/base/majors/{api['major'].id}", headers=admin_h)
    assert res.status_code == 409


def test_换专业负责人会同步归属(api, admin_h):
    """换了负责人但不改他的 major_id，他就看不到自己的方案。"""
    new_user = api["client"].post(
        "/base/users",
        json={"username": "wangwu", "name": "王五", "role": "major",
              "major_id": api["major"].id, "password": "Temp12345"},
        headers=admin_h,
    ).json()
    api["client"].patch(
        f"/base/majors/{api['major'].id}",
        json={"group_id": api["major"].group_id, "name": "环境监测技术",
              "code": "520801", "lead_user_id": new_user["id"]},
        headers=admin_h,
    )
    api["db"].expire_all()
    refreshed = api["db"].get(User, new_user["id"])
    assert refreshed.major_id == api["major"].id
    assert refreshed.college_id == api["eco"].id


def test_专业负责人不能改组织结构(api, lead_h):
    res = api["client"].post("/base/colleges", json={"name": "X"}, headers=lead_h)
    assert res.status_code == 403


# ==========================================================================
# 账号
# ==========================================================================


def test_新建账号没给密码时返回初始密码(api, admin_h):
    res = api["client"].post(
        "/base/users",
        json={"username": "zhaoliu", "name": "赵六", "role": "college",
              "college_id": api["eco"].id},
        headers=admin_h,
    )
    assert res.status_code == 201
    body = res.json()
    assert body["initial_password"]
    # 真能用这个密码登上
    login = api["client"].post(
        "/login", json={"username": "zhaoliu", "password": body["initial_password"]}
    )
    assert login.status_code == 200


def test_用户名重复要拒绝(api, admin_h):
    body = {"username": "liling", "name": "重名", "role": "admin"}
    res = api["client"].post("/base/users", json=body, headers=admin_h)
    assert res.status_code == 409


def test_专业负责人必须指定专业(api, admin_h):
    res = api["client"].post(
        "/base/users",
        json={"username": "nomajor", "name": "没专业", "role": "major"},
        headers=admin_h,
    )
    assert res.status_code == 422


def test_停用账号后登不上(api, admin_h):
    api["client"].patch(
        f"/base/users/{api['lead'].id}", json={"active": False}, headers=admin_h
    )
    res = api["client"].post("/login", json={"username": "liling", "password": PASSWORD})
    assert res.status_code == 403


def test_不能停用自己(api, admin_h):
    res = api["client"].patch(
        f"/base/users/{api['admin'].id}", json={"active": False}, headers=admin_h
    )
    assert res.status_code == 409


def test_教务处可以重置密码(api, admin_h):
    api["client"].patch(
        f"/base/users/{api['lead'].id}", json={"password": "ResetPass99"}, headers=admin_h
    )
    assert api["client"].post(
        "/login", json={"username": "liling", "password": "ResetPass99"}
    ).status_code == 200


def test_账号列表仅教务处可见(api, lead_h):
    assert api["client"].get("/base/users", headers=lead_h).status_code == 403


# ==========================================================================
# 课程库
# ==========================================================================


def test_课程库按类型筛选(api, admin_h):
    public = api["client"].get("/base/courses?kind=public", headers=admin_h).json()
    assert [c["name"] for c in public] == ["大学英语"]
    assert public[0]["locked"] is True


def test_专业负责人不能改课程库(api, lead_h):
    res = api["client"].post(
        "/base/courses",
        json={"name": "新课", "category": "专业基础", "nature": "必修"},
        headers=lead_h,
    )
    assert res.status_code == 403


def test_学院管理员不能动公共课(api):
    """公共课由教务处维护——教务处答复第 2 条。"""
    res = api["client"].post(
        "/base/courses",
        json={"name": "新公共课", "category": "公共基础", "nature": "必修", "is_public": True},
        headers=token(api, "linke"),
    )
    assert res.status_code == 403


def test_学院管理员可以维护本学院的群课(api, admin_h):
    group_id = api["major"].group_id
    res = api["client"].post(
        "/base/courses",
        json={"name": "本群课", "category": "专业基础", "nature": "必修",
              "is_group": True, "group_id": group_id},
        headers=token(api, "linke"),
    )
    assert res.status_code == 201
    assert res.json()["locked"] is True


def test_学院管理员不能维护别的学院的群课(api):
    group_id = api["other_major"].group_id
    res = api["client"].post(
        "/base/courses",
        json={"name": "别人的群课", "category": "专业基础", "nature": "必修",
              "is_group": True, "group_id": group_id},
        headers=token(api, "linke"),
    )
    assert res.status_code == 403


def test_群课必须指定专业群(api, admin_h):
    res = api["client"].post(
        "/base/courses",
        json={"name": "无群课", "category": "专业基础", "nature": "必修", "is_group": True},
        headers=admin_h,
    )
    assert res.status_code == 422


def test_被方案引用的课不能删(api, admin_h, lead_h):
    plan_id = new_plan(api, lead_h)
    api["client"].post(
        f"/plans/{plan_id}/courses/from-library",
        json={"course_id": api["english"].id},
        headers=lead_h,
    )
    res = api["client"].delete(f"/base/courses/{api['english'].id}", headers=admin_h)
    assert res.status_code == 409
    assert "引用" in res.json()["detail"]


def test_设公共课的按学院开课学期(api, admin_h):
    res = api["client"].put(
        f"/base/courses/{api['english'].id}/semesters",
        json={"semester_by_college": {str(api["eco"].id): 2, str(api["food"].id): 3}},
        headers=admin_h,
    )
    assert res.status_code == 200
    assert res.json()["semester_by_college"][str(api["eco"].id)] == 2


def test_开课学期超出范围要拒绝(api, admin_h):
    res = api["client"].put(
        f"/base/courses/{api['english'].id}/semesters",
        json={"semester_by_college": {str(api["eco"].id): 9}},
        headers=admin_h,
    )
    assert res.status_code == 422


# ==========================================================================
# 证书库
# ==========================================================================


def test_证书库增改删(api, admin_h):
    created = api["client"].post(
        "/base/certificates",
        json={"name": "水环境监测员", "type": "职业技能等级证书", "level": "中级"},
        headers=admin_h,
    )
    assert created.status_code == 201
    cid = created.json()["id"]
    api["client"].patch(
        f"/base/certificates/{cid}",
        json={"name": "水环境监测员", "type": "职业技能等级证书", "level": "高级"},
        headers=admin_h,
    )
    assert api["client"].delete(f"/base/certificates/{cid}", headers=admin_h).status_code == 204


def test_被引用的证书不能删(api, admin_h, lead_h):
    plan_id = new_plan(api, lead_h)
    cid = api["client"].post(
        "/base/certificates", json={"name": "化学检验员"}, headers=admin_h
    ).json()["id"]
    api["client"].put(
        f"/plans/{plan_id}/certs",
        json=[{"certificate_id": cid, "credits": 2, "exempt": ""}],
        headers=lead_h,
    )
    assert api["client"].delete(f"/base/certificates/{cid}", headers=admin_h).status_code == 409


# ==========================================================================
# 校名文号
# ==========================================================================


def test_改校名(api, admin_h):
    """新校名何时启用是落地方案的待定项，所以做成配置。"""
    res = api["client"].put(
        "/settings/school",
        json={"name": "湖南环境职业技术学院", "doc_no": "湘环院〔2026〕2号"},
        headers=admin_h,
    )
    assert res.status_code == 200
    assert api["client"].get("/settings/school").json()["name"] == "湖南环境职业技术学院"


def test_专业负责人不能改校名(api, lead_h):
    res = api["client"].put(
        "/settings/school", json={"name": "乱改", "doc_no": ""}, headers=lead_h
    )
    assert res.status_code == 403


def test_管理员重置密码后对方旧token失效(api, admin_h):
    """重置密码的动机通常是「这个号可能被别人用了」，旧会话还活着等于没重置。"""
    from app import ratelimit
    from tests.test_api import PASSWORD

    ratelimit.clear_all()
    token = api["client"].post(
        "/login", json={"username": "liling", "password": PASSWORD}
    ).json()["token"]
    victim = {"Authorization": f"Bearer {token}"}
    assert api["client"].get("/me", headers=victim).status_code == 200

    lead_id = api["client"].get(
        "/base/users", params={"keyword": "liling"}, headers=admin_h
    ).json()[0]["id"]
    assert api["client"].patch(
        f"/base/users/{lead_id}", json={"password": "ResetByAdmin@1"}, headers=admin_h
    ).status_code == 200

    assert api["client"].get("/me", headers=victim).status_code == 401
    ratelimit.clear_all()


def test_停用账号后旧token失效(api, admin_h):
    from app import ratelimit
    from tests.test_api import PASSWORD

    ratelimit.clear_all()
    token = api["client"].post(
        "/login", json={"username": "liling", "password": PASSWORD}
    ).json()["token"]
    victim = {"Authorization": f"Bearer {token}"}

    lead_id = api["client"].get(
        "/base/users", params={"keyword": "liling"}, headers=admin_h
    ).json()[0]["id"]
    api["client"].patch(f"/base/users/{lead_id}", json={"active": False}, headers=admin_h)

    assert api["client"].get("/me", headers=victim).status_code == 401
    ratelimit.clear_all()


# ==========================================================================
# 外键与配置的硬保证
# ==========================================================================


def test_sqlite_外键约束是开的(api):
    """模型里一堆 ForeignKey，SQLite 不开 pragma 的话它们纯属注释。"""
    from sqlalchemy import text

    assert api["db"].execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_删掉还有专业群的学院会被拦(api, admin_h):
    """接口层先拦。就算绕过接口，pragma 也会在数据库层挡住。"""
    res = api["client"].delete(f"/base/colleges/{api['eco'].id}", headers=admin_h)
    assert res.status_code == 409


def test_直接写悬空外键会被数据库拒绝(api):
    """这是 pragma 的价值：绕过接口的写入路径也挡得住。"""
    from sqlalchemy.exc import IntegrityError

    from app.models import MajorGroup

    api["db"].add(MajorGroup(college_id=999999, name="野群", code="X"))
    with pytest.raises(IntegrityError):
        api["db"].commit()
    api["db"].rollback()


def test_引用不存在的学院给422而不是500(api, admin_h):
    """pragma 保证数据不烂，预检保证报错能看懂。"""
    res = api["client"].post(
        "/base/groups",
        json={"college_id": 999999, "name": "野群", "code": "X"},
        headers=admin_h,
    )
    assert res.status_code == 422
    assert "学院不存在" in res.json()["detail"]


def test_改专业群换到不存在的学院也给422(api, admin_h):
    group = api["client"].post(
        "/base/groups",
        json={"college_id": api["eco"].id, "name": "临时群", "code": "T"},
        headers=admin_h,
    ).json()
    res = api["client"].patch(
        f"/base/groups/{group['id']}",
        json={"college_id": 999999, "name": "临时群", "code": "T"},
        headers=admin_h,
    )
    assert res.status_code == 422


def test_指定不存在的负责人给422(api, admin_h):
    group = api["client"].post(
        "/base/groups",
        json={"college_id": api["eco"].id, "name": "群2", "code": "G2"},
        headers=admin_h,
    ).json()
    res = api["client"].post(
        "/base/majors",
        json={"group_id": group["id"], "name": "新专业", "code": "999999",
              "lead_user_id": 999999},
        headers=admin_h,
    )
    assert res.status_code == 422
    assert "负责人账号不存在" in res.json()["detail"]


def test_登录用户名不区分大小写(api):
    """创建侧存小写，登录侧也要小写——否则换个数据库行为就变。"""
    from app import ratelimit
    from tests.test_api import PASSWORD

    ratelimit.clear_all()
    res = api["client"].post(
        "/login", json={"username": "LiLing", "password": PASSWORD}
    )
    assert res.status_code == 200
    ratelimit.clear_all()


# ==========================================================================
# patch_course：要和 create_course 对称
# ==========================================================================


def _group_course(api, admin_h) -> int:
    res = api["client"].post(
        "/base/courses",
        json={"code": "GRP-1", "name": "专业群平台课", "category": "专业基础",
              "nature": "必修", "credits": 2, "theory_hours": 32,
              "practice_hours": 0, "exam": "考查",
              "is_group": True, "group_id": api["g1"].id},
        headers=admin_h,
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_改课程不能把群课的群清空(api, admin_h):
    """群课没有群的话，学院就再也维护不了它——can_edit_library_course 里
    group_id is None 恒 False。create_course 拦了这种组合，patch 也得拦。"""
    cid = _group_course(api, admin_h)
    res = api["client"].patch(
        f"/base/courses/{cid}",
        json={"code": "GRP-1", "name": "专业群平台课", "category": "专业基础",
              "nature": "必修", "credits": 2, "theory_hours": 32,
              "practice_hours": 0, "exam": "考查",
              "is_group": True, "group_id": None},
        headers=admin_h,
    )
    assert res.status_code == 422
    assert "群课必须指定专业群" in res.json()["detail"]


def test_改课程指到不存在的群给422不给500(api, admin_h):
    """外键开着的话这里会抛 IntegrityError 冒成 500，正好绕过
    「pragma 管数据、预检管报错」的分工。"""
    cid = _group_course(api, admin_h)
    res = api["client"].patch(
        f"/base/courses/{cid}",
        json={"code": "GRP-1", "name": "专业群平台课", "category": "专业基础",
              "nature": "必修", "credits": 2, "theory_hours": 32,
              "practice_hours": 0, "exam": "考查",
              "is_group": True, "group_id": 999999},
        headers=admin_h,
    )
    assert res.status_code == 422
    assert "专业群不存在" in res.json()["detail"]


def test_学院不能把本院群课挪到别的学院(api):
    """权限是按改之前的属性判的，改完才覆盖——不同时校验目标状态的话，
    学院管理员可以把课挪进另一个学院的专业群，等于写别人的数据。"""
    admin_h = token(api, "zhouning")
    cid = _group_course(api, admin_h)
    eco_h = token(api, "linke")

    body = {"code": "GRP-1", "name": "专业群平台课", "category": "专业基础",
            "nature": "必修", "credits": 2, "theory_hours": 32,
            "practice_hours": 0, "exam": "考查",
            "is_group": True, "group_id": api["g2"].id}
    res = api["client"].patch(f"/base/courses/{cid}", json=body, headers=eco_h)
    assert res.status_code == 403, f"学院把课挪到别的学院成功了：{res.text}"

    # 本院内改动照样允许
    body["group_id"] = api["g1"].id
    body["name"] = "改个名字"
    assert api["client"].patch(
        f"/base/courses/{cid}", json=body, headers=eco_h
    ).status_code == 200


def test_课程库查重与规范体检(api, admin_h, lead_h):
    """P2: 课程库查重与规范检测 API。"""
    # 准备测试课程：添加两门名称相似或重复的课程
    api["client"].post(
        "/base/courses",
        json={"name": "高级大学英语", "code": "ENG-901", "category": "公共基础", "nature": "必修", "is_public": True},
        headers=admin_h,
    )
    api["client"].post(
        "/base/courses",
        json={"name": "高级大学英语拓展", "code": "ENG-902", "category": "公共基础", "nature": "选修", "is_public": True},
        headers=admin_h,
    )

    res = api["client"].get("/base/courses/audit", headers=lead_h)
    assert res.status_code == 200
    data = res.json()
    assert "duplicate_codes" in data
    assert "duplicate_names" in data
    assert "similar_names" in data
    assert "total_courses" in data
    assert data["total_courses"] >= 2
    # 相似课程应当被检出（高级大学英语 vs 高级大学英语拓展）
    similars = data["similar_names"]
    has_pair = any(
        ("高级大学英语" in s["name_a"] and "高级大学英语拓展" in s["name_b"]) or
        ("高级大学英语拓展" in s["name_a"] and "高级大学英语" in s["name_b"])
        for s in similars
    )
    assert has_pair, f"应检测到相似课程: {similars}"

