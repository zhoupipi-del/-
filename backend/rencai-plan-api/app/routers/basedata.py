"""基础数据维护（教务处页面）。

学院、专业群、专业、账号、课程库、证书库、校名文号。

权限按落地方案第二节：
- 教务处管理员：全部
- 二级学院管理员：只能维护本学院专业群的群课
- 专业负责人：只读
"""

from __future__ import annotations

import secrets

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import permissions as perm
from ..deps import CurrentUser, Db, RequireAdmin
from ..enums import Category, Nature, Role
from ..schemas import CourseAuditOut
from ..models import (
    Certificate,
    College,
    Course,
    Major,
    MajorGroup,
    Plan,
    PlanCourse,
    User,
)
from ..security import hash_password

router = APIRouter(prefix="/base", tags=["基础数据"])


def _conflict(exc: IntegrityError, what: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, f"{what}重复或违反约束")


def _in_use(db: Session, course_id: int) -> int:
    return db.scalar(
        select(Course.id).select_from(PlanCourse).where(PlanCourse.course_id == course_id).limit(1)
    ) or db.query(PlanCourse).filter(PlanCourse.course_id == course_id).count()


# --------------------------------------------------------------------------
# 学院 / 专业群 / 专业
# --------------------------------------------------------------------------


class CollegeIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    code: str = ""


class GroupIn(BaseModel):
    college_id: int
    name: str = Field(min_length=1, max_length=100)
    code: str = ""


class MajorIn(BaseModel):
    group_id: int
    name: str = Field(min_length=1, max_length=100)
    code: str = ""
    lead_user_id: int | None = None


@router.get("/colleges", summary="学院列表（含专业群与专业）")
def list_colleges(db: Db, user: CurrentUser) -> list[dict[str, Any]]:
    colleges = db.scalars(select(College).order_by(College.id)).all()
    visible = perm.visible_major_ids(db, user)
    out = []
    for college in colleges:
        groups = []
        for group in college.groups:
            majors = [
                {
                    "id": m.id, "name": m.name, "code": m.code,
                    "lead_user_id": m.lead_user_id,
                    "lead_name": db.get(User, m.lead_user_id).name if m.lead_user_id else None,
                }
                for m in group.majors
                if visible is None or m.id in visible
            ]
            if majors or visible is None:
                groups.append(
                    {"id": group.id, "name": group.name, "code": group.code, "majors": majors}
                )
        if groups or visible is None:
            out.append({"id": college.id, "name": college.name, "code": college.code, "groups": groups})
    return out


@router.post("/colleges", status_code=201, summary="新增学院")
def create_college(payload: CollegeIn, db: Db, _: RequireAdmin) -> dict[str, Any]:
    college = College(name=payload.name.strip(), code=payload.code.strip())
    db.add(college)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _conflict(exc, "学院名称") from exc
    return {"id": college.id, "name": college.name, "code": college.code}


@router.patch("/colleges/{college_id}", summary="改学院")
def patch_college(
    college_id: int, payload: CollegeIn, db: Db, _: RequireAdmin
) -> dict[str, Any]:
    college = db.get(College, college_id)
    if college is None:
        raise HTTPException(404, "学院不存在")
    college.name = payload.name.strip()
    college.code = payload.code.strip()
    db.commit()
    return {"id": college.id, "name": college.name, "code": college.code}


@router.delete("/colleges/{college_id}", status_code=204, summary="删学院")
def delete_college(college_id: int, db: Db, _: RequireAdmin) -> None:
    college = db.get(College, college_id)
    if college is None:
        raise HTTPException(404, "学院不存在")
    if college.groups:
        raise HTTPException(409, "学院下面还有专业群，先把它们移走或删掉")
    db.delete(college)
    db.commit()


def _must_exist(db, model, pk, label: str):
    """外键落库前先确认目标在。

    打开 SQLite 外键 pragma 之后，指向不存在行的写入会抛 IntegrityError，
    冒到接口层就是 500。这里提前查一下，给的是 422「学院不存在」这种
    能看懂的话——pragma 负责数据不烂，这个负责话能听懂。
    """
    if pk is None:
        return None
    row = db.get(model, pk)
    if row is None:
        raise HTTPException(422, f"{label}不存在")
    return row


