import { useRef, useState } from "react";
import { plans as planApi, type PlanDetail } from "@/lib/api";
import { keys, useApiMutation } from "@/lib/queries";
import { Button, Field, areaClass, fieldClass } from "../ui";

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

export function Chapters({ plan, editable }: { plan: PlanDetail; editable: boolean }) {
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
          <Button
            tone="primary"
            disabled={!dirty || save.isPending}
            onClick={() => save.mutate(undefined)}
          >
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
