import { useState } from "react";
import { toast } from "sonner";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { plans as planApi, type BoardRow } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApiMutation, useBoard } from "@/lib/queries";
import { Badge, Button, Modal, Panel, areaClass } from "./ui";

export function Board({ onOpen }: { onOpen: (id: number) => void }) {
  const { user } = useAuth();
  const [year, setYear] = useState("");
  const [recheck, setRecheck] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [returnModalOpen, setReturnModalOpen] = useState(false);
  const [returnComment, setReturnComment] = useState("");
  const [batchOperating, setBatchOperating] = useState(false);
  const { data, isLoading, isFetching, refetch } = useBoard(year || undefined, recheck);

  const batch = useApiMutation(
    () => planApi.exportBatch({ grade_year: year || undefined }),
    { success: (name) => `已下载 ${name}` },
  );

  if (isLoading) return <p className="text-sm text-muted">加载中…</p>;
  if (!data) return <p className="text-sm text-muted">没有数据</p>;

  const { totals, rows, scope } = data;
  const canBatch = user?.role === "admin" || user?.role === "college";
  const selectableRows = rows.filter((r) => r.plan_id !== null);
  const selectablePlanIds = selectableRows.map((r) => r.plan_id as number);
  const allSelected =
    selectablePlanIds.length > 0 && selectablePlanIds.every((id) => selectedIds.has(id));

  const toggleSelectAll = () => {
    if (allSelected) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(selectablePlanIds));
    }
  };

  const toggleSelect = (id: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleBatchPublish = async () => {
    if (selectedIds.size === 0) return;
    if (!confirm(`确认要对选中的 ${selectedIds.size} 个方案执行批量审核通过并发布吗？`)) return;

    setBatchOperating(true);
    try {
      const res = await planApi.batchAction(Array.from(selectedIds), "publish");
      if (res.failed_count === 0) {
        toast.success(`批量发布成功：共发布 ${res.success_count} 个方案`);
      } else {
        toast.warning(
          `批量发布完成：成功 ${res.success_count} 个，失败 ${res.failed_count} 个。\n${res.results
            .filter((r) => !r.success)
            .map((r) => `方案#${r.plan_id}: ${r.message}`)
            .join("; ")}`,
        );
      }
      setSelectedIds(new Set());
      void refetch();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "请求失败";
      toast.error("批量发布失败: " + msg);
    } finally {
      setBatchOperating(false);
    }
  };

  const handleBatchReturn = async () => {
    if (selectedIds.size === 0) return;
    if (!returnComment.trim()) {
      toast.error("请填写退回意见");
      return;
    }

    setBatchOperating(true);
    try {
      const res = await planApi.batchAction(Array.from(selectedIds), "return", returnComment.trim());
      if (res.failed_count === 0) {
        toast.success(`批量退回成功：共退回 ${res.success_count} 个方案`);
      } else {
        toast.warning(
          `批量退回完成：成功 ${res.success_count} 个，失败 ${res.failed_count} 个。\n${res.results
            .filter((r) => !r.success)
            .map((r) => `方案#${r.plan_id}: ${r.message}`)
            .join("; ")}`,
        );
      }
      setReturnModalOpen(false);
      setReturnComment("");
      setSelectedIds(new Set());
      void refetch();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "请求失败";
      toast.error("批量退回失败: " + msg);
    } finally {
      setBatchOperating(false);
    }
  };

  const chart = rows
    .filter((r) => r.plan_id !== null)
    .map((r) => ({
      name: r.major_name.slice(0, 7),
      拦截: r.blocking ?? 0,
      提示: r.warnings ?? 0,
    }));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-serif text-2xl font-medium">进度看板</h1>
          <p className="text-sm text-muted">
            {user?.name} · {scope}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            className="h-11 w-28 rounded-md border border-line bg-surface px-3 text-sm"
            placeholder="年级，如 2026"
            value={year}
            onChange={(e) => setYear(e.target.value.replace(/\D/g, "").slice(0, 4))}
          />
          <Button
            tone="quiet"
            disabled={isFetching}
            onClick={() => {
              setRecheck(true);
              void refetch();
            }}
          >
            {isFetching ? "核查中…" : "重新核查"}
          </Button>
          {user?.role !== "major" ? (
            <Button tone="primary" disabled={batch.isPending} onClick={() => batch.mutate(undefined)}>
              打包已发布方案
            </Button>
          ) : null}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Metric label="未建方案" value={totals.not_started} tone={totals.not_started ? "warn" : "ok"} />
        <Metric label="草稿 / 已退回" value={totals.draft + totals.returned} />
        <Metric label="有拦截项" value={totals.with_blocking} tone={totals.with_blocking ? "danger" : "ok"} />
        <Metric label="已发布" value={totals.published} tone="ok" />
      </div>

      {chart.length ? (
        <Panel>
          <p className="mb-2 text-sm text-muted">各专业规则命中</p>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chart}>
                <XAxis dataKey="name" tick={{ fontSize: 11 }} interval={0} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="拦截" fill="#8c3a3a" />
                <Bar dataKey="提示" fill="#8a5a22" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      ) : null}

      <div className="overflow-x-auto rounded-lg border border-line bg-surface">
        <table className="w-full min-w-[900px] border-collapse text-left text-sm">
          <thead className="bg-inset text-muted">
            <tr>
              {canBatch ? (
                <th className="w-10 px-3 py-2">
                  <input
                    type="checkbox"
                    className="h-4 w-4 rounded border-line"
                    checked={allSelected}
                    onChange={toggleSelectAll}
                    title="全选/取消全选"
                  />
                </th>
              ) : null}
              {["学院", "专业", "状态", "拦截", "提示", "缺材料", "学分", "课程数", "操作"].map((h) => (
                <th key={h} className="px-3 py-2 font-medium">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <Row
                key={`${row.major_id}-${row.plan_id ?? "none"}`}
                row={row}
                canBatch={canBatch}
                selected={row.plan_id !== null && selectedIds.has(row.plan_id)}
                onToggleSelect={() => row.plan_id && toggleSelect(row.plan_id)}
                onOpen={onOpen}
              />
            ))}
          </tbody>
        </table>
      </div>

      {canBatch && selectedIds.size > 0 ? (
        <div className="sticky bottom-4 z-30 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-accent bg-surface p-4 shadow-lg animate-in fade-in slide-in-from-bottom-2">
          <div className="flex items-center gap-2">
            <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-accent text-xs font-semibold text-accent-fg">
              {selectedIds.size}
            </span>
            <span className="text-sm font-medium text-ink">已选 {selectedIds.size} 个专业培养方案</span>
          </div>
          <div className="flex items-center gap-2">
            <Button
              tone="primary"
              className="h-9 px-3 text-xs"
              disabled={batchOperating}
              onClick={handleBatchPublish}
            >
              {batchOperating ? "处理中…" : "批量发布"}
            </Button>
            <Button
              tone="danger"
              className="h-9 px-3 text-xs"
              disabled={batchOperating}
              onClick={() => setReturnModalOpen(true)}
            >
              批量退回
            </Button>
            <Button
              tone="ghost"
              className="h-9 px-3 text-xs"
              disabled={batchOperating}
              onClick={() => setSelectedIds(new Set())}
            >
              取消选择
            </Button>
          </div>
        </div>
      ) : null}

      <Modal
        open={returnModalOpen}
        title={`批量审核退回 (${selectedIds.size}个方案)`}
        onClose={() => setReturnModalOpen(false)}
      >
        <div className="space-y-4">
          <p className="text-sm text-muted">
            退回后方案状态将变更为「草稿/已退回」，专业负责人需根据意见整改后重新提交。
          </p>
          <label className="block">
            <span className="mb-1 block text-sm font-medium text-ink">统一退回意见</span>
            <textarea
              className={areaClass}
              placeholder="请输入退回原因及修改建议（必填）…"
              value={returnComment}
              onChange={(e) => setReturnComment(e.target.value)}
            />
          </label>
          <div className="flex justify-end gap-2 pt-2 border-t border-line">
            <Button tone="quiet" onClick={() => setReturnModalOpen(false)}>
              取消
            </Button>
            <Button
              tone="danger"
              disabled={batchOperating || !returnComment.trim()}
              onClick={handleBatchReturn}
            >
              {batchOperating ? "退回中…" : "确认退回"}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

function Metric({
  label,
  value,
  tone = "quiet",
}: {
  label: string;
  value: number;
  tone?: "quiet" | "ok" | "warn" | "danger";
}) {
  const color =
    tone === "danger" ? "text-danger" : tone === "warn" ? "text-warn" : tone === "ok" ? "text-ok" : "";
  return (
    <Panel>
      <p className="text-sm text-muted">{label}</p>
      <p className={`mt-1 font-serif text-3xl ${color}`}>{value}</p>
    </Panel>
  );
}

function Row({
  row,
  canBatch,
  selected,
  onToggleSelect,
  onOpen,
}: {
  row: BoardRow;
  canBatch?: boolean;
  selected?: boolean;
  onToggleSelect?: () => void;
  onOpen: (id: number) => void;
}) {
  const tone =
    row.status === "published" ? "ok" : row.status === "none" ? "quiet" : row.status === "returned" ? "danger" : "warn";
  return (
    <tr className="border-t border-line hover:bg-surface/50">
      {canBatch ? (
        <td className="px-3 py-2">
          {row.plan_id ? (
            <input
              type="checkbox"
              className="h-4 w-4 rounded border-line"
              checked={selected}
              onChange={onToggleSelect}
            />
          ) : null}
        </td>
      ) : null}
      <td className="px-3 py-2 text-muted">{row.college_name}</td>
      <td className="px-3 py-2">
        <span className="block">{row.major_name}</span>
        <span className="block text-xs text-muted">{row.major_code}</span>
      </td>
      <td className="px-3 py-2">
        <Badge tone={tone}>{row.status_label}</Badge>
      </td>
      <td className="px-3 py-2 tabular-nums">
        {row.checked ? (row.blocking ? <span className="text-danger">{row.blocking}</span> : 0) : "—"}
      </td>
      <td className="px-3 py-2 tabular-nums">{row.checked ? (row.warnings ?? 0) : "—"}</td>
      <td className="px-3 py-2">
        {row.missing_count ? (
          <span className="text-warn" title={row.missing_materials.join("、")}>
            缺 {row.missing_count} 项
          </span>
        ) : row.plan_id ? (
          <span className="text-ok">齐全</span>
        ) : (
          "—"
        )}
      </td>
      <td className="px-3 py-2 tabular-nums">{row.plan_id ? row.credits : "—"}</td>
      <td className="px-3 py-2 tabular-nums">{row.plan_id ? row.course_count : "—"}</td>
      <td className="px-3 py-2">
        {row.plan_id ? (
          <Button tone="quiet" className="h-8 px-3" onClick={() => onOpen(row.plan_id as number)}>
            打开
          </Button>
        ) : (
          <span className="text-xs text-muted">尚未建立</span>
        )}
      </td>
    </tr>
  );
}
