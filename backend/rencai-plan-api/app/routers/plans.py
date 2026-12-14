"""方案编制。所有写操作都走 `PlanForWrite`，权限在依赖里校验过。"""

from __future__ import annotations

from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Path, Response, UploadFile, status
from sqlalchemy import select

from .. import permissions as perm
from ..deps import CurrentUser, Db, PlanForRead, PlanForWrite, RequireAdmin
from ..enums import MaterialKind, PlanStatus
from ..models import Course, Plan, PlanAbility, PlanCert, PlanCourse, PlanFile
from ..rules import blocking, check_plan
from ..schemas import (
    AbilityIn,
    AddLibraryCourseIn,
    AiAssistIn,
    AiAssistOut,
    AuditLogOut,
    BatchActionIn,
    BatchActionOut,
    ChaptersIn,
    CheckOut,
    IssueOut,
    ObeMatrixOut,
    PlanAnnotationCreateIn,
    PlanAnnotationOut,
    PlanAnnotationUpdateIn,
    PlanCertIn,
    PlanCloneIn,
    PlanCourseIn,
    PlanCoursePatch,
    PlanCreateIn,
    PlanDiffOut,
    PlanOut,
    ReorderIn,
    ReturnPlanIn,
    StartChangeIn,
)
from ..services import plans as svc

router = APIRouter(prefix="/plans", tags=["方案编制"])


def _business(exc: svc.BusinessError, code: int = status.HTTP_409_CONFLICT):
    return HTTPException(code, str(exc))


#: 导入预览的临时缓存。一期单进程部署，内存够用；上多进程要换 Redis。
_PREVIEW_CACHE: dict[str, tuple[int, Any, float]] = {}
PREVIEW_TTL_SECONDS = 1800


def _cache_preview(plan_id: int, preview: Any) -> str:
    import secrets
    import time

    now = time.time()
    # 顺手清掉过期的，免得进程跑久了越堆越多
    for key in [k for k, (_, _, ts) in _PREVIEW_CACHE.items() if now - ts > PREVIEW_TTL_SECONDS]:
        _PREVIEW_CACHE.pop(key, None)
    token = secrets.token_urlsafe(16)
    _PREVIEW_CACHE[token] = (plan_id, preview, now)
    return token


def _take_preview(plan_id: int, token: str) -> Any:
    import time

    entry = _PREVIEW_CACHE.pop(token, None)
    if entry is None:
        return None
    cached_plan_id, preview, ts = entry
    if cached_plan_id != plan_id or time.time() - ts > PREVIEW_TTL_SECONDS:
        return None
    return preview


# --------------------------------------------------------------------------
# 方案
# --------------------------------------------------------------------------


@router.get("", summary="方案列表（按角色过滤）")
def list_plans(db: Db, user: CurrentUser, grade_year: str | None = None) -> list[dict[str, Any]]:
    stmt = select(Plan)
    visible = perm.visible_major_ids(db, user)
    if visible is not None:
        if not visible:
            return []
        stmt = stmt.where(Plan.major_id.in_(visible))
    if grade_year:
        stmt = stmt.where(Plan.grade_year == grade_year)
    rows = db.scalars(stmt.order_by(Plan.grade_year.desc(), Plan.major_id)).all()
    return [svc.plan_out(p) for p in rows]


@router.post("", response_model=PlanOut, status_code=201, summary="新建方案")
def create_plan(payload: PlanCreateIn, db: Db, user: CurrentUser) -> dict[str, Any]:
    if not perm.can_create_plan(user, payload.major_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "只能创建本专业的方案")
    try:
        plan = svc.create_plan(
            db, user, major_id=payload.major_id, grade_year=payload.grade_year, mode=payload.mode
        )
    except svc.BusinessError as exc:
        raise _business(exc) from exc
    db.commit()
    svc.log_audit(db, user, "新建方案", f"创建 {plan.grade_year} 级人才培养方案", plan_id=plan.id)
    db.commit()
    return svc.plan_out(plan)


@router.post("/{plan_id}/clone", response_model=PlanOut, status_code=201, summary="克隆/衍生新年级方案")
def clone_plan(
    plan_id: Annotated[int, Path(description="源方案 ID")],
    payload: PlanCloneIn,
    db: Db,
    user: CurrentUser,
) -> dict[str, Any]:
    source = db.get(Plan, plan_id)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "源方案不存在")
    if not perm.can_create_plan(user, source.major_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "只能克隆本专业的方案")
    try:
        new_plan = svc.clone_plan_to_grade(db, source, payload.target_grade_year)
    except svc.BusinessError as exc:
        raise _business(exc) from exc
    db.commit()
    svc.log_audit(db, user, "复制衍生", f"从 {source.grade_year} 级方案复制衍生为 {payload.target_grade_year} 级方案", plan_id=new_plan.id)
    db.commit()
    return svc.plan_out(new_plan)


