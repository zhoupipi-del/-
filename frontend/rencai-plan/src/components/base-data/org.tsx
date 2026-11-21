import { useState } from "react";
import { base as baseApi, type College, type User } from "@/lib/api";
import { keys, useApiMutation, useColleges, useUsers } from "@/lib/queries";
import { Badge, Button, Field, Modal, Panel, fieldClass } from "../ui";

// 组织结构

export function Org() {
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
      <Button tone="primary" onClick={() => setDialog({ kind: "college", name: "", code: "" })}>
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
                  setDialog({
                    kind: "college",
                    id: college.id,
                    name: college.name,
                    code: college.code,
                  })
                }
              >
                改
              </button>
              <button
                type="button"
                className="text-accent hover:underline"
                onClick={() =>
                  setDialog({ kind: "group", collegeId: college.id, name: "", code: "" })
                }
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
  const groups = colleges.flatMap((c) => c.groups.map((g) => ({ ...g, college: c.name })));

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