@router.post("/groups", status_code=201, summary="新增专业群")
def create_group(payload: GroupIn, db: Db, _: RequireAdmin) -> dict[str, Any]:
    if db.get(College, payload.college_id) is None:
        raise HTTPException(422, "学院不存在")
    group = MajorGroup(
        college_id=payload.college_id, name=payload.name.strip(), code=payload.code.strip()
    )
    db.add(group)
    db.commit()
    return {"id": group.id, "college_id": group.college_id, "name": group.name, "code": group.code}


@router.patch("/groups/{group_id}", summary="改专业群")
def patch_group(group_id: int, payload: GroupIn, db: Db, _: RequireAdmin) -> dict[str, Any]:
    group = db.get(MajorGroup, group_id)
    if group is None:
        raise HTTPException(404, "专业群不存在")
    _must_exist(db, College, payload.college_id, "学院")
    group.college_id = payload.college_id
    group.name = payload.name.strip()
    group.code = payload.code.strip()
    db.commit()
    return {"id": group.id, "college_id": group.college_id, "name": group.name, "code": group.code}


@router.delete("/groups/{group_id}", status_code=204, summary="删专业群")
def delete_group(group_id: int, db: Db, _: RequireAdmin) -> None:
    group = db.get(MajorGroup, group_id)
    if group is None:
        raise HTTPException(404, "专业群不存在")
    if group.majors:
        raise HTTPException(409, "专业群下面还有专业")
    db.delete(group)
    db.commit()


@router.post("/majors", status_code=201, summary="新增专业")
def create_major(payload: MajorIn, db: Db, _: RequireAdmin) -> dict[str, Any]:
    if db.get(MajorGroup, payload.group_id) is None:
        raise HTTPException(422, "专业群不存在")
    _must_exist(db, User, payload.lead_user_id, "负责人账号")
    major = Major(
        group_id=payload.group_id, name=payload.name.strip(),
        code=payload.code.strip(), lead_user_id=payload.lead_user_id,
    )
    db.add(major)
    db.commit()
    return {"id": major.id, "name": major.name, "code": major.code}


@router.patch("/majors/{major_id}", summary="改专业（含换负责人）")
def patch_major(major_id: int, payload: MajorIn, db: Db, _: RequireAdmin) -> dict[str, Any]:
    major = db.get(Major, major_id)
    if major is None:
        raise HTTPException(404, "专业不存在")
    _must_exist(db, MajorGroup, payload.group_id, "专业群")
    major.group_id = payload.group_id
    major.name = payload.name.strip()
    major.code = payload.code.strip()
    major.lead_user_id = payload.lead_user_id
    if payload.lead_user_id:
        lead = db.get(User, payload.lead_user_id)
        if lead is None:
            raise HTTPException(422, "负责人账号不存在")
        # 负责人自动归到这个专业，否则他看不到自己的方案
        lead.major_id = major.id
        lead.college_id = major.group.college_id
    db.commit()
    return {"id": major.id, "name": major.name, "code": major.code,
            "lead_user_id": major.lead_user_id}


@router.delete("/majors/{major_id}", status_code=204, summary="删专业")
def delete_major(major_id: int, db: Db, _: RequireAdmin) -> None:
    major = db.get(Major, major_id)
    if major is None:
        raise HTTPException(404, "专业不存在")
    if db.scalar(select(Plan.id).where(Plan.major_id == major_id).limit(1)):
        raise HTTPException(409, "这个专业已经有方案了，不能删")
    db.delete(major)
    db.commit()


# --------------------------------------------------------------------------
# 账号
# --------------------------------------------------------------------------


class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    name: str = Field(min_length=1, max_length=64)
    role: Role
    password: str | None = Field(default=None, min_length=8)
    college_id: int | None = None
    major_id: int | None = None

    @field_validator("username")
    @classmethod
    def _clean(cls, value: str) -> str:
        return value.strip().lower()


class UserPatch(BaseModel):
    name: str | None = None
    role: Role | None = None
    college_id: int | None = None
    major_id: int | None = None
    active: bool | None = None
    #: 教务处重置密码
    password: str | None = Field(default=None, min_length=8)


def _user_out(db: Session, user: User) -> dict[str, Any]:
    major = db.get(Major, user.major_id) if user.major_id else None
    college = db.get(College, user.college_id) if user.college_id else None
    return {
        "id": user.id, "username": user.username, "name": user.name,
        "role": user.role.value, "active": user.active,
        "college_id": user.college_id, "college_name": college.name if college else None,
        "major_id": user.major_id, "major_name": major.name if major else None,
    }


