/**
 * 规则配置（只有教务处能看）。
 *
 * 规则本身是后端 @rule 注册表里的代码，这里改的是「按年级生效的那一份」：
 * 开关、拦截还是提示、参数阈值。年级之间可以整套复制——明年政策没变就
 * 复制一份，变了再改那几条。
 */

import { useMemo, useState } from "react";
import { toast } from "sonner";
import { rules as ruleApi, type IssueLevel, type RuleConfig, type RuleSpec } from "@/lib/api";
import { keys, useApiMutation, useRuleCatalog, useRules } from "@/lib/queries";
import { Badge, Button, Field, Modal, Panel, fieldClass } from "./ui";

const TAB_LABEL: Record<string, string> = {
  chapters: "章节",
  ability: "能力链",
  table: "进程表",
  desc: "课程描述",
  files: "配套材料",
};

export function RulesPage() {
  const thisYear = String(new Date().getFullYear());
  const [year, setYear] = useState(thisYear);
  const [copying, setCopying] = useState(false);
  const { data: catalog } = useRuleCatalog();
  const { data: configs, isLoading } = useRules(year, year.length === 4);

  const merged = useMemo(() => {
    const byCode = new Map((configs ?? []).map((c) => [c.rule_code, c]));
    return (catalog ?? []).map((spec) => ({ spec, config: byCode.get(spec.code) ?? null }));
  }, [catalog, configs]);

  const configured = (configs ?? []).length;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-serif text-2xl font-medium">规则配置</h1>
          <p className="text-sm text-muted">
            改的是 {year} 级生效的那一份。没配过的规则按代码里的默认值跑。
          </p>
        </div>
        <div className="flex items-end gap-2">
          <label className="text-sm">
            <span className="mb-1 block text-muted">年级</span>
            <input
              className="h-11 w-28 rounded-md border border-line bg-surface px-3 text-sm"
              value={year}
              onChange={(e) => setYear(e.target.value.replace(/\D/g, "").slice(0, 4))}
            />
          </label>
          <Button tone="quiet" onClick={() => setCopying(true)}>
            从别的年级复制
          </Button>
        </div>
      </div>

      <Panel>
        <p className="text-sm">
          共 {catalog?.length ?? 0} 条规则，{year} 级已单独配置 {configured} 条。
          <span className="ml-2 text-muted">
            「拦截」会挡住提交，「提示」只提醒。改完立刻生效，下次核查就按新的算。
          </span>
        </p>
      </Panel>

      {isLoading ? <p className="text-sm text-muted">加载中…</p> : null}

      <div className="space-y-2">
        {merged.map(({ spec, config }) => (
          <RuleRow key={spec.code} year={year} spec={spec} config={config} />
        ))}
      </div>

      <CopyModal open={copying} toYear={year} onClose={() => setCopying(false)} />
    </div>
  );
}

function RuleRow({
  year,
  spec,
  config,
}: {
  year: string;
  spec: RuleSpec;
  config: RuleConfig | null;
}) {
  const [editing, setEditing] = useState(false);
  const enabled = config?.enabled ?? true;
  const level = config?.level ?? spec.default_level;
  const params = config?.params ?? spec.default_params;

  const patch = useApiMutation(
    (body: Record<string, unknown>) => ruleApi.patch(year, spec.code, body),
    { invalidate: [keys.rules(year)] },
  );

  const paramText = Object.entries(params)
    .map(([key, value]) => `${key}=${String(value)}`)
    .join("  ");

  return (
    <>
      <div
        className={`flex flex-wrap items-center gap-3 rounded-lg border border-line bg-surface px-3 py-2 ${
          enabled ? "" : "opacity-60"
        }`}
      >
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(e) => patch.mutate({ enabled: e.target.checked })}
          />
          <span className="font-mono text-xs text-muted">{spec.code}</span>
        </label>

        <div className="min-w-0 flex-1">
          <p className="text-sm">{spec.title}</p>
          <p className="truncate text-xs text-muted">{spec.description}</p>
        </div>

        <Badge>{TAB_LABEL[spec.tab] ?? spec.tab}</Badge>

        <select
          className="h-9 rounded-md border border-line bg-surface px-2 text-xs"
          value={level}
          onChange={(e) => patch.mutate({ level: e.target.value as IssueLevel })}
        >
          <option value="error">拦截</option>
          <option value="warning">提示</option>
        </select>

        {Object.keys(params).length ? (
          <button
            type="button"
            className="font-mono text-xs text-accent hover:underline"
            onClick={() => setEditing(true)}
          >
            {paramText || "设参数"}
          </button>
        ) : (
          <span className="text-xs text-muted">无参数</span>
        )}

        {config ? <Badge tone="ok">已配置</Badge> : <Badge>默认</Badge>}
      </div>

      <ParamModal
        open={editing}
        spec={spec}
        params={params}
        onClose={() => setEditing(false)}
        onSave={(next) => {
          patch.mutate({ params: next });
          setEditing(false);
        }}
      />
    </>
  );
}