@router.get("/templates/import-schedule", summary="下载教学进程表标准导入模板 (CSV)")
def download_import_template() -> Response:
    """生成带 UTF-8 BOM 的标准 CSV 模板，Excel 打开不乱码。"""
    headers = [
        "序号", "课程编码", "课程名称", "课程类别", "课程性质",
        "学分", "理论学时", "实践学时", "考核方式",
        "第1学期", "第2学期", "第3学期", "第4学期", "第5学期", "第6学期", "备注"
    ]
    sample_rows = [
        ["1", "G001", "思想道德与法治", "公共基础课", "必修", "3", "32", "16", "考查", "2(1-16)", "", "", "", "", "", "公共必修"],
        ["2", "P001", "数据结构与算法", "专业核心课", "必修", "4", "32", "32", "考试", "", "4(1-16)", "", "", "", "", "专业核心"],
        ["3", "S001", "企业综合岗位实习", "综合实践课", "必修", "16", "0", "480", "考查", "", "", "", "", "", "20周*", "顶岗实习"],
    ]
    lines = [",".join(headers)]
    for r in sample_rows:
        lines.append(",".join(r))
    content = "\ufeff" + "\r\n".join(lines) + "\r\n"
    return Response(
        content=content.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote('教学进程表导入模板.csv')}"
        },
    )


@router.post("/batch-action", response_model=BatchActionOut, summary="批量审批操作（发布或退回）")
def batch_action(payload: BatchActionIn, db: Db, user: CurrentUser) -> dict[str, Any]:
    if user.role not in (perm.Role.ADMIN, perm.Role.COLLEGE):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "仅教务处管理员或二级学院管理员可执行批量审批")
    try:
        res = svc.batch_action(db, user, payload.plan_ids, payload.action, payload.comment)
    except svc.BusinessError as exc:
        raise _business(exc, status.HTTP_422_UNPROCESSABLE_CONTENT) from exc
    db.commit()
    return res


@router.get("/{plan_id}/logs", response_model=list[AuditLogOut], summary="方案变更履历与操作日志")
def get_plan_logs(plan: PlanForRead, db: Db) -> list[Any]:
    return svc.list_audit_logs(db, plan.id)


@router.get("/{plan_id}/diff/{other_id}", response_model=PlanDiffOut, summary="方案版本对比 (Diff)")
def get_plan_diff(
    plan_id: Annotated[int, Path(description="方案 A ID")],
    other_id: Annotated[int, Path(description="方案 B ID")],
    db: Db,
    user: CurrentUser,
) -> dict[str, Any]:
    plan_a = db.get(Plan, plan_id)
    plan_b = db.get(Plan, other_id)
    if plan_a is None or plan_b is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "方案不存在")
    visible = perm.visible_major_ids(db, user)
    if visible is not None:
        if plan_a.major_id not in visible or plan_b.major_id not in visible:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "无权查看该方案对比")
    return svc.diff_plans(db, plan_a, plan_b)


@router.get("/{plan_id}", summary="方案详情（含进程表与汇总）")
def get_plan(plan: PlanForRead) -> dict[str, Any]:
    return svc.plan_out(plan, detail=True)


@router.put("/{plan_id}/chapters", summary="保存章节正文")
def save_chapters(payload: ChaptersIn, plan: PlanForWrite, db: Db) -> dict[str, Any]:
    from .. import chapters as ch

    unknown = set(payload.chapters) - set(ch.ALL_KEYS)
    if unknown:
        raise HTTPException(422, f"未知的章节键：{sorted(unknown)}")
    plan.chapters = {**(plan.chapters or {}), **payload.chapters}
    db.commit()
    return {"chapters": plan.chapters}


# --------------------------------------------------------------------------
# 进程表
# --------------------------------------------------------------------------


def _get_course(
    course_id: Annotated[int, Path()], plan: PlanForWrite, db: Db
) -> PlanCourse:
    row = db.get(PlanCourse, course_id)
    if row is None or row.plan_id != plan.id:
        raise HTTPException(404, "进程行不存在")
    return row