@router.get("/users", summary="账号列表")
def list_users(
    db: Db, _: RequireAdmin, role: Role | None = None, keyword: str = ""
) -> list[dict[str, Any]]:
    stmt = select(User).order_by(User.id)
    if role is not None:
        stmt = stmt.where(User.role == role)
    rows = db.scalars(stmt).all()
    if keyword.strip():
        needle = keyword.strip().lower()
        rows = [u for u in rows if needle in u.name.lower() or needle in u.username]
    return [_user_out(db, u) for u in rows]


@router.post("/users", status_code=201, summary="新建账号")
def create_user(payload: UserIn, db: Db, _: RequireAdmin) -> dict[str, Any]:
    if db.scalar(select(User.id).where(User.username == payload.username)):
        raise HTTPException(409, f"用户名「{payload.username}」已存在")
    if payload.role == Role.MAJOR and payload.major_id is None:
        raise HTTPException(422, "专业负责人必须指定所属专业")
    if payload.role == Role.COLLEGE and payload.college_id is None:
        raise HTTPException(422, "学院管理员必须指定所属学院")
    _must_exist(db, College, payload.college_id, "学院")
    _must_exist(db, Major, payload.major_id, "专业")

    # 只生成一次。以前这里调了两次 _default_password——当时它是
    # f"Rencai@{用户名}" 这种确定性函数，两次结果一样所以没出错；
    # 改成随机串之后，存进去的和返回给教务处的就不是同一个了。
    initial = payload.password or _default_password(payload.username)
    user = User(
        username=payload.username, name=payload.name.strip(), role=payload.role,
        password_hash=hash_password(initial),
        college_id=payload.college_id, major_id=payload.major_id,
    )
    db.add(user)
    db.commit()
    out = _user_out(db, user)
    if payload.password is None:
        out["initial_password"] = initial
    return out


def _default_password(username: str) -> str:
    """没给密码时随机生成一个，让教务处转告本人后立即改。

    早先是 `Rencai@{用户名前6位}`——知道用户名就等于知道密码，而用户名
    本来就是半公开的。新建的账号在本人改密码前一直是这个密码，等于全校
    账号默认可登。改成随机串，只在创建那一次返回给教务处。
    """
    del username  # 故意不用：密码不能从用户名推出来
    return secrets.token_urlsafe(9)


@router.patch("/users/{user_id}", summary="改账号 / 停用 / 重置密码")
def patch_user(
    user_id: int, payload: UserPatch, db: Db, actor: RequireAdmin
) -> dict[str, Any]:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "账号不存在")
    if user.id == actor.id and payload.active is False:
        raise HTTPException(409, "不能停用自己")

    data = payload.model_dump(exclude_unset=True)
    password = data.pop("password", None)
    _must_exist(db, College, data.get("college_id"), "学院")
    _must_exist(db, Major, data.get("major_id"), "专业")
    for field, value in data.items():
        setattr(user, field, value)
    if password:
        user.password_hash = hash_password(password)
    # 重置密码和停用都要把已签发的 token 作废。教务处重置密码的场景通常是
    # 「这个号可能被别人用了」，停用是「这个人不该再进来了」——两种情况下
    # 旧 token 还能再用满一个 TTL 的话，这两个操作都等于没做。
    if password or data.get("active") is False:
        user.session_epoch += 1
    db.commit()
    return _user_out(db, user)


# --------------------------------------------------------------------------
# 课程库
# --------------------------------------------------------------------------


class CourseIn(BaseModel):
    code: str = ""
    name: str = Field(min_length=1, max_length=100)
    category: Category
    nature: Nature
    credits: float = Field(default=0, ge=0)
    theory_hours: int = Field(default=0, ge=0)
    practice_hours: int = Field(default=0, ge=0)
    exam: str = ""
    is_public: bool = False
    is_group: bool = False
    group_id: int | None = None
    #: {学院id: 开课学期}
    semester_by_college: dict[str, int] = Field(default_factory=dict)


def _course_out(course: Course) -> dict[str, Any]:
    return {
        "id": course.id, "code": course.code, "name": course.name,
        "category": course.category.value, "nature": course.nature.value,
        "credits": course.credits, "theory_hours": course.theory_hours,
        "practice_hours": course.practice_hours,
        "total_hours": course.theory_hours + course.practice_hours,
        "exam": course.exam, "is_public": course.is_public, "is_group": course.is_group,
        "group_id": course.group_id, "locked": course.locked,
        "semester_by_college": course.semester_by_college or {},
    }


