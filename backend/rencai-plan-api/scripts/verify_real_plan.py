"""拿一份真实方案走完整流程，检查系统算的数和文件自报的一致。

    python3 scripts/verify_real_plan.py 方案.doc [材料.docx]

单元测试覆盖的是各个零件，这个脚本覆盖的是「把真文件丢进去会怎样」：
导入 → 传材料 → 替换材料 → 核查 → 对账 → 批量导出 → 检查归档 zip。
换一份新方案，或者改了导入/导出/规则之后跑一次最省心。

EXPECT 里是环境监测技术 2026 级那份的数（取自原件附表2），换文件要改。
"""

from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

#: 原件附表2「主要数据」自己写的数。系统算出来必须一模一样。
EXPECT = {
    "总学分": ("credits", 145.5),
    "总学时": ("total_hours", 2579),
    "实践占比": ("practice_ratio", 52.85),
    "公共基础占比": ("public_ratio", 35.67),
    "选修占比": ("elective_ratio", 16.29),
}

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    plan_file = Path(sys.argv[1])
    if not plan_file.is_file():
        print(f"找不到文件：{plan_file}")
        return 2

    run = Path(tempfile.mkdtemp(prefix="verify-plan-"))
    os.environ.update(
        DATABASE_URL=f"sqlite:///{run}/app.db",
        UPLOAD_ROOT=str(run / "uploads"),
        SECRET_KEY="verify-only",
        BCRYPT_ROUNDS="4",
        AUTO_CREATE_TABLES="1",
    )
    sys.path.insert(0, str(ROOT))

    from fastapi.testclient import TestClient

    from app import seed
    from app.main import app

    try:
        seed.main()
        client = TestClient(app)

        def login(user: str) -> dict[str, str]:
            res = client.post(
                "/login", json={"username": user, "password": seed.DEFAULT_PASSWORD}
            )
            return {"Authorization": f"Bearer {res.json()['token']}"}

        lead, admin = login("liling"), login("zhouning")
        failures: list[str] = []

        # ---- 导入 ----
        preview = client.post(
            "/plans/1/import/preview",
            files={"file": (plan_file.name, plan_file.read_bytes(), "application/msword")},
            headers=lead,
        ).json()
        if "detail" in preview:
            print(f"导入失败：{preview['detail']}")
            return 1
        print(
            f"导入预览：{preview['total']} 门课，"
            f"{preview['with_issues']} 门待确认，警告 {len(preview['warnings'])} 条"
        )
        for warning in preview["warnings"]:
            print(f"   ⚠ {warning}")

        applied = client.post(
            f"/plans/1/import/apply?token={preview['token']}"
            "&mode=replace&keep_locked=false",
            headers=lead,
        ).json()
        print(f"写入：{applied}")

        # ---- 材料：上传 + 替换（验证旧文件不残留） ----
        material = (
            Path(sys.argv[2]).read_bytes() if len(sys.argv) > 2 else b"PK\x03\x04placeholder"
        )
        client.post(
            "/plans/1/files?kind=调研报告",
            files={"file": ("专业调研报告.docx", material, "application/octet-stream")},
            headers=lead,
        )
        folder = run / "uploads" / "1"
        before = len(list(folder.iterdir()))
        client.post(
            "/plans/1/files?kind=调研报告",
            files={"file": ("专业调研报告v2.docx", material + b"v2", "application/octet-stream")},
            headers=lead,
        )
        after = len(list(folder.iterdir()))
        print(f"替换材料后磁盘文件数：{before} → {after}")
        if after != before:
            failures.append(f"替换材料没删旧文件（{before} → {after}）")

        # ---- 核查 ----
        check = client.post("/plans/1/check", headers=lead).json()
        print(f"核查：共 {check['total']} 条，拦截 {check['blocking']} 条")
        for issue in check["issues"]:
            if issue["level"] == "warning":
                print(f"   提示 {issue['code']}  {issue['message']}")

        # ---- 对账：系统算的 vs 文件自报的 ----
        summary = client.get("/plans/1", headers=lead).json()["summary"]
        print("对账（系统 / 原件附表2）：")
        for label, (key, want) in EXPECT.items():
            got = summary[key]
            if key.endswith("_ratio"):
                got = round(got * 100, 2)
            ok = abs(got - want) < 0.05
            print(f"   {'✓' if ok else '✗'} {label}: {got} / {want}")
            if not ok:
                failures.append(f"{label} 对不上：系统 {got}，原件 {want}")

        # ---- 批量导出 ----
        batch = client.get("/plans/export/batch?status=all", headers=admin)
        if batch.status_code != 200:
            failures.append(f"批量导出失败：{batch.status_code}")
        else:
            bundle = zipfile.ZipFile(io.BytesIO(batch.content))
            names = bundle.namelist()
            print(f"批量导出：{len(batch.content) // 1024} KB")
            for name in names:
                print(f"   {name}")
            if not any("配套材料" in n for n in names):
                failures.append("归档 zip 里没有配套材料")
            if any("MaterialKind" in n for n in names):
                failures.append("材料文件名里漏出了枚举名")
            if "材料缺失清单.txt" in names:
                failures.append(
                    "有材料在磁盘上找不到：\n"
                    + bundle.read("材料缺失清单.txt").decode()
                )

        print()
        if failures:
            print(f"失败 {len(failures)} 项：")
            for item in failures:
                print(f"   ✗ {item}")
            return 1
        print("全部通过")
        return 0
    finally:
        shutil.rmtree(run, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
