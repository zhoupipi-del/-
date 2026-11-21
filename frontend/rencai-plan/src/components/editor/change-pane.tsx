import { useState } from "react";
import { plans as planApi, type PlanDetail } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { keys, useApiMutation } from "@/lib/queries";
import { Button, Field, Modal, Panel, areaClass } from "../ui";

export function ChangePane({ plan }: { plan: PlanDetail }) {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [diff, setDiff] = useState<Awaited<ReturnType<typeof planApi.diff>> | null>(null);

  const start = useApiMutation(() => planApi.startChange(plan.id, reason), {
    success: "新版本已生成",
    invalidate: [keys.plans(), keys.board()],
    onDone: () => setOpen(false),
  });
  const loadDiff = useApiMutation(() => planApi.diff(plan.id), { onDone: setDiff });

  const isOwner = user?.role === "major" && user.major_id === plan.major_id;

  return (
    <div className="space-y-4">
      {plan.change_reason ? (
        <Panel>
          <p className="text-sm">本版本变更理由：{plan.change_reason}</p>
        </Panel>
      ) : null}

      <div className="flex flex-wrap gap-2">
        {isOwner && plan.status === "published" ? (
          <Button tone="primary" onClick={() => setOpen(true)}>
            发起变更
          </Button>
        ) : null}
        <Button
          tone="quiet"
          disabled={loadDiff.isPending}
          onClick={() => loadDiff.mutate(undefined)}
        >
          {loadDiff.isPending ? "对比中…" : "与上一版本对比"}
        </Button>
      </div>

      {diff ? <DiffView diff={diff} /> : null}

      <Modal open={open} title="发起变更" onClose={() => setOpen(false)}>
        <Field label="变更理由（会写进变更登记表）">
          <textarea
            className={areaClass}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        </Field>
        <p className="mt-2 text-xs text-muted">
          会复制出新版本草稿，配套材料需要重新上传。教务处确认后旧版归档。
        </p>
        <div className="mt-4 flex justify-end gap-2">
          <Button tone="ghost" onClick={() => setOpen(false)}>
            取消
          </Button>
          <Button
            tone="primary"
            disabled={!reason.trim() || start.isPending}
            onClick={() => start.mutate(undefined)}
          >
            生成新版本
          </Button>
        </div>
      </Modal>
    </div>
  );
}

function DiffView({ diff }: { diff: NonNullable<Awaited<ReturnType<typeof planApi.diff>>> }) {
  return (
    <div className="space-y-3">
      <Panel>
        <p className="text-sm">
          v{diff.from.version} → v{diff.to.version}
        </p>
        <p className="mt-1 text-sm text-muted">{diff.text}</p>
      </Panel>

      {diff.summary.length ? (
        <Panel>
          <p className="mb-2 text-sm font-medium">汇总变化</p>
          <div className="flex flex-wrap gap-4 text-sm tabular-nums">
            {diff.summary.map((item) => (
              <span key={item.field}>
                {item.field} {item.before} → {item.after}
                <span className={item.delta > 0 ? "ml-1 text-ok" : "ml-1 text-danger"}>
                  ({item.delta > 0 ? "+" : ""}
                  {item.delta})
                </span>
              </span>
            ))}
          </div>
        </Panel>
      ) : null}

      {(["added", "removed", "changed"] as const).map((key) => {
        const rows = diff.courses[key];
        if (!rows.length) return null;
        const label = { added: "新增课程", removed: "删除课程", changed: "修改课程" }[key];
        return (
          <Panel key={key}>
            <p className="mb-2 text-sm font-medium">
              {label}（{rows.length}）
            </p>
            <ul className="space-y-1 text-sm">
              {rows.map((row) => (
                <li key={row.id}>
                  {row.name}
                  {"fields" in row && row.fields?.length ? (
                    <span className="ml-2 text-xs text-muted">
                      {row.fields
                        .map((f) => `${f.field} ${String(f.before)}→${String(f.after)}`)
                        .join("，")}
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
          </Panel>
        );
      })}

      {diff.chapters.length ? (
        <Panel>
          <p className="mb-2 text-sm font-medium">章节变化（{diff.chapters.length}）</p>
          <ul className="space-y-1 text-sm">
            {diff.chapters.map((item) => (
              <li key={item.key}>
                {item.label} · {item.change}
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}
    </div>
  );
}