@router.get("/courses", summary="课程库")
def list_courses(
    db: Db,
    user: CurrentUser,
    kind: Annotated[str, Query(pattern="^(all|public|group|major)$")] = "all",
    keyword: str = "",
) -> list[dict[str, Any]]:
    stmt = select(Course).order_by(Course.category, Course.id)
    if kind == "public":
        stmt = stmt.where(Course.is_public.is_(True))
    elif kind == "group":
        stmt = stmt.where(Course.is_group.is_(True))
    elif kind == "major":
        stmt = stmt.where(Course.is_public.is_(False), Course.is_group.is_(False))
    rows = db.scalars(stmt).all()
    if keyword.strip():
        needle = keyword.strip()
        rows = [c for c in rows if needle in c.name or needle in (c.code or "")]
    return [_course_out(c) for c in rows]


@router.get("/courses/audit", response_model=CourseAuditOut, summary="课程库查重与体检")
def audit_courses(db: Db, user: CurrentUser) -> dict[str, Any]:
    """检查课程库中重复的编码、完全相同的名称以及相似度高的疑似重复课程。"""
    import difflib
    from collections import defaultdict

    all_courses = list(db.scalars(select(Course).order_by(Course.id)).all())

    # 1. 编码查重
    by_code = defaultdict(list)
    for c in all_courses:
        code = (c.code or "").strip()
        if code:
            by_code[code].append(c)

    duplicate_codes = []
    for code, courses in by_code.items():
        if len(courses) > 1:
            duplicate_codes.append({
                "key": code,
                "count": len(courses),
                "course_ids": [c.id for c in courses],
                "course_names": [c.name for c in courses],
                "details": [_course_out(c) for c in courses],
            })

    # 2. 名称查重
    by_name = defaultdict(list)
    for c in all_courses:
        norm_name = c.name.strip().lower()
        if norm_name:
            by_name[norm_name].append(c)

    duplicate_names = []
    for name, courses in by_name.items():
        if len(courses) > 1:
            duplicate_names.append({
                "key": name,
                "count": len(courses),
                "course_ids": [c.id for c in courses],
                "course_names": [c.name for c in courses],
                "details": [_course_out(c) for c in courses],
            })

    # 3. 相似名称检测
    similar_names = []
    names = list(by_name.keys())
    for i in range(len(names)):
        for j in range(i + 1, min(len(names), i + 50)):
            n1 = names[i]
            n2 = names[j]
            ratio = difflib.SequenceMatcher(None, n1.replace(" ", ""), n2.replace(" ", "")).ratio()
            if ratio >= 0.8 and ratio < 1.0:
                c1 = by_name[n1][0]
                c2 = by_name[n2][0]
                similar_names.append({
                    "name_a": c1.name,
                    "id_a": c1.id,
                    "code_a": c1.code,
                    "name_b": c2.name,
                    "id_b": c2.id,
                    "code_b": c2.code,
                    "similarity": round(ratio, 2),
                    "reason": "名称高度相似，可能为重复录入或同课异名",
                })

    return {
        "total_courses": len(all_courses),
        "duplicate_codes": duplicate_codes,
        "duplicate_names": duplicate_names,
        "similar_names": similar_names[:30],
    }



@router.post("/courses", status_code=201, summary="新增课程")
def create_course(payload: CourseIn, db: Db, user: CurrentUser) -> dict[str, Any]:
    perm.ensure(
        perm.can_edit_library_course(
            db, user, is_public=payload.is_public,
            is_group=payload.is_group, group_id=payload.group_id,
        ),
        "没有权限维护这类课程",
    )
    if payload.is_group and payload.group_id is None:
        raise HTTPException(422, "群课必须指定专业群")
    _must_exist(db, MajorGroup, payload.group_id, "专业群")
    course = Course(**payload.model_dump())
    course.name = course.name.strip()
    db.add(course)
    db.commit()
    return _course_out(course)


