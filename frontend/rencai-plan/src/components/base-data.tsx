/**
 * 基础数据。教务处能看全部，专业负责人只看课程库（只读）。
 *
 * 课程库里「锁定」的课是公共课：专业引用它时数字跟着课程库走，专业改
 * 不动。公共课的开课学期各学院不同（公共课教学部按学院排），所以学期
 * 存成 college_id → semester 的表，而不是一个数。
 */

import { useState } from "react";
import { toast } from "sonner";
import {
  CATEGORIES,
  NATURES,
  ROLE_LABEL,
  base as baseApi,
  meta as metaApi,
  type Category,
  type Certificate,
  type College,
  type LibraryCourse,
  type Nature,
  type Role,
  type User,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import {
  keys,
  useApiMutation,
  useCertificates,
  useColleges,
  useLibrary,
  useMarks,
  useSchool,
  useTemplates,
  useUsers,
} from "@/lib/queries";
import { Badge, Button, Field, Modal, Panel, fieldClass } from "./ui";

type Pane = "courses" | "org" | "users" | "certs" | "school";

export function BaseData() {
  const { user } = useAuth();
  const readOnly = user?.role === "major";
  const [pane, setPane] = useState<Pane>("courses");

  const panes: { id: Pane; label: string }[] = readOnly
    ? [{ id: "courses", label: "课程库" }]
    : [
        { id: "courses", label: "课程库" },
        { id: "org", label: "学院 / 专业群 / 专业" },
        { id: "users", label: "账号" },
        { id: "certs", label: "证书" },
        { id: "school", label: "学校与模板" },
      ];

  return (
    <div className="space-y-4">
      <h1 className="font-serif text-2xl font-medium">{readOnly ? "课程库" : "基础数据"}</h1>

      {panes.length > 1 ? (
        <div className="flex flex-wrap gap-1 border-b border-line">
          {panes.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setPane(item.id)}
              className={
                pane === item.id
                  ? "h-10 rounded-t-md bg-surface px-3 text-sm text-ink"
                  : "h-10 rounded-t-md px-3 text-sm text-muted hover:text-ink"
              }
            >
              {item.label}
            </button>
          ))}
        </div>
      ) : null}

      {pane === "courses" ? <Library readOnly={readOnly} /> : null}
      {pane === "org" ? <Org /> : null}
      {pane === "users" ? <Users /> : null}
      {pane === "certs" ? <Certs /> : null}
      {pane === "school" ? <School /> : null}
    </div>
  );
}

// --------------------------------------------------------------------------
// 课程库
// --------------------------------------------------------------------------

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

