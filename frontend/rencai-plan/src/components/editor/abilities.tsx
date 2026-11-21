import { useState } from "react";
import { plans as planApi, type PlanDetail } from "@/lib/api";
import { keys, useApiMutation } from "@/lib/queries";
import { Button, fieldClass } from "../ui";

export function Abilities({ plan, editable }: { plan: PlanDetail; editable: boolean }) {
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
                {
                  id: -Date.now(),
                  post: "",
                  task: "",
                  quality: "",
                  knowledge: "",
                  ability: "",
                  spec: "",
                  course_names: [],
                },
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
              {["职业岗位", "典型工作任务", "核心素质", "主要知识", "关键能力", "关联课程", ""].map(
                (h) => (
                  <th key={h} className="px-2 py-2 font-medium">
                    {h}
                  </th>
                ),
              )}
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
                            ? {
                                ...r,
                                course_names: e.target.value
                                  .split(/[、,，]/)
                                  .map((s) => s.trim())
                                  .filter(Boolean),
                              }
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
