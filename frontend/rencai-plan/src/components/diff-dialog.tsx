import { useState, useEffect } from "react";
import { toast } from "sonner";
import { plans as planApi, type Plan, type CrossPlanDiff } from "@/lib/api";
import { Badge, Button, Modal, Panel, fieldClass } from "./ui";

export function DiffDialog({
  open,
  planId,
  currentPlan,
  allPlans,
  onClose,
}: {
  open: boolean;
  planId: number;
  currentPlan?: Plan;
  allPlans: Plan[];
  onClose: () => void;
}) {
  const candidatePlans = allPlans.filter((p) => p.id !== planId);
  const [targetId, setTargetId] = useState<number | null>(candidatePlans[0]?.id ?? null);
  const [diff, setDiff] = useState<CrossPlanDiff | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (candidatePlans.length > 0 && (!targetId || !candidatePlans.some((p) => p.id === targetId))) {
      setTargetId(candidatePlans[0].id);
    }
  }, [allPlans, planId, candidatePlans, targetId]);

  useEffect(() => {
    if (!open || !targetId) {
      setDiff(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    planApi
      .diffBetween(planId, targetId)
      .then((res) => {
        if (!cancelled) setDiff(res);
      })
      .catch((err) => {
        if (!cancelled) toast.error("对比失败: " + (err.message || "请求错误"));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, planId, targetId]);

  return (
    <Modal open={open} title="方案版本对比 (Diff)" onClose={onClose} wide>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-3">
          <div className="text-sm">
            <span className="font-semibold text-accent">当前方案：</span>
            <span>
              {currentPlan?.major_name ?? "方案"} · {currentPlan?.grade_year}级 (v{currentPlan?.version})
            </span>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-sm text-muted">对比目标：</span>
            <select
              className={fieldClass + " h-9 w-auto text-xs py-0"}
              value={targetId ?? ""}
              onChange={(e) => setTargetId(Number(e.target.value))}
            >
              {candidatePlans.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.major_name} · {p.grade_year}级 (v{p.version})
                </option>
              ))}
            </select>
          </div>
        </div>

        {loading ? (
          <p className="py-8 text-center text-sm text-muted">计算差异中…</p>
        ) : !diff ? (
          <p className="py-8 text-center text-sm text-muted">暂无可对比方案或未选择目标方案</p>
        ) : (
          <div className="space-y-5">
            {/* KPI 指标对比网格 */}
            <div>
              <h3 className="mb-2 text-sm font-semibold text-foreground/80">核心指标概览</h3>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                {Object.entries(diff.summary_diff).map(([key, item]) => {
                  const labelMap: Record<string, string> = {
                    credits: "总学分",
                    total_hours: "总学时",
                    theory_hours: "理论学时",
                    practice_hours: "实践学时",
                    practice_ratio: "实践占比",
                    public_ratio: "公共课占比",
                    elective_ratio: "选修占比",
                    core_count: "核心课门数",
                  };
                  const isPct = key.includes("ratio");
                  const formatVal = (v: number) => (isPct ? `${(v * 100).toFixed(1)}%` : String(v));
                  const delta = item.diff;
                  return (
                    <div key={key} className="rounded border border-line bg-surface p-2.5">
                      <div className="text-xs text-muted">{labelMap[key] || key}</div>
                      <div className="mt-1 flex items-baseline justify-between">
                        <span className="text-sm font-medium">
                          {formatVal(item.before)} → {formatVal(item.after)}
                        </span>
                        {delta !== 0 ? (
                          <Badge tone={delta > 0 ? "ok" : "danger"}>
                            {delta > 0 ? `+${formatVal(delta)}` : formatVal(delta)}
                          </Badge>
                        ) : (
                          <span className="text-xs text-muted">无变化</span>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* 课程变更明细 */}
            <div>
              <div className="mb-2 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-foreground/80">课程变更清单</h3>
                <span className="text-xs text-muted">
                  {diff.courses_diff.unchanged_count} 门课程保持一致
                </span>
              </div>
              <div className="space-y-3">
                {/* 新增课程 */}
                {diff.courses_diff.added.length > 0 && (
                  <div className="rounded border border-ok/30 bg-ok/5 p-3">
                    <div className="mb-2 flex items-center gap-2">
                      <Badge tone="ok">新增 {diff.courses_diff.added.length} 门</Badge>
                    </div>
                    <div className="divide-y divide-line/40 text-xs">
                      {diff.courses_diff.added.map((c, i) => (
                        <div key={i} className="flex items-center justify-between py-1.5">
                          <span className="font-medium text-ok">+{c.name}</span>
                          <span className="text-muted">
                            {c.category} · {c.nature} · {c.credits}学分 · {c.total_hours}学时
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* 删除课程 */}
                {diff.courses_diff.removed.length > 0 && (
                  <div className="rounded border border-danger/30 bg-danger/5 p-3">
                    <div className="mb-2 flex items-center gap-2">
                      <Badge tone="danger">减少 {diff.courses_diff.removed.length} 门</Badge>
                    </div>
                    <div className="divide-y divide-line/40 text-xs">
                      {diff.courses_diff.removed.map((c, i) => (
                        <div key={i} className="flex items-center justify-between py-1.5">
                          <span className="font-medium text-danger">-{c.name}</span>
                          <span className="text-muted">
                            {c.category} · {c.nature} · {c.credits}学分 · {c.total_hours}学时
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* 属性修改课程 */}
                {diff.courses_diff.modified.length > 0 && (
                  <div className="rounded border border-warn/30 bg-warn/5 p-3">
                    <div className="mb-2 flex items-center gap-2">
                      <Badge tone="warn">调整 {diff.courses_diff.modified.length} 门</Badge>
                    </div>
                    <div className="divide-y divide-line/40 text-xs">
                      {diff.courses_diff.modified.map((c, i) => (
                        <div key={i} className="py-2">
                          <span className="font-medium text-foreground">{c.name}</span>
                          {c.changes && (
                            <div className="mt-1 flex flex-wrap gap-2 text-muted">
                              {Object.entries(c.changes).map(([f, chg]) => (
                                <span key={f} className="rounded bg-surface px-1.5 py-0.5 border border-line">
                                  {f}: {String(chg.before)} → {String(chg.after)}
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {diff.courses_diff.added.length === 0 &&
                  diff.courses_diff.removed.length === 0 &&
                  diff.courses_diff.modified.length === 0 && (
                    <Panel className="py-4 text-center text-xs text-muted">课程进程表完全一致</Panel>
                  )}
              </div>
            </div>

            {/* 章节文本对比 */}
            <div>
              <h3 className="mb-2 text-sm font-semibold text-foreground/80">章节内容变化</h3>
              <div className="divide-y divide-line rounded border border-line bg-surface text-xs">
                {diff.chapters_diff.map((ch) => {
                  const statusMap: Record<string, { label: string; tone: "ok" | "danger" | "warn" | "quiet" }> = {
                    added: { label: "新增章节", tone: "ok" },
                    removed: { label: "已删除", tone: "danger" },
                    modified: { label: "已修改", tone: "warn" },
                    unchanged: { label: "无变化", tone: "quiet" },
                  };
                  const meta = statusMap[ch.status] || { label: ch.status, tone: "quiet" };
                  return (
                    <div key={ch.key} className="flex items-center justify-between p-2.5">
                      <div className="flex items-center gap-2">
                        <span className="font-medium">{ch.title}</span>
                        <Badge tone={meta.tone}>{meta.label}</Badge>
                      </div>
                      <span className="text-muted">
                        字数：{ch.before_len} 字 → {ch.after_len} 字 ({ch.after_len - ch.before_len >= 0 ? `+${ch.after_len - ch.before_len}` : ch.after_len - ch.before_len})
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        )}

        <div className="flex justify-end pt-3">
          <Button tone="ghost" onClick={onClose}>
            关闭
          </Button>
        </div>
      </div>
    </Modal>
  );
}