function ParamModal({
  open,
  spec,
  params,
  onClose,
  onSave,
}: {
  open: boolean;
  spec: RuleSpec;
  params: Record<string, unknown>;
  onClose: () => void;
  onSave: (next: Record<string, unknown>) => void;
}) {
  const [draft, setDraft] = useState<Record<string, string>>(
    Object.fromEntries(Object.entries(params).map(([k, v]) => [k, String(v)])),
  );

  const save = () => {
    const next: Record<string, unknown> = {};
    for (const [key, text] of Object.entries(draft)) {
      const original = params[key];
      if (typeof original === "number") {
        const value = Number(text);
        if (!Number.isFinite(value)) {
          toast.error(`${key} 要是数字`);
          return;
        }
        next[key] = value;
      } else if (typeof original === "boolean") {
        next[key] = text === "true";
      } else {
        next[key] = text;
      }
    }
    onSave(next);
  };

  return (
    <Modal open={open} title={`${spec.code} · 参数`} onClose={onClose}>
      <p className="mb-3 text-sm text-muted">{spec.description}</p>
      <div className="space-y-3">
        {Object.keys(params).map((key) => (
          <Field key={key} label={key}>
            {typeof params[key] === "boolean" ? (
              <select
                className={fieldClass}
                value={draft[key]}
                onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
              >
                <option value="true">是</option>
                <option value="false">否</option>
              </select>
            ) : (
              <input
                className={fieldClass}
                value={draft[key]}
                onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
              />
            )}
          </Field>
        ))}
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <Button tone="ghost" onClick={onClose}>
          取消
        </Button>
        <Button tone="primary" onClick={save}>
          保存
        </Button>
      </div>
    </Modal>
  );
}

function CopyModal({
  open,
  toYear,
  onClose,
}: {
  open: boolean;
  toYear: string;
  onClose: () => void;
}) {
  const [fromYear, setFromYear] = useState(String(Number(toYear) - 1));
  const copy = useApiMutation(() => ruleApi.copy(fromYear, toYear), {
    success: (r) => `复制了 ${r.copied} 条规则`,
    invalidate: [keys.rules(toYear)],
    onDone: onClose,
  });

  return (
    <Modal open={open} title="复制规则配置" onClose={onClose}>
      <Field label="从哪个年级复制">
        <input
          className={fieldClass}
          value={fromYear}
          onChange={(e) => setFromYear(e.target.value.replace(/\D/g, "").slice(0, 4))}
        />
      </Field>
      <p className="mt-2 text-xs text-muted">
        会覆盖 {toYear} 级已有的配置。已发布的方案不会重新核查，下次打开才按新规则算。
      </p>
      <div className="mt-4 flex justify-end gap-2">
        <Button tone="ghost" onClick={onClose}>
          取消
        </Button>
        <Button
          tone="primary"
          disabled={fromYear.length !== 4 || fromYear === toYear || copy.isPending}
          onClick={() => copy.mutate(undefined)}
        >
          复制
        </Button>
      </div>
    </Modal>
  );
}
