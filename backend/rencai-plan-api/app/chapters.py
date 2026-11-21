"""十个章节的字段键，与前端 `Chapters` 类型一一对应。"""

from __future__ import annotations

ENTRY = "entry"  # 入学要求
YEARS = "years"  # 修业年限
AWARD = "award"  # 学历
INDUSTRY = "industry"  # 面向产业
POSTS = "posts"  # 就业岗位
GOAL = "goal"  # 培养目标
SPEC_QUALITY = "specQuality"  # 素质规格
SPEC_KNOWLEDGE = "specKnowledge"  # 知识规格
SPEC_ABILITY = "specAbility"  # 能力规格
CURRICULUM = "curriculum"  # 课程设置及要求
SCHEDULE_NOTE = "scheduleNote"  # 教学进程说明
FACULTY = "faculty"  # 师资队伍
FACILITY = "facility"  # 教学设施
RESOURCE = "resource"  # 教学资源
QA = "qa"  # 质量保障
GRADUATION = "graduation"  # 毕业要求
CERT_NOTE = "certNote"  # 证书置换说明
APPENDIX = "appendix"  # 附录

ALL_KEYS: tuple[str, ...] = (
    ENTRY,
    YEARS,
    AWARD,
    INDUSTRY,
    POSTS,
    GOAL,
    SPEC_QUALITY,
    SPEC_KNOWLEDGE,
    SPEC_ABILITY,
    CURRICULUM,
    SCHEDULE_NOTE,
    FACULTY,
    FACILITY,
    RESOURCE,
    QA,
    GRADUATION,
    CERT_NOTE,
    APPENDIX,
)

#: 实施保障的四个子项，R22 用
SUPPORT_FIELDS: tuple[tuple[str, str], ...] = (
    ("师资队伍", FACULTY),
    ("教学设施", FACILITY),
    ("教学资源", RESOURCE),
    ("质量保障", QA),
)


def empty() -> dict[str, str]:
    return {key: "" for key in ALL_KEYS}