CourseForWrite = Annotated[PlanCourse, Depends(_get_course)]


@router.post("/{plan_id}/courses", status_code=201, summary="新增进程行")
def add_course(payload: PlanCourseIn, plan: PlanForWrite, db: Db) -> dict[str, Any]:
    try:
        row = svc.add_course(db, plan, payload)
    except svc.BusinessError as exc:
        raise _business(exc) from exc
    db.commit()
    return svc.course_out(row)


@router.post("/{plan_id}/courses/from-library", status_code=201, summary="从课程库引用")
def add_from_library(payload: AddLibraryCourseIn, plan: PlanForWrite, db: Db) -> dict[str, Any]:
    try:
        row = svc.add_library_course(db, plan, payload)
    except svc.BusinessError as exc:
        raise _business(exc) from exc
    db.commit()
    return svc.course_out(row)


@router.patch("/{plan_id}/courses/{course_id}", summary="修改进程行")
def patch_course(payload: PlanCoursePatch, row: CourseForWrite, db: Db) -> dict[str, Any]:
    try:
        svc.patch_course(db, row, payload)
    except svc.BusinessError as exc:
        raise _business(exc) from exc
    db.commit()
    return svc.course_out(row)


@router.delete("/{plan_id}/courses/{course_id}", status_code=204, summary="删除进程行")
def delete_course(row: CourseForWrite, db: Db) -> None:
    try:
        svc.remove_course(db, row)
    except svc.BusinessError as exc:
        raise _business(exc, status.HTTP_403_FORBIDDEN) from exc
    db.commit()


@router.post("/{plan_id}/courses/reorder", summary="调整进程行顺序")
def reorder(payload: ReorderIn, plan: PlanForWrite, db: Db) -> dict[str, Any]:
    try:
        svc.reorder_courses(db, plan, payload.course_ids)
    except svc.BusinessError as exc:
        raise _business(exc, 422) from exc
    db.commit()
    return {"courses": [svc.course_out(c) for c in sorted(plan.courses, key=lambda c: c.sort_order)]}


@router.post("/{plan_id}/courses/restore-locked", summary="把锁定课拉回课程库的值")
def restore_locked(plan: PlanForWrite, db: Db) -> dict[str, Any]:
    restored = svc.restore_locked(db, plan)
    db.commit()
    return {"restored": restored}


# --------------------------------------------------------------------------
# 能力链 / 证书置换
# --------------------------------------------------------------------------


@router.put("/{plan_id}/abilities", summary="整体保存能力链")
def save_abilities(payload: list[AbilityIn], plan: PlanForWrite, db: Db) -> list[dict[str, Any]]:
    plan.abilities = [
        PlanAbility(
            post=item.post,
            task=item.task,
            quality=item.quality,
            knowledge=item.knowledge,
            ability=item.ability,
            spec=item.spec,
            sort_order=index,
            course_names=list(item.course_names),
        )
        for index, item in enumerate(payload)
    ]
    db.commit()
    return svc.plan_out(plan, detail=True)["abilities"]


@router.put("/{plan_id}/certs", summary="整体保存证书置换")
def save_certs(payload: list[PlanCertIn], plan: PlanForWrite, db: Db) -> list[dict[str, Any]]:
    plan.certs = [
        PlanCert(certificate_id=item.certificate_id, credits=item.credits, exempt=item.exempt)
        for item in payload
    ]
    db.commit()
    return svc.plan_out(plan, detail=True)["certs"]


# --------------------------------------------------------------------------
# 配套材料
# --------------------------------------------------------------------------


