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
        <div
          key={`${issue.code}-${index}`}
          className="rounded-md border border-line bg-surface p-3 transition-colors hover:border-accent/60"
        >
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-start gap-3 min-w-0 flex-1">
              <Badge tone={issue.level === "error" ? "danger" : "warn"}>
                {issue.level === "error" ? "拦截" : "提示"}
              </Badge>
              <div className="min-w-0 flex-1">
                <div className="text-sm">
                  <b className="mr-2">{issue.code}</b>
                  {issue.message}
                </div>
                <div className="mt-0.5 text-xs text-muted">{issue.location}</div>
              </div>
            </div>
            <Button
              type="button"
              tone="quiet"
              className="text-xs shrink-0 py-1 px-2.5 h-auto text-accent hover:underline"
              onClick={() => onJump(issue.tab as EditorTab)}
            >
              前往修复 →
            </Button>
          </div>
          {issue.suggestion ? (
            <div className="mt-2.5 rounded bg-line/20 px-2.5 py-1.5 text-xs text-foreground/80 border-l-2 border-accent">
              <span className="font-medium text-accent mr-1.5">💡 修复建议:</span>
              {issue.suggestion}
            </div>
          ) : null}
        </div>
      ))}
    </div>
  );
}
