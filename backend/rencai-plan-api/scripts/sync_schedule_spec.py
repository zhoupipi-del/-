"""把 shared/schedule-spec.json 里的常量生成到前后端源码里。

进程表解析器前后端各有一份实现（TS 一份、Py 一份），这是有意为之：
前端要边输边校验，不能等提交到后端才报错。代价是两份代码可能走偏。

常量表（符号含义、全角映射、别名、周次边界）是最容易悄悄走偏的部分——
它们是纯数据，谁改一边都不会有任何编译错误。所以不让人手写：从 spec
生成，写进两边源码里一对标记注释之间。

    python3 scripts/sync_schedule_spec.py          # 生成
    python3 scripts/sync_schedule_spec.py --check  # 只检查，不一致就非零退出（CI 用）

行为上的一致由 tests/test_schedule_contract.py 保证，见那里的说明。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "shared" / "schedule-spec.json"

BEGIN = "GENERATED-BEGIN schedule-spec"
END = "GENERATED-END schedule-spec"


def load_spec() -> dict:
    data = json.loads(SPEC.read_text(encoding="utf-8"))
    for key in ("markMeanings", "normalize", "markAliases"):
        data[key] = {k: v for k, v in data[key].items() if not k.startswith("$")}
    return data


def py_block(spec: dict) -> str:
    def table(mapping: dict[str, str], indent: str = "    ") -> str:
        return "\n".join(f'{indent}{k!r}: {v!r},' for k, v in mapping.items())

    return f'''#: 学校在附表1 注 3 里定义的符号。
MARK_MEANINGS: dict[str, str] = {{
{table(spec["markMeanings"])}
}}

MARKS: tuple[str, ...] = tuple(MARK_MEANINGS)

#: 全角转半角，外加几种常见的波折号写法
_NORMALIZE = {{
{table(spec["normalize"])}
}}

#: 历史数据里出现过的等价写法
_MARK_ALIASES = {{
{table(spec["markAliases"])}
}}

#: 周次的合法范围。{spec["weekBounds"]["$comment"]}
MIN_WEEK = {spec["weekBounds"]["min"]}
MAX_WEEK = {spec["weekBounds"]["max"]}'''


def ts_block(spec: dict) -> str:
    def table(mapping: dict[str, str]) -> str:
        return "\n".join(f'  "{k}": "{v}",' for k, v in mapping.items())

    return f'''/** 符号含义来自方案附表1 的注 3，不是通用约定。 */
export const MARK_MEANINGS: Record<string, string> = {{
{table(spec["markMeanings"])}
}};

export const MARKS = Object.keys(MARK_MEANINGS);

const NORMALIZE: Record<string, string> = {{
{table(spec["normalize"])}
}};

/** 历史数据里出现过的等价写法。 */
const ALIASES: Record<string, string> = {{
{table(spec["markAliases"])}
}};

/** 周次的合法范围。{spec["weekBounds"]["$comment"]} */
export const MIN_WEEK = {spec["weekBounds"]["min"]};
export const MAX_WEEK = {spec["weekBounds"]["max"]};'''


def splice(path: Path, block: str, comment: str) -> tuple[bool, str]:
    """把 block 塞进两条标记注释之间。返回（是否有变化，新内容）。"""
    text = path.read_text(encoding="utf-8")
    begin = f"{comment} {BEGIN}"
    end = f"{comment} {END}"
    if begin not in text or end not in text:
        raise SystemExit(
            f"{path} 里找不到生成标记。请加上：\n  {begin}\n  （内容）\n  {end}"
        )
    head = text[: text.index(begin) + len(begin)]
    tail = text[text.index(end) :]
    merged = f"{head}\n{block}\n{tail}"
    return merged != text, merged


def main() -> int:
    check = "--check" in sys.argv
    spec = load_spec()
    targets = [
        (ROOT / "app" / "schedule.py", py_block(spec), "#"),
        (frontend_schedule(), ts_block(spec), "//"),
    ]

    stale = []
    for path, block, comment in targets:
        if path is None:
            continue
        changed, merged = splice(path, block, comment)
        if not changed:
            continue
        if check:
            stale.append(path)
        else:
            path.write_text(merged, encoding="utf-8")
            print(f"已更新 {path.relative_to(path.parent.parent.parent)}")

    if check and stale:
        print("以下文件和 shared/schedule-spec.json 不一致：")
        for path in stale:
            print(f"  - {path}")
        print("\n跑 `make sync-schedule` 重新生成。")
        return 1
    if check:
        print("前后端常量与 spec 一致")
    elif not stale:
        print("已是最新")
    return 0


def frontend_schedule() -> Path | None:
    """按约定的相对位置找前端；找不到就只同步后端。

    单仓库布局：<repo>/backend/rencai-plan-api 与 <repo>/frontend/rencai-plan。
    """
    for candidate in (
        ROOT.parent.parent / "frontend" / "rencai-plan" / "src" / "lib" / "schedule.ts",
        ROOT.parent / "rencai-plan" / "src" / "lib" / "schedule.ts",
        ROOT.parent / "frontend" / "rencai-plan" / "src" / "lib" / "schedule.ts",
    ):
        if candidate.is_file():
            return candidate
    print("（没找到前端仓库，只同步后端。前端请在它自己的仓库里跑同名脚本）")
    return None


if __name__ == "__main__":
    raise SystemExit(main())
