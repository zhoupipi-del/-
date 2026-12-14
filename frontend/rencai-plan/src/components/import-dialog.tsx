/**
 * 导入旧方案（两步：预览 → 确认写入）。
 *
 * 为什么不一步到位：解析老 Word 一定会有猜错的地方——课程类别靠表头
 * 和"小计"行推断、限选写在备注列、网络课程的周学时×周数对不上总学时。
 * 先让人看一眼再写库，比写完再改便宜。
 */

import { useState } from "react";
import { toast } from "sonner";
import { plans as planApi, type ImportPreview } from "@/lib/api";
import { keys, useApiMutation } from "@/lib/queries";
import { Badge, Button, Modal, fieldClass } from "./ui";

export function ImportDialog({
  open,
  planId,
  onClose,
}: {
  open: boolean;
  planId: number;
  onClose: () => void;
}) {
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [mode, setMode] = useState<"replace" | "append">("replace");
  const [keepLocked, setKeepLocked] = useState(true);

  const upload = useApiMutation((file: File) => planApi.importPreview(planId, file), {
    onDone: (result) => {
      setPreview(result);
      toast.success(`解析出 ${result.total} 门课${result.with_issues ? `，${result.with_issues} 门要确认` : ""}`);
    },
  });

  const apply = useApiMutation(
    () => planApi.importApply(planId, (preview as ImportPreview).token, mode, keepLocked),
    {
      invalidate: [keys.plan(planId), keys.board()],
      onDone: (result) => {
        toast.success(
          `已写入 ${result.added} 门课${result.kept_locked ? `，保留 ${result.kept_locked} 门锁定课` : ""}`,
        );
        close();
      },
    },
  );

  const close = () => {
    setPreview(null);
    onClose();
  };

  return (
    <Modal open={open} title="导入旧方案" onClose={close} wide>
      {!preview ? (
        <div className="space-y-3">
          <p className="text-sm text-muted">
            传上一年的人才培养方案（.doc 或 .docx），系统找到附表1 的教学进程表并解析。
            解析结果先给你看，确认了才写库。
          </p>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="inline-flex h-11 cursor-pointer items-center rounded-md border border-line px-4 text-sm hover:bg-line/20">
              {upload.isPending ? "解析中…" : "选择文件"}
              <input
                type="file"
                accept=".doc,.docx"
                className="sr-only"
                disabled={upload.isPending}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (file) upload.mutate(file);
                }}
              />
            </label>
            <Button
              type="button"
              tone="quiet"
              className="text-xs"
              onClick={() => planApi.downloadImportTemplate()}
            >
              📥 下载标准导入模板 (CSV)
            </Button>
          </div>
          <p className="text-xs text-muted">.doc 要在服务器上转一次格式，可能要等十几秒。</p>
        </div>
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <span>{preview.source_name}</span>
            <Badge tone={preview.needs_review ? "warn" : "ok"}>
              {preview.total} 门课 · {preview.with_issues} 门待确认
            </Badge>
          </div>

          {preview.warnings.length ? (
            <ul className="space-y-1 rounded-md bg-inset px-3 py-2 text-xs text-warn">
              {preview.warnings.map((text, i) => (
                <li key={i}>· {text}</li>
              ))}
            </ul>
          ) : null}

          {Object.keys(preview.elective_quotas).length ? (
            <p className="text-xs text-muted">
              读到选修组计划值：
              {Object.entries(preview.elective_quotas)
                .map(([group, q]) => `${group}（${q.count ?? "?"}门/${q.credits ?? "?"}学分）`)
                .join("，")}
              。小计会按这些数算，和原件一致。
            </p>
          ) : null}

          <div className="max-h-72 overflow-auto rounded-md border border-line">
            <table className="w-full min-w-[720px] border-collapse text-left text-xs">
              <thead className="sticky top-0 bg-inset text-muted">
                <tr>
                  {["行", "课程名称", "类别", "性质", "学分", "理论", "实践", "学期", "问题"].map((h) => (
                    <th key={h} className="px-2 py-1.5 font-medium">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {preview.courses.map((course) => (
                  <tr
                    key={course.row}
                    className={`border-t border-line ${course.issues.length ? "bg-warn/5" : ""}`}
                  >
                    <td className="px-2 py-1 tabular-nums text-muted">{course.row}</td>
                    <td className="px-2 py-1">{course.name}</td>
                    <td className="px-2 py-1">
                      {course.category ?? <span className="text-danger">未识别</span>}
                    </td>
                    <td className="px-2 py-1">{course.nature}</td>
                    {/* 显示文件里的原值；和课程库冲突的并排标出来，勾了「保留锁定课」才按右边写 */}
                    {(["credits", "theory_hours", "practice_hours"] as const).map((key) => {
                      const mine = course[key];
                      const lib = course.library_values?.[key];
                      const differs = keepLocked && lib !== undefined && lib !== mine;
                      return (
                        <td key={key} className="whitespace-nowrap px-2 py-1 tabular-nums">
                          <span className={differs ? "text-muted line-through" : ""}>{mine}</span>
                          {differs ? <span className="ml-1 text-warn">→{lib}</span> : null}
                        </td>
                      );
                    })}
                    <td className="px-2 py-1">
                      {course.schedules.map((s) => `${s.semester}:${s.text}`).join(" ")}
                    </td>
                    <td className="px-2 py-1 text-warn">{course.issues.join("；")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap items-end gap-3">
            <label className="text-sm">
              <span className="mb-1 block text-muted">写入方式</span>
              <select
                className={fieldClass}
                value={mode}
                onChange={(e) => setMode(e.target.value as "replace" | "append")}
              >
                <option value="replace">替换现有进程表</option>
                <option value="append">追加到现有进程表</option>
              </select>
            </label>
            <label className="flex h-11 items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={keepLocked}
                onChange={(e) => setKeepLocked(e.target.checked)}
              />
              保留锁定的公共课（用课程库的值，不用文件里的）
              <span className="text-xs text-muted">
                — 归档旧方案时取消勾选，按文件原样写
              </span>
            </label>
          </div>

          <div className="flex justify-end gap-2">
            <Button tone="ghost" onClick={() => setPreview(null)}>
              换个文件
            </Button>
            <Button tone="primary" disabled={apply.isPending} onClick={() => apply.mutate(undefined)}>
              {apply.isPending ? "写入中…" : "确认写入"}
            </Button>
          </div>
        </div>
      )}
    </Modal>
  );
}
