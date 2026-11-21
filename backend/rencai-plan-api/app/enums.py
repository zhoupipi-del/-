"""业务枚举。值与前端 `src/lib/model.ts` 保持一致，不要随意改字面量。"""

from __future__ import annotations

import enum


class Role(str, enum.Enum):
    ADMIN = "admin"  # 教务处管理员
    COLLEGE = "college"  # 二级学院管理员
    MAJOR = "major"  # 专业负责人


class Category(str, enum.Enum):
    PUBLIC = "公共基础"
    BASIC = "专业基础"
    CORE = "专业核心"
    EXTEND = "专业拓展"
    PRACTICE = "集中实践"


class Nature(str, enum.Enum):
    REQUIRED = "必修"
    RESTRICTED = "限选"
    ELECTIVE = "选修"


class PlanStatus(str, enum.Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    RETURNED = "returned"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class MaterialKind(str, enum.Enum):
    NOTE = "编制说明"
    RESEARCH = "调研报告"
    STANDARD = "课程标准"


class IssueLevel(str, enum.Enum):
    ERROR = "error"  # 拦截级，有则不能提交
    WARNING = "warning"  # 提示级


class IssueTab(str, enum.Enum):
    """核查结果定位到编辑器的哪个标签页。"""

    CHAPTERS = "chapters"
    ABILITY = "ability"
    TABLE = "table"
    DESC = "desc"
    FILES = "files"


#: 类别在附表中的固定顺序
CATEGORY_ORDER: tuple[Category, ...] = (
    Category.PUBLIC,
    Category.BASIC,
    Category.CORE,
    Category.EXTEND,
    Category.PRACTICE,
)
