import { useState } from "react";
import * as Tabs from "@radix-ui/react-tabs";
import { toast } from "sonner";
import { STATUS_LABEL, plans as planApi, type Issue, type PlanDetail } from "@/lib/api";
import { can, useAuth } from "@/lib/auth";
import { keys, useAnnotations, useApiMutation, usePlan } from "@/lib/queries";
import { Badge, Button, Field, Modal, Panel, areaClass } from "./ui";
import type { EditorTab } from "./studio";
import { Abilities } from "./editor/abilities";
import { ChangePane } from "./editor/change-pane";
import { Chapters } from "./editor/chapters";
import { CheckReport } from "./editor/check-report";
import { Descriptions } from "./editor/descriptions";
import { Materials } from "./editor/materials";
import { SchedulePane } from "./editor/schedule-pane";
import { AuditLogsDialog } from "./editor/audit-logs-dialog";
import { ObeMatrixPane } from "./editor/obe-matrix-pane";
import { AnnotationsDialog } from "./editor/annotations-dialog";

const TABS: { id: EditorTab; label: string }[] = [
  { id: "chapters", label: "十个章节" },
  { id: "ability", label: "能力链" },
  { id: "obe", label: "OBE矩阵" },
  { id: "table", label: "进程表" },
  { id: "desc", label: "课程描述" },
  { id: "files", label: "配套材料" },
  { id: "check", label: "核查" },
  { id: "change", label: "变更" },
];

export function Editor({
  planId,
  tab,
  onTab,
  onBack,
}: {
  planId: number;
  tab: EditorTab;
  onTab: (tab: EditorTab) => void;
  onBack: () => void;
}) {
  const { user } = useAuth();
  const { data: plan, isLoading } = usePlan(planId);
  const { data: annotations = [] } = useAnnotations(planId);
  const [issues, setIssues] = useState<Issue[] | null>(null);
  const [showLogs, setShowLogs] = useState(false);
  const [showAnnotations, setShowAnnotations] = useState(false);

  const openAnnotationsCount = annotations.filter((a) => a.status === "open").length;

  const check = useApiMutation(() => planApi.check(planId), {
    invalidate: [keys.plan(planId), keys.board()],
    onDone: (result) => {
      setIssues(result.issues);
      toast[result.can_submit ? "success" : "warning"](
        result.can_submit
          ? `核查通过，${result.total} 条提示`
          : `${result.blocking} 条拦截项，不能提交`,
      );
    },
  });

  const exportWord = useApiMutation(
    () => planApi.exportWord(planId, `${plan?.major_name ?? "方案"}.docx`),
    { success: (name) => `已下载 ${name}` },
  );

  const exportJw = useApiMutation(
    () => planApi.exportJw(planId, `${plan?.major_name ?? "方案"}_教务排课导入表.csv`),
    { success: (name) => `已下载 ${name}` },
  );

  if (isLoading) return <p className="text-sm text-muted">加载中…</p>;
  if (!plan || !user) return <p className="text-sm text-muted">方案不存在</p>;

  const editable = can.editPlan(user, plan);
  const blocking = issues?.filter((i) => i.level === "error").length ?? null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Button tone="ghost" className="mb-1 h-8 px-0" onClick={onBack}>
            ← 返回方案列表
          </Button>
          <h1 className="font-serif text-2xl font-medium">{plan.major_name}</h1>
          <p className="text-sm text-muted">
            {plan.grade_year} 级 · 版本 {plan.version} ·{" "}
            <Badge tone={plan.status === "published" ? "ok" : "warn"}>
              {STATUS_LABEL[plan.status]}
            </Badge>
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button tone="quiet" disabled={check.isPending} onClick={() => check.mutate(undefined)}>
            {check.isPending ? "核查中…" : "运行核查"}
          </Button>
          <Button
            tone="quiet"
            disabled={exportWord.isPending}
            onClick={() => exportWord.mutate(undefined)}
          >
            导出 Word
          </Button>
          <Button
            tone="quiet"
            disabled={exportJw.isPending}
            onClick={() => exportJw.mutate(undefined)}
            title="导出正方/青果/强智等教务系统排课专用标准CSV"
          >
            导出排课表
          </Button>
          <Button
            tone="quiet"
            onClick={() => setShowAnnotations(true)}
            className="relative"
          >
            专家批注
            {openAnnotationsCount > 0 ? (
              <span className="ml-1 rounded-full bg-warn px-1.5 py-0.2 text-[10px] font-bold text-surface">
                {openAnnotationsCount}
              </span>
            ) : null}
          </Button>
          <Button tone="quiet" onClick={() => setShowLogs(true)}>
            操作日志
          </Button>
          <Flow plan={plan} />
        </div>
      </div>

      {plan.return_comment ? (
        <Panel className="border-danger">
          <p className="text-sm text-danger">教务处退回意见：{plan.return_comment}</p>
        </Panel>
      ) : null}

      <Tabs.Root value={tab} onValueChange={(value) => onTab(value as EditorTab)}>
        <Tabs.List className="flex flex-wrap gap-1 border-b border-line">
          {TABS.map((item) => (
            <Tabs.Trigger
              key={item.id}
              value={item.id}
              className="h-10 rounded-t-md px-3 text-sm text-muted data-[state=active]:bg-surface data-[state=active]:text-ink"
            >
              {item.label}
              {item.id === "check" && blocking !== null ? (
                <span className={`ml-1 ${blocking ? "text-danger" : "text-ok"}`}>
                  {blocking || "✓"}
                </span>
              ) : null}
            </Tabs.Trigger>
          ))}
        </Tabs.List>

        <Tabs.Content value="chapters" className="pt-4">
          <Chapters plan={plan} editable={editable} />
        </Tabs.Content>
        <Tabs.Content value="ability" className="pt-4">
          <Abilities plan={plan} editable={editable} />
        </Tabs.Content>
        <Tabs.Content value="obe" className="pt-4">
          <ObeMatrixPane plan={plan} editable={editable} />
        </Tabs.Content>
        <Tabs.Content value="table" className="pt-4">
          <SchedulePane plan={plan} editable={editable} issues={issues} />
        </Tabs.Content>
        <Tabs.Content value="desc" className="pt-4">
          <Descriptions plan={plan} editable={editable} />
        </Tabs.Content>
        <Tabs.Content value="files" className="pt-4">
          <Materials plan={plan} editable={editable} />
        </Tabs.Content>
        <Tabs.Content value="check" className="pt-4">
          <CheckReport
            issues={issues}
            running={check.isPending}
            onRun={() => check.mutate(undefined)}
            onJump={onTab}
          />
        </Tabs.Content>
        <Tabs.Content value="change" className="pt-4">
          <ChangePane plan={plan} />
        </Tabs.Content>
      </Tabs.Root>

      <AuditLogsDialog
        open={showLogs}
        planId={planId}
        planName={plan.major_name ?? undefined}
        onClose={() => setShowLogs(false)}
      />

      <AnnotationsDialog
        open={showAnnotations}
        planId={planId}
        planName={plan.major_name ?? undefined}
        onClose={() => setShowAnnotations(false)}
      />
    </div>
  );
}

