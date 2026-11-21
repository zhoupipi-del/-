import { toast } from "sonner";
import { plans as planApi, type PlanDetail } from "@/lib/api";
import { keys, useApiMutation } from "@/lib/queries";
import { Panel } from "../ui";

export function Materials({ plan, editable }: { plan: PlanDetail; editable: boolean }) {
  const core = plan.courses.filter((c) => c.category === "专业核心");
  const upload = useApiMutation(
    ({ kind, file, courseName }: { kind: string; file: File; courseName: string }) =>
      planApi.uploadFile(plan.id, kind, file, courseName),
    { success: "已上传", invalidate: [keys.plan(plan.id), keys.board()] },
  );
  const remove = useApiMutation((fileId: number) => planApi.removeFile(plan.id, fileId), {
    success: "已删除",
    invalidate: [keys.plan(plan.id), keys.board()],
  });
  const downloadFile = useApiMutation(({ fileId, label }: { fileId: number; label: string }) =>
    planApi.downloadFile(plan.id, fileId, label),
  );

  const find = (kind: string, courseName = "") =>
    plan.files.find((f) => f.kind === kind && f.course_name === courseName);

  const Slot = ({
    kind,
    courseName = "",
    label,
  }: {
    kind: string;
    courseName?: string;
    label: string;
  }) => {
    const file = find(kind, courseName);
    return (
      <div className="flex items-center justify-between gap-3 rounded-md border border-line px-3 py-2">
        <div className="min-w-0">
          <p className="truncate text-sm">{label}</p>
          <p className="truncate text-xs text-muted">
            {file ? `${file.file_name} · ${Math.round(file.size_bytes / 1024)} KB` : "未上传"}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {/* 下载不分角色：教务处审的时候要能打开看，不然「已上传」只是个勾 */}
          {file ? (
            <button
              type="button"
              className="text-xs text-accent hover:underline"
              onClick={() => downloadFile.mutate({ fileId: file.id, label: file.file_name })}
            >
              下载
            </button>
          ) : null}
          {editable ? (
            <label className="inline-flex h-9 cursor-pointer items-center rounded-md border border-line px-3 text-xs">
              {file ? "替换" : "上传"}
              <input
                type="file"
                className="sr-only"
                onChange={(e) => {
                  const picked = e.target.files?.[0];
                  e.target.value = "";
                  if (!picked) return;
                  if (picked.size <= 0) {
                    toast.error("空文件不能当作材料");
                    return;
                  }
                  upload.mutate({ kind, file: picked, courseName });
                }}
              />
            </label>
          ) : null}
          {editable && file ? (
            <button
              type="button"
              className="text-xs text-danger hover:underline"
              onClick={() => remove.mutate(file.id)}
            >
              删
            </button>
          ) : null}
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">空文件不算已上传。复制上一年方案时不带材料，需重新上传。</p>
      <Panel className="space-y-2">
        <p className="text-sm font-medium">方案级材料</p>
        <Slot kind="编制说明" label="编制说明" />
        <Slot kind="调研报告" label="专业调研报告" />
      </Panel>
      <Panel className="space-y-2">
        <p className="text-sm font-medium">核心课课程标准（每门一份）</p>
        {core.map((course) => (
          <Slot key={course.id} kind="课程标准" courseName={course.name} label={course.name} />
        ))}
        {!core.length ? <p className="text-sm text-muted">还没有专业核心课。</p> : null}
      </Panel>
    </div>
  );
}