@router.post("/{plan_id}/files", status_code=201, summary="上传配套材料")
async def upload_file(
    plan: PlanForWrite,
    db: Db,
    kind: MaterialKind,
    file: UploadFile,
    course_name: str = "",
) -> dict[str, Any]:
    from ..storage import (
        MAX_UPLOAD_BYTES,
        UploadRejected,
        check_upload,
        delete_stored,
        save_upload,
    )

    if kind == MaterialKind.STANDARD and not course_name.strip():
        raise HTTPException(422, "课程标准必须说明对应哪门课")

    # 分块读，超限就立刻断掉，不要把一个几百 MB 的文件整个吃进内存
    chunks: list[bytes] = []
    size = 0
    while chunk := await file.read(1 << 20):
        size += len(chunk)
        if size > MAX_UPLOAD_BYTES:
            mb = MAX_UPLOAD_BYTES // 1024 // 1024
            raise HTTPException(413, f"文件超过 {mb}MB，请压缩后再传")
        chunks.append(chunk)
    payload = b"".join(chunks)
    if not payload:
        raise HTTPException(422, "空文件不能当作材料")

    try:
        check_upload(file.filename or "", size)
    except UploadRejected as exc:
        raise HTTPException(422, str(exc)) from exc

    path = save_upload(plan.id, file.filename or "未命名", payload)
    # 同类同课的旧材料替换掉。磁盘文件一起删——每次上传都是新的随机文件名，
    # 只删库记录的话 UPLOAD_ROOT 会一直涨，而且涨的全是没人引用的垃圾。
    for old in list(plan.files):
        if old.kind == kind and old.course_name == (course_name or ""):
            delete_stored(old.storage_path)
            plan.files.remove(old)
    row = PlanFile(
        plan_id=plan.id,
        kind=kind,
        course_name=course_name.strip(),
        file_name=file.filename or "未命名",
        storage_path=str(path),
        size_bytes=len(payload),
    )
    db.add(row)
    db.commit()
    return {
        "id": row.id,
        "kind": row.kind,
        "course_name": row.course_name,
        "file_name": row.file_name,
        "size_bytes": row.size_bytes,
    }


@router.get("/{plan_id}/files/{file_id}", summary="下载配套材料")
def download_file(file_id: int, plan: PlanForRead) -> Response:
    """教务处审方案时要能打开材料看，不然「已上传」只是个勾。

    读权限跟着方案走（PlanForRead），所以学院只能下自己学院的。
    一律按附件下发、不猜 content-type，免得浏览器就地渲染上传的内容。
    """
    from ..storage import UploadRejected, resolve_stored

    row = db_get_file(plan, file_id)
    try:
        path = resolve_stored(row.storage_path)
    except UploadRejected as exc:
        raise HTTPException(500, str(exc)) from exc
    if not path.is_file():
        raise HTTPException(410, "文件已不在服务器上，请重新上传")
    return Response(
        path.read_bytes(),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(row.file_name)}"
        },
    )


def db_get_file(plan: Plan, file_id: int) -> PlanFile:
    for row in plan.files:
        if row.id == file_id:
            return row
    raise HTTPException(404, "材料不存在")


@router.delete("/{plan_id}/files/{file_id}", status_code=204, summary="删除配套材料")
def delete_file(file_id: int, plan: PlanForWrite, db: Db) -> None:
    from ..storage import delete_stored

    row = db.get(PlanFile, file_id)
    if row is None or row.plan_id != plan.id:
        raise HTTPException(404, "材料不存在")
    delete_stored(row.storage_path)
    db.delete(row)
    db.commit()


# --------------------------------------------------------------------------
# 核查与流转
# --------------------------------------------------------------------------


def _check_out(plan: Plan, issues: list) -> CheckOut:
    blocked = blocking(issues)
    return CheckOut(
        plan_id=plan.id,
        total=len(issues),
        blocking=len(blocked),
        can_submit=not blocked,
        issues=[
            IssueOut(
                code=i.code,
                level=i.level,
                tab=i.tab.value,
                location=i.location,
                message=i.message,
                plan_course_id=i.plan_course_id,
                suggestion=getattr(i, "suggestion", "") or "",
            )
            for i in issues
        ],
    )


# --------------------------------------------------------------------------
# Word 导入
# --------------------------------------------------------------------------


