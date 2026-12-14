import { useState, useEffect } from "react";
import { toast } from "sonner";
import { plans as planApi, type AuditLog } from "@/lib/api";
import { Badge, Button, Modal, Panel } from "../ui";

export function AuditLogsDialog({
  open,
  planId,
  planName,
  onClose,
}: {
  open: boolean;
  planId: number;
  planName?: string;
  onClose: () => void;
}) {
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [loading, setLoading] = useState(false);

  const fetchLogs = () => {
    setLoading(true);
    planApi
      .logs(planId)
      .then((res) => setLogs(res))
      .catch((err) => toast.error("加载操作日志失败: " + (err.message || "请求失败")))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    if (!open) return;
    fetchLogs();
  }, [open, planId]);

  const getActionTone = (action: string): "ok" | "warn" | "danger" | "quiet" => {
    if (action.includes("发布")) return "ok";
    if (action.includes("退回")) return "danger";
    if (action.includes("提交")) return "warn";
    return "quiet";
  };

  return (
    <Modal open={open} title={`操作审计与变更日志${planName ? ` - ${planName}` : ""}`} onClose={onClose} wide>
      <div className="space-y-4">
        <div className="flex items-center justify-between text-sm text-muted">
          <p>共记录 {logs.length} 条操作历史，按时间倒序排列</p>
          <Button tone="ghost" className="h-8 text-xs" disabled={loading} onClick={fetchLogs}>
            {loading ? "刷新中…" : "刷新记录"}
          </Button>
        </div>

        {loading && logs.length === 0 ? (
          <div className="py-8 text-center text-sm text-muted">正在加载日志记录…</div>
        ) : logs.length === 0 ? (
          <Panel className="py-8 text-center text-sm text-muted">暂无操作审计记录</Panel>
        ) : (
          <div className="relative border-l-2 border-line ml-4 pl-4 space-y-4 py-1">
            {logs.map((log) => {
              const tone = getActionTone(log.action);
              const formattedTime = log.created_at ? log.created_at.replace("T", " ").slice(0, 19) : "";

              return (
                <div key={log.id} className="relative group">
                  <div className="absolute -left-[23px] top-1.5 h-3 w-3 rounded-full border-2 border-surface bg-muted group-hover:bg-accent" />
                  <div className="rounded-lg border border-line bg-surface p-3 text-sm transition-colors hover:border-accent">
                    <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
                      <div className="flex items-center gap-2">
                        <Badge tone={tone}>{log.action}</Badge>
                        <span className="font-medium text-ink">{log.user_name}</span>
                      </div>
                      <span className="text-xs text-muted">{formattedTime}</span>
                    </div>
                    <p className="text-muted leading-relaxed whitespace-pre-wrap">{log.detail}</p>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        <div className="flex justify-end pt-2 border-t border-line">
          <Button tone="quiet" onClick={onClose}>
            关闭
          </Button>
        </div>
      </div>
    </Modal>
  );
}
