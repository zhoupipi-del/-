/**
 * 学期单元格的解析与回写（前端版，与后端 app/schedule.py 一一对应）。
 *
 * 前端也要有一份，是为了边输边校验——等提交到后端才报错，老师已经
 * 填完一整行了。两边规则必须一致，改一边记得改另一边。
 *
 * 真实格式取自长沙环境保护职业技术学院《环境监测技术（420801）2026级
 * 人才培养方案》附表1，样本里 52 种写法全部覆盖：
 *
 *   2（2-19）        周学时 2，第 2–19 周
 *   0.5+※（10-17）   周学时 0.5，网络课程
 *   2+△（2-9）       周学时 2，集中辅教
 *   2※（2-19）       省掉加号的变体
 *   ※（2-9）         只有符号，不占周学时
 *   △               只有符号，贯穿整学期
 *   （2-3）          只有周次，集中实践
 *   16              纯数字，集中实践行里是「周数」
 */

// 下面两条标记之间的内容由 backend/rencai-plan-api/shared/schedule-spec.json 生成，不要手改。
// 改常量请改 spec，然后在后端目录跑 `python3 scripts/sync_schedule_spec.py`。
// GENERATED-BEGIN schedule-spec
/** 符号含义来自方案附表1 的注 3，不是通用约定。 */
export const MARK_MEANINGS: Record<string, string> = {
  "△": "集中辅教或课外实践活动",
  "※": "网络课程",
  "○": "学校课程",
  "◎": "校企课程",
  "●": "企业课程",
};

export const MARKS = Object.keys(MARK_MEANINGS);

const NORMALIZE: Record<string, string> = {
  "（": "(",
  "）": ")",
  "－": "-",
  "–": "-",
  "—": "-",
  "~": "-",
  "～": "-",
  "　": " ",
  "／": "/",
  "．": ".",
  "＋": "+",
};

/** 历史数据里出现过的等价写法。 */
const ALIASES: Record<string, string> = {
  "•": "●",
  "·": "●",
  "▲": "△",
};

/** 周次的合法范围。学校的学期是 20 周，留到 30 是给集中实践的长周段余地 */
export const MIN_WEEK = 1;
export const MAX_WEEK = 30;
// GENERATED-END schedule-spec

export type SemesterSlot = {
  semester: number;
  weeklyHours: number | null;
  marks: string;
  startWeek: number | null;
  endWeek: number | null;
  /** 集中实践行里的周数 */
  weeks: number | null;
  raw: string;
};

export class ScheduleParseError extends Error {}

function normalize(text: string) {
  return [...text]
    .map((char) => NORMALIZE[char] ?? ALIASES[char] ?? char)
    .join("")
    .trim();
}

export function emptySlot(semester: number): SemesterSlot {
  return {
    semester,
    weeklyHours: null,
    marks: "",
    startWeek: null,
    endWeek: null,
    weeks: null,
    raw: "",
  };
}

export function isEmpty(slot: SemesterSlot) {
  return slot.weeklyHours === null && !slot.marks && slot.startWeek === null && slot.weeks === null;
}

export function parseCell(text: string, semester: number): SemesterSlot {
  const raw = text ?? "";
  let body = normalize(raw);
  if (!body) return emptySlot(semester);

  // 1. 先摘括号里的周次
  let startWeek: number | null = null;
  let endWeek: number | null = null;
  const paren = /\(([^)]*)\)/.exec(body);
  if (paren) {
    const matched = /^\s*(\d+)\s*(?:-\s*(\d+))?\s*$/.exec(paren[1].trim());
    if (!matched) throw new ScheduleParseError(`看不懂的周次：${raw}`);
    startWeek = Number(matched[1]);
    endWeek = matched[2] ? Number(matched[2]) : startWeek;
    if (endWeek < startWeek) throw new ScheduleParseError("止周小于起周");
    if (startWeek < MIN_WEEK || endWeek > MAX_WEEK)
      throw new ScheduleParseError(`周次要在 ${MIN_WEEK}–${MAX_WEEK} 之间`);
    body = body.slice(0, paren.index) + body.slice(paren.index + paren[0].length);
  }

  // 2. 摘符号
  let marks = "";
  for (const char of body) {
    if (char in MARK_MEANINGS) marks += char;
  }
  for (const char of marks) body = body.split(char).join("");

  // 3. 剩下的数字是周学时（或集中实践的周数）
  body = body.replace(/[+/]/g, " ").trim();
  let weeklyHours: number | null = null;
  let weeks: number | null = null;
  if (body) {
    const value = Number(body);
    if (!Number.isFinite(value)) throw new ScheduleParseError(`看不懂的内容：${raw}`);
    if (value < 0) throw new ScheduleParseError("不能是负数");
    if (startWeek === null && !marks) weeks = Math.trunc(value);
    else weeklyHours = value;
  }

  return { semester, weeklyHours, marks, startWeek, endWeek, weeks, raw };
}

function trimNumber(value: number) {
  return Number.isInteger(value) ? String(value) : String(value);
}

/** 回写成附表里的写法。导出时后端也这么写，保持一致。 */
export function formatCell(slot: SemesterSlot): string {
  if (isEmpty(slot)) return "";
  if (slot.weeks !== null) return String(slot.weeks);

  let head = slot.weeklyHours !== null ? trimNumber(slot.weeklyHours) : "";
  if (slot.marks) head = head ? `${head}+${slot.marks}` : slot.marks;
  if (slot.startWeek === null) return head;
  const span =
    slot.endWeek === null || slot.endWeek === slot.startWeek
      ? String(slot.startWeek)
      : `${slot.startWeek}-${slot.endWeek}`;
  return `${head}（${span}）`;
}

export function weekCount(slot: SemesterSlot) {
  if (slot.weeks !== null) return slot.weeks;
  if (slot.startWeek === null) return 0;
  return (slot.endWeek ?? slot.startWeek) - slot.startWeek + 1;
}

/** 周学时 × 周数。网络课程的线上部分不在这里面。 */
export function computedHours(slot: SemesterSlot) {
  return (slot.weeklyHours ?? 0) * weekCount(slot);
}

/** 边输边校验用：返回错误文案，没问题返回 null。 */
export function validateCell(text: string): string | null {
  if (!text.trim()) return null;
  try {
    parseCell(text, 1);
    return null;
  } catch (error) {
    return error instanceof Error ? error.message : "格式不对";
  }
}

/** 把后端返回的排课转成前端的 slot。 */
export function fromApi(item: {
  semester: number;
  weekly_hours: number | null;
  marks: string;
  start_week: number | null;
  end_week: number | null;
  weeks: number | null;
  text: string;
}): SemesterSlot {
  return {
    semester: item.semester,
    weeklyHours: item.weekly_hours,
    marks: item.marks,
    startWeek: item.start_week,
    endWeek: item.end_week,
    weeks: item.weeks,
    raw: item.text,
  };
}

/** 提交给后端：直接给原文让后端解析，避免两边算出不同结果。 */
export function toApi(slot: SemesterSlot) {
  return { semester: slot.semester, raw: formatCell(slot) };
}
