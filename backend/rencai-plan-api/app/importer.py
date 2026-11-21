"""从旧方案 Word 里把教学进程表读出来。

两步走：先 `parse_upload` 解析成预览，人工核对后再 `apply_preview` 写库。
不做「上传即覆盖」——解析难免有认不准的地方，直接写进去会把人坑了。

.doc 走 LibreOffice 转 .docx。学校存档的老方案大多是 .doc。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from .enums import Category, Nature
from .models import Course, Plan, PlanCourse, PlanCourseSchedule
from .schedule import ScheduleParseError, parse_cell

#: LibreOffice 转换的超时。78 页的方案实测 20 秒左右，留足余量。
CONVERT_TIMEOUT = int(os.getenv("SOFFICE_TIMEOUT", "180"))

SKIP_NAMES = {"小计", "合计", "总计", "周学时数", "所占百分比"}
SKIP_CATEGORIES = {"周学时数", "总计", "所占百分比"}

#: 「课程性质」里出现这些词就能定类别
NATURE_CATEGORY = (
    ("专业基础课", Category.BASIC),
    ("专业核心课", Category.CORE),
    ("专业拓展课", Category.EXTEND),
    ("集中实践", Category.PRACTICE),
)
PRACTICE_KEYWORDS = ("岗位实习", "顶岗实习", "毕业设计", "综合实训", "认识实习")


class ImportError_(Exception):
    """导入失败。调用方翻成 4xx。"""


class ConversionError(ImportError_):
    """.doc 转换失败。"""


@dataclass
class ImportedSchedule:
    semester: int
    raw: str
    weekly_hours: float | None = None
    marks: str = ""
    start_week: int | None = None
    end_week: int | None = None
    weeks: int | None = None


@dataclass
class ImportedCourse:
    """解析出来的一行。`issues` 非空表示要人工确认。"""

    row: int
    name: str
    code: str = ""
    category: Category | None = None
    nature: Nature = Nature.REQUIRED
    credits: float = 0.0
    theory_hours: int = 0
    practice_hours: int = 0
    exam: str = ""
    remark: str = ""
    schedules: list[ImportedSchedule] = field(default_factory=list)
    #: 命中课程库的话记下来，公共课要锁定
    matched_course_id: int | None = None
    locked: bool = False
    #: 锁定课和课程库对不上时，课程库那边的值。上面的字段始终是文件里的原值——
    #: 预览要让人看见文件到底写了什么，取哪一边是 apply 时 keep_locked 决定的。
    library_values: dict[str, Any] | None = None
    issues: list[str] = field(default_factory=list)

    def resolved(self, *, keep_locked: bool) -> dict[str, Any]:
        """最终写库用的值。"""
        base = {
            "credits": self.credits,
            "theory_hours": self.theory_hours,
            "practice_hours": self.practice_hours,
            "exam": self.exam,
            "category": self.category,
            "nature": self.nature,
        }
        if keep_locked and self.library_values:
            base.update(self.library_values)
        return base


@dataclass
class ImportPreview:
    source_name: str
    table_index: int
    courses: list[ImportedCourse]
    #: 整表级别的问题，例如认不出的行
    warnings: list[str] = field(default_factory=list)
    elective_quotas: dict[str, dict] = field(default_factory=dict)

    @property
    def needs_review(self) -> bool:
        return bool(self.warnings) or any(c.issues for c in self.courses)


# --------------------------------------------------------------------------
# 文件转换
# --------------------------------------------------------------------------


def convert_to_docx(payload: bytes, filename: str) -> tuple[bytes, str]:
    """.doc 转 .docx。已经是 .docx 就原样返回。"""
    suffix = Path(filename).suffix.lower()
    if suffix == ".docx":
        return payload, filename
    if suffix != ".doc":
        raise ImportError_(f"只认 .doc 和 .docx，收到的是 {suffix or '无扩展名'}")

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice is None:
        raise ConversionError(
            "服务器上没装 LibreOffice，无法读取旧版 .doc。"
            "请先在 Word 里另存为 .docx 再上传。"
        )

    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "input.doc"
        source.write_bytes(payload)
        try:
            subprocess.run(
                [
                    soffice, "--headless", "--norestore",
                    "--convert-to", "docx", "--outdir", tmp, str(source),
                ],
                check=True,
                timeout=CONVERT_TIMEOUT,
                capture_output=True,
                # LibreOffice 要能写 HOME，否则在只读家目录下会静默失败
                env={**os.environ, "HOME": os.environ.get("HOME", tmp)},
            )
        except subprocess.TimeoutExpired as exc:
            raise ConversionError("转换超时，文件可能太大或已损坏") from exc
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or b"").decode(errors="replace")[:200]
            raise ConversionError(f"转换失败：{detail}") from exc

        converted = Path(tmp) / "input.docx"
        if not converted.exists():
            raise ConversionError("转换没有产出文件，请确认这是一份有效的 Word 文档")
        return converted.read_bytes(), Path(filename).with_suffix(".docx").name


# --------------------------------------------------------------------------
# 解析
# --------------------------------------------------------------------------


def _score_table(table) -> int:
    """给表打分，找出最像教学进程表的那张。"""
    try:
        header = " ".join(c.text for c in table.rows[0].cells)
        second = " ".join(c.text for c in table.rows[1].cells) if len(table.rows) > 1 else ""
    except IndexError:
        return 0
    text = header + second
    score = 0
    for keyword, weight in (
        ("课程名称", 5), ("课程类别", 4), ("课程性质", 3), ("学分", 3),
        ("教学周及周学时分配", 6), ("考核", 2), ("课程编码", 2),
    ):
        if keyword in text:
            score += weight
    if len(table.columns) == 16:
        score += 6
    score += min(len(table.rows) // 10, 5)
    return score


def find_schedule_table(document) -> int:
    """定位教学进程表。不同年份的方案表序号不一样，靠打分找。"""
    best_index, best_score = -1, 0
    for index, table in enumerate(document.tables):
        score = _score_table(table)
        if score > best_score:
            best_index, best_score = index, score
    if best_index < 0 or best_score < 12:
        raise ImportError_("在这份文档里找不到教学进程表，请确认上传的是人才培养方案")
    return best_index


def _first_course_row(table) -> int:
    """跳过表头和教学周那几行，返回第一行课程的下标。"""
    for index, row in enumerate(table.rows):
        cells = [c.text.strip() for c in row.cells]
        if len(cells) < 4:
            continue
        name = cells[3]
        if not name or name in SKIP_NAMES:
            continue
        if any(word in cells[0] for word in ("教学活动", "教学准备", "考核总结", "课堂教学")):
            continue
        if name in ("课程名称",) or cells[0] in ("课程类别",):
            continue
        return index
    return len(table.rows)


def _classify(
    category_text: str, nature_text: str, name: str, remark: str = ""
) -> tuple[Category | None, Nature]:
    """判课程类别和性质。

    「限选」在真实样本里是标在**备注**列的，课程性质那列写的是
    「选修（不少于8学分）」，所以两处都要看。
    """
    nature = Nature.REQUIRED
    if "限选" in nature_text or "限选" in remark or "限选" in name:
        nature = Nature.RESTRICTED
    elif "选修" in nature_text:
        nature = Nature.ELECTIVE

    for keyword, category in NATURE_CATEGORY:
        if keyword in nature_text:
            return category, nature
    if any(word in name for word in PRACTICE_KEYWORDS):
        return Category.PRACTICE, nature
    if "公共基础" in category_text or "公共" in nature_text:
        return Category.PUBLIC, nature
    if "专业课程" in category_text:
        return Category.EXTEND, nature
    return None, nature


def _number(text: str) -> float:
    cleaned = (text or "").strip().replace("，", "").replace(" ", "")
    if not cleaned:
        return 0.0
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def parse_upload(
    payload: bytes,
    filename: str,
    *,
    library: list[Course] | None = None,
    college_id: int | None = None,
) -> ImportPreview:
    """解析上传的方案，返回预览。不写库。"""
    import docx
    import io

    data, name = convert_to_docx(payload, filename)
    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001 —— python-docx 的异常类型不稳定
        raise ImportError_("这个文件打不开，可能已损坏或不是 Word 文档") from exc

    index = find_schedule_table(document)
    table = document.tables[index]
    start = _first_course_row(table)

    by_name = {c.name.strip(): c for c in (library or [])}
    by_code = {c.code.strip(): c for c in (library or []) if c.code}

    courses: list[ImportedCourse] = []
    warnings: list[str] = []

    for row_index, row in enumerate(table.rows[start:], start=start):
        cells = [c.text.strip().replace("\n", "") for c in row.cells]
        if len(cells) < 16:
            continue
        category_text, nature_text, code, course_name = cells[0], cells[1], cells[2], cells[3]
        if not course_name or course_name in SKIP_NAMES:
            continue
        if nature_text in SKIP_NAMES or code in SKIP_NAMES:
            continue
        if category_text in SKIP_CATEGORIES:
            continue

        category, nature = _classify(category_text, nature_text, course_name, cells[15])
        item = ImportedCourse(
            row=row_index + 1,
            name=course_name,
            code=code,
            category=category,
            nature=nature,
            credits=_number(cells[4]),
            theory_hours=int(_number(cells[6])),
            practice_hours=int(_number(cells[7])),
            exam=cells[8],
            remark=cells[15],
        )
        if category is None:
            item.category = Category.EXTEND
            item.issues.append(f"认不出课程类别（原文「{category_text}/{nature_text}」），暂按专业拓展")

        # 对课程库：公共课和群课要锁定，专业端不能改
        matched = by_code.get(code) or by_name.get(course_name)
        if matched is not None:
            item.matched_course_id = matched.id
            item.locked = matched.locked
            if matched.locked:
                drift = []
                if matched.credits != item.credits:
                    drift.append(f"学分 {item.credits}→{matched.credits}")
                if matched.theory_hours != item.theory_hours:
                    drift.append(f"理论 {item.theory_hours}→{matched.theory_hours}")
                if matched.practice_hours != item.practice_hours:
                    drift.append(f"实践 {item.practice_hours}→{matched.practice_hours}")
                # 不要就地改掉 item——预览表要显示文件里的原值，
                # 把课程库的值另记一份，写库时再按 keep_locked 选。
                item.library_values = {
                    "credits": matched.credits,
                    "theory_hours": matched.theory_hours,
                    "practice_hours": matched.practice_hours,
                    "exam": matched.exam,
                    "category": matched.category,
                    "nature": matched.nature,
                }
                if drift:
                    item.issues.append(
                        "公共课/群课，和课程库不一致（保留锁定课时按课程库取值）："
                        + "，".join(drift)
                    )

        for offset in range(6):
            raw = cells[9 + offset]
            if not raw.strip():
                continue
            try:
                slot = parse_cell(raw, semester=offset + 1)
            except ScheduleParseError as exc:
                item.issues.append(f"第{offset + 1}学期「{raw}」看不懂：{exc}")
                continue
            if slot.is_empty:
                continue
            item.schedules.append(
                ImportedSchedule(
                    semester=slot.semester, raw=raw, weekly_hours=slot.weekly_hours,
                    marks=slot.marks, start_week=slot.start_week,
                    end_week=slot.end_week, weeks=slot.weeks,
                )
            )

        if item.credits <= 0 and item.theory_hours + item.practice_hours <= 0:
            item.issues.append("学分和学时都是 0，可能不是课程行")
        courses.append(item)

    if not courses:
        raise ImportError_("找到了进程表，但一行课程也没解析出来，请检查表头是否被改过")

    seen: dict[str, int] = {}
    for item in courses:
        if item.name in seen:
            item.issues.append(f"与第 {seen[item.name]} 行重名")
        seen[item.name] = item.row

    return ImportPreview(
        source_name=name,
        table_index=index,
        courses=courses,
        warnings=warnings,
        elective_quotas=_read_quotas(document, table),
    )


def _read_quotas(document, schedule_table) -> dict[str, dict]:
    """选修组的计划值。见 Plan.elective_quotas 的说明。"""
    import re

    structure_category = {
        "公共基础课": Category.PUBLIC, "专业基础课": Category.BASIC,
        "专业核心课": Category.CORE, "专业拓展课": Category.EXTEND,
        "集中实践课": Category.PRACTICE,
    }
    quotas: dict[str, dict] = {}
    for table in document.tables:
        try:
            header = " ".join(c.text for c in table.rows[0].cells)
        except IndexError:
            continue
        # 附表1 的表头里也有「教学周及周学时分配」，光匹配「学时分配」会撞上它。
        # 附表2 独有的是「门数」。
        if "课程类别" not in header or "门数" not in header.replace(" ", ""):
            continue
        if "教学周" in header:
            continue
        for row in table.rows[2:]:
            cells = [c.text.strip().replace("\n", "") for c in row.cells]
            if len(cells) < 8:
                continue
            category = structure_category.get(cells[1])
            if category is None or "选修" not in cells[2]:
                continue
            quotas[category.value] = {
                "count": _number(cells[3]), "credits": _number(cells[4]),
                "theory_hours": _number(cells[5]), "practice_hours": _number(cells[6]),
                "total_hours": _number(cells[7]),
            }
        break

    for row in schedule_table.rows:
        cells = [c.text.strip().replace("\n", "") for c in row.cells]
        if len(cells) < 4 or "选修" not in cells[1]:
            continue
        matched = re.search(r"不少于\s*([\d.]+)\s*学分", cells[1])
        if matched is None:
            continue
        category, _ = _classify(cells[0], cells[1], cells[3])
        if category is not None and category.value in quotas:
            quotas[category.value]["min_credits"] = float(matched.group(1))
    return quotas


# --------------------------------------------------------------------------
# 写库
# --------------------------------------------------------------------------


def apply_preview(
    db: Session,
    plan: Plan,
    preview: ImportPreview,
    *,
    mode: str = "replace",
    keep_locked: bool = True,
) -> dict[str, int]:
    """把确认过的预览写进方案。

    `keep_locked` 保留方案里已有的公共课和群课——导入的旧方案里这些课
    很可能和今年的课程库对不上，直接覆盖会让公共课锁定失效。
    """
    if mode not in ("replace", "append"):
        raise ImportError_("mode 只能是 replace 或 append")

    kept: list[PlanCourse] = []
    if mode == "replace":
        if keep_locked:
            kept = [c for c in plan.courses if c.locked]
        existing_names = {c.name.strip() for c in kept}
        for course in list(plan.courses):
            if course not in kept:
                db.delete(course)
        db.flush()
    else:
        existing_names = {c.name.strip() for c in plan.courses}

    added = skipped = 0
    order = max((c.sort_order for c in kept), default=-1) + 1
    for item in preview.courses:
        if item.name.strip() in existing_names:
            skipped += 1
            continue
        values = item.resolved(keep_locked=keep_locked)
        course = PlanCourse(
            plan_id=plan.id,
            course_id=item.matched_course_id,
            name=item.name,
            code=item.code,
            category=values["category"] or Category.EXTEND,
            nature=values["nature"],
            credits=values["credits"],
            theory_hours=values["theory_hours"],
            practice_hours=values["practice_hours"],
            exam=values["exam"],
            remark=item.remark,
            # keep_locked=False 时按文件原值写，这门课就不再是"跟着课程库走"的了，
            # 否则下次核查 R07 会拿课程库的值来比，一定报不一致。
            locked=item.locked and keep_locked,
            sort_order=order,
        )
        course.schedules = [
            PlanCourseSchedule(
                semester=s.semester, weekly_hours=s.weekly_hours, marks=s.marks,
                start_week=s.start_week, end_week=s.end_week, weeks=s.weeks,
                raw_text=s.raw,
            )
            for s in item.schedules
        ]
        db.add(course)
        existing_names.add(item.name.strip())
        order += 1
        added += 1

    if preview.elective_quotas:
        plan.elective_quotas = {**(plan.elective_quotas or {}), **preview.elective_quotas}

    db.flush()
    from .services.plans import _resequence

    _resequence(plan)
    db.flush()
    return {"added": added, "skipped": skipped, "kept_locked": len(kept)}
