import { useState } from "react";
import { STATUS_LABEL, plans as planApi, type Plan } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { keys, useApiMutation, useColleges, usePlans } from "@/lib/queries";
import { DiffDialog } from "./diff-dialog";
import { Badge, Button, Field, Modal, Panel, fieldClass } from "./ui";

export function PlanList({ onOpen }: { onOpen: (id: number) => void }) {
  const { user } = useAuth();
  const { data: list, isLoading } = usePlans();
  const { data: colleges } = useColleges();
  const [creating, setCreating] = useState(false);
  const [cloningPlan, setCloningPlan] = useState<Plan | null>(null);
  const [diffingPlan, setDiffingPlan] = useState<Plan | null>(null);

  const majors = (colleges ?? []).flatMap((college) =>
    college.groups.flatMap((group) =>
      group.majors.map((major) => ({ ...major, college: college.name, group: group.name })),
    ),
  );
  const canCreate = user?.role === "admin" || user?.role === "major";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="font-serif text-2xl font-medium">方案编制</h1>
        {canCreate ? (
          <Button tone="primary" onClick={() => setCreating(true)}>
            新建方案
          </Button>
        ) : null}
      </div>

      {isLoading ? <p className="text-sm text-muted">加载中…</p> : null}
      {list && !list.length ? (
        <Panel>
          <p className="text-sm text-muted">还没有方案。点右上角新建，或从上一年复制。</p>
        </Panel>
      ) : null}

      <div className="grid gap-3 md:grid-cols-2">
        {(list ?? []).map((plan) => (
          <PlanCard
            key={plan.id}
            plan={plan}
            canClone={canCreate}
            onOpen={onOpen}
            onClone={(p) => setCloningPlan(p)}
            onDiff={(p) => setDiffingPlan(p)}
          />
        ))}
      </div>

      <CreateModal
        open={creating}
        majors={majors}
        defaultMajorId={user?.major_id ?? majors[0]?.id ?? null}
        lockMajor={user?.role === "major"}
        onClose={() => setCreating(false)}
        onCreated={onOpen}
      />

      <CloneModal
        open={Boolean(cloningPlan)}
        plan={cloningPlan}
        onClose={() => setCloningPlan(null)}
        onCloned={onOpen}
      />

      {diffingPlan && (
        <DiffDialog
          open={Boolean(diffingPlan)}
          planId={diffingPlan.id}
          currentPlan={diffingPlan}
          allPlans={list ?? []}
          onClose={() => setDiffingPlan(null)}
        />
      )}
    </div>
  );
}