@router.patch("/courses/{course_id}", summary="改课程")
def patch_course(
    course_id: int, payload: CourseIn, db: Db, user: CurrentUser
) -> dict[str, Any]:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(404, "课程不存在")
    # 改之前和改之后都要有权限。只判改之前的话，学院管理员可以把本院的
    # 群课 patch 到别的学院的专业群——权限用旧 group_id 过了，数据却落到
    # 了别人家，等于往别的学院写东西。
    for label, is_public, is_group, group_id in (
        ("这门课", course.is_public, course.is_group, course.group_id),
        ("目标专业群下的课", payload.is_public, payload.is_group, payload.group_id),
    ):
        perm.ensure(
            perm.can_edit_library_course(
                db, user, is_public=is_public, is_group=is_group, group_id=group_id
            ),
            f"没有权限维护{label}",
        )
    # 和 create_course 对称：群课必须有群，群必须存在。
    # 少了前一条，课会变成「群课但没有群」——学院从此改不动它（权限判定里
    # group_id is None 恒 False），只剩教务处能救。少了后一条，外键开着会抛
    # IntegrityError 冒成 500，正好绕开「pragma 管数据、预检管报错」的分工。
    if payload.is_group and payload.group_id is None:
        raise HTTPException(422, "群课必须指定专业群")
    _must_exist(db, MajorGroup, payload.group_id, "专业群")

    for field, value in payload.model_dump().items():
        setattr(course, field, value)
    course.name = course.name.strip()
    db.commit()
    return _course_out(course)


@router.delete("/courses/{course_id}", status_code=204, summary="删课程")
def delete_course(course_id: int, db: Db, user: CurrentUser) -> None:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(404, "课程不存在")
    perm.ensure(
        perm.can_edit_library_course(
            db, user, is_public=course.is_public,
            is_group=course.is_group, group_id=course.group_id,
        ),
        "没有权限维护这门课",
    )
    used = db.query(PlanCourse).filter(PlanCourse.course_id == course_id).count()
    if used:
        raise HTTPException(409, f"已有 {used} 份方案引用了这门课，不能删")
    db.delete(course)
    db.commit()


class SemesterIn(BaseModel):
    """公共课按学院区分开课学期。"""

    semester_by_college: dict[str, int]


@router.put("/courses/{course_id}/semesters", summary="设公共课在各学院的开课学期")
def set_semesters(
    course_id: int, payload: SemesterIn, db: Db, _: RequireAdmin
) -> dict[str, Any]:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(404, "课程不存在")
    for key, value in payload.semester_by_college.items():
        if not 1 <= value <= 6:
            raise HTTPException(422, f"学院 {key} 的开课学期 {value} 超出 1-6")
    course.semester_by_college = payload.semester_by_college
    db.commit()
    return _course_out(course)


# --------------------------------------------------------------------------
# 证书库
# --------------------------------------------------------------------------


class CertificateIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    type: str = ""
    level: str = ""


@router.get("/certificates", summary="证书库")
def list_certificates(db: Db, user: CurrentUser) -> list[dict[str, Any]]:
    rows = db.scalars(select(Certificate).order_by(Certificate.id)).all()
    return [{"id": c.id, "name": c.name, "type": c.type, "level": c.level} for c in rows]


@router.post("/certificates", status_code=201, summary="新增证书")
def create_certificate(payload: CertificateIn, db: Db, _: RequireAdmin) -> dict[str, Any]:
    cert = Certificate(name=payload.name.strip(), type=payload.type, level=payload.level)
    db.add(cert)
    db.commit()
    return {"id": cert.id, "name": cert.name, "type": cert.type, "level": cert.level}


@router.patch("/certificates/{cert_id}", summary="改证书")
def patch_certificate(
    cert_id: int, payload: CertificateIn, db: Db, _: RequireAdmin
) -> dict[str, Any]:
    cert = db.get(Certificate, cert_id)
    if cert is None:
        raise HTTPException(404, "证书不存在")
    cert.name = payload.name.strip()
    cert.type = payload.type
    cert.level = payload.level
    db.commit()
    return {"id": cert.id, "name": cert.name, "type": cert.type, "level": cert.level}


@router.delete("/certificates/{cert_id}", status_code=204, summary="删证书")
def delete_certificate(cert_id: int, db: Db, _: RequireAdmin) -> None:
    from ..models import PlanCert

    cert = db.get(Certificate, cert_id)
    if cert is None:
        raise HTTPException(404, "证书不存在")
    used = db.query(PlanCert).filter(PlanCert.certificate_id == cert_id).count()
    if used:
        raise HTTPException(409, f"已有 {used} 份方案引用了这个证书，不能删")
    db.delete(cert)
    db.commit()
