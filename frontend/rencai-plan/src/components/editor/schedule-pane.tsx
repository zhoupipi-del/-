import { useState } from "react";
import { plans as planApi, type Issue, type PlanDetail } from "@/lib/api";
import { keys, useApiMutation, useLibrary } from "@/lib/queries";
import { ScheduleTable } from "../schedule-table";
import { ImportDialog } from "../import-dialog";
import { Badge, Modal, Panel, fieldClass } from "../ui";

export function SchedulePane({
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
        {!options.length ? (
          <p className="py-6 text-center text-sm text-muted">没有可添加的课程</p>
        ) : null}
      </div>
    </Modal>
  );
}
