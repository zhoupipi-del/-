import { useState } from "react";
import { toast } from "sonner";
import { plans as planApi, type PlanDetail, type ObeMatrixItem } from "@/lib/api";
import { useObeMatrix, useApiMutation } from "@/lib/queries";
import { Badge, Button, Field, Modal, Panel, areaClass, fieldClass } from "../ui";

export function ObeMatrixPane({ plan }: { plan: PlanDetail; editable: boolean }) {
  const { data: matrix, isLoading, refetch } = useObeMatrix(plan.id);
  const [aiModalOpen, setAiModalOpen] = useState(false);
  const [aiPrompt, setAiPrompt] = useState("");
  const [aiField, setAiField] = useState<string>("goal");
  const [aiResult, setAiResult] = useState<string | null>(null);
  const [filter, setFilter] = useState("");

  const runAiAssist = useApiMutation(
    () =>
      planApi.aiAssist(plan.id, {
        field: aiField,
        prompt_extra: aiPrompt.trim() || undefined,
      }),
    {
      success: "AI 辅助分析已完成",
      onDone: (data) => {
        setAiResult(data.content);
      },
    },
  );

  if (isLoading) {
    return <p className="text-sm text-muted">正在进行 OBE 支撑矩阵智能诊断…</p>;
  }

  if (!matrix) {
    return (
      <Panel>
        <p className="text-sm text-muted">暂无 OBE 支撑矩阵诊断数据，请先在“能力链”与“进程表”录入基础数据。</p>
      </Panel>
    );
  }

  const coveragePct = Math.round(matrix.coverage_rate * 100);
  const coverageColor = coveragePct >= 90 ? "bg-ok" : coveragePct >= 60 ? "bg-warn" : "bg-danger";
  const coverageTone: "ok" | "warn" | "danger" =
    coveragePct >= 90 ? "ok" : coveragePct >= 60 ? "warn" : "danger";

  const danglingItems = matrix.indicators.filter((item) => item.status === "dangling");

  const filteredIndicators = matrix.indicators.filter(
    (item: ObeMatrixItem) =>
      item.indicator_name.toLowerCase().includes(filter.toLowerCase()) ||
      item.indicator_type.toLowerCase().includes(filter.toLowerCase()) ||
      item.task.toLowerCase().includes(filter.toLowerCase()) ||
      item.courses.some((c: string) => c.toLowerCase().includes(filter.toLowerCase())),
  );

  return (
    <div className="space-y-4">
      {/* 顶部操作与简介 */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-medium">OBE 培养目标与课程支撑矩阵智能诊断</h2>
          <p className="text-sm text-muted">
            基于成果导向教育（OBE）理念，双向映射毕业要求指标点与课程体系，检测断链与悬空指标。
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button tone="quiet" onClick={() => refetch()}>
            重新诊断
          </Button>
          <Button
            tone="primary"
            onClick={() => {
              setAiPrompt("");
              setAiResult(null);
              setAiModalOpen(true);
            }}
          >
            ✨ AI 智能辅助编制
          </Button>
        </div>
      </div>

      {/* 核心指标统计卡片 */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        <Panel className="text-center">
          <p className="text-xs text-muted">指标点总数</p>
          <p className="font-serif text-2xl font-medium">{matrix.total_indicators}</p>
        </Panel>
        <Panel className="text-center">
          <p className="text-xs text-muted">有效支撑指标</p>
          <p className="font-serif text-2xl font-medium text-ok">{matrix.covered_indicators}</p>
        </Panel>
        <Panel className="text-center">
          <p className="text-xs text-muted">矩阵覆盖率</p>
          <p className="font-serif text-2xl font-medium">
            <Badge tone={coverageTone}>{coveragePct}%</Badge>
          </p>
        </Panel>
        <Panel className="text-center">
          <p className="text-xs text-muted">悬空指标点</p>
          <p className={`font-serif text-2xl font-medium ${danglingItems.length > 0 ? "text-danger" : "text-muted"}`}>
            {danglingItems.length}
          </p>
        </Panel>
        <Panel className="text-center">
          <p className="text-xs text-muted">未关联课程</p>
          <p className={`font-serif text-2xl font-medium ${matrix.unmapped_courses.length > 0 ? "text-warn" : "text-muted"}`}>
            {matrix.unmapped_courses.length}
          </p>
        </Panel>
      </div>

      {/* 覆盖率进度条 */}
      <div className="rounded-lg border border-line bg-surface p-3">
        <div className="flex items-center justify-between text-xs text-muted mb-1.5">
          <span>矩阵达成度（指标覆盖率）</span>
          <span>{matrix.covered_indicators} / {matrix.total_indicators} 项 ({coveragePct}%)</span>
        </div>
        <div className="h-2 w-full overflow-hidden rounded-full bg-inset">
          <div className={`h-full ${coverageColor} transition-all duration-300`} style={{ width: `${Math.min(100, coveragePct)}%` }} />
        </div>
      </div>

      {/* 诊断问题提示 */}
      {matrix.issues.length > 0 && (
        <div className="space-y-2">
          {matrix.issues.map((iss, idx) => (
            <Panel
              key={idx}
              className={iss.level === "error" ? "border-danger/60 bg-danger/5" : "border-warn/60 bg-warn/5"}
            >
              <div className="flex items-start gap-2 text-xs">
                <span className={iss.level === "error" ? "text-danger font-bold" : "text-warn font-bold"}>
                  {iss.level === "error" ? "⚠️ 悬空断链" : "ℹ️ 优化提示"}:
                </span>
                <div className="space-y-0.5">
                  <p className="font-medium text-ink">{iss.message}</p>
                  <p className="text-muted">建议：{iss.suggestion}</p>
                </div>
              </div>
            </Panel>
          ))}
        </div>
      )}

      {/* 搜索过滤与矩阵详情表格 */}
      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <input
            className={fieldClass + " max-w-xs"}
            placeholder="搜索指标点、典型任务或课程…"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
          <span className="text-xs text-muted">共 {filteredIndicators.length} 个指标点</span>
        </div>

        <div className="overflow-x-auto rounded-lg border border-line bg-surface">
          <table className="w-full min-w-[850px] border-collapse text-left text-sm">
            <thead className="bg-inset text-muted">
              <tr>
                <th className="p-2.5 w-28">维度分类</th>
                <th className="p-2.5 w-48">对应工作任务 / 岗位</th>
                <th className="p-2.5">指标点内涵</th>
                <th className="p-2.5 w-72">支撑课程与学分</th>
                <th className="p-2.5 w-24">达成状态</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {filteredIndicators.length === 0 ? (
                <tr>
                  <td colSpan={5} className="p-6 text-center text-muted">
                    未找到匹配的指标项
                  </td>
                </tr>
              ) : (
                filteredIndicators.map((item: ObeMatrixItem, idx: number) => {
                  const isDangling = item.status === "dangling";
                  const statusTone =
                    item.status === "strong"
                      ? "ok"
                      : item.status === "good"
                        ? "ok"
                        : item.status === "weak"
                          ? "warn"
                          : "danger";
                  const statusLabel =
                    item.status === "strong"
                      ? "强支撑"
                      : item.status === "good"
                        ? "良好"
                        : item.status === "weak"
                          ? "偏弱"
                          : "断链";

                  return (
                    <tr key={idx} className={isDangling ? "bg-danger/5" : ""}>
                      <td className="p-2.5 align-top">
                        <Badge
                          tone={
                            item.indicator_type.includes("能力")
                              ? "ok"
                              : item.indicator_type.includes("素质")
                                ? "warn"
                                : "quiet"
                          }
                        >
                          {item.indicator_type || "能力项"}
                        </Badge>
                      </td>
                      <td className="p-2.5 align-top font-medium text-ink">
                        {item.task || "-"}
                      </td>
                      <td className="p-2.5 align-top leading-relaxed text-ink/90">
                        {item.indicator_name}
                      </td>
                      <td className="p-2.5 align-top">
                        {item.courses.length > 0 ? (
                          <div className="space-y-1">
                            <div className="flex flex-wrap gap-1">
                              {item.courses.map((c: string, ci: number) => (
                                <span
                                  key={ci}
                                  className="inline-flex items-center rounded bg-inset px-2 py-0.5 text-xs text-ink"
                                >
                                  {c}
                                </span>
                              ))}
                            </div>
                            <p className="text-[11px] text-muted">
                              支撑学分: {item.supported_credits} / 学时: {item.supported_hours}
                            </p>
                          </div>
                        ) : (
                          <span className="text-xs text-danger font-medium">❌ 暂无支撑课程</span>
                        )}
                      </td>
                      <td className="p-2.5 align-top">
                        <Badge tone={statusTone}>{statusLabel}</Badge>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* AI 辅助编制弹窗 */}
      <Modal
        open={aiModalOpen}
        title="✨ AI 智能辅助编制与推演"
        wide
        onClose={() => setAiModalOpen(false)}
      >
        <div className="space-y-4">
          <p className="text-xs text-muted">
            基于方案已有的专业方向与课程库，由 AI 自动推演生成符合教育部新版规范的文本与矩阵草案。
          </p>

          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Button
              tone={aiField === "goal" ? "primary" : "quiet"}
              onClick={() => setAiField("goal")}
            >
              培养目标凝练
            </Button>
            <Button
              tone={aiField === "spec_ability" ? "primary" : "quiet"}
              onClick={() => setAiField("spec_ability")}
            >
              能力规格推演
            </Button>
            <Button
              tone={aiField === "spec_knowledge" ? "primary" : "quiet"}
              onClick={() => setAiField("spec_knowledge")}
            >
              知识规格提炼
            </Button>
            <Button
              tone={aiField === "spec_quality" ? "primary" : "quiet"}
              onClick={() => setAiField("spec_quality")}
            >
              思政与素养规格
            </Button>
          </div>

          <Field label="补充定制引导要求（可选，如：突出AI赋能、强化实践教学、校企合作产教融合）">
            <textarea
              className={areaClass}
              rows={3}
              placeholder="请输入提示词，或直接留空由系统自动提取专业特征生成规范文本…"
              value={aiPrompt}
              onChange={(e) => setAiPrompt(e.target.value)}
            />
          </Field>

          <div className="flex justify-end gap-2">
            <Button
              tone="primary"
              disabled={runAiAssist.isPending}
              onClick={() => runAiAssist.mutate(undefined)}
            >
              {runAiAssist.isPending ? "AI 正在分析推演中…" : "开始 AI 推演生成"}
            </Button>
          </div>

          {aiResult && (
            <div className="mt-4 space-y-2 rounded-lg border border-line bg-inset p-3.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-accent">AI 推演生成结果</span>
                <Button
                  tone="quiet"
                  className="h-7 px-2 text-xs"
                  onClick={() => {
                    void navigator.clipboard.writeText(aiResult);
                    toast.success("已复制到剪贴板");
                  }}
                >
                  复制结果
                </Button>
              </div>
              <div className="max-h-80 overflow-y-auto whitespace-pre-wrap font-mono text-xs leading-relaxed text-ink/90">
                {aiResult}
              </div>
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
}