function PlanCard({
  plan,
  canClone,
  onOpen,
  onClone,
  onDiff,
}: {
  plan: Plan;
  canClone: boolean;
  onOpen: (id: number) => void;
  onClone: (plan: Plan) => void;
  onDiff: (plan: Plan) => void;
}) {
  const tone =
    plan.status === "published" ? "ok" : plan.status === "returned" ? "danger" : "warn";
  const exportWord = useApiMutation(
    () => planApi.exportWord(plan.id, `${plan.major_name ?? "方案"}.docx`),
    { success: (name) => `已下载 ${name}` },
  );
  return (
    <Panel className="flex flex-col gap-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="font-medium">{plan.major_name}</p>
          <p className="text-sm text-muted">
            {plan.grade_year} 级 · 版本 {plan.version}
          </p>
        </div>
        <Badge tone={tone}>{STATUS_LABEL[plan.status]}</Badge>
      </div>
      {plan.return_comment ? (
        <p className="rounded-md bg-inset px-3 py-2 text-sm text-danger">
          退回意见：{plan.return_comment}
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        <Button tone="primary" className="h-9 px-3" onClick={() => onOpen(plan.id)}>
          打开
        </Button>
        <Button
          tone="quiet"
          className="h-9 px-3"
          onClick={() => onDiff(plan)}
        >
          版本对比
        </Button>
        {canClone ? (
          <Button
            tone="quiet"
            className="h-9 px-3"
            onClick={() => onClone(plan)}
          >
            复制衍生
          </Button>
        ) : null}
        <Button
          tone="quiet"
          className="h-9 px-3"
          disabled={exportWord.isPending}
          onClick={() => exportWord.mutate(undefined)}
        >
          导出 Word
        </Button>
      </div>
    </Panel>
  );
}

function CloneModal({
  open,
  plan,
  onClose,
  onCloned,
}: {
  open: boolean;
  plan: Plan | null;
  onClose: () => void;
  onCloned: (id: number) => void;
}) {
  const currentYearNum = plan ? parseInt(plan.grade_year, 10) || new Date().getFullYear() : new Date().getFullYear();
  const [targetYear, setTargetYear] = useState(String(currentYearNum + 1));

  const cloneMutation = useApiMutation(
    () => planApi.clone(plan!.id, targetYear),
    {
      success: "已克隆衍生新方案",
      invalidate: [keys.plans(), keys.board()],
      onDone: (newPlan) => {
        onClose();
        onCloned(newPlan.id);
      },
    },
  );

  return (
    <Modal open={open} title="复制衍生方案" onClose={onClose}>
      <div className="space-y-4">
        <p className="text-sm text-muted">
          将「{plan?.major_name} ({plan?.grade_year}级)」的进程表与正文结构完整复制为新学年方案草稿。
        </p>
        <Field label="目标学年/年级">
          <input
            className={fieldClass}
            placeholder="例如 2026"
            value={targetYear}
            onChange={(e) => setTargetYear(e.target.value.replace(/\D/g, "").slice(0, 4))}
          />
        </Field>
        <div className="flex justify-end gap-2">
          <Button tone="ghost" onClick={onClose}>
            取消
          </Button>
          <Button
            tone="primary"
            disabled={cloneMutation.isPending || targetYear.length !== 4 || targetYear === plan?.grade_year}
            onClick={() => cloneMutation.mutate(undefined)}
          >
            {cloneMutation.isPending ? "克隆中…" : "确认克隆"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function CreateModal({
  open,
  majors,
  defaultMajorId,
  lockMajor,
  onClose,
  onCreated,
}: {
  open: boolean;
  majors: { id: number; name: string; college: string }[];
  defaultMajorId: number | null;
  lockMajor: boolean;
  onClose: () => void;
  onCreated: (id: number) => void;
}) {
  const [majorId, setMajorId] = useState<number | null>(defaultMajorId);
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const [mode, setMode] = useState<"blank" | "copy">("blank");

  const create = useApiMutation(
    () => planApi.create(majorId as number, year, mode),
    {
      success: "方案已创建",
      invalidate: [keys.plans(), keys.board()],
      onDone: (plan) => {
        onClose();
        onCreated(plan.id);
      },
    },
  );

  return (
    <Modal open={open} title="新建方案" onClose={onClose}>
      <div className="space-y-4">
        <Field label="专业">
          <select
            className={fieldClass}
            disabled={lockMajor}
            value={majorId ?? ""}
            onChange={(e) => setMajorId(Number(e.target.value))}
          >
            {majors.map((major) => (
              <option key={major.id} value={major.id}>
                {major.college} · {major.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="年级">
          <input
            className={fieldClass}
            value={year}
            onChange={(e) => setYear(e.target.value.replace(/\D/g, "").slice(0, 4))}
          />
        </Field>
        <Field label="创建方式">
          <select
            className={fieldClass}
            value={mode}
            onChange={(e) => setMode(e.target.value as "blank" | "copy")}
          >
            <option value="blank">空白新建</option>
            <option value="copy">从上一年复制（不带配套材料）</option>
          </select>
        </Field>
        <p className="text-xs text-muted">
          复制不会带上配套材料——上一年的材料不能算作今年已交。导入旧 Word 方案在进程表那一页。
        </p>
        <div className="flex justify-end gap-2">
          <Button tone="ghost" onClick={onClose}>
            取消
          </Button>
          <Button
            tone="primary"
            disabled={create.isPending || majorId === null || year.length !== 4}
            onClick={() => create.mutate(undefined)}
          >
            创建
          </Button>
        </div>
      </div>
    </Modal>
  );
}
