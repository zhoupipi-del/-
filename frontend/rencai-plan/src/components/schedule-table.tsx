/**
 * 教学进程表编辑器（附表1）。
 *
 * 为什么是手写的表格而不是 vxe-table / Handsontable：
 * 这张表的形状太特殊——三行合并表头、课程类别纵向合并、中间夹着按组
 * 算的小计/合计行、六个学期列里填的是 `2+※（2-19）` 这种表达式。通用
 * 表格控件要么表达不了这些合并，要么得写一堆配置去绕，还不如直接按
 * 这张表的样子写。vxe-table 只有 Vue 版，Handsontable 商用要授权。
 *
 * 行为对齐后端：分组方式、小计口径（选修组用计划值）、符号含义都和
 * app/export/layout.py 一致，所以屏幕上看到的和导出的 Word 是一份数。
 */

import { useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import {
  CATEGORIES,
  type Category,
  type Nature,
  type PlanCourse,
  type Schedule,
} from "@/lib/api";
import {
  MARKS,
  MARK_MEANINGS,
  formatCell,
  fromApi,
  parseCell,
  validateCell,
} from "@/lib/schedule";
import { Button } from "./ui";

const SEMESTERS = [1, 2, 3, 4, 5, 6];
const SEMESTER_LABEL = ["一学期", "二学期", "三学期", "四学期", "五学期", "六学期"];

/** 选修组的计划值，见后端 Plan.elective_quotas。 */
export type ElectiveQuotas = Record<
  string,
  { count?: number; credits?: number; theory_hours?: number; practice_hours?: number }
>;

type Totals = { count: number; credits: number; theory: number; practice: number; hours: number };

function sum(courses: PlanCourse[]): Totals {
  const theory = courses.reduce((acc, c) => acc + (c.theory_hours || 0), 0);
  const practice = courses.reduce((acc, c) => acc + (c.practice_hours || 0), 0);
  return {
    count: courses.length,
    credits: courses.reduce((acc, c) => acc + (c.credits || 0), 0),
    theory,
    practice,
    hours: theory + practice,
  };
}

/** 选修组给了计划值就用计划值——列出的课比学生实际修的多。 */
function totalsOf(courses: PlanCourse[], quota?: ElectiveQuotas[string]): Totals {
  if (!quota) return sum(courses);
  const theory = quota.theory_hours ?? 0;
  const practice = quota.practice_hours ?? 0;
  return {
    count: quota.count ?? courses.length,
    credits: quota.credits ?? 0,
    theory,
    practice,
    hours: theory + practice,
  };
}

const isElective = (c: PlanCourse) => c.nature !== "必修";

function num(value: number) {
  return Number.isInteger(value) ? String(value) : String(Math.round(value * 100) / 100);
}

type Row =
  | { kind: "course"; course: PlanCourse; category: string; nature: string; groupKey: string }
  | { kind: "subtotal" | "total"; label: string; category: string; totals: Totals; weekly: number[] }
  | { kind: "weekly"; label: string; weekly: number[] }
  | { kind: "grand"; label: string; totals: Totals }
  | { kind: "percent"; label: string; totals: Totals };

function weeklyBySemester(courses: PlanCourse[]): number[] {
  const out = [0, 0, 0, 0, 0, 0];
  for (const course of courses) {
    for (const item of course.schedules) {
      if (item.weekly_hours && item.semester >= 1 && item.semester <= 6) {
        out[item.semester - 1] += item.weekly_hours;
      }
    }
  }
  return out;
}

/** 按学校的分组方式摊成行，和后端 build_rows 一致。 */
function buildRows(courses: PlanCourse[], quotas: ElectiveQuotas): Row[] {
  const ordered = [...courses].sort((a, b) => a.sort_order - b.sort_order);
  const pick = (category: Category, elective?: boolean) =>
    ordered.filter(
      (c) => c.category === category && (elective === undefined || isElective(c) === elective),
    );

  const rows: Row[] = [];
  const addTotal = (
    kind: "subtotal" | "total",
    label: string,
    category: string,
    parts: [PlanCourse[], ElectiveQuotas[string] | undefined][],
    forWeekly: PlanCourse[],
  ) => {
    const acc: Totals = { count: 0, credits: 0, theory: 0, practice: 0, hours: 0 };
    for (const [group, quota] of parts) {
      if (!group.length) continue;
      const t = totalsOf(group, quota);
      acc.count += t.count;
      acc.credits += t.credits;
      acc.theory += t.theory;
      acc.practice += t.practice;
      acc.hours += t.hours;
    }
    rows.push({ kind, label, category, totals: acc, weekly: weeklyBySemester(forWeekly) });
  };

  // 公共基础
  const pubReq = pick("公共基础", false);
  const pubEle = pick("公共基础", true);
  const pubQuota = quotas["公共基础"];
  if (pubReq.length) {
    for (const course of pubReq) {
      rows.push({
        kind: "course", course, category: "公共基础", nature: "必修",
        groupKey: "公共基础/必修",
      });
    }
    addTotal("subtotal", "小计", "公共基础", [[pubReq, undefined]], pubReq);
  }
  if (pubEle.length) {
    const floor = pubQuota?.credits ?? sum(pubEle).credits;
    const label = `选修（不少于${num(floor)}学分）`;
    for (const course of pubEle) {
      rows.push({
        kind: "course", course, category: "公共基础", nature: label,
        groupKey: "公共基础/选修",
      });
    }
    addTotal("subtotal", "小计", "公共基础", [[pubEle, pubQuota]], pubEle);
  }
  if (pubReq.length || pubEle.length) {
    addTotal("total", "合计", "公共基础", [[pubReq, undefined], [pubEle, pubQuota]], [...pubReq, ...pubEle]);
  }

  // 专业课程
  for (const [category, title] of [
    ["专业基础", "专业基础课"],
    ["专业核心", "专业核心课"],
    ["专业拓展", "专业拓展课"],
  ] as [Category, string][]) {
    const required = pick(category, false);
    const elective = pick(category, true);
    if (!required.length && !elective.length) continue;
    const quota = quotas[category];
    for (const course of required) {
      rows.push({
        kind: "course", course, category: "专业课程", nature: `${title}（必修）`,
        groupKey: `${title}/必修`,
      });
    }
    if (elective.length) {
      const floor = quota?.credits ?? sum(elective).credits;
      for (const course of elective) {
        rows.push({
          kind: "course", course, category: "专业课程",
          nature: `${title}（选修、不少于${num(floor)}学分）`,
          groupKey: `${title}/选修`,
        });
      }
    }
    addTotal("total", "合计", "专业课程", [[required, undefined], [elective, quota]], [...required, ...elective]);
  }

  // 周学时数（不含集中实践）
  rows.push({
    kind: "weekly",
    label: "周学时数",
    weekly: weeklyBySemester(ordered.filter((c) => c.category !== "集中实践")),
  });

  // 集中实践
  const practice = pick("集中实践");
  if (practice.length) {
    for (const course of practice) {
      rows.push({ kind: "course", course, category: "", nature: "必修", groupKey: "集中实践/必修" });
    }
    addTotal("total", "合计", "", [[practice, undefined]], practice);
  }

  // 总计与百分比
  const acc: Totals = { count: 0, credits: 0, theory: 0, practice: 0, hours: 0 };
  for (const category of CATEGORIES) {
    const required = pick(category, false);
    const elective = pick(category, true);
    for (const [group, quota] of [
      [required, undefined],
      [elective, quotas[category]],
    ] as [PlanCourse[], ElectiveQuotas[string] | undefined][]) {
      if (!group.length) continue;
      const t = totalsOf(group, quota);
      acc.count += t.count;
      acc.credits += t.credits;
      acc.theory += t.theory;
      acc.practice += t.practice;
      acc.hours += t.hours;
    }
  }
  rows.push({ kind: "grand", label: "总计", totals: acc });
  rows.push({ kind: "percent", label: "所占百分比", totals: acc });
  return rows;
}

// --------------------------------------------------------------------------

type Props = {
  courses: PlanCourse[];
  quotas?: ElectiveQuotas;
  editable: boolean;
  /** 出问题的课程行，核查报告点过来时高亮 */
  highlightIds?: number[];
  onPatch: (courseId: number, patch: Record<string, unknown>) => void;
  onRemove: (courseId: number) => void;
  onAdd: () => void;
  onAddFromLibrary: () => void;
  onImport: () => void;
  onRestoreLocked: () => void;
};

export function ScheduleTable({
  courses,
  quotas = {},
  editable,
  highlightIds = [],
  onPatch,
  onRemove,
  onAdd,
  onAddFromLibrary,
  onImport,
  onRestoreLocked,
}: Props) {
  const rows = useMemo(() => buildRows(courses, quotas), [courses, quotas]);
  const highlight = useMemo(() => new Set(highlightIds), [highlightIds]);

  // 纵向合并：同组的第一行写字，后面留空
  let prevCategory: string | null = null;
  let prevNature: string | null = null;

  return (
    <div className="space-y-3">
      {editable ? (
        <div className="flex flex-wrap gap-2">
          <Button tone="primary" onClick={onAddFromLibrary}>
            从课程库添加
          </Button>
          <Button tone="quiet" onClick={onAdd}>
            空白行
          </Button>
          <Button tone="quiet" onClick={onImport}>
            导入 Word
          </Button>
          <Button tone="quiet" onClick={onRestoreLocked}>
            恢复锁定课
          </Button>
        </div>
      ) : (
        <p className="text-sm text-muted">当前状态只读。已发布方案要改，请发起变更。</p>
      )}

      <MarkLegend />

      <div className="overflow-x-auto rounded-lg border border-line bg-surface">
        <table className="w-full min-w-[1500px] border-collapse text-center text-xs">
          <thead className="sticky top-0 z-10 bg-inset">
            <tr>
              <th rowSpan={3} className={th}>课程<br />类别</th>
              <th rowSpan={3} className={th}>课程<br />性质</th>
              <th rowSpan={3} className={th}>课程编码</th>
              <th rowSpan={3} className={`${th} min-w-[180px]`}>课程名称</th>
              <th rowSpan={3} className={th}>学分</th>
              <th colSpan={3} className={th}>学时</th>
              <th rowSpan={3} className={th}>考核<br />方式</th>
              <th colSpan={6} className={th}>教学周及周学时分配</th>
              <th rowSpan={3} className={th}>备注</th>
              {editable ? <th rowSpan={3} className={th} /> : null}
            </tr>
            <tr>
              <th rowSpan={2} className={th}>总学时</th>
              <th rowSpan={2} className={th}>理论<br />学时</th>
              <th rowSpan={2} className={th}>实践<br />学时</th>
              <th colSpan={2} className={th}>第一学年</th>
              <th colSpan={2} className={th}>第二学年</th>
              <th colSpan={2} className={th}>第三学年</th>
            </tr>
            <tr>
              {SEMESTER_LABEL.map((label) => (
                <th key={label} className={`${th} min-w-[110px]`}>{label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => {
              if (row.kind !== "course") {
                prevCategory = null;
                prevNature = null;
                return <SummaryRow key={`${row.kind}-${index}`} row={row} editable={editable} />;
              }
              const sameCategory = row.category === prevCategory;
              const sameNature = row.groupKey === prevNature;
              prevCategory = row.category;
              prevNature = row.groupKey;
              return (
                <CourseRow
                  key={row.course.id}
                  course={row.course}
                  category={sameCategory ? "" : row.category}
                  nature={sameNature ? "" : row.nature}
                  editable={editable}
                  flagged={highlight.has(row.course.id)}
                  onPatch={onPatch}
                  onRemove={onRemove}
                />
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const th = "border border-line px-2 py-1.5 font-medium align-middle";
const td = "border border-line px-1 py-1 align-middle";

function MarkLegend() {
  return (
    <p className="text-xs text-muted">
      学期格子写法：<code className="rounded bg-inset px-1">2（2-19）</code> 周学时2、第2–19周；
      <code className="ml-1 rounded bg-inset px-1">0.5+※（10-17）</code> 带符号。符号含义：
      {MARKS.map((mark) => (
        <span key={mark} className="ml-2">
          <b>{mark}</b> {MARK_MEANINGS[mark]}
        </span>
      ))}
    </p>
  );
}

function SummaryRow({ row, editable }: { row: Row; editable: boolean }) {
  if (row.kind === "course") return null;
  const span = editable ? 1 : 0;

  if (row.kind === "weekly") {
    return (
      <tr className="bg-inset font-medium">
        <td className={td} colSpan={9}>周学时数</td>
        {row.weekly.map((value, i) => (
          <td key={i} className={td}>{value ? num(value) : 0}</td>
        ))}
        <td className={td} colSpan={1 + span} />
      </tr>
    );
  }
  if (row.kind === "grand" || row.kind === "percent") {
    const t = row.totals;
    const isPercent = row.kind === "percent";
    const theory = isPercent ? (t.hours ? `${((t.theory / t.hours) * 100).toFixed(2)}%` : "") : num(t.theory);
    const practice = isPercent ? (t.hours ? `${((t.practice / t.hours) * 100).toFixed(2)}%` : "") : num(t.practice);
    return (
      <tr className="bg-inset font-semibold">
        <td className={td} colSpan={4}>{row.label}</td>
        <td className={td}>{isPercent ? "" : num(t.credits)}</td>
        <td className={td}>{isPercent ? "" : num(t.hours)}</td>
        <td className={td}>{theory}</td>
        <td className={td}>{practice}</td>
        <td className={td} colSpan={8 + span} />
      </tr>
    );
  }

  const t = row.totals;
  const isSubtotal = row.kind === "subtotal";
  return (
    <tr className={isSubtotal ? "bg-inset/60 font-medium" : "bg-inset font-semibold"}>
      <td className={td}>{isSubtotal ? "" : row.category}</td>
      <td className={td} colSpan={isSubtotal ? 2 : 2}>{row.label}</td>
      <td className={td} />
      <td className={td}>{num(t.credits)}</td>
      <td className={td}>{num(t.hours)}</td>
      <td className={td}>{num(t.theory)}</td>
      <td className={td}>{num(t.practice)}</td>
      <td className={td} />
      {row.weekly.map((value, i) => (
        <td key={i} className={td}>{value ? num(value) : 0}</td>
      ))}
      <td className={td} colSpan={1 + span} />
    </tr>
  );
}

function CourseRow({
  course,
  category,
  nature,
  editable,
  flagged,
  onPatch,
  onRemove,
}: {
  course: PlanCourse;
  category: string;
  nature: string;
  editable: boolean;
  flagged: boolean;
  onPatch: (id: number, patch: Record<string, unknown>) => void;
  onRemove: (id: number) => void;
}) {
  const locked = course.locked;
  const canEditField = editable && !locked;
  const rowClass = flagged
    ? "bg-danger/10"
    : locked
      ? "bg-inset/40"
      : "";

  return (
    <tr className={rowClass}>
      <td className={`${td} whitespace-nowrap text-muted`}>{category}</td>
      <td className={`${td} whitespace-nowrap text-muted`}>{nature}</td>
      <td className={td}>
        <Cell
          value={course.code}
          disabled={!canEditField}
          onCommit={(v) => onPatch(course.id, { code: v })}
          width="w-24"
        />
      </td>
      <td className={`${td} text-left`}>
        <Cell
          value={course.name}
          disabled={!canEditField}
          onCommit={(v) => onPatch(course.id, { name: v })}
          width="w-full"
          align="text-left"
        />
        {locked ? <span className="ml-1 text-[10px] text-muted">锁定</span> : null}
      </td>
      <td className={td}>
        <NumberCell
          value={course.credits}
          disabled={!canEditField}
          onCommit={(v) => onPatch(course.id, { credits: v })}
        />
      </td>
      <td className={`${td} tabular-nums text-muted`}>{course.total_hours}</td>
      <td className={td}>
        <NumberCell
          value={course.theory_hours}
          disabled={!canEditField}
          integer
          onCommit={(v) => onPatch(course.id, { theory_hours: v })}
        />
      </td>
      <td className={td}>
        <NumberCell
          value={course.practice_hours}
          disabled={!canEditField}
          integer
          onCommit={(v) => onPatch(course.id, { practice_hours: v })}
        />
      </td>
      <td className={td}>
        <Cell
          value={course.exam}
          disabled={!canEditField}
          onCommit={(v) => onPatch(course.id, { exam: v })}
          width="w-14"
        />
      </td>
      {SEMESTERS.map((semester) => (
        <td key={semester} className={td}>
          <ScheduleCell
            course={course}
            semester={semester}
            disabled={!editable}
            onCommit={(schedules) => onPatch(course.id, { schedules })}
          />
        </td>
      ))}
      <td className={td}>
        <Cell
          value={course.remark}
          disabled={!editable}
          onCommit={(v) => onPatch(course.id, { remark: v })}
          width="w-16"
        />
      </td>
      {editable ? (
        <td className={td}>
          <button
            type="button"
            className="text-xs text-danger hover:underline disabled:text-muted disabled:no-underline"
            disabled={locked}
            title={locked ? "公共课或群课不能删" : "删除这一行"}
            onClick={() => onRemove(course.id)}
          >
            删
          </button>
        </td>
      ) : null}
    </tr>
  );
}

/** 失焦才提交，避免每敲一个字就发一次请求。 */
function Cell({
  value,
  disabled,
  onCommit,
  width = "w-20",
  align = "text-center",
}: {
  value: string;
  disabled?: boolean;
  onCommit: (value: string) => void;
  width?: string;
  align?: string;
}) {
  const [draft, setDraft] = useState(value);
  const committed = useRef(value);
  if (value !== committed.current) {
    committed.current = value;
    if (draft !== value) setDraft(value);
  }
  return (
    <input
      className={`${width} ${align} rounded border border-transparent bg-transparent px-1 py-0.5 text-xs hover:border-line focus:border-accent focus:bg-surface focus:outline-none disabled:cursor-not-allowed disabled:text-muted`}
      disabled={disabled}
      value={draft}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={() => {
        if (draft !== committed.current) {
          committed.current = draft;
          onCommit(draft);
        }
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") e.currentTarget.blur();
        if (e.key === "Escape") {
          setDraft(committed.current);
          e.currentTarget.blur();
        }
      }}
    />
  );
}

function NumberCell({
  value,
  disabled,
  integer,
  onCommit,
}: {
  value: number;
  disabled?: boolean;
  integer?: boolean;
  onCommit: (value: number) => void;
}) {
  return (
    <Cell
      value={String(value ?? 0)}
      disabled={disabled}
      width="w-14"
      onCommit={(text) => {
        const parsed = Number(text);
        if (!Number.isFinite(parsed) || parsed < 0) {
          toast.error("要填一个不小于 0 的数");
          return;
        }
        onCommit(integer ? Math.round(parsed) : parsed);
      }}
    />
  );
}

/**
 * 学期格子。边输边校验，格式不对当场标红，不用等提交。
 */
function ScheduleCell({
  course,
  semester,
  disabled,
  onCommit,
}: {
  course: PlanCourse;
  semester: number;
  disabled?: boolean;
  onCommit: (schedules: { semester: number; raw: string }[]) => void;
}) {
  const current = course.schedules.find((s) => s.semester === semester);
  const value = current?.text ?? "";
  const [draft, setDraft] = useState(value);
  const committed = useRef(value);
  if (value !== committed.current) {
    committed.current = value;
    if (draft !== value) setDraft(value);
  }
  const error = validateCell(draft);

  const commit = () => {
    if (draft === committed.current) return;
    if (error) {
      toast.error(`第${semester}学期：${error}`);
      setDraft(committed.current);
      return;
    }
    committed.current = draft;
    // 整行一起提交：后端按学期整体替换
    const rest = course.schedules
      .filter((s) => s.semester !== semester)
      .map((s) => ({ semester: s.semester, raw: s.text }));
    const next = draft.trim()
      ? [...rest, { semester, raw: draft.trim() }]
      : rest;
    next.sort((a, b) => a.semester - b.semester);
    onCommit(next);
  };

  return (
    <input
      className={`w-[100px] rounded border px-1 py-0.5 text-center text-xs focus:outline-none disabled:cursor-not-allowed disabled:text-muted ${
        error
          ? "border-danger bg-danger/5"
          : "border-transparent bg-transparent hover:border-line focus:border-accent focus:bg-surface"
      }`}
      disabled={disabled}
      value={draft}
      placeholder="—"
      title={error ?? (current ? describeSlot(current) : "例：2（2-19）")}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === "Enter") e.currentTarget.blur();
        if (e.key === "Escape") {
          setDraft(committed.current);
          e.currentTarget.blur();
        }
      }}
    />
  );
}

function describeSlot(item: Schedule) {
  const slot = fromApi(item);
  const parts: string[] = [];
  if (slot.weeklyHours !== null) parts.push(`周学时 ${slot.weeklyHours}`);
  if (slot.startWeek !== null) parts.push(`第 ${slot.startWeek}–${slot.endWeek} 周`);
  if (slot.weeks !== null) parts.push(`${slot.weeks} 周`);
  for (const mark of slot.marks) parts.push(MARK_MEANINGS[mark] ?? mark);
  return parts.join("，");
}

export { buildRows, totalsOf, parseCell, formatCell };
export type { Category, Nature };
