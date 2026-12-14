"""接口层：鉴权、权限、方案编制 CRUD。

重点不是「接口能跑通」，而是**越权要被挡住**——前端那版的权限只是
UI 提示，搬到服务端后必须真的拦得住。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.db import enable_sqlite_foreign_keys
from sqlalchemy.orm import sessionmaker

from app import chapters as ch
from app.db import get_db
from app.enums import Category, MaterialKind, Nature, PlanStatus, Role
from app.main import app
from app.models import Base, College, Course, Major, MajorGroup, Plan, User
from app.rules import sync_rule_set
from app.security import hash_password
from tests.conftest import full_chapters

YEAR = "2026"
PASSWORD = "SenseiPass123"


@pytest.fixture()
def api(tmp_path):
    """一个带两个学院、三个角色账号的完整环境。"""
    engine = create_engine(
        f"sqlite:///{tmp_path/'t.db'}", connect_args={"check_same_thread": False}
    )
    enable_sqlite_foreign_keys(engine)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    db = Session()

    eco = College(name="环境监测学院", code="ECO")
    food = College(name="食品与化工学院", code="FOOD")
    db.add_all([eco, food]); db.flush()
    g1 = MajorGroup(college_id=eco.id, name="环境监测技术专业群", code="ENVG")
    g2 = MajorGroup(college_id=food.id, name="食品药品专业群", code="FOODG")
    db.add_all([g1, g2]); db.flush()

    def mk(username, name, role, **kw):
        u = User(username=username, name=name, role=role,
                 password_hash=hash_password(PASSWORD), **kw)
        db.add(u); return u

    admin = mk("zhouning", "周宁", Role.ADMIN)
    eco_mgr = mk("linke", "林可", Role.COLLEGE, college_id=eco.id)
    food_mgr = mk("heqing", "何清", Role.COLLEGE, college_id=food.id)
    lead = mk("liling", "李灵", Role.MAJOR, college_id=eco.id)
    other_lead = mk("suwan", "苏晚", Role.MAJOR, college_id=food.id)
    db.flush()

    m1 = Major(group_id=g1.id, name="环境监测技术", code="420801", lead_user_id=lead.id)
    m2 = Major(group_id=g2.id, name="食品质量与安全", code="490102", lead_user_id=other_lead.id)
    db.add_all([m1, m2]); db.flush()
    lead.major_id = m1.id
    other_lead.major_id = m2.id

    english = Course(
        code="PUB-05", name="大学英语", category=Category.PUBLIC, nature=Nature.REQUIRED,
        credits=8, theory_hours=128, practice_hours=0, exam="考试",
        is_public=True, semester_by_college={str(eco.id): 1},
    )
    db.add(english)
    sync_rule_set(db, YEAR)
    db.commit()

    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    try:
        yield {
            "client": client, "db": db, "eco": eco, "food": food,
            "admin": admin, "eco_mgr": eco_mgr, "food_mgr": food_mgr,
            "lead": lead, "other_lead": other_lead,
            "major": m1, "other_major": m2, "english": english,
            "g1": g1, "g2": g2,
        }
    finally:
        app.dependency_overrides.clear()
        db.close()


def token(api, username: str) -> dict[str, str]:
    res = api["client"].post("/login", json={"username": username, "password": PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


@pytest.fixture()
def lead_h(api):
    return token(api, "liling")


@pytest.fixture()
def admin_h(api):
    return token(api, "zhouning")


def new_plan(api, headers, major_id=None, year=YEAR) -> int:
    res = api["client"].post(
        "/plans",
        json={"major_id": major_id or api["major"].id, "grade_year": year, "mode": "blank"},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


# ==========================================================================
# 登录
# ==========================================================================


def test_登录成功返回token和用户(api):
    res = api["client"].post("/login", json={"username": "liling", "password": PASSWORD})
    assert res.status_code == 200
    body = res.json()
    assert body["user"]["name"] == "李灵"
    assert body["user"]["role"] == "major"
    assert body["token"]


def test_密码错误(api):
    res = api["client"].post("/login", json={"username": "liling", "password": "wrong"})
    assert res.status_code == 401


def test_用户名不存在和密码错误提示一致(api):
    """不能让人拿登录接口枚举账号。"""
    a = api["client"].post("/login", json={"username": "liling", "password": "wrong"})
    b = api["client"].post("/login", json={"username": "nobody", "password": "wrong"})
    assert a.status_code == b.status_code == 401
    assert a.json()["detail"] == b.json()["detail"]


def test_密码不以明文入库(api):
    user = api["db"].query(User).filter(User.username == "liling").one()
    assert PASSWORD not in user.password_hash
    assert user.password_hash.startswith("$2")


def test_停用账号不能登录(api):
    api["lead"].active = False
    api["db"].commit()
    assert api["client"].post(
        "/login", json={"username": "liling", "password": PASSWORD}
    ).status_code == 403


def test_没token访问要401(api):
    assert api["client"].get("/plans").status_code == 401


def test_伪造token要401(api):
    bad = {"Authorization": "Bearer AAAA.BBBB"}
    assert api["client"].get("/plans", headers=bad).status_code == 401


def test_过期token要401(api, monkeypatch):
    from app import security
    tok = security.issue_token(api["lead"].id, ttl=-10)
    assert api["client"].get(
        "/plans", headers={"Authorization": f"Bearer {tok}"}
    ).status_code == 401


def test_改密码后旧密码失效(api, lead_h):
    res = api["client"].post(
        "/me/password",
        json={"old_password": PASSWORD, "new_password": "BrandNewPass9"},
        headers=lead_h,
    )
    assert res.status_code == 200
    assert api["client"].post(
        "/login", json={"username": "liling", "password": PASSWORD}
    ).status_code == 401
    assert api["client"].post(
        "/login", json={"username": "liling", "password": "BrandNewPass9"}
    ).status_code == 200


# ==========================================================================
# 可见性：visibleMajors 搬到服务端
# ==========================================================================


def test_专业负责人只看得到本专业方案(api, lead_h, admin_h):
    new_plan(api, lead_h)
    new_plan(api, admin_h, major_id=api["other_major"].id)

    mine = api["client"].get("/plans", headers=lead_h).json()
    assert [p["major_id"] for p in mine] == [api["major"].id]

    all_plans = api["client"].get("/plans", headers=admin_h).json()
    assert len(all_plans) == 2


def test_学院管理员只看得到本学院(api, admin_h):
    new_plan(api, admin_h, major_id=api["major"].id)
    new_plan(api, admin_h, major_id=api["other_major"].id)

    eco = api["client"].get("/plans", headers=token(api, "linke")).json()
    assert [p["major_id"] for p in eco] == [api["major"].id]

    food = api["client"].get("/plans", headers=token(api, "heqing")).json()
    assert [p["major_id"] for p in food] == [api["other_major"].id]


def test_看不见的方案返回404而不是403(api, lead_h, admin_h):
    """不泄露「这个方案存在但你没权限」。"""
    other = new_plan(api, admin_h, major_id=api["other_major"].id)
    assert api["client"].get(f"/plans/{other}", headers=lead_h).status_code == 404


# ==========================================================================
# 编辑权限：canEditPlan 搬到服务端
# ==========================================================================


def test_别的专业负责人改不了我的方案(api, lead_h):
    plan_id = new_plan(api, lead_h)
    res = api["client"].put(
        f"/plans/{plan_id}/chapters",
        json={"chapters": {ch.GOAL: "被别人改了"}},
        headers=token(api, "suwan"),
    )
    assert res.status_code == 404  # 本来就看不见


def test_学院管理员不能编制方案(api, lead_h):
    plan_id = new_plan(api, lead_h)
    res = api["client"].put(
        f"/plans/{plan_id}/chapters",
        json={"chapters": {ch.GOAL: "学院管理员改的"}},
        headers=token(api, "linke"),
    )
    assert res.status_code == 403


def test_学院管理员不能新建方案(api):
    res = api["client"].post(
        "/plans",
        json={"major_id": api["major"].id, "grade_year": YEAR, "mode": "blank"},
        headers=token(api, "linke"),
    )
    assert res.status_code == 403


def test_已提交的方案谁都改不了(api, lead_h, admin_h):
    plan_id = new_plan(api, lead_h)
    api["db"].get(Plan, plan_id).status = PlanStatus.SUBMITTED
    api["db"].commit()
    for headers in (lead_h, admin_h):
        res = api["client"].put(
            f"/plans/{plan_id}/chapters", json={"chapters": {ch.GOAL: "x"}}, headers=headers
        )
        assert res.status_code == 409, headers
        assert "已提交" in res.json()["detail"]


# ==========================================================================
# 流转权限
# ==========================================================================


def test_只有教务处能退回和发布(api, lead_h):
    plan_id = new_plan(api, lead_h)
    api["db"].get(Plan, plan_id).status = PlanStatus.SUBMITTED
    api["db"].commit()
    for path, body in (("return", {"comment": "补材料"}), ("publish", None)):
        res = api["client"].post(f"/plans/{plan_id}/{path}", json=body, headers=lead_h)
        assert res.status_code == 403


def test_只有本专业负责人能提交(api, lead_h, admin_h):
    plan_id = new_plan(api, lead_h)
    assert api["client"].post(f"/plans/{plan_id}/submit", headers=admin_h).status_code == 403


def test_有拦截项不能提交(api, lead_h):
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(f"/plans/{plan_id}/submit", headers=lead_h)
    assert res.status_code == 422
    assert "拦截项" in res.json()["detail"]
    assert api["db"].get(Plan, plan_id).status == PlanStatus.DRAFT


def test_退回必须写意见(api, lead_h, admin_h):
    plan_id = new_plan(api, lead_h)
    api["db"].get(Plan, plan_id).status = PlanStatus.SUBMITTED
    api["db"].commit()
    res = api["client"].post(
        f"/plans/{plan_id}/return", json={"comment": ""}, headers=admin_h
    )
    assert res.status_code == 422


# ==========================================================================
# 进程表 CRUD
# ==========================================================================


def test_新增进程行并带排课(api, lead_h):
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/courses",
        json={
            "name": "水环境监测", "category": "专业核心", "nature": "必修",
            "credits": 4.5, "theory_hours": 36, "practice_hours": 36, "exam": "考试",
            "schedules": [{"semester": 3, "raw": "4（2-19）"}],
        },
        headers=lead_h,
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["total_hours"] == 72
    assert body["schedules"][0]["weekly_hours"] == 4
    assert body["schedules"][0]["text"] == "4（2-19）"


def test_排课可以跨多个学期(api, lead_h):
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/courses",
        json={
            "name": "大学体育", "category": "公共基础", "nature": "必修",
            "credits": 7, "theory_hours": 0, "practice_hours": 112,
            "schedules": [
                {"semester": 1, "raw": "2（5-18）"},
                {"semester": 2, "raw": "2（2-18）"},
                {"semester": 3, "raw": "2（2-17）"},
                {"semester": 4, "raw": "1（2-19）"},
            ],
        },
        headers=lead_h,
    )
    assert res.status_code == 201
    assert [s["semester"] for s in res.json()["schedules"]] == [1, 2, 3, 4]


def test_同一学期重复排课要报错(api, lead_h):
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/courses",
        json={
            "name": "重复排课", "category": "专业基础", "nature": "必修",
            "schedules": [{"semester": 1, "raw": "2（2-19）"}, {"semester": 1, "raw": "4（2-19）"}],
        },
        headers=lead_h,
    )
    assert res.status_code == 409
    assert "重复排课" in res.json()["detail"]


def test_看不懂的排课写法要报错而不是猜(api, lead_h):
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/courses",
        json={"name": "怪课", "category": "专业基础", "nature": "必修",
              "schedules": [{"semester": 1, "raw": "随堂安排"}]},
        headers=lead_h,
    )
    assert res.status_code == 409


def test_课程不能重名(api, lead_h):
    plan_id = new_plan(api, lead_h)
    body = {"name": "分析化学", "category": "专业基础", "nature": "必修"}
    assert api["client"].post(f"/plans/{plan_id}/courses", json=body, headers=lead_h).status_code == 201
    res = api["client"].post(f"/plans/{plan_id}/courses", json=body, headers=lead_h)
    assert res.status_code == 409
    assert "已经有" in res.json()["detail"]


def test_改课程描述会标记为本人填写(api, lead_h):
    """R24 据 description_source 判断，不是靠正则认套话。"""
    plan_id = new_plan(api, lead_h)
    cid = api["client"].post(
        f"/plans/{plan_id}/courses",
        json={"name": "水环境监测", "category": "专业核心", "nature": "必修"},
        headers=lead_h,
    ).json()["id"]
    assert api["db"].get(Plan, plan_id).courses[0].description_source == "template"

    res = api["client"].patch(
        f"/plans/{plan_id}/courses/{cid}",
        json={"goal": "能独立完成地表水例行监测的采样与分析。"},
        headers=lead_h,
    )
    assert res.status_code == 200
    assert res.json()["description_source"] == "authored"


def test_删除进程行(api, lead_h):
    plan_id = new_plan(api, lead_h)
    cid = api["client"].post(
        f"/plans/{plan_id}/courses",
        json={"name": "可删课", "category": "专业基础", "nature": "必修"},
        headers=lead_h,
    ).json()["id"]
    assert api["client"].delete(f"/plans/{plan_id}/courses/{cid}", headers=lead_h).status_code == 204
    assert api["client"].get(f"/plans/{plan_id}", headers=lead_h).json()["courses"] == []


# ==========================================================================
# 公共课锁定 —— 教务处答复第 2 条
# ==========================================================================


def test_从课程库引用公共课会自动锁定(api, lead_h):
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/courses/from-library",
        json={"course_id": api["english"].id},
        headers=lead_h,
    )
    assert res.status_code == 201
    body = res.json()
    assert body["locked"] is True
    assert body["credits"] == 8
    # 课程库里配了本学院第 1 学期开课
    assert body["schedules"][0]["semester"] == 1


def test_专业端改不了锁定课的学分学时(api, lead_h):
    plan_id = new_plan(api, lead_h)
    cid = api["client"].post(
        f"/plans/{plan_id}/courses/from-library",
        json={"course_id": api["english"].id},
        headers=lead_h,
    ).json()["id"]

    res = api["client"].patch(
        f"/plans/{plan_id}/courses/{cid}",
        json={"credits": 99, "theory_hours": 999, "name": "改名试试"},
        headers=lead_h,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["credits"] == 8          # 没被改
    assert body["theory_hours"] == 128   # 没被改
    assert body["name"] == "大学英语"      # 没被改


def test_锁定课可以改排课但改不了学分(api, lead_h):
    """排课是专业自己安排的，学分学时才是教务处锁的。"""
    plan_id = new_plan(api, lead_h)
    cid = api["client"].post(
        f"/plans/{plan_id}/courses/from-library",
        json={"course_id": api["english"].id},
        headers=lead_h,
    ).json()["id"]
    res = api["client"].patch(
        f"/plans/{plan_id}/courses/{cid}",
        json={"schedules": [{"semester": 1, "raw": "4（5-18）"}]},
        headers=lead_h,
    )
    assert res.status_code == 200
    assert res.json()["schedules"][0]["weekly_hours"] == 4


def test_锁定课不能删除(api, lead_h):
    plan_id = new_plan(api, lead_h)
    cid = api["client"].post(
        f"/plans/{plan_id}/courses/from-library",
        json={"course_id": api["english"].id},
        headers=lead_h,
    ).json()["id"]
    res = api["client"].delete(f"/plans/{plan_id}/courses/{cid}", headers=lead_h)
    assert res.status_code == 403
    assert "不能删除" in res.json()["detail"]


# ==========================================================================
# 配套材料
# ==========================================================================


def test_空文件不能当作材料(api, lead_h):
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/files?kind=编制说明",
        files={"file": ("空的.docx", b"", "application/octet-stream")},
        headers=lead_h,
    )
    assert res.status_code == 422


def test_上传材料后文件真的落盘(api, lead_h, tmp_path, monkeypatch):
    from app import storage
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "up")
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/files?kind=编制说明",
        files={"file": ("编制说明.docx", b"x" * 2048, "application/octet-stream")},
        headers=lead_h,
    )
    assert res.status_code == 201
    assert res.json()["size_bytes"] == 2048
    from app.models import PlanFile
    row = api["db"].query(PlanFile).filter(PlanFile.plan_id == plan_id).one()
    from pathlib import Path
    assert Path(row.storage_path).read_bytes() == b"x" * 2048


def test_文件名里的路径分隔符被清掉(api, lead_h, tmp_path, monkeypatch):
    """防止 ../../ 这种写到别处去。"""
    from app import storage
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "up")
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/files?kind=调研报告",
        files={"file": ("../../etc/passwd.docx", b"data", "text/plain")},
        headers=lead_h,
    )
    assert res.status_code == 201
    from app.models import PlanFile
    row = api["db"].query(PlanFile).filter(PlanFile.plan_id == plan_id).one()
    assert ".." not in row.storage_path


def test_只收指定格式的材料(api, lead_h, tmp_path, monkeypatch):
    """不做白名单的话，传上来的 .html 配上下载接口就是存储型 XSS。"""
    from app import storage
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "up")
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/files?kind=调研报告",
        files={"file": ("报告.html", b"<script>alert(1)</script>", "text/html")},
        headers=lead_h,
    )
    assert res.status_code == 422
    assert ".html" in res.json()["detail"]


def test_超大文件被拒(api, lead_h, tmp_path, monkeypatch):
    """后端被直连时没有 nginx 挡着，必须自己限。"""
    from app import storage
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "up")
    monkeypatch.setattr(storage, "MAX_UPLOAD_BYTES", 1024)
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/files?kind=调研报告",
        files={"file": ("大.docx", b"x" * 5000, "application/octet-stream")},
        headers=lead_h,
    )
    assert res.status_code == 413


def test_材料能下载回来(api, lead_h, admin_h, tmp_path, monkeypatch):
    """教务处审方案要能打开材料看，不然「已上传」只是个勾。"""
    from app import storage
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "up")
    plan_id = new_plan(api, lead_h)
    up = api["client"].post(
        f"/plans/{plan_id}/files?kind=调研报告",
        files={"file": ("调研报告.docx", b"real-bytes", "application/octet-stream")},
        headers=lead_h,
    )
    file_id = up.json()["id"]

    # 教务处（不是上传者）也能下
    res = api["client"].get(f"/plans/{plan_id}/files/{file_id}", headers=admin_h)
    assert res.status_code == 200
    assert res.content == b"real-bytes"
    # 一律按附件下发，不让浏览器就地渲染
    assert res.headers["content-type"] == "application/octet-stream"
    assert "attachment" in res.headers["content-disposition"]


# ==========================================================================
# 复制与变更
# ==========================================================================


def test_从上一年复制不带材料(api, lead_h, admin_h, tmp_path, monkeypatch):
    """复制过来的材料是假的齐全，必须重新上传。"""
    from app import storage
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "up")
    old = new_plan(api, lead_h, year="2025")
    api["client"].post(
        f"/plans/{old}/files?kind=编制说明",
        files={"file": ("说明.docx", b"y" * 100, "application/octet-stream")},
        headers=lead_h,
    )
    res = api["client"].post(
        "/plans",
        json={"major_id": api["major"].id, "grade_year": "2026", "mode": "copy"},
        headers=lead_h,
    )
    assert res.status_code == 201
    detail = api["client"].get(f"/plans/{res.json()['id']}", headers=lead_h).json()
    assert detail["files"] == []


def test_同专业同年级不能重复建方案(api, lead_h):
    new_plan(api, lead_h)
    res = api["client"].post(
        "/plans",
        json={"major_id": api["major"].id, "grade_year": YEAR, "mode": "blank"},
        headers=lead_h,
    )
    assert res.status_code == 409


def test_只有已发布方案能发起变更(api, lead_h):
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/change", json={"reason": "课程调整"}, headers=lead_h
    )
    assert res.status_code == 409


# ==========================================================================
# 汇总与核查
# ==========================================================================


def test_方案详情带汇总数字(api, lead_h):
    plan_id = new_plan(api, lead_h)
    api["client"].post(
        f"/plans/{plan_id}/courses",
        json={"name": "限选课", "category": "专业拓展", "nature": "限选",
              "credits": 2, "theory_hours": 32, "practice_hours": 0},
        headers=lead_h,
    )
    api["client"].post(
        f"/plans/{plan_id}/courses",
        json={"name": "必修课", "category": "专业基础", "nature": "必修",
              "credits": 2, "theory_hours": 0, "practice_hours": 32},
        headers=lead_h,
    )
    s = api["client"].get(f"/plans/{plan_id}", headers=lead_h).json()["summary"]
    assert s["total_hours"] == 64
    assert s["practice_ratio"] == 0.5
    assert s["elective_ratio"] == 0.5  # 限选计入选修


def test_核查接口返回可提交状态(api, lead_h):
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(f"/plans/{plan_id}/check", headers=lead_h).json()
    assert res["can_submit"] is False
    assert res["blocking"] > 0
    assert {i["code"] for i in res["issues"]}


def test_符号图例来自学校约定(api, lead_h):
    marks = {m["mark"]: m["meaning"] for m in api["client"].get("/marks").json()}
    assert marks["※"] == "网络课程"
    assert marks["△"] == "集中辅教或课外实践活动"


def test_规则配置仅教务处可见(api, lead_h, admin_h):
    assert api["client"].get(f"/rules/{YEAR}", headers=lead_h).status_code == 403
    assert api["client"].get(f"/rules/{YEAR}", headers=admin_h).status_code == 200


# ==========================================================================
# 材料的磁盘生命周期
# ==========================================================================


def test_替换材料会删掉旧文件(api, lead_h, tmp_path, monkeypatch):
    """每次上传都是新的随机文件名，不删旧的，UPLOAD_ROOT 只会一直涨。"""
    from app import storage
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "up")
    plan_id = new_plan(api, lead_h)

    def upload(content: bytes):
        return api["client"].post(
            f"/plans/{plan_id}/files?kind=编制说明",
            files={"file": ("说明.docx", content, "application/octet-stream")},
            headers=lead_h,
        )

    upload(b"first-version")
    from app.models import PlanFile
    old_path = Path(
        api["db"].query(PlanFile).filter(PlanFile.plan_id == plan_id).one().storage_path
    )
    assert old_path.is_file()

    upload(b"second-version")
    api["db"].expire_all()
    rows = api["db"].query(PlanFile).filter(PlanFile.plan_id == plan_id).all()
    assert len(rows) == 1
    assert not old_path.exists(), "旧文件还在磁盘上"
    assert Path(rows[0].storage_path).read_bytes() == b"second-version"


def test_删除材料会删掉磁盘文件(api, lead_h, tmp_path, monkeypatch):
    from app import storage
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "up")
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/files?kind=编制说明",
        files={"file": ("说明.docx", b"data", "application/octet-stream")},
        headers=lead_h,
    )
    file_id = res.json()["id"]
    from app.models import PlanFile
    path = Path(api["db"].get(PlanFile, file_id).storage_path)
    assert path.is_file()

    assert api["client"].delete(
        f"/plans/{plan_id}/files/{file_id}", headers=lead_h
    ).status_code == 204
    assert not path.exists()


def test_越界的存储路径读不出来(api, lead_h, tmp_path, monkeypatch):
    """库被改脏或以后多一条写入路径时，不该变成任意文件读取。"""
    from app import storage
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "up")
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/files?kind=编制说明",
        files={"file": ("说明.docx", b"data", "application/octet-stream")},
        headers=lead_h,
    )
    file_id = res.json()["id"]

    outside = tmp_path / "secret.txt"
    outside.write_text("不该被读到")
    from app.models import PlanFile
    api["db"].get(PlanFile, file_id).storage_path = str(outside)
    api["db"].commit()

    got = api["client"].get(f"/plans/{plan_id}/files/{file_id}", headers=lead_h)
    assert got.status_code == 500
    assert b"\xe4\xb8\x8d\xe8\xaf\xa5\xe8\xa2\xab\xe8\xaf\xbb\xe5\x88\xb0" not in got.content


# ==========================================================================
# 批量导出里的配套材料
# ==========================================================================


def test_批量导出带上配套材料(api, lead_h, admin_h, tmp_path, monkeypatch):
    """方案 Word 和材料分开导的话，教务处归档后对不上哪份材料属于哪个专业。"""
    import io
    import zipfile

    from app import storage
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "up")

    plan_id = new_plan(api, lead_h)
    api["client"].post(
        f"/plans/{plan_id}/files?kind=调研报告",
        files={"file": ("调研.docx", b"diaoyan", "application/octet-stream")},
        headers=lead_h,
    )
    api["client"].post(
        f"/plans/{plan_id}/files?kind=课程标准&course_name=水环境监测",
        files={"file": ("标准.docx", b"biaozhun", "application/octet-stream")},
        headers=lead_h,
    )

    res = api["client"].get("/plans/export/batch?status=all", headers=admin_h)
    assert res.status_code == 200
    bundle = zipfile.ZipFile(io.BytesIO(res.content))
    names = bundle.namelist()

    materials = [n for n in names if "配套材料" in n]
    assert len(materials) == 2, names
    assert any("调研报告" in n for n in materials)
    assert any("课程标准" in n and "水环境监测" in n for n in materials)
    assert bundle.read(next(n for n in materials if "调研报告" in n)) == b"diaoyan"


def test_材料文件丢了只记清单不中断导出(api, lead_h, admin_h, tmp_path, monkeypatch):
    import io
    import zipfile

    from app import storage
    from app.models import PlanFile
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "up")

    plan_id = new_plan(api, lead_h)
    up = api["client"].post(
        f"/plans/{plan_id}/files?kind=调研报告",
        files={"file": ("调研.docx", b"x", "application/octet-stream")},
        headers=lead_h,
    )
    # 模拟运维把文件删了，库记录还在
    from pathlib import Path
    Path(api["db"].get(PlanFile, up.json()["id"]).storage_path).unlink()

    res = api["client"].get("/plans/export/batch?status=all", headers=admin_h)
    assert res.status_code == 200
    bundle = zipfile.ZipFile(io.BytesIO(res.content))
    assert "材料缺失清单.txt" in bundle.namelist()
    assert "调研报告" in bundle.read("材料缺失清单.txt").decode()


# ==========================================================================
# 安全：登录与会话
# ==========================================================================


def test_用户不存在时也要跑一次bcrypt(api):
    """只统一错误文案不够——耗时差一样能枚举用户名。

    `user is None or verify_password(...)` 会短路掉 bcrypt，实测存在与
    不存在差了 290ms vs 3ms，隔着网络都看得出来。
    """
    import statistics
    import time

    def elapsed(username: str) -> float:
        start = time.perf_counter()
        api["client"].post(
            "/login", json={"username": username, "password": "definitely-wrong"}
        )
        return time.perf_counter() - start

    ratelimit_off(api)
    elapsed("zhouning")  # 预热
    exists = statistics.median(elapsed("zhouning") for _ in range(5))
    missing = statistics.median(elapsed("meiyouzhegeren") for _ in range(5))

    # 测试环境 BCRYPT_ROUNDS=4，绝对耗时很小，所以比的是量级而不是毫秒数
    assert missing > exists * 0.3, (
        f"用户不存在时明显更快（{missing * 1000:.1f}ms vs {exists * 1000:.1f}ms），"
        "说明 bcrypt 被短路了"
    )


def ratelimit_off(api):
    """清掉限流计数，免得前面的用例把后面的锁了。"""
    from app import ratelimit

    ratelimit.clear_all()


def test_连续失败会被限流(api, monkeypatch):
    from app import ratelimit

    ratelimit.clear_all()
    monkeypatch.setattr(ratelimit, "MAX_FAILURES", 3)

    for _ in range(3):
        res = api["client"].post(
            "/login", json={"username": "zhouning", "password": "wrong"}
        )
        assert res.status_code == 401

    # 第 4 次应当被挡下，而且就算密码对了也进不去
    blocked = api["client"].post(
        "/login", json={"username": "zhouning", "password": "wrong"}
    )
    assert blocked.status_code == 429
    right = api["client"].post(
        "/login", json={"username": "zhouning", "password": PASSWORD}
    )
    assert right.status_code == 429, "锁定期内密码正确也不该放行"
    ratelimit.clear_all()


def test_改密码后旧token立刻失效(api):
    """改密码的动机常常是「怀疑密码泄露」，旧会话还活着等于没改。"""
    from app import ratelimit

    ratelimit.clear_all()
    login = api["client"].post(
        "/login", json={"username": "liling", "password": PASSWORD}
    ).json()
    old = {"Authorization": f"Bearer {login['token']}"}

    assert api["client"].get("/me", headers=old).status_code == 200

    changed = api["client"].post(
        "/me/password",
        json={"old_password": PASSWORD, "new_password": "BrandNew@2026"},
        headers=old,
    )
    assert changed.status_code == 200

    stale = api["client"].get("/me", headers=old)
    assert stale.status_code == 401, "旧 token 改完密码还能用"
    assert "失效" in stale.json()["detail"]

    # 新密码能登，拿到的新 token 可用
    again = api["client"].post(
        "/login", json={"username": "liling", "password": "BrandNew@2026"}
    ).json()
    assert api["client"].get(
        "/me", headers={"Authorization": f"Bearer {again['token']}"}
    ).status_code == 200
    ratelimit.clear_all()


def test_新建账号的初始密码不可预测(api, admin_h):
    """早先是 Rencai@{用户名前6位}——知道用户名就等于知道密码。"""
    seen = set()
    for i in range(3):
        res = api["client"].post(
            "/base/users",
            json={"username": f"laoshi{i}", "name": f"老师{i}", "role": "admin"},
            headers=admin_h,
        )
        assert res.status_code == 201, res.text
        pwd = res.json()["initial_password"]
        assert f"laoshi{i}" not in pwd
        assert "Rencai" not in pwd
        assert len(pwd) >= 12
        seen.add(pwd)
    assert len(seen) == 3, "同一批生成的密码重复了"


def test_导入预览也限大小(api, lead_h, monkeypatch):
    """上传那边做了分块限流，预览这边漏了——几个并发就能把内存撑爆。"""
    from app import storage

    monkeypatch.setattr(storage, "MAX_UPLOAD_BYTES", 2048)
    plan_id = new_plan(api, lead_h)
    res = api["client"].post(
        f"/plans/{plan_id}/import/preview",
        files={"file": ("大方案.docx", b"x" * 10_000, "application/octet-stream")},
        headers=lead_h,
    )
    assert res.status_code == 413


def test_方案克隆与衍生(api, lead_h):
    """P0: 支持将已有方案克隆为新学年衍生版本。"""
    plan_id = new_plan(api, lead_h, year="2025")

    # 尝试克隆到同一年份，应当拒绝 (409 Conflict)
    dup_res = api["client"].post(
        f"/plans/{plan_id}/clone",
        json={"target_grade_year": "2025"},
        headers=lead_h,
    )
    assert dup_res.status_code in (400, 409)

    # 正常克隆到2026年
    clone_res = api["client"].post(
        f"/plans/{plan_id}/clone",
        json={"target_grade_year": "2026"},
        headers=lead_h,
    )
    assert clone_res.status_code == 201
    cloned_data = clone_res.json()
    assert cloned_data["grade_year"] == "2026"
    assert cloned_data["status"] == "draft"
    assert cloned_data["major_id"] == api["major"].id


def test_下载导入教学进程表模板(api, lead_h):
    """P0: 下载标准教学进程导入 CSV 模板。"""
    res = api["client"].get("/plans/templates/import-schedule", headers=lead_h)
    assert res.status_code == 200
    assert "text/csv" in res.headers.get("content-type", "")
    assert "课程名称" in res.text
    assert "课程类别" in res.text


def test_方案差异对比Diff(api, lead_h):
    """P1: 方案版本对比（Diff）。"""
    plan_1 = new_plan(api, lead_h, year="2025")
    plan_2 = new_plan(api, lead_h, year="2026")

    # 在 plan_2 中添加一门自定义课程
    add_res = api["client"].post(
        f"/plans/{plan_2}/courses",
        json={
            "name": "Python数据分析",
            "category": "专业核心",
            "nature": "必修",
            "credits": 4.0,
            "theory_hours": 32,
            "practice_hours": 32,
            "exam": "考试",
        },
        headers=lead_h,
    )
    assert add_res.status_code == 201

    diff_res = api["client"].get(f"/plans/{plan_1}/diff/{plan_2}", headers=lead_h)
    assert diff_res.status_code == 200
    diff_data = diff_res.json()
    assert "summary_diff" in diff_data
    assert "courses_diff" in diff_data
    # 应当检测到 plan_2 新增了 Python数据分析
    added_names = [c["name"] for c in diff_data["courses_diff"]["added"]]
    assert "Python数据分析" in added_names


def test_合规检查包含修复建议(api, lead_h):
    """P1: 规则校验返回建议字段 (suggestion)。"""
    plan_id = new_plan(api, lead_h)
    check_res = api["client"].post(f"/plans/{plan_id}/check", headers=lead_h)
    assert check_res.status_code == 200
    data = check_res.json()
    assert "issues" in data
    # 检查返回的 issues 中是否有非空的 suggestion
    has_suggestion = any(bool(issue.get("suggestion")) for issue in data["issues"])
    assert has_suggestion, "应包含修复建议"


def test_操作审计日志记录与查询(api, lead_h, admin_h, monkeypatch):
    """P2: 操作审计日志（新建、提交、退回、发布等全生命周期记录）。"""
    monkeypatch.setattr("app.services.plans.blocking", lambda _: [])
    plan_id = new_plan(api, lead_h)

    # 查初始创建日志
    logs_res = api["client"].get(f"/plans/{plan_id}/logs", headers=lead_h)
    assert logs_res.status_code == 200
    logs = logs_res.json()
    assert len(logs) >= 1
    assert logs[0]["action"] == "新建方案"
    assert "新建" in logs[0]["detail"] or "创建" in logs[0]["detail"]
    assert logs[0]["user_name"] == "李灵"

    # 提交审核
    sub_res = api["client"].post(f"/plans/{plan_id}/submit", headers=lead_h)
    assert sub_res.status_code == 200

    # 审核退回
    ret_res = api["client"].post(
        f"/plans/{plan_id}/return",
        json={"comment": "学分分配不合理"},
        headers=admin_h,
    )
    assert ret_res.status_code == 200

    # 重新提交并发布
    api["client"].post(f"/plans/{plan_id}/submit", headers=lead_h)
    pub_res = api["client"].post(f"/plans/{plan_id}/publish", headers=admin_h)
    assert pub_res.status_code == 200

    # 获取全量日志
    full_logs_res = api["client"].get(f"/plans/{plan_id}/logs", headers=lead_h)
    assert full_logs_res.status_code == 200
    all_logs = full_logs_res.json()
    actions = [l["action"] for l in all_logs]
    assert "正式发布" in actions
    assert "审核退回" in actions
    assert "提交审核" in actions
    assert "新建方案" in actions
    # 验证退回日志包含原因
    return_log = next(l for l in all_logs if l["action"] == "审核退回")
    assert "学分分配不合理" in return_log["detail"]


def test_批量审批流转_发布与退回(api, lead_h, admin_h, monkeypatch):
    """P2: 批量审批流转（批量发布、批量退回）。"""
    monkeypatch.setattr("app.services.plans.blocking", lambda _: [])
    # 创建2个方案并提交
    p1 = new_plan(api, lead_h, year="2025")
    p2 = new_plan(api, lead_h, year="2026")
    api["client"].post(f"/plans/{p1}/submit", headers=lead_h)
    api["client"].post(f"/plans/{p2}/submit", headers=lead_h)

    # 专业负责人无权进行批量审批操作
    major_batch = api["client"].post(
        "/plans/batch-action",
        json={"plan_ids": [p1, p2], "action": "publish"},
        headers=lead_h,
    )
    assert major_batch.status_code == 403

    # 教务处管理员批量发布
    admin_batch = api["client"].post(
        "/plans/batch-action",
        json={"plan_ids": [p1, p2], "action": "publish"},
        headers=admin_h,
    )
    assert admin_batch.status_code == 200
    res_data = admin_batch.json()
    assert res_data["success_count"] == 2
    assert res_data["failed_count"] == 0

    # 验证状态变更为已发布
    assert api["client"].get(f"/plans/{p1}", headers=lead_h).json()["status"] == "published"
    assert api["client"].get(f"/plans/{p2}", headers=lead_h).json()["status"] == "published"

    # 再创建两个提交状态的方案进行批量退回
    p3 = new_plan(api, lead_h, year="2027")
    p4 = new_plan(api, lead_h, year="2028")
    api["client"].post(f"/plans/{p3}/submit", headers=lead_h)
    api["client"].post(f"/plans/{p4}/submit", headers=lead_h)

    batch_return = api["client"].post(
        "/plans/batch-action",
        json={"plan_ids": [p3, p4], "action": "return", "comment": "批量退回整改"},
        headers=admin_h,
    )
    assert batch_return.status_code == 200
    ret_data = batch_return.json()
    assert ret_data["success_count"] == 2

    p3_data = api["client"].get(f"/plans/{p3}", headers=lead_h).json()
    assert p3_data["status"] == "returned"
    assert p3_data["return_comment"] == "批量退回整改"


def test_obe支撑矩阵智能诊断(api, lead_h):
    """验证 OBE 支撑矩阵智能诊断与双向映射。"""
    pid = new_plan(api, lead_h, year="2026")

    # 录入能力链
    abilities = [
        {
            "post": "水环境监测员",
            "task": "水质采样与分析",
            "quality": "具备良好的生态环境保护意识",
            "knowledge": "掌握水质常规监测指标分析原理",
            "ability": "能够熟练操作分光光度计测定化学需氧量",
            "spec": "分析能力",
            "course_names": ["大学英语", "水质理化检验技术"],
        },
        {
            "post": "大气监测员",
            "task": "废气监测",
            "quality": "严谨求实",
            "knowledge": "废气监测标准",
            "ability": "烟气采样操作规范",
            "spec": "操作能力",
            "course_names": [],  # 故意留空作为悬空断链指标
        },
    ]
    save_res = api["client"].put(f"/plans/{pid}/abilities", json=abilities, headers=lead_h)
    assert save_res.status_code == 200

    # 诊断接口
    diag_res = api["client"].get(f"/plans/{pid}/obe-matrix", headers=lead_h)
    assert diag_res.status_code == 200
    data = diag_res.json()
    assert data["total_indicators"] == 2
    assert data["covered_indicators"] == 1
    assert data["coverage_rate"] == 0.5
    # 验证检测到了悬空断链指标和问题项
    assert any(iss["level"] == "error" for iss in data["issues"])
    assert any("能够熟练操作分光光度计" in item["indicator_name"] for item in data["indicators"])


def test_ai辅助编制(api, lead_h):
    """验证 AI 辅助编制与推演接口（内建智能领域回退引擎）。"""
    pid = new_plan(api, lead_h, year="2026")
    res = api["client"].post(
        f"/plans/{pid}/ai-assist",
        json={"field": "goal", "prompt_extra": "突出新质生产力与数字化智能化赋能"},
        headers=lead_h,
    )
    assert res.status_code == 200
    data = res.json()
    assert data["field"] == "goal"
    assert len(data["content"]) > 30

    res2 = api["client"].post(
        f"/plans/{pid}/ai-assist",
        json={"field": "spec_ability"},
        headers=lead_h,
    )
    assert res2.status_code == 200
    assert len(res2.json()["content"]) > 30


def test_专家在线论证与协同批注crud(api, lead_h, admin_h):
    """验证专家评审与协同批注的创建、列表、状态切换与删除。"""
    pid = new_plan(api, lead_h, year="2026")

    # 专业负责人提交批注
    create_res = api["client"].post(
        f"/plans/{pid}/annotations",
        json={
            "section": "第三章 培养目标",
            "quote": "培养德智体美劳全面发展的高素质技术技能人才",
            "content": "建议结合区域经济支柱产业特色，补充环保监测数字化方向的表述。",
        },
        headers=lead_h,
    )
    assert create_res.status_code == 201
    ann = create_res.json()
    ann_id = ann["id"]
    assert ann["status"] == "open"
    assert ann["user_name"] == "李灵"
    assert ann["section"] == "第三章 培养目标"

    # 管理员查看批注列表
    list_res = api["client"].get(f"/plans/{pid}/annotations", headers=admin_h)
    assert list_res.status_code == 200
    items = list_res.json()
    assert len(items) == 1
    assert items[0]["id"] == ann_id

    # 管理员标记为已解决
    resolve_res = api["client"].patch(
        f"/plans/{pid}/annotations/{ann_id}",
        json={"status": "resolved"},
        headers=admin_h,
    )
    assert resolve_res.status_code == 200
    assert resolve_res.json()["status"] == "resolved"
    assert resolve_res.json()["resolved_by"] == "周宁"

    # 删除批注
    del_res = api["client"].delete(f"/plans/{pid}/annotations/{ann_id}", headers=admin_h)
    assert del_res.status_code == 200

    # 验证已删除
    empty_list = api["client"].get(f"/plans/{pid}/annotations", headers=admin_h).json()
    assert len(empty_list) == 0


def test_教务排课系统接口导出(api, lead_h):
    """验证教务排课系统专用标准 CSV 导出格式与 UTF-8 BOM。"""
    pid = new_plan(api, lead_h, year="2026")
    add_c = api["client"].post(
        f"/plans/{pid}/courses/from-library",
        json={"course_id": api["english"].id},
        headers=lead_h,
    )
    assert add_c.status_code == 201

    res = api["client"].get(f"/plans/{pid}/export/jw", headers=lead_h)
    assert res.status_code == 200
    assert "text/csv" in res.headers["content-type"]
    assert "attachment" in res.headers["content-disposition"]
    content = res.content.decode("utf-8-sig")
    assert "专业代码,专业名称,年级,课程代码,课程名称" in content
    assert "PUB-05,大学英语" in content


def test_对象存储抽象接口(tmp_path, monkeypatch):
    """验证对象存储 LocalStorage 正常工作与通用抽象。"""
    from app.storage import LocalStorage, S3CompatibleStorage, get_storage

    store = LocalStorage()
    test_data = b"hello obe and jw test content"
    path = store.save(1, "test.txt", test_data)
    assert store.get(path) == test_data
    store.delete(path)

    # 验证 S3CompatibleStorage 实例创建与配置
    monkeypatch.setenv("S3_BUCKET_NAME", "my-test-bucket")
    s3_store = S3CompatibleStorage()
    assert s3_store.bucket == "my-test-bucket"

    # 验证 get_storage 工厂默认返回 LocalStorage
    monkeypatch.delenv("STORAGE_BACKEND", raising=False)
    assert isinstance(get_storage(), LocalStorage)



