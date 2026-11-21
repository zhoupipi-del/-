import { useState } from "react";
import { plans as planApi, type PlanCourse, type PlanDetail } from "@/lib/api";
import { keys, useApiMutation } from "@/lib/queries";
import { Badge, Button, Field, Panel, areaClass } from "../ui";

export function Descriptions({ plan, editable }: { plan: PlanDetail; editable: boolean }) {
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
