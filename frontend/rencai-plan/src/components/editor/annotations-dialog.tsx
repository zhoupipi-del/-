import { useState } from "react";
import { plans as planApi, ROLE_LABEL } from "@/lib/api";
import { keys, useAnnotations, useApiMutation } from "@/lib/queries";
import { useAuth } from "@/lib/auth";
import { Badge, Button, Field, Modal, areaClass, fieldClass } from "../ui";

export function AnnotationsDialog({
  open,
  planId,
  planName,
  onClose,
}: {
  open: boolean;
  planId: number;
  planName?: string;
  onClose: () => void;
}) {
  const { user } = useAuth();
  const { data: annotations = [], isLoading } = useAnnotations(open ? planId : null);
  const [filter, setFilter] = useState<"all" | "open" | "resolved">("all");
  const [section, setSection] = useState("");
  const [quote, setQuote] = useState("");
  const [content, setContent] = useState("");

  const invalidate = [keys.annotations(planId)];

  const create = useApiMutation(
    () =>
      planApi.createAnnotation(planId, {
        section: section.trim() || undefined,
        quote: quote.trim() || undefined,
        content: content.trim(),
      }),
    {
      success: "评审批注已发表",
      invalidate,
      onDone: () => {
        setSection("");
        setQuote("");
        setContent("");
      },
    },
  );

  const toggleStatus = useApiMutation(
    ({ id, status }: { id: number; status: "open" | "resolved" }) =>
      planApi.updateAnnotation(planId, id, status),
    {
      success: (res) => (res.status === "resolved" ? "已标记为解决" : "已重新开启"),
      invalidate,
    },
  );

  const remove = useApiMutation(
    (id: number) => planApi.deleteAnnotation(planId, id),
    {
      success: "批注已删除",
      invalidate,
    },
  );

  const openCount = annotations.filter((a) => a.status === "open").length;
  const resolvedCount = annotations.filter((a) => a.status === "resolved").length;

  const filtered = annotations.filter((a) => {
    if (filter === "open") return a.status === "open";
    if (filter === "resolved") return a.status === "resolved";
    return true;
  });

  return (
    <Modal
      open={open}
      title={`专家在线论证与协同批注评审${planName ? ` · ${planName}` : ""}`}
      wide
      onClose={onClose}
    >
      <div className="space-y-4">
        {/* 新增批注表单 */}
        <div className="rounded-lg border border-line bg-surface p-3.5 space-y-3">
          <p className="text-xs font-semibold text-accent">✍️ 添加专家评审意见 / 协同批注</p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <Field label="评审章节 / 环节（如：第三章 培养目标、课程进程表）">
              <input
                className={fieldClass}
                placeholder="例如：第四章 毕业要求指标点"
                value={section}
                onChange={(e) => setSection(e.target.value)}
              />
            </Field>
            <Field label="引述原文字句（可选）">
              <input
                className={fieldClass}
                placeholder="引述方案中的原文或课程名称"
                value={quote}
                onChange={(e) => setQuote(e.target.value)}
              />
            </Field>
          </div>
          <Field label="专家修改建议与评语（必填）">
            <textarea
              className={areaClass}
              rows={2}
              placeholder="请输入具体的修改建议、合规性质疑或论证批注…"
              value={content}
              onChange={(e) => setContent(e.target.value)}
            />
          </Field>
          <div className="flex justify-end">
            <Button
              tone="primary"
              disabled={!content.trim() || create.isPending}
              onClick={() => create.mutate(undefined)}
            >
              {create.isPending ? "提交中…" : "发表评审批注"}
            </Button>
          </div>
        </div>

        {/* 筛选标签栏 */}
        <div className="flex items-center justify-between border-b border-line pb-2">
          <div className="flex gap-1.5">
            <Button
              tone={filter === "all" ? "primary" : "ghost"}
              className="h-8 px-2.5 text-xs"
              onClick={() => setFilter("all")}
            >
              全部 ({annotations.length})
            </Button>
            <Button
              tone={filter === "open" ? "primary" : "ghost"}
              className="h-8 px-2.5 text-xs"
              onClick={() => setFilter("open")}
            >
              待处理 ({openCount})
            </Button>
            <Button
              tone={filter === "resolved" ? "primary" : "ghost"}
              className="h-8 px-2.5 text-xs"
              onClick={() => setFilter("resolved")}
            >
              已解决 ({resolvedCount})
            </Button>
          </div>
          <span className="text-xs text-muted">共 {filtered.length} 条批注</span>
        </div>

        {/* 批注列表 */}
        <div className="max-h-96 space-y-2.5 overflow-y-auto pr-1">
          {isLoading ? (
            <p className="py-6 text-center text-xs text-muted">加载批注中…</p>
          ) : filtered.length === 0 ? (
            <p className="py-8 text-center text-xs text-muted">暂无相关评审批注</p>
          ) : (
            filtered.map((item) => {
              const isResolved = item.status === "resolved";
              const canDelete =
                user && (user.role === "admin" || user.id === item.user_id);
              return (
                <div
                  key={item.id}
                  className={`rounded-lg border p-3 transition-colors ${
                    isResolved
                      ? "border-line bg-inset/50 opacity-80"
                      : "border-line bg-surface"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1.5">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-xs text-ink">{item.user_name}</span>
                      <Badge tone="quiet">
                        {ROLE_LABEL[item.user_role as keyof typeof ROLE_LABEL] ?? item.user_role}
                      </Badge>
                      {item.section && (
                        <span className="rounded bg-accent/10 px-1.5 py-0.5 text-xs text-accent">
                          {item.section}
                        </span>
                      )}
                      <span className="text-[11px] text-muted">
                        {new Date(item.created_at).toLocaleString("zh-CN", { hour12: false })}
                      </span>
                    </div>
                    <Badge tone={isResolved ? "ok" : "warn"}>
                      {isResolved ? "已解决" : "待处理"}
                    </Badge>
                  </div>

                  {item.quote && (
                    <blockquote className="mb-2 border-l-2 border-accent/60 pl-2 text-xs italic text-muted">
                      “{item.quote}”
                    </blockquote>
                  )}

                  <p className="text-xs leading-relaxed text-ink whitespace-pre-wrap">{item.content}</p>

                  <div className="mt-2.5 flex items-center justify-between border-t border-line/50 pt-2 text-xs">
                    <span className="text-[11px] text-muted">
                      {isResolved && item.resolved_by && `解决人: ${item.resolved_by}`}
                    </span>
                    <div className="flex items-center gap-2">
                      <Button
                        tone={isResolved ? "quiet" : "primary"}
                        className="h-7 px-2 text-xs"
                        disabled={toggleStatus.isPending}
                        onClick={() =>
                          toggleStatus.mutate({
                            id: item.id,
                            status: isResolved ? "open" : "resolved",
                          })
                        }
                      >
                        {isResolved ? "重新开启" : "✓ 标记解决"}
                      </Button>
                      {canDelete && (
                        <Button
                          tone="ghost"
                          className="h-7 px-2 text-xs text-danger hover:bg-danger/10"
                          disabled={remove.isPending}
                          onClick={() => remove.mutate(item.id)}
                        >
                          删除
                        </Button>
                      )}
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </Modal>
  );
}
