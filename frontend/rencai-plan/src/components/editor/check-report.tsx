import { type Issue } from "@/lib/api";
import { Badge, Button, Panel } from "../ui";
import type { EditorTab } from "../studio";

export function CheckReport({
  issues,
  running,
  onRun,
  onJump,
}: {
  issues: Issue[] | null;
  running: boolean;
  onRun: () => void;
  onJump: (tab: EditorTab) => void;
}) {
  if (issues === null) {
    return (
      <Panel className="text-center">
        <p className="text-sm text-muted">还没有核查结果。</p>
        <Button tone="primary" className="mt-3" disabled={running} onClick={onRun}>
          {running ? "核查中…" : "运行核查"}
        </Button>
      </Panel>
    );
  }
  const errors = issues.filter((i) => i.level === "error");
  const warnings = issues.filter((i) => i.level === "warning");

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3">
        <Button tone="quiet" disabled={running} onClick={onRun}>
          重新核查
        </Button>
        <span className="text-sm">
          <span className={errors.length ? "text-danger" : "text-ok"}>拦截 {errors.length}</span>
          <span className="ml-3 text-warn">提示 {warnings.length}</span>
        </span>
      </div>
      {!issues.length ? (
        <Panel>
          <p className="text-sm text-ok">全部通过，可以提交。</p>
        </Panel>
      ) : null}
      {[...errors, ...warnings].map((issue, index) => (
        <button
          key={`${issue.code}-${index}`}
          type="button"
          onClick={() => onJump(issue.tab as EditorTab)}
          className="flex w-full items-start gap-3 rounded-md border border-line bg-surface px-3 py-2 text-left hover:border-accent"
        >
          <Badge tone={issue.level === "error" ? "danger" : "warn"}>
            {issue.level === "error" ? "拦截" : "提示"}
          </Badge>
          <span className="min-w-0 flex-1">
            <span className="block text-sm">
              <b className="mr-2">{issue.code}</b>
              {issue.message}
            </span>
            <span className="block text-xs text-muted">{issue.location} · 点击跳到对应位置</span>
          </span>
        </button>
      ))}
    </div>
  );
}