function Library({ readOnly }: { readOnly: boolean }) {
  const [keyword, setKeyword] = useState("");
  const [kind, setKind] = useState("");
  const [editing, setEditing] = useState<LibraryCourse | null>(null);
  const [creating, setCreating] = useState(false);
  const [semesterFor, setSemesterFor] = useState<LibraryCourse | null>(null);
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
                      <button type="button" className="text-accent hover:underline" onClick={() => setEditing(course)}>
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
            <input className={fieldClass} value={String(draft.code ?? "")} onChange={(e) => set("code", e.target.value)} />
          </Field>
          <Field label="课程名称">
            <input className={fieldClass} value={String(draft.name ?? "")} onChange={(e) => set("name", e.target.value)} />
          </Field>
          <Field label="课程类别">
            <select className={fieldClass} value={String(draft.category)} onChange={(e) => set("category", e.target.value)}>
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </Field>
          <Field label="课程性质">
            <select className={fieldClass} value={String(draft.nature)} onChange={(e) => set("nature", e.target.value)}>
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
            <select className={fieldClass} value={String(draft.exam ?? "考查")} onChange={(e) => set("exam", e.target.value)}>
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
  const save = useApiMutation(
    () => baseApi.setSemesters((course as LibraryCourse).id, draft),
    { success: "已保存", invalidate: [keys.courses()], onDone: onClose },
  );

  return (
    <Modal open={course !== null} title={`${course?.name ?? ""} · 各学院开课学期`} onClose={onClose}>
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

// --------------------------------------------------------------------------
// 组织结构
// --------------------------------------------------------------------------

function Org() {
  const { data: colleges, isLoading } = useColleges();
  const { data: users } = useUsers({ role: "major" });
  const [dialog, setDialog] = useState<
    | { kind: "college"; id?: number; name: string; code: string }
    | { kind: "group"; id?: number; collegeId: number; name: string; code: string }
    | {
        kind: "major";
        id?: number;
        groupId: number;
        name: string;
        code: string;
        leadUserId: number | null;
      }
    | null
  >(null);

  const invalidate = [keys.colleges()];
  const removeCollege = useApiMutation((id: number) => baseApi.removeCollege(id), {
    success: "已删除",
    invalidate,
  });
  const removeGroup = useApiMutation((id: number) => baseApi.removeGroup(id), {
    success: "已删除",
    invalidate,
  });
  const removeMajor = useApiMutation((id: number) => baseApi.removeMajor(id), {
    success: "已删除",
    invalidate,
  });

  if (isLoading) return <p className="text-sm text-muted">加载中…</p>;

  return (
    <div className="space-y-3">
      <Button
        tone="primary"
        onClick={() => setDialog({ kind: "college", name: "", code: "" })}
      >
        新增学院
      </Button>

      {(colleges ?? []).map((college) => (
        <Panel key={college.id} className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-medium">{college.name}</p>
            <span className="font-mono text-xs text-muted">{college.code}</span>
            <span className="ml-auto flex gap-2 text-xs">
              <button
                type="button"
                className="text-accent hover:underline"
                onClick={() =>
                  setDialog({ kind: "college", id: college.id, name: college.name, code: college.code })
                }
              >
                改
              </button>
              <button
                type="button"
                className="text-accent hover:underline"
                onClick={() => setDialog({ kind: "group", collegeId: college.id, name: "", code: "" })}
              >
                加专业群
              </button>
              <button
                type="button"
                className="text-danger hover:underline"
                onClick={() => {
                  if (confirm(`删除「${college.name}」？下面还有专业群时会被拒绝。`))
                    removeCollege.mutate(college.id);
                }}
              >
                删
              </button>
            </span>
          </div>

          {college.groups.map((group) => (
            <div key={group.id} className="rounded-md border border-line px-3 py-2">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm">{group.name}</p>
                <span className="font-mono text-xs text-muted">{group.code}</span>
                <span className="ml-auto flex gap-2 text-xs">
                  <button
                    type="button"
                    className="text-accent hover:underline"
                    onClick={() =>
                      setDialog({
                        kind: "group",
                        id: group.id,
                        collegeId: college.id,
                        name: group.name,
                        code: group.code,
                      })
                    }
                  >
                    改
                  </button>
                  <button
                    type="button"
                    className="text-accent hover:underline"
                    onClick={() =>
                      setDialog({
                        kind: "major",
                        groupId: group.id,
                        name: "",
                        code: "",
                        leadUserId: null,
                      })
                    }
                  >
                    加专业
                  </button>
                  <button
                    type="button"
                    className="text-danger hover:underline"
                    onClick={() => {
                      if (confirm(`删除「${group.name}」？`)) removeGroup.mutate(group.id);
                    }}
                  >
                    删
                  </button>
                </span>
              </div>
              <ul className="mt-2 space-y-1">
                {group.majors.map((major) => (
                  <li key={major.id} className="flex flex-wrap items-center gap-2 text-sm">
                    <span>{major.name}</span>
                    <span className="font-mono text-xs text-muted">{major.code}</span>
                    {major.lead_name ? (
                      <Badge>负责人 {major.lead_name}</Badge>
                    ) : (
                      <Badge tone="warn">未指定负责人</Badge>
                    )}
                    <span className="ml-auto flex gap-2 text-xs">
                      <button
                        type="button"
                        className="text-accent hover:underline"
                        onClick={() =>
                          setDialog({
                            kind: "major",
                            id: major.id,
                            groupId: group.id,
                            name: major.name,
                            code: major.code,
                            leadUserId: major.lead_user_id,
                          })
                        }
                      >
                        改
                      </button>
                      <button
                        type="button"
                        className="text-danger hover:underline"
                        onClick={() => {
                          if (confirm(`删除「${major.name}」？已有方案时会被拒绝。`))
                            removeMajor.mutate(major.id);
                        }}
                      >
                        删
                      </button>
                    </span>
                  </li>
                ))}
                {!group.majors.length ? <li className="text-xs text-muted">还没有专业</li> : null}
              </ul>
            </div>
          ))}
          {!college.groups.length ? <p className="text-sm text-muted">还没有专业群</p> : null}
        </Panel>
      ))}

      <OrgModal
        dialog={dialog}
        colleges={colleges ?? []}
        leads={users ?? []}
        onClose={() => setDialog(null)}
      />
    </div>
  );
}

type OrgDialog = NonNullable<Parameters<typeof OrgModal>[0]["dialog"]>;

function OrgModal({
  dialog,
  colleges,
  leads,
  onClose,
}: {
  dialog:
    | { kind: "college"; id?: number; name: string; code: string }
    | { kind: "group"; id?: number; collegeId: number; name: string; code: string }
    | {
        kind: "major";
        id?: number;
        groupId: number;
        name: string;
        code: string;
        leadUserId: number | null;
      }
    | null;
  colleges: College[];
  leads: User[];
  onClose: () => void;
}) {
  const [draft, setDraft] = useState(dialog);
  const current = draft && dialog && draft.kind === dialog.kind ? draft : dialog;

  const save = useApiMutation(
    () => {
      const d = current as OrgDialog;
      if (d.kind === "college")
        return d.id
          ? baseApi.patchCollege(d.id, d.name, d.code)
          : baseApi.createCollege(d.name, d.code);
      if (d.kind === "group")
        return d.id
          ? baseApi.patchGroup(d.id, d.collegeId, d.name, d.code)
          : baseApi.createGroup(d.collegeId, d.name, d.code);
      return d.id
        ? baseApi.patchMajor(d.id, d.groupId, d.name, d.code, d.leadUserId)
        : baseApi.createMajor(d.groupId, d.name, d.code, d.leadUserId);
    },
    { success: "已保存", invalidate: [keys.colleges()], onDone: onClose },
  );

  if (!current) return null;
  const title = { college: "学院", group: "专业群", major: "专业" }[current.kind];
  const groups = colleges.flatMap((c) =>
    c.groups.map((g) => ({ ...g, college: c.name })),
  );

  return (
    <Modal open title={`${current.id ? "改" : "新增"}${title}`} onClose={onClose}>
      <div className="space-y-3">
        <Field label="名称">
          <input
            className={fieldClass}
            value={current.name}
            onChange={(e) => setDraft({ ...current, name: e.target.value })}
          />
        </Field>
        <Field label="代码">
          <input
            className={fieldClass}
            value={current.code}
            onChange={(e) => setDraft({ ...current, code: e.target.value })}
          />
        </Field>

        {current.kind === "group" ? (
          <Field label="所属学院">
            <select
              className={fieldClass}
              value={current.collegeId}
              onChange={(e) => setDraft({ ...current, collegeId: Number(e.target.value) })}
            >
              {colleges.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </Field>
        ) : null}

        {current.kind === "major" ? (
          <>
            <Field label="所属专业群">
              <select
                className={fieldClass}
                value={current.groupId}
                onChange={(e) => setDraft({ ...current, groupId: Number(e.target.value) })}
              >
                {groups.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.college} · {g.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="专业负责人">
              <select
                className={fieldClass}
                value={current.leadUserId ?? ""}
                onChange={(e) =>
                  setDraft({
                    ...current,
                    leadUserId: e.target.value ? Number(e.target.value) : null,
                  })
                }
              >
                <option value="">暂不指定</option>
                {leads.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name}（{u.username}）
                  </option>
                ))}
              </select>
            </Field>
          </>
        ) : null}

        <div className="flex justify-end gap-2">
          <Button tone="ghost" onClick={onClose}>
            取消
          </Button>
          <Button
            tone="primary"
            disabled={!current.name.trim() || save.isPending}
            onClick={() => save.mutate(undefined)}
          >
            保存
          </Button>
        </div>
      </div>
    </Modal>
  );
}

// --------------------------------------------------------------------------
// 账号
// --------------------------------------------------------------------------

function Users() {
  const [keyword, setKeyword] = useState("");
  const [role, setRole] = useState("");
  const [creating, setCreating] = useState(false);
  const { data: users, isLoading } = useUsers({
    keyword: keyword || undefined,
    role: role || undefined,
  });
  const { data: colleges } = useColleges();

  const patch = useApiMutation(
    ({ id, body }: { id: number; body: Record<string, unknown> }) => baseApi.patchUser(id, body),
    { invalidate: [keys.users()] },
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <input
          className="h-11 w-56 rounded-md border border-line bg-surface px-3 text-sm"
          placeholder="搜姓名或用户名"
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
        />
        <select
          className="h-11 rounded-md border border-line bg-surface px-3 text-sm"
          value={role}
          onChange={(e) => setRole(e.target.value)}
        >
          <option value="">全部角色</option>
          <option value="admin">教务处</option>
          <option value="college">学院</option>
          <option value="major">专业负责人</option>
        </select>
        <Button tone="primary" onClick={() => setCreating(true)}>
          新增账号
        </Button>
      </div>

      {isLoading ? <p className="text-sm text-muted">加载中…</p> : null}

      <div className="overflow-x-auto rounded-lg border border-line bg-surface">
        <table className="w-full min-w-[760px] border-collapse text-left text-sm">
          <thead className="bg-inset text-muted">
            <tr>
              {["用户名", "姓名", "角色", "范围", "状态", "操作"].map((h) => (
                <th key={h} className="px-3 py-2 font-medium">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(users ?? []).map((u) => (
              <tr key={u.id} className="border-t border-line">
                <td className="px-3 py-2 font-mono text-xs">{u.username}</td>
                <td className="px-3 py-2">{u.name}</td>
                <td className="px-3 py-2">{ROLE_LABEL[u.role]}</td>
                <td className="px-3 py-2 text-muted">
                  {u.major_name ?? u.college_name ?? "全校"}
                </td>
                <td className="px-3 py-2">
                  {u.active === false ? <Badge tone="danger">已停用</Badge> : <Badge tone="ok">正常</Badge>}
                </td>
                <td className="px-3 py-2">
                  <span className="flex gap-2 text-xs">
                    <button
                      type="button"
                      className="text-accent hover:underline"
                      onClick={() => {
                        const next = prompt(`给「${u.name}」设新密码（至少 8 位）`);
                        if (!next) return;
                        if (next.length < 8) {
                          toast.error("密码至少 8 位");
                          return;
                        }
                        patch.mutate(
                          { id: u.id, body: { password: next } },
                          { onSuccess: () => toast.success("密码已重置") },
                        );
                      }}
                    >
                      重置密码
                    </button>
                    <button
                      type="button"
                      className={u.active === false ? "text-ok hover:underline" : "text-danger hover:underline"}
                      onClick={() =>
                        patch.mutate(
                          { id: u.id, body: { active: u.active === false } },
                          { onSuccess: () => toast.success(u.active === false ? "已启用" : "已停用") },
                        )
                      }
                    >
                      {u.active === false ? "启用" : "停用"}
                    </button>
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <UserModal open={creating} colleges={colleges ?? []} onClose={() => setCreating(false)} />
    </div>
  );
}

function UserModal({
  open,
  colleges,
  onClose,
}: {
  open: boolean;
  colleges: College[];
  onClose: () => void;
}) {
  const [draft, setDraft] = useState({
    username: "",
    name: "",
    password: "",
    role: "major" as Role,
    college_id: null as number | null,
    major_id: null as number | null,
  });

  const create = useApiMutation(() => baseApi.createUser(draft), {
    invalidate: [keys.users()],
    onDone: (user) => {
      toast.success(
        user.initial_password
          ? `已创建，初始密码 ${user.initial_password}`
          : "账号已创建",
      );
      onClose();
    },
  });

  const majors = colleges.flatMap((c) =>
    c.groups.flatMap((g) => g.majors.map((m) => ({ ...m, college: c.name }))),
  );

  return (
    <Modal open={open} title="新增账号" onClose={onClose}>
      <div className="space-y-3">
        <Field label="用户名（登录用）">
          <input
            className={fieldClass}
            value={draft.username}
            onChange={(e) => setDraft({ ...draft, username: e.target.value.trim() })}
          />
        </Field>
        <Field label="姓名">
          <input
            className={fieldClass}
            value={draft.name}
            onChange={(e) => setDraft({ ...draft, name: e.target.value })}
          />
        </Field>
        <Field label="初始密码（留空则系统生成）">
          <input
            className={fieldClass}
            value={draft.password}
            onChange={(e) => setDraft({ ...draft, password: e.target.value })}
          />
        </Field>
        <Field label="角色">
          <select
            className={fieldClass}
            value={draft.role}
            onChange={(e) =>
              setDraft({ ...draft, role: e.target.value as Role, college_id: null, major_id: null })
            }
          >
            <option value="major">专业负责人</option>
            <option value="college">学院</option>
            <option value="admin">教务处</option>
          </select>
        </Field>
        {draft.role === "college" ? (
          <Field label="所属学院">
            <select
              className={fieldClass}
              value={draft.college_id ?? ""}
              onChange={(e) => setDraft({ ...draft, college_id: Number(e.target.value) })}
            >
              <option value="">请选择</option>
              {colleges.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </Field>
        ) : null}
        {draft.role === "major" ? (
          <Field label="负责的专业">
            <select
              className={fieldClass}
              value={draft.major_id ?? ""}
              onChange={(e) => setDraft({ ...draft, major_id: Number(e.target.value) })}
            >
              <option value="">请选择</option>
              {majors.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.college} · {m.name}
                </option>
              ))}
            </select>
          </Field>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button tone="ghost" onClick={onClose}>
            取消
          </Button>
          <Button
            tone="primary"
            disabled={
              !draft.username.trim() ||
              !draft.name.trim() ||
              (draft.role === "college" && !draft.college_id) ||
              (draft.role === "major" && !draft.major_id) ||
              create.isPending
            }
            onClick={() => create.mutate(undefined)}
          >
            创建
          </Button>
        </div>
      </div>
    </Modal>
  );
}

// --------------------------------------------------------------------------
// 证书
// --------------------------------------------------------------------------

function Certs() {
  const { data: list, isLoading } = useCertificates();
  const [editing, setEditing] = useState<Certificate | null>(null);
  const [creating, setCreating] = useState(false);
  const remove = useApiMutation((id: number) => baseApi.removeCertificate(id), {
    success: "已删除",
    invalidate: [keys.certificates()],
  });

  return (
    <div className="space-y-3">
      <Button tone="primary" onClick={() => setCreating(true)}>
        新增证书
      </Button>
      <p className="text-sm text-muted">
        方案里的「证书置换」从这个表里选。1+X 和职业技能等级证书都放这里。
      </p>
      {isLoading ? <p className="text-sm text-muted">加载中…</p> : null}
      <div className="overflow-x-auto rounded-lg border border-line bg-surface">
        <table className="w-full min-w-[520px] border-collapse text-left text-sm">
          <thead className="bg-inset text-muted">
            <tr>
              {["证书名称", "类型", "等级", ""].map((h) => (
                <th key={h} className="px-3 py-2 font-medium">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(list ?? []).map((cert) => (
              <tr key={cert.id} className="border-t border-line">
                <td className="px-3 py-2">{cert.name}</td>
                <td className="px-3 py-2">{cert.type}</td>
                <td className="px-3 py-2">{cert.level}</td>
                <td className="px-3 py-2">
                  <span className="flex gap-2 text-xs">
                    <button type="button" className="text-accent hover:underline" onClick={() => setEditing(cert)}>
                      改
                    </button>
                    <button
                      type="button"
                      className="text-danger hover:underline"
                      onClick={() => remove.mutate(cert.id)}
                    >
                      删
                    </button>
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <CertModal
        open={creating || editing !== null}
        cert={editing}
        onClose={() => {
          setCreating(false);
          setEditing(null);
        }}
      />
    </div>
  );
}

function CertModal({
  open,
  cert,
  onClose,
}: {
  open: boolean;
  cert: Certificate | null;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState({
    name: cert?.name ?? "",
    type: cert?.type ?? "1+X",
    level: cert?.level ?? "中级",
  });
  const save = useApiMutation(
    () =>
      cert
        ? baseApi.patchCertificate(cert.id, draft.name, draft.type, draft.level)
        : baseApi.createCertificate(draft.name, draft.type, draft.level),
    { success: "已保存", invalidate: [keys.certificates()], onDone: onClose },
  );

  return (
    <Modal open={open} title={cert ? "改证书" : "新增证书"} onClose={onClose}>
      <div className="space-y-3">
        <Field label="证书名称">
          <input className={fieldClass} value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
        </Field>
        <Field label="类型">
          <select className={fieldClass} value={draft.type} onChange={(e) => setDraft({ ...draft, type: e.target.value })}>
            <option value="1+X">1+X</option>
            <option value="职业技能等级">职业技能等级</option>
            <option value="行业资格">行业资格</option>
          </select>
        </Field>
        <Field label="等级">
          <select className={fieldClass} value={draft.level} onChange={(e) => setDraft({ ...draft, level: e.target.value })}>
            <option value="初级">初级</option>
            <option value="中级">中级</option>
            <option value="高级">高级</option>
          </select>
        </Field>
        <div className="flex justify-end gap-2">
          <Button tone="ghost" onClick={onClose}>
            取消
          </Button>
          <Button tone="primary" disabled={!draft.name.trim() || save.isPending} onClick={() => save.mutate(undefined)}>
            保存
          </Button>
        </div>
      </div>
    </Modal>
  );
}

// --------------------------------------------------------------------------
// 学校 / 模板 / 符号
// --------------------------------------------------------------------------

function School() {
  const { data: school } = useSchool();
  const { data: templates } = useTemplates();
  const { data: marks } = useMarks();
  const [draft, setDraft] = useState<{ name: string; doc_no: string } | null>(null);
  const current = draft ?? school ?? { name: "", doc_no: "" };

  const save = useApiMutation(() => metaApi.saveSchool(current.name, current.doc_no), {
    success: "已保存",
    invalidate: [keys.school()],
  });
  const downloadTemplate = useApiMutation((key: string) => metaApi.downloadTemplate(key), {
    success: (name) => `已下载 ${name}`,
  });

  return (
    <div className="space-y-4">
      <Panel className="space-y-3">
        <p className="text-sm font-medium">学校信息（导出时写进封面和页眉）</p>
        <Field label="学校名称">
          <input
            className={fieldClass}
            value={current.name}
            onChange={(e) => setDraft({ ...current, name: e.target.value })}
          />
        </Field>
        <Field label="文件编号">
          <input
            className={fieldClass}
            value={current.doc_no}
            onChange={(e) => setDraft({ ...current, doc_no: e.target.value })}
          />
        </Field>
        <p className="text-xs text-muted">
          学校正在更名（长沙环境保护职业技术学院 → 湖南环境职业技术学院）。改这里，
          所有后续导出跟着变，已导出的 Word 不受影响。
        </p>
        <Button tone="primary" disabled={save.isPending} onClick={() => save.mutate(undefined)}>
          保存
        </Button>
      </Panel>

      <Panel className="space-y-2">
        <p className="text-sm font-medium">Word 模板</p>
        <p className="text-xs text-muted">
          导出直接套这些模板的格式。缺哪个就只能导出纯文本结构，格式会跟学校要求不一致。
        </p>
        {(templates ?? []).map((t) => (
          <div key={t.key} className="flex items-center justify-between gap-3 rounded-md border border-line px-3 py-2">
            <span className="text-sm">
              {t.label}
              <span className="ml-2 font-mono text-xs text-muted">{t.key}</span>
            </span>
            <span className="flex items-center gap-2">
              {t.available ? <Badge tone="ok">在位</Badge> : <Badge tone="danger">缺失</Badge>}
              {t.available ? (
                <Button
                  tone="quiet"
                  className="h-8 px-3 text-xs"
                  onClick={() => downloadTemplate.mutate(t.key)}
                >
                  下载
                </Button>
              ) : null}
            </span>
          </div>
        ))}
      </Panel>

      <Panel>
        <p className="mb-2 text-sm font-medium">进程表符号（附表1 注3，导出时原样写回）</p>
        <ul className="grid gap-1 text-sm md:grid-cols-2">
          {(marks ?? []).map((m) => (
            <li key={m.mark}>
              <span className="mr-2 font-serif text-base">{m.mark}</span>
              {m.meaning}
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}
