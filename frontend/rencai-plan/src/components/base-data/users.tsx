import { useState } from "react";
import { toast } from "sonner";
import { ROLE_LABEL, base as baseApi, type College, type Role } from "@/lib/api";
import { keys, useApiMutation, useColleges, useUsers } from "@/lib/queries";
import { Badge, Button, Field, Modal, fieldClass } from "../ui";

// 账号

export function Users() {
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
                <td className="px-3 py-2 text-muted">{u.major_name ?? u.college_name ?? "全校"}</td>
                <td className="px-3 py-2">
                  {u.active === false ? (
                    <Badge tone="danger">已停用</Badge>
                  ) : (
                    <Badge tone="ok">正常</Badge>
                  )}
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
                      className={
                        u.active === false
                          ? "text-ok hover:underline"
                          : "text-danger hover:underline"
                      }
                      onClick={() =>
                        patch.mutate(
                          { id: u.id, body: { active: u.active === false } },
                          {
                            onSuccess: () =>
                              toast.success(u.active === false ? "已启用" : "已停用"),
                          },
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
        user.initial_password ? `已创建，初始密码 ${user.initial_password}` : "账号已创建",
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
