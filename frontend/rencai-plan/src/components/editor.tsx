import { useRef, useState } from "react";
import * as Tabs from "@radix-ui/react-tabs";
import { toast } from "sonner";
import {
  STATUS_LABEL,
  plans as planApi,
  type Issue,
  type PlanCourse,
  type PlanDetail,
} from "@/lib/api";
import { can, useAuth } from "@/lib/auth";
import { keys, useApiMutation, useLibrary, usePlan } from "@/lib/queries";
import { ScheduleTable } from "./schedule-table";
import { ImportDialog } from "./import-dialog";
import { Badge, Button, Field, Modal, Panel, areaClass, fieldClass } from "./ui";
import type { EditorTab } from "./studio";

const CHAPTER_FIELDS: { key: string; label: string; area?: boolean }[] = [
  { key: "entry", label: "二、入学要求" },
  { key: "years", label: "三、修业年限" },
  { key: "award", label: "学历" },
  { key: "industry", label: "四、职业面向 · 面向产业", area: true },
  { key: "posts", label: "四、职业面向 · 就业岗位", area: true },
  { key: "goal", label: "五、培养目标", area: true },
  { key: "specQuality", label: "培养规格 · 素质", area: true },
  { key: "specKnowledge", label: "培养规格 · 知识", area: true },
  { key: "specAbility", label: "培养规格 · 能力", area: true },
  { key: "curriculum", label: "六、课程设置及要求", area: true },
  { key: "scheduleNote", label: "七、教学进程总体安排", area: true },
  { key: "faculty", label: "八、实施保障 · 师资队伍", area: true },
  { key: "facility", label: "八、实施保障 · 教学设施", area: true },
  { key: "resource", label: "八、实施保障 · 教学资源", area: true },
  { key: "qa", label: "八、实施保障 · 质量保障", area: true },
  { key: "graduation", label: "九、毕业要求", area: true },
  { key: "certNote", label: "证书置换说明", area: true },
  { key: "appendix", label: "十、附录", area: true },
];

const TABS: { id: EditorTab; label: string }[] = [
  { id: "chapters", label: "十个章节" },
  { id: "ability", label: "能力链" },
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
  const [issues, setIssues] = useState<Issue[] | null>(null);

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
          <Button tone="quiet" disabled={exportWord.isPending} onClick={() => exportWord.mutate(undefined)}>
            导出 Word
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
                <span className={`ml-1 ${blocking ? "text-danger" : "text-ok"}`}>{blocking || "✓"}</span>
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
    </div>
  );
}

// --------------------------------------------------------------------------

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
          <Button tone="primary" disabled={publish.isPending} onClick={() => publish.mutate(undefined)}>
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
          <textarea className={areaClass} value={comment} onChange={(e) => setComment(e.target.value)} />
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

function Chapters({ plan, editable }: { plan: PlanDetail; editable: boolean }) {
  const [draft, setDraft] = useState<Record<string, string>>(plan.chapters ?? {});
  const baseline = useRef(plan.chapters ?? {});
  const dirty = JSON.stringify(draft) !== JSON.stringify(baseline.current);

  const save = useApiMutation(() => planApi.saveChapters(plan.id, draft), {
    success: "章节已保存",
    invalidate: [keys.plan(plan.id)],
    onDone: () => {
      baseline.current = { ...draft };
    },
  });

  return (
    <div className="space-y-4">
      {editable ? (
        <div className="sticky top-0 z-10 flex items-center gap-3 bg-paper py-2">
          <Button tone="primary" disabled={!dirty || save.isPending} onClick={() => save.mutate(undefined)}>
            {save.isPending ? "保存中…" : "保存章节"}
          </Button>
          {dirty ? <span className="text-sm text-warn">有未保存的修改</span> : null}
        </div>
      ) : null}
      <div className="grid gap-4 md:grid-cols-2">
        {CHAPTER_FIELDS.map((field) => (
          <Field key={field.key} label={field.label}>
            {field.area ? (
              <textarea
                className={areaClass}
                disabled={!editable}
                value={draft[field.key] ?? ""}
                onChange={(e) => setDraft({ ...draft, [field.key]: e.target.value })}
              />
            ) : (
              <input
                className={fieldClass}
                disabled={!editable}
                value={draft[field.key] ?? ""}
                onChange={(e) => setDraft({ ...draft, [field.key]: e.target.value })}
              />
            )}
          </Field>
        ))}
      </div>
    </div>
  );
}