function Flow({ plan }: { plan: PlanDetail }) {
  const { user } = useAuth();
  const [returning, setReturning] = useState(false);
  const [comment, setComment] = useState("");
  const invalidate = [keys.plan(plan.id), keys.plans(), keys.board()];

  const submit = useApiMutation(() => planApi.submit(plan.id), {
    success: "已提交，等教务处处理",
    invalidate,
  });
  const publish = useApiMutation(() => planApi.publish(plan.id), {
    success: "已发布",
    invalidate,
  });
  const returnPlan = useApiMutation(() => planApi.returnPlan(plan.id, comment), {
    success: "已退回",
    invalidate,
    onDone: () => {
      setReturning(false);
      setComment("");
    },
  });
  const confirmChange = useApiMutation(() => planApi.confirmChange(plan.id), {
    success: "变更已确认，旧版本归档",
    invalidate,
  });

  if (!user) return null;
  const isOwner = user.role === "major" && user.major_id === plan.major_id;

  return (
    <>
      {isOwner && (plan.status === "draft" || plan.status === "returned") ? (
        <Button tone="primary" disabled={submit.isPending} onClick={() => submit.mutate(undefined)}>
          提交
        </Button>
      ) : null}
      {user.role === "admin" && plan.status === "submitted" ? (
        <>
          <Button
            tone="primary"
            disabled={publish.isPending}
            onClick={() => publish.mutate(undefined)}
          >
            发布
          </Button>
          <Button tone="danger" onClick={() => setReturning(true)}>
            退回
          </Button>
          {plan.parent_id ? (
            <Button tone="quiet" onClick={() => confirmChange.mutate(undefined)}>
              确认变更
            </Button>
          ) : null}
        </>
      ) : null}

      <Modal open={returning} title="退回方案" onClose={() => setReturning(false)}>
        <Field label="退回意见（必填，专业负责人会看到）">
          <textarea
            className={areaClass}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
        </Field>
        <div className="mt-4 flex justify-end gap-2">
          <Button tone="ghost" onClick={() => setReturning(false)}>
            取消
          </Button>
          <Button
            tone="danger"
            disabled={!comment.trim() || returnPlan.isPending}
            onClick={() => returnPlan.mutate(undefined)}
          >
            确认退回
          </Button>
        </div>
      </Modal>
    </>
  );
}