@router.post("/{plan_id}/import/preview", summary="上传旧方案，解析出预览（不写库）")
async def import_preview(plan: PlanForWrite, db: Db, file: UploadFile) -> dict[str, Any]:
    """先看再写。解析难免有认不准的地方，直接覆盖会把人坑了。"""
    from ..importer import ImportError_, parse_upload
    from ..storage import MAX_UPLOAD_BYTES

    # 和 upload_file 一样分块读。方案 Word 动辄几 MB，一次 read() 全进内存，
    # 几个并发请求就能把进程撑爆——上传那边做了，这边漏了。
    chunks: list[bytes] = []
    size = 0
    while chunk := await file.read(1 << 20):
        size += len(chunk)
        if size > MAX_UPLOAD_BYTES:
            mb = MAX_UPLOAD_BYTES // 1024 // 1024
            raise HTTPException(413, f"文件超过 {mb}MB，请压缩后再传")
        chunks.append(chunk)
    payload = b"".join(chunks)
    if not payload:
        raise HTTPException(422, "文件是空的")

    library = db.scalars(select(Course)).all()
    college_id = plan.major.group.college_id if plan.major and plan.major.group else None
    try:
        preview = parse_upload(
            payload, file.filename or "上传.docx",
            library=list(library), college_id=college_id,
        )
    except ImportError_ as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc

    # 预览缓存起来，确认时按 token 取，免得前端再传一次文件
    token = _cache_preview(plan.id, preview)
    return {
        "token": token,
        "source_name": preview.source_name,
        "needs_review": preview.needs_review,
        "warnings": preview.warnings,
        "total": len(preview.courses),
        "with_issues": sum(1 for c in preview.courses if c.issues),
        "elective_quotas": preview.elective_quotas,
        "courses": [
            {
                "row": c.row, "name": c.name, "code": c.code,
                "category": c.category.value if c.category else None,
                "nature": c.nature.value,
                "credits": c.credits,
                "theory_hours": c.theory_hours,
                "practice_hours": c.practice_hours,
                "total_hours": c.theory_hours + c.practice_hours,
                "exam": c.exam, "remark": c.remark,
                "locked": c.locked,
                # 课程库那边的值，前端用来并排显示「文件 8 → 课程库 4」
                "library_values": (
                    {
                        **{
                            k: (v.value if hasattr(v, "value") else v)
                            for k, v in c.library_values.items()
                        }
                    }
                    if c.library_values
                    else None
                ),
                "schedules": [
                    {"semester": s.semester, "text": s.raw, "weekly_hours": s.weekly_hours}
                    for s in c.schedules
                ],
                "issues": c.issues,
            }
            for c in preview.courses
        ],
    }


@router.post("/{plan_id}/import/apply", summary="确认后写入进程表")
def import_apply(
    plan: PlanForWrite,
    db: Db,
    token: str,
    mode: str = "replace",
    keep_locked: bool = True,
) -> dict[str, Any]:
    from ..importer import ImportError_, apply_preview

    preview = _take_preview(plan.id, token)
    if preview is None:
        raise HTTPException(404, "预览已过期，请重新上传")
    try:
        result = apply_preview(db, plan, preview, mode=mode, keep_locked=keep_locked)
    except ImportError_ as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    db.commit()
    return {**result, "courses": len(plan.courses)}


@router.get("/{plan_id}/export", summary="导出 Word（套学校模板）")
def export_word(plan: PlanForRead) -> Response:

    from ..export.exporter import TemplateError, plan_filename, render_plan

    try:
        payload = render_plan(plan)
    except TemplateError as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from exc

    name = plan_filename(plan)
    return Response(
        content=payload,
        media_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ),
        headers={
            # 中文文件名要用 RFC 5987 的写法，不然浏览器会乱码
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"
        },
    )


@router.post("/{plan_id}/check", response_model=CheckOut, summary="跑核查")
def run_check(plan: PlanForRead, db: Db) -> CheckOut:
    issues = check_plan(db, plan, persist=True)
    db.commit()
    return _check_out(plan, issues)


@router.post("/{plan_id}/submit", summary="提交（仅本专业负责人）")
def submit(plan: PlanForRead, db: Db, user: CurrentUser) -> dict[str, Any]:
    if not perm.can_submit_plan(user, plan):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "只有本专业负责人可以提交")
    try:
        svc.submit(db, plan)
    except svc.BusinessError as exc:
        db.commit()  # 核查结果仍然落库，方便前端直接展示
        raise _business(exc, status.HTTP_422_UNPROCESSABLE_CONTENT) from exc
    db.commit()
    svc.log_audit(db, user, "提交审核", "专业负责人完成方案编制并提交审核", plan_id=plan.id)
    db.commit()
    return svc.plan_out(plan)


@router.post("/{plan_id}/return", summary="退回（仅教务处）")
def return_plan(
    payload: ReturnPlanIn, plan: PlanForRead, db: Db, _: RequireAdmin
) -> dict[str, Any]:
    try:
        svc.return_plan(db, plan, payload.comment)
    except svc.BusinessError as exc:
        raise _business(exc) from exc
    db.commit()
    svc.log_audit(db, _, "审核退回", f"审核不通过退回，意见：{payload.comment.strip()}", plan_id=plan.id)
    db.commit()
    return svc.plan_out(plan)


@router.post("/{plan_id}/publish", summary="发布（仅教务处）")
def publish(plan: PlanForRead, db: Db, _: RequireAdmin) -> dict[str, Any]:
    try:
        svc.publish(db, plan)
    except svc.BusinessError as exc:
        db.commit()
        raise _business(exc, status.HTTP_422_UNPROCESSABLE_CONTENT) from exc
    db.commit()
    svc.log_audit(db, _, "正式发布", "教务处审核通过，方案正式发布", plan_id=plan.id)
    db.commit()
    return svc.plan_out(plan)


