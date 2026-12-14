import { useState } from "react";
import {
  CATEGORIES,
  NATURES,
  base as baseApi,
  type Category,
  type LibraryCourse,
  type Nature,
} from "@/lib/api";
import { keys, useApiMutation, useColleges, useLibrary } from "@/lib/queries";
import { Badge, Button, Field, Modal, fieldClass } from "../ui";
import { CourseAuditDialog } from "./course-audit-dialog";

// 课程库

const BLANK_COURSE = {
  code: "",
  name: "",
  category: "专业基础" as Category,
  nature: "必修" as Nature,
  credits: 2,
  theory_hours: 32,
  practice_hours: 0,
  exam: "考查",
  is_public: false,
  is_group: false,
  locked: false,
};

export function Library({ readOnly }: { readOnly: boolean }) {
  const [keyword, setKeyword] = useState("");
  const [kind, setKind] = useState("");
  const [editing, setEditing] = useState<LibraryCourse | null>(null);
  const [creating, setCreating] = useState(false);
  const [semesterFor, setSemesterFor] = useState<LibraryCourse | null>(null);
  const [showAudit, setShowAudit] = useState(false);
  const { data: list, isLoading } = useLibrary({
    keyword: keyword || undefined,
    kind: kind || undefined,
  });

  const remove = useApiMutation((id: number) => baseApi.removeCourse(id), {
    success: "已删除",
    invalidate: [keys.courses()],
  });

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <input
          className="h-11 w-56 rounded-md border border-line bg-surface px-3 text-sm"
          placeholder="搜课程名或编码"
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
        />
        <select
          className="h-11 rounded-md border border-line bg-surface px-3 text-sm"
          value={kind}
          onChange={(e) => setKind(e.target.value)}
        >
          <option value="">全部</option>
          <option value="public">公共课（锁定）</option>
          <option value="group">专业群平台课</option>
          <option value="major">专业课</option>
        </select>
        {!readOnly ? (
          <Button tone="primary" onClick={() => setCreating(true)}>
            新增课程
          </Button>
        ) : null}
        <Button tone="quiet" onClick={() => setShowAudit(true)}>
          课程库体检
        </Button>
      </div>

      {readOnly ? (
        <p className="text-sm text-muted">
          课程库由教务处维护。带「锁定」的是公共课，引用到方案里以后数字不能改——
          如果被改过，进程表上有「恢复锁定课」可以拉回来。
        </p>
      ) : null}

      {isLoading ? <p className="text-sm text-muted">加载中…</p> : null}

      <div className="overflow-x-auto rounded-lg border border-line bg-surface">
        <table className="w-full min-w-[860px] border-collapse text-left text-sm">
          <thead className="bg-inset text-muted">
            <tr>
              {["编码", "课程名称", "类别", "性质", "学分", "理论", "实践", "考核", "标记", ""].map(
                (h) => (
                  <th key={h} className="px-3 py-2 font-medium">
                    {h}
                  </th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {(list ?? []).map((course) => (
              <tr key={course.id} className="border-t border-line">
                <td className="px-3 py-2 font-mono text-xs text-muted">{course.code}</td>
                <td className="px-3 py-2">{course.name}</td>
                <td className="px-3 py-2">{course.category}</td>
                <td className="px-3 py-2">{course.nature}</td>
                <td className="px-3 py-2 tabular-nums">{course.credits}</td>
                <td className="px-3 py-2 tabular-nums">{course.theory_hours}</td>
                <td className="px-3 py-2 tabular-nums">{course.practice_hours}</td>
                <td className="px-3 py-2">{course.exam}</td>
                <td className="px-3 py-2">
                  <span className="flex flex-wrap gap-1">
                    {course.locked ? <Badge tone="warn">锁定</Badge> : null}
                    {course.is_group ? <Badge>平台课</Badge> : null}
                  </span>
                </td>
                <td className="px-3 py-2">
                  {!readOnly ? (
                    <span className="flex gap-2 text-xs">
                      <button
                        type="button"
                        className="text-accent hover:underline"
                        onClick={() => setEditing(course)}
                      >
                        改
                      </button>
                      {course.locked ? (
                        <button
                          type="button"
                          className="text-accent hover:underline"
                          onClick={() => setSemesterFor(course)}
                        >
                          学期
                        </button>
                      ) : null}
                      <button
                        type="button"
                        className="text-danger hover:underline"
                        onClick={() => {
                          if (confirm(`删除「${course.name}」？已引用它的方案不受影响。`))
                            remove.mutate(course.id);
                        }}
                      >
                        删
                      </button>
                    </span>
                  ) : null}
                </td>
              </tr>
            ))}
            {list && !list.length ? (
              <tr>
                <td className="px-3 py-6 text-center text-muted" colSpan={10}>
                  没有匹配的课程
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>

      <CourseModal
        open={creating || editing !== null}
        course={editing}
        onClose={() => {
          setCreating(false);
          setEditing(null);
        }}
      />
      <SemesterModal course={semesterFor} onClose={() => setSemesterFor(null)} />
      <CourseAuditDialog open={showAudit} onClose={() => setShowAudit(false)} />
    </div>
  );
}

function CourseModal({
  open,
  course,
  onClose,
}: {
  open: boolean;
  course: LibraryCourse | null;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState<Record<string, unknown>>(course ?? BLANK_COURSE);
  // course 变了要重置草稿；用 key 重挂比在 effect 里同步干净
  const invalidate = [keys.courses()];

  const save = useApiMutation(
    () => (course ? baseApi.patchCourse(course.id, draft) : baseApi.createCourse(draft)),
    { success: course ? "已保存" : "已新增", invalidate, onDone: onClose },
  );

  const set = (key: string, value: unknown) => setDraft({ ...draft, [key]: value });
  const numeric = (key: string, label: string) => (
    <Field key={key} label={label}>
      <input
        className={fieldClass}
        inputMode="decimal"
        value={String(draft[key] ?? "")}
        onChange={(e) => set(key, Number(e.target.value) || 0)}
      />
    </Field>
  );

  return (
    <Modal open={open} title={course ? `改「${course.name}」` : "新增课程"} onClose={onClose}>
      <div className="space-y-3">
        <div className="grid gap-3 md:grid-cols-2">
          <Field label="课程编码">
            <input
              className={fieldClass}
              value={String(draft.code ?? "")}
              onChange={(e) => set("code", e.target.value)}
            />
          </Field>
          <Field label="课程名称">
            <input
              className={fieldClass}
              value={String(draft.name ?? "")}
              onChange={(e) => set("name", e.target.value)}
            />
          </Field>
          <Field label="课程类别">
            <select
              className={fieldClass}
              value={String(draft.category)}
              onChange={(e) => set("category", e.target.value)}
            >
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </Field>
          <Field label="课程性质">
            <select
              className={fieldClass}
              value={String(draft.nature)}
              onChange={(e) => set("nature", e.target.value)}
            >
              {NATURES.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </Field>
          {numeric("credits", "学分")}
          {numeric("theory_hours", "理论学时")}
          {numeric("practice_hours", "实践学时")}
          <Field label="考核方式">
            <select
              className={fieldClass}
              value={String(draft.exam ?? "考查")}
              onChange={(e) => set("exam", e.target.value)}
            >
              <option value="考试">考试</option>
              <option value="考查">考查</option>
            </select>
          </Field>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={Boolean(draft.locked)}
            onChange={(e) => set("locked", e.target.checked)}
          />
          锁定（公共课，专业不能改数字）
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={Boolean(draft.is_group)}
            onChange={(e) => set("is_group", e.target.checked)}
          />
          专业群平台课
        </label>
        <div className="flex justify-end gap-2">
          <Button tone="ghost" onClick={onClose}>
            取消
          </Button>
          <Button
            tone="primary"
            disabled={!String(draft.name ?? "").trim() || save.isPending}
            onClick={() => save.mutate(undefined)}
          >
            保存
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function SemesterModal({ course, onClose }: { course: LibraryCourse | null; onClose: () => void }) {
  const { data: colleges } = useColleges();
  const [draft, setDraft] = useState<Record<string, number>>(course?.semester_by_college ?? {});
  const save = useApiMutation(() => baseApi.setSemesters((course as LibraryCourse).id, draft), {
    success: "已保存",
    invalidate: [keys.courses()],
    onDone: onClose,
  });

  return (
    <Modal
      open={course !== null}
      title={`${course?.name ?? ""} · 各学院开课学期`}
      onClose={onClose}
    >
      <p className="mb-3 text-sm text-muted">
        公共课由公共课教学部按学院排，各学院可能不在同一个学期。留空表示沿用默认。
      </p>
      <div className="max-h-72 space-y-2 overflow-y-auto">
        {(colleges ?? []).map((college) => (
          <div key={college.id} className="flex items-center justify-between gap-3">
            <span className="text-sm">{college.name}</span>
            <select
              className="h-9 w-24 rounded-md border border-line bg-surface px-2 text-sm"
              value={draft[String(college.id)] ?? ""}
              onChange={(e) => {
                const next = { ...draft };
                if (e.target.value) next[String(college.id)] = Number(e.target.value);
                else delete next[String(college.id)];
                setDraft(next);
              }}
            >
              <option value="">—</option>
              {[1, 2, 3, 4, 5, 6].map((s) => (
                <option key={s} value={s}>
                  第 {s} 学期
                </option>
              ))}
            </select>
          </div>
        ))}
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <Button tone="ghost" onClick={onClose}>
          取消
        </Button>
        <Button tone="primary" disabled={save.isPending} onClick={() => save.mutate(undefined)}>
          保存
        </Button>
      </div>
    </Modal>
  );
}
