"""批量打包与材料模板下载。"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import select

from .. import permissions as perm
from ..deps import CurrentUser, Db
from ..enums import MaterialKind, PlanStatus
from ..models import Plan

router = APIRouter(tags=["导出"])

DOCX_MEDIA = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

#: 三类配套材料的模板。文件放在 app/export/templates/ 下。
MATERIAL_TEMPLATES: dict[MaterialKind, tuple[str, str]] = {
    MaterialKind.RESEARCH: ("research_report.docx", "专业社会需求与人才培养调研报告模板.docx"),
    MaterialKind.STANDARD: ("course_standard.docx", "专业核心课程标准模板.docx"),
    MaterialKind.NOTE: ("plan_template.docx", "专业人才培养方案模板.docx"),
}

#: 技能考核题库不在一期的三类材料里，但模板有，一并提供
EXTRA_TEMPLATES: dict[str, tuple[str, str]] = {
    "技能考核": ("skill_assessment.docx", "专业技能考核标准与题库模板.docx"),
}


def _attachment(name: str) -> dict[str, str]:
    # 中文文件名要用 RFC 5987，不然浏览器会乱码
    return {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"}


def _template_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "export" / "templates"


@router.get("/templates", summary="可下载的材料模板清单")
def list_templates(user: CurrentUser) -> list[dict[str, Any]]:
    out = []
    folder = _template_dir()
    for kind, (filename, label) in MATERIAL_TEMPLATES.items():
        path = folder / filename
        out.append(
            {"key": kind.value, "label": label, "available": path.exists()}
        )
    for key, (filename, label) in EXTRA_TEMPLATES.items():
        out.append({"key": key, "label": label, "available": (folder / filename).exists()})
    return out


@router.get("/templates/{key}", summary="下载材料模板")
def download_template(key: str, user: CurrentUser) -> Response:
    lookup = {k.value: v for k, v in MATERIAL_TEMPLATES.items()} | EXTRA_TEMPLATES
    entry = lookup.get(key)
    if entry is None:
        raise HTTPException(404, f"没有「{key}」这个模板")
    filename, label = entry
    path = _template_dir() / filename
    if not path.exists():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            f"模板文件还没放到服务器上（{filename}）",
        )
    return Response(path.read_bytes(), media_type=DOCX_MEDIA, headers=_attachment(label))


@router.get("/plans/export/batch", summary="批量打包导出（zip）")
def export_batch(
    db: Db,
    user: CurrentUser,
    grade_year: str | None = None,
    college_id: int | None = None,
    status_filter: str = Query(
        "published", alias="status", pattern="^(published|all|submitted)$"
    ),
) -> Response:
    """把一批方案导出成一个 zip。教务处年底归档用。"""
    from ..export.exporter import TemplateError, plan_filename, render_plan
    from ..models import Major, MajorGroup
    from ..storage import UploadRejected, resolve_stored

    stmt = select(Plan)
    if status_filter == "published":
        stmt = stmt.where(Plan.status == PlanStatus.PUBLISHED)
    elif status_filter == "submitted":
        stmt = stmt.where(Plan.status.in_((PlanStatus.SUBMITTED, PlanStatus.PUBLISHED)))
    else:
        stmt = stmt.where(Plan.status != PlanStatus.ARCHIVED)

    visible = perm.visible_major_ids(db, user)
    if visible is not None:
        if not visible:
            raise HTTPException(404, "没有可导出的方案")
        stmt = stmt.where(Plan.major_id.in_(visible))
    if grade_year:
        stmt = stmt.where(Plan.grade_year == grade_year)
    if college_id is not None:
        ids = db.scalars(
            select(Major.id)
            .join(MajorGroup, Major.group_id == MajorGroup.id)
            .where(MajorGroup.college_id == college_id)
        ).all()
        stmt = stmt.where(Plan.major_id.in_(list(ids)))

    plans = db.scalars(stmt.order_by(Plan.major_id, Plan.version)).all()
    if not plans:
        raise HTTPException(404, "按这个条件没有找到方案")

    buffer = io.BytesIO()
    failures: list[str] = []
    missing_files: list[str] = []
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        for plan in plans:
            major = plan.major
            group = major.group if major else None
            college = group.college if group else None
            folder = _safe(college.name) if college else "未分学院"
            try:
                payload = render_plan(plan)
            except TemplateError as exc:
                failures.append(f"{major.name if major else plan.id}：{exc}")
                continue
            stem = _safe(major.name if major else f"方案{plan.id}")
            bundle.writestr(f"{folder}/{plan_filename(plan)}", payload)
            # 材料和方案一起归档。分开放的话教务处年底还要再导一次材料，
            # 而且对不上哪份材料属于哪个专业。
            for item in plan.files:
                try:
                    data = resolve_stored(item.storage_path).read_bytes()
                except (UploadRejected, OSError):
                    missing_files.append(
                        f"{major.name if major else plan.id}："
                        f"{_kind(item.kind)} {item.file_name}"
                    )
                    continue
                label = _safe(item.file_name)
                if item.course_name:
                    label = f"{_safe(item.course_name)}-{label}"
                bundle.writestr(f"{folder}/{stem}-配套材料/{_kind(item.kind)}-{label}", data)
        if failures:
            bundle.writestr(
                "导出失败清单.txt",
                "以下方案没能导出：\n" + "\n".join(failures),
            )
        if missing_files:
            bundle.writestr(
                "材料缺失清单.txt",
                "以下材料在服务器上找不到，需要重新上传：\n" + "\n".join(missing_files),
            )

    if len(failures) == len(plans):
        raise HTTPException(500, "全部导出失败：" + failures[0])

    label = f"人才培养方案_{grade_year or '全部年级'}_{len(plans) - len(failures)}份.zip"
    return Response(
        buffer.getvalue(), media_type="application/zip", headers=_attachment(label)
    )


def _kind(kind) -> str:
    """枚举直接拼进文件名会变成 MaterialKind.RESEARCH。"""
    return getattr(kind, "value", str(kind))


def _safe(name: str) -> str:
    return "".join(c for c in name if c not in '\\/:*?"<>|').strip() or "未命名"