@router.post("/{plan_id}/change", status_code=201, summary="发起变更（仅本专业负责人）")
def start_change(
    payload: StartChangeIn, plan: PlanForRead, db: Db, user: CurrentUser
) -> dict[str, Any]:
    if not perm.can_submit_plan(user, plan):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "只有本专业负责人可以发起变更")
    try:
        new_plan = svc.start_change(db, plan, payload.reason)
    except svc.BusinessError as exc:
        raise _business(exc) from exc
    db.commit()
    return svc.plan_out(new_plan)


@router.post("/{plan_id}/confirm-change", summary="确认变更（仅教务处）")
def confirm_change(plan: PlanForRead, db: Db, user: RequireAdmin) -> dict[str, Any]:
    try:
        svc.confirm_change(db, plan, user)
    except svc.BusinessError as exc:
        db.commit()
        raise _business(exc, status.HTTP_422_UNPROCESSABLE_CONTENT) from exc
    db.commit()
    return svc.plan_out(plan)


# --------------------------------------------------------------------------
# OBE 矩阵智能诊断
# --------------------------------------------------------------------------


@router.get("/{plan_id}/obe-matrix", response_model=ObeMatrixOut, summary="OBE 支撑矩阵诊断")
def get_obe_matrix(plan: PlanForRead) -> dict[str, Any]:
    return svc.diagnose_obe_matrix(plan)


# --------------------------------------------------------------------------
# AI 辅助方案与大纲编写
# --------------------------------------------------------------------------


@router.post("/{plan_id}/ai-assist", response_model=AiAssistOut, summary="AI 辅助生成培养方案文本与大纲")
def get_ai_assist(
    payload: AiAssistIn, plan: PlanForRead, user: CurrentUser
) -> dict[str, Any]:
    return svc.generate_ai_assist(
        plan,
        field=payload.field,
        course_name=payload.course_name,
        prompt_extra=payload.prompt_extra,
    )


# --------------------------------------------------------------------------
# 专家协同评审批注
# --------------------------------------------------------------------------


@router.get("/{plan_id}/annotations", response_model=list[PlanAnnotationOut], summary="获取评审批注列表")
def list_annotations(plan: PlanForRead, db: Db) -> list[Any]:
    return svc.list_annotations(db, plan.id)


@router.post("/{plan_id}/annotations", response_model=PlanAnnotationOut, status_code=201, summary="新增评审批注")
def create_annotation(
    payload: PlanAnnotationCreateIn,
    plan: PlanForRead,
    db: Db,
    user: CurrentUser,
) -> Any:
    ann = svc.create_annotation(
        db,
        plan_id=plan.id,
        user=user,
        section=payload.section,
        quote=payload.quote,
        content=payload.content,
    )
    db.commit()
    return ann


@router.patch("/{plan_id}/annotations/{annotation_id}", response_model=PlanAnnotationOut, summary="更新批注状态（处理/采纳/关闭）")
def update_annotation(
    annotation_id: int,
    payload: PlanAnnotationUpdateIn,
    plan: PlanForRead,
    db: Db,
    user: CurrentUser,
) -> Any:
    try:
        ann = svc.update_annotation_status(db, annotation_id, payload.status, user)
    except svc.BusinessError as exc:
        raise _business(exc) from exc
    db.commit()
    return ann


@router.delete("/{plan_id}/annotations/{annotation_id}", summary="删除批注")
def delete_annotation(
    annotation_id: int,
    plan: PlanForRead,
    db: Db,
    user: CurrentUser,
) -> dict[str, bool]:
    try:
        svc.delete_annotation(db, annotation_id, user)
    except svc.BusinessError as exc:
        raise _business(exc) from exc
    db.commit()
    return {"ok": True}


# --------------------------------------------------------------------------
# 教务排课系统接口导出适配器
# --------------------------------------------------------------------------


@router.get("/{plan_id}/export/jw", summary="导出教务排课接口规范 CSV")
def export_jw(plan: PlanForRead) -> Response:
    content = svc.export_jw_schedule_csv(plan)
    major_name = plan.major.name if plan.major else "方案"
    filename = f"{plan.grade_year}级_{major_name}_教务排课导入表.csv"
    quoted = quote(filename)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quoted}",
        },
    )

