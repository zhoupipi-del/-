/**
 * 前端解析器必须和后端 app/schedule.py 给出完全相同的结果。
 * 测试数据是真实样本（环境监测技术 420801）附表1 里出现过的 52 种写法。
 */

import assert from "node:assert/strict";
import test from "node:test";
import {
  MARK_MEANINGS,
  ScheduleParseError,
  computedHours,
  formatCell,
  isEmpty,
  parseCell,
  validateCell,
  weekCount,
} from "./schedule.ts";

const REAL_CELLS = [
  "△", "2（2-19）", "2（2-17）", "4（2-19）", "2（16-19）", "1（2-17）",
  "2（5-12）", "2（6-13）", "4（5-18）", "8（2-10）", "※（2-9）", "0",
  "0.5+※（10-17）", "0.5+※（2-17）", "0.5+※（2-19）", "1  （2-17）",
  "1+※（5-19）", "16", "1（2-19）", "2", "2+※（2-19）", "2+※（2-6）",
  "2+※（5-7）", "2+△（2-10）", "2+△（2-9）", "22", "23", "24", "25",
  "29", "2※（2-19）", "2（12-19）", "2（15-18）", "2（2-11）", "2（2-15）",
  "2（2-18）", "2（2-7）", "2（5-18）", "2（5-19）", "2（6-15）",
  "3（2-18）", "3（5-19）", "4（11-19）", "4（2-10）", "4（2-11）",
  "6（2-11）", "8", "※（10-17）", "※（2-5）", "※（5-12）", "（2-3）", "（4）",
];

test("样本里 52 种写法全部能解析", () => {
  for (const cell of REAL_CELLS) {
    const slot = parseCell(cell, 1);
    assert.equal(isEmpty(slot), false, `${cell} 被当成空的了`);
  }
});

test("周学时加周次", () => {
  const slot = parseCell("2（2-19）", 3);
  assert.equal(slot.semester, 3);
  assert.equal(slot.weeklyHours, 2);
  assert.equal(slot.startWeek, 2);
  assert.equal(slot.endWeek, 19);
  assert.equal(slot.marks, "");
});

test("带符号", () => {
  const slot = parseCell("0.5+※（10-17）", 1);
  assert.equal(slot.weeklyHours, 0.5);
  assert.equal(slot.marks, "※");
  assert.equal(slot.startWeek, 10);
});

test("省掉加号的变体", () => {
  assert.equal(parseCell("2※（2-19）", 1).marks, "※");
  assert.equal(parseCell("2※（2-19）", 1).weeklyHours, 2);
});

test("只有符号，贯穿整学期", () => {
  const slot = parseCell("△", 1);
  assert.equal(slot.marks, "△");
  assert.equal(slot.weeklyHours, null);
  assert.equal(slot.startWeek, null);
});

test("只有周次的集中实践", () => {
  assert.deepEqual(
    [parseCell("（2-3）", 1).startWeek, parseCell("（2-3）", 1).endWeek],
    [2, 3],
  );
  assert.equal(parseCell("（4）", 1).startWeek, 4);
});

test("纯数字是集中实践的周数", () => {
  assert.equal(parseCell("16", 6).weeks, 16);
  assert.equal(parseCell("16", 6).weeklyHours, null);
});

test("多余空格不影响", () => {
  assert.equal(parseCell("1  （2-17）", 1).weeklyHours, 1);
});

test("半角括号也认", () => {
  assert.equal(parseCell("2(2-19)", 1).startWeek, 2);
});

test("空单元格", () => {
  for (const cell of ["", "   ", "　"]) assert.equal(isEmpty(parseCell(cell, 1)), true);
});

test("看不懂的要报错而不是猜", () => {
  for (const bad of ["随堂", "2（abc）", "见备注"]) {
    assert.throws(() => parseCell(bad, 1), ScheduleParseError);
  }
});

test("止周小于起周要报错", () => {
  assert.throws(() => parseCell("2（19-2）", 1), ScheduleParseError);
});

test("周次超出范围要报错", () => {
  assert.throws(() => parseCell("2（0-19）", 1), ScheduleParseError);
  assert.throws(() => parseCell("2（2-99）", 1), ScheduleParseError);
});

test("负数要报错", () => {
  assert.throws(() => parseCell("-2（2-19）", 1), ScheduleParseError);
});

test("解析再回写保持一致", () => {
  for (const cell of ["2（2-19）", "0.5+※（10-17）", "2+△（2-9）", "※（2-9）", "△", "（2-3）", "16"]) {
    assert.equal(formatCell(parseCell(cell, 1)), cell, `${cell} 回写变了`);
  }
});

test("省略加号的写法回写时规范化", () => {
  assert.equal(formatCell(parseCell("2※（2-19）", 1)), "2+※（2-19）");
});

test("按周次算学时", () => {
  const slot = parseCell("2（2-19）", 1);
  assert.equal(weekCount(slot), 18);
  assert.equal(computedHours(slot), 36);
});

test("纯符号不产生学时", () => {
  assert.equal(computedHours(parseCell("△", 1)), 0);
});

test("符号含义按学校的约定", () => {
  assert.equal(MARK_MEANINGS["△"], "集中辅教或课外实践活动");
  assert.equal(MARK_MEANINGS["※"], "网络课程");
  assert.equal(MARK_MEANINGS["◎"], "校企课程");
  assert.equal(MARK_MEANINGS["●"], "企业课程");
});

test("圆点别名按企业课程处理", () => {
  assert.equal(parseCell("•（2-9）", 1).marks, "●");
});

test("边输边校验", () => {
  assert.equal(validateCell("2（2-19）"), null);
  assert.equal(validateCell(""), null);
  assert.ok(validateCell("随堂"));
});
