/**
 * 进程表解析器的契约用例集（前端这一半）。
 *
 * 后端 tests/test_schedule_contract.py 读同一个文件
 * backend/rencai-plan-api/shared/schedule-corpus.json。
 * 用例的期望值是后端实现跑出来的，这里逐条对照：前端解析、回写、报错
 * 必须和后端完全一致，任何一边改了行为另一边没跟上，CI 就红。
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  MARK_MEANINGS,
  MAX_WEEK,
  MIN_WEEK,
  ScheduleParseError,
  computedHours,
  formatCell,
  isEmpty,
  parseCell,
  weekCount,
} from "./schedule.ts";

const SHARED = new URL("../../../../backend/rencai-plan-api/shared/", import.meta.url);
const corpus = JSON.parse(readFileSync(new URL("schedule-corpus.json", SHARED), "utf-8"));
const spec = JSON.parse(readFileSync(new URL("schedule-spec.json", SHARED), "utf-8"));

type Case = {
  input: string;
  real: boolean;
  error: boolean;
  parsed?: {
    weeklyHours: number | null;
    marks: string;
    startWeek: number | null;
    endWeek: number | null;
    weeks: number | null;
    weekCount: number;
    computedHours: number;
    isEmpty: boolean;
  };
  formatted?: string;
};

const cases: Case[] = corpus.cases;

test("解析结果与用例集一致", () => {
  const failures: string[] = [];
  for (const c of cases.filter((x) => !x.error)) {
    try {
      const slot = parseCell(c.input, 1);
      const want = c.parsed!;
      const got = {
        weeklyHours: slot.weeklyHours,
        marks: slot.marks,
        startWeek: slot.startWeek,
        endWeek: slot.endWeek,
        weeks: slot.weeks,
        weekCount: weekCount(slot),
        computedHours: computedHours(slot),
        isEmpty: isEmpty(slot),
      };
      for (const k of Object.keys(want) as (keyof typeof want)[]) {
        const a = got[k];
        const b = want[k];
        const same = typeof a === "number" && typeof b === "number" ? Math.abs(a - b) < 1e-9 : a === b;
        if (!same) failures.push(`${JSON.stringify(c.input)} ${k}: 前端 ${a}，后端 ${b}`);
      }
    } catch (e) {
      failures.push(`${JSON.stringify(c.input)} 前端报错：${(e as Error).message}`);
    }
  }
  assert.deepEqual(failures, []);
});

test("回写结果与用例集一致", () => {
  const failures: string[] = [];
  for (const c of cases.filter((x) => !x.error)) {
    let got: string;
    try {
      got = formatCell(parseCell(c.input, 1));
    } catch {
      continue; // 解析失败已在上一个测试报告
    }
    if (got !== c.formatted) failures.push(`${JSON.stringify(c.input)}：前端 ${got}，后端 ${c.formatted}`);
  }
  assert.deepEqual(failures, []);
});

test("该报错的稳定报错", () => {
  const failures: string[] = [];
  for (const c of cases.filter((x) => x.error)) {
    try {
      parseCell(c.input, 1);
      failures.push(`${JSON.stringify(c.input)} 前端没有报错`);
    } catch (e) {
      if (!(e instanceof ScheduleParseError)) failures.push(`${JSON.stringify(c.input)} 报了别的错`);
    }
  }
  assert.deepEqual(failures, []);
});

test("常量与 spec 一致", () => {
  const marks = Object.fromEntries(
    Object.entries(spec.markMeanings).filter(([k]) => !k.startsWith("$")),
  );
  assert.deepEqual(MARK_MEANINGS, marks);
  assert.equal(MIN_WEEK, spec.weekBounds.min);
  assert.equal(MAX_WEEK, spec.weekBounds.max);
});