function Abilities({ plan, editable }: { plan: PlanDetail; editable: boolean }) {
  const [rows, setRows] = useState(plan.abilities);
  const save = useApiMutation(() => planApi.saveAbilities(plan.id, rows), {
    success: "能力链已保存",
    invalidate: [keys.plan(plan.id)],
  });

  const patch = (index: number, key: string, value: string) =>
    setRows(rows.map((row, i) => (i === index ? { ...row, [key]: value } : row)));

  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">
        岗位 → 典型工作任务 → 素质/知识/能力。导出时拆成模板的表3 和表4。
      </p>
      {editable ? (
        <div className="flex gap-2">
          <Button
            tone="quiet"
            onClick={() =>
              setRows([
                ...rows,
                { id: -Date.now(), post: "", task: "", quality: "", knowledge: "", ability: "", spec: "", course_names: [] },
              ])
            }
          >
            加一行
          </Button>
          <Button tone="primary" disabled={save.isPending} onClick={() => save.mutate(undefined)}>
            保存
          </Button>
        </div>
      ) : null}
      <div className="overflow-x-auto rounded-lg border border-line bg-surface">
        <table className="w-full min-w-[900px] border-collapse text-left text-sm">
          <thead className="bg-inset text-muted">
            <tr>
              {["职业岗位", "典型工作任务", "核心素质", "主要知识", "关键能力", "关联课程", ""].map((h) => (
                <th key={h} className="px-2 py-2 font-medium">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={row.id} className="border-t border-line">
                {(["post", "task", "quality", "knowledge", "ability"] as const).map((key) => (
                  <td key={key} className="px-2 py-1">
                    <input
                      className={fieldClass}
                      disabled={!editable}
                      value={(row[key] as string) ?? ""}
                      onChange={(e) => patch(index, key, e.target.value)}
                    />
                  </td>
                ))}
                <td className="px-2 py-1">
                  <input
                    className={fieldClass}
                    disabled={!editable}
                    placeholder="课程名，顿号分隔"
                    value={row.course_names.join("、")}
                    onChange={(e) =>
                      setRows(
                        rows.map((r, i) =>
                          i === index
                            ? { ...r, course_names: e.target.value.split(/[、,，]/).map((s) => s.trim()).filter(Boolean) }
                            : r,
                        ),
                      )
                    }
                  />
                </td>
                <td className="px-2 py-1">
                  {editable ? (
                    <button
                      type="button"
                      className="text-xs text-danger hover:underline"
                      onClick={() => setRows(rows.filter((_, i) => i !== index))}
                    >
                      删
                    </button>
                  ) : null}
                </td>
              </tr>
            ))}
            {!rows.length ? (
              <tr>
                <td className="px-3 py-6 text-center text-muted" colSpan={7}>
                  还没有能力链。核查会提示「未关联课程」。
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function SchedulePane({
  plan,
  editable,
  issues,
}: {
  plan: PlanDetail;
  editable: boolean;
  issues: Issue[] | null;
}) {
  const [picker, setPicker] = useState(false);
  const [importing, setImporting] = useState(false);
  const invalidate = [keys.plan(plan.id), keys.board()];

  const patch = useApiMutation(
    ({ id, body }: { id: number; body: Record<string, unknown> }) =>
      planApi.patchCourse(plan.id, id, body),
    { invalidate },
  );
  const remove = useApiMutation((id: number) => planApi.removeCourse(plan.id, id), {
    success: "已删除",
    invalidate,
  });
  const addBlank = useApiMutation(
    () =>
      planApi.addCourse(plan.id, {
        name: `新课程 ${plan.courses.length + 1}`,
        category: "专业基础",
        nature: "必修",
        credits: 2,
        theory_hours: 32,
        practice_hours: 0,
        exam: "考查",
      } as never),
    { success: "已加一行", invalidate },
  );
  const restore = useApiMutation(() => planApi.restoreLocked(plan.id), {
    success: (r) => `已恢复 ${r.restored} 门锁定课`,
    invalidate,
  });

  const flagged = (issues ?? [])
    .filter((i) => i.plan_course_id !== null)
    .map((i) => i.plan_course_id as number);

  return (
    <>
      <Summary plan={plan} />
      <div className="mt-3">
        <ScheduleTable
          courses={plan.courses}
          editable={editable}
          highlightIds={flagged}
          onPatch={(id, body) => patch.mutate({ id, body })}
          onRemove={(id) => remove.mutate(id)}
          onAdd={() => addBlank.mutate(undefined)}
          onAddFromLibrary={() => setPicker(true)}
          onImport={() => setImporting(true)}
          onRestoreLocked={() => restore.mutate(undefined)}
        />
      </div>
      <LibraryPicker open={picker} plan={plan} onClose={() => setPicker(false)} />
      <ImportDialog open={importing} planId={plan.id} onClose={() => setImporting(false)} />
    </>
  );
}

function Summary({ plan }: { plan: PlanDetail }) {
  const s = plan.summary;
  const items = [
    { label: "总学分", value: s.credits },
    { label: "总学时", value: s.total_hours },
    { label: "实践占比", value: `${(s.practice_ratio * 100).toFixed(1)}%` },
    { label: "公共课占比", value: `${(s.public_ratio * 100).toFixed(1)}%` },
    { label: "选修占比", value: `${(s.elective_ratio * 100).toFixed(1)}%` },
    { label: "核心课", value: `${s.core_count} 门` },
  ];
  return (
    <div className="grid grid-cols-3 gap-2 md:grid-cols-6">
      {items.map((item) => (
        <Panel key={item.label} className="px-3 py-2">
          <p className="text-xs text-muted">{item.label}</p>
          <p className="font-serif text-lg tabular-nums">{item.value}</p>
        </Panel>
      ))}
    </div>
  );
}

function LibraryPicker({
  open,
  plan,
  onClose,
}: {
  open: boolean;
  plan: PlanDetail;
  onClose: () => void;
}) {
  const [keyword, setKeyword] = useState("");
  const { data: library } = useLibrary({ keyword });
  const add = useApiMutation((courseId: number) => planApi.addFromLibrary(plan.id, courseId), {
    success: "已加入进程表",
    invalidate: [keys.plan(plan.id)],
  });

  const used = new Set(plan.courses.map((c) => c.course_id));
  const options = (library ?? []).filter((c) => !used.has(c.id));

  return (
    <Modal open={open} title="从课程库添加" onClose={onClose}>
      <input
        className={fieldClass}
        placeholder="搜课程名或编码"
        value={keyword}
        onChange={(e) => setKeyword(e.target.value)}
      />
      <div className="mt-3 max-h-80 space-y-1 overflow-y-auto">
        {options.map((course) => (
          <button
            key={course.id}
            type="button"
            className="flex w-full items-center justify-between rounded-md border border-line px-3 py-2 text-left text-sm hover:border-accent"
            onClick={() => add.mutate(course.id)}
          >
            <span>
              {course.name}
              <span className="ml-2 text-xs text-muted">
                {course.category} · {course.credits}学分 · {course.total_hours}学时
              </span>
            </span>
            {course.locked ? <Badge>锁定</Badge> : null}
          </button>
        ))}
        {!options.length ? <p className="py-6 text-center text-sm text-muted">没有可添加的课程</p> : null}
      </div>
    </Modal>
  );
}

function Descriptions({ plan, editable }: { plan: PlanDetail; editable: boolean }) {
  const core = plan.courses.filter((c) => c.category === "专业核心");
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">
        核心课的目标、内容、要求必须本人填写——系统生成的模板文字不算，核查会拦。
      </p>
      {core.map((course) => (
        <CourseDescription key={course.id} planId={plan.id} course={course} editable={editable} />
      ))}
      {!core.length ? (
        <Panel>
          <p className="text-sm text-muted">还没有专业核心课。</p>
        </Panel>
      ) : null}
    </div>
  );
}

function CourseDescription({
  planId,
  course,
  editable,
}: {
  planId: number;
  course: PlanCourse;
  editable: boolean;
}) {
  const [draft, setDraft] = useState({
    goal: course.goal,
    content: course.content,
    requirement: course.requirement,
  });
  const save = useApiMutation(() => planApi.patchCourse(planId, course.id, draft), {
    success: `「${course.name}」已保存`,
    invalidate: [keys.plan(planId)],
  });
  const authored = course.description_source === "authored";

  return (
    <Panel className="space-y-3">
      <div className="flex items-center justify-between">
        <p className="font-medium">{course.name}</p>
        <Badge tone={authored ? "ok" : "warn"}>{authored ? "已填写" : "待填写"}</Badge>
      </div>
      {(["goal", "content", "requirement"] as const).map((key) => (
        <Field
          key={key}
          label={{ goal: "课程目标", content: "主要内容", requirement: "教学要求" }[key]}
        >
          <textarea
            className={areaClass}
            disabled={!editable}
            value={draft[key]}
            onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
          />
        </Field>
      ))}
      {editable ? (
        <Button tone="primary" disabled={save.isPending} onClick={() => save.mutate(undefined)}>
          保存
        </Button>
      ) : null}
    </Panel>
  );
}

function Materials({ plan, editable }: { plan: PlanDetail; editable: boolean }) {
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
  const downloadFile = useApiMutation(
    ({ fileId, label }: { fileId: number; label: string }) =>
      planApi.downloadFile(plan.id, fileId, label),
  );

  const find = (kind: string, courseName = "") =>
    plan.files.find((f) => f.kind === kind && f.course_name === courseName);

  const Slot = ({ kind, courseName = "", label }: { kind: string; courseName?: string; label: string }) => {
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

function CheckReport({
  issues,
  running,
  onRun,
  onJump,
}: {
  issues: Issue[] | null;
  running: boolean;
  onRun: () => void;
  onJump: (tab: EditorTab) => void;
}) {
  if (issues === null) {
    return (
      <Panel className="text-center">
        <p className="text-sm text-muted">还没有核查结果。</p>
        <Button tone="primary" className="mt-3" disabled={running} onClick={onRun}>
          {running ? "核查中…" : "运行核查"}
        </Button>
      </Panel>
    );
  }
  const errors = issues.filter((i) => i.level === "error");
  const warnings = issues.filter((i) => i.level === "warning");

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3">
        <Button tone="quiet" disabled={running} onClick={onRun}>
          重新核查
        </Button>
        <span className="text-sm">
          <span className={errors.length ? "text-danger" : "text-ok"}>拦截 {errors.length}</span>
          <span className="ml-3 text-warn">提示 {warnings.length}</span>
        </span>
      </div>
      {!issues.length ? (
        <Panel>
          <p className="text-sm text-ok">全部通过，可以提交。</p>
        </Panel>
      ) : null}
      {[...errors, ...warnings].map((issue, index) => (
        <button
          key={`${issue.code}-${index}`}
          type="button"
          onClick={() => onJump(issue.tab as EditorTab)}
          className="flex w-full items-start gap-3 rounded-md border border-line bg-surface px-3 py-2 text-left hover:border-accent"
        >
          <Badge tone={issue.level === "error" ? "danger" : "warn"}>
            {issue.level === "error" ? "拦截" : "提示"}
          </Badge>
          <span className="min-w-0 flex-1">
            <span className="block text-sm">
              <b className="mr-2">{issue.code}</b>
              {issue.message}
            </span>
            <span className="block text-xs text-muted">{issue.location} · 点击跳到对应位置</span>
          </span>
        </button>
      ))}
    </div>
  );
}

function ChangePane({ plan }: { plan: PlanDetail }) {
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
        <Button tone="quiet" disabled={loadDiff.isPending} onClick={() => loadDiff.mutate(undefined)}>
          {loadDiff.isPending ? "对比中…" : "与上一版本对比"}
        </Button>
      </div>

      {diff ? <DiffView diff={diff} /> : null}

      <Modal open={open} title="发起变更" onClose={() => setOpen(false)}>
        <Field label="变更理由（会写进变更登记表）">
          <textarea className={areaClass} value={reason} onChange={(e) => setReason(e.target.value)} />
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
