"""从真实方案里抽出所有学期单元格，连同边界/错误用例，生成契约用例集。

    python3 scripts/build_schedule_corpus.py 方案.docx

输出 shared/schedule-corpus.json。前后端的测试都读它，CI 还会把两边
跑出来的结果逐条对比（见 tests/test_schedule_contract.py）。

用例的期望值是拿**当前后端实现**跑出来的，所以这份用例集证明不了
"解析得对"——它保证的是两件别的事：

1. 前后端不会走偏（两边跑同一份，结果必须一字不差）
2. 改解析器不会悄悄改掉已有行为（期望值变了就得在 diff 里解释为什么）

"解析得对"由另外两样东西保证：真实方案导入导出 roundtrip 逐表对比，
以及 scripts/verify_real_plan.py 里和原件附表2 自报数字的对账。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "shared" / "schedule-corpus.json"

#: 真实文件里不会有、但必须钉住的用例
SYNTHETIC = [
    "",
    "   ",
    "2(2-19)",  # 半角括号
    "2（2-19）",  # 全角，应与上一条等价
    "2（2—19）",  # 破折号
    "2（2~19）",  # 波浪号
    "2＋※（2-19）",  # 全角加号
    "2•（2-19）",  # 历史数据里的 • 应按 ● 处理
    "2▲（2-19）",  # ▲ 按 △ 处理
    "　2（2-19）　",  # 全角空格包裹
    "2（30）",  # 周次上界
    "2（1）",  # 周次下界
]

#: 必须报错的用例。错的要稳定地错，不能某天悄悄变成能解析。
INVALID = [
    "2（0-19）",  # 周次下界外
    "2（2-31）",  # 周次上界外
    "2（19-2）",  # 止周小于起周
    "2（abc）",  # 括号里不是周次
    "abc",  # 整个看不懂
    "2（2-19）x",  # 尾巴上有垃圾
]


def extract(docx_path: Path) -> list[str]:
    from docx import Document

    from app.importer import _first_course_row, find_schedule_table

    doc = Document(str(docx_path))
    table = doc.tables[find_schedule_table(doc)]
    # 从第一行课程开始取，否则会把三行合并表头（「第一学年」「一学期」…）
    # 当成数据格收进来——那些本来就不该送进解析器。
    start = _first_course_row(table)
    found: list[str] = []
    for row in table.rows[start:]:
        cells = [c.text.strip() for c in row.cells]
        if len(cells) >= 15:
            found.extend(c.strip() for c in cells[9:15] if c.strip())
    return found


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from app.schedule import ScheduleParseError, format_cell, parse_cell

    real: list[str] = []
    if len(sys.argv) > 1:
        real = extract(Path(sys.argv[1]))
        print(f"从文件里取到 {len(real)} 个单元格，去重后 {len(set(real))} 种")
    elif OUT.is_file():
        real = [c["input"] for c in json.loads(OUT.read_text())["cases"] if c["real"]]
        print(f"沿用已有用例集里的 {len(real)} 种真实写法")

    cases = []
    seen: set[str] = set()

    def add(text: str, is_real: bool) -> None:
        if text in seen:
            return
        seen.add(text)
        entry: dict = {"input": text, "real": is_real}
        try:
            slot = parse_cell(text, semester=1)
        except ScheduleParseError as exc:
            entry["error"] = True
            entry["$why"] = str(exc)[:60]
        else:
            entry["error"] = False
            entry["parsed"] = {
                "weeklyHours": slot.weekly_hours,
                "marks": slot.marks,
                "startWeek": slot.start_week,
                "endWeek": slot.end_week,
                "weeks": slot.weeks,
                "weekCount": slot.week_count,
                "computedHours": slot.computed_hours,
                "isEmpty": slot.is_empty,
            }
            entry["formatted"] = format_cell(slot)
        cases.append(entry)

    for text in sorted(set(real)):
        add(text, True)
    for text in SYNTHETIC + INVALID:
        add(text, False)

    payload = {
        "$comment": "由 scripts/build_schedule_corpus.py 生成。前后端测试都读它。",
        "version": 1,
        "cases": cases,
    }
    OUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    ok = sum(1 for c in cases if not c["error"])
    print(f"写入 {OUT.relative_to(ROOT)}：{len(cases)} 条（{ok} 条可解析，{len(cases) - ok} 条应报错）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
