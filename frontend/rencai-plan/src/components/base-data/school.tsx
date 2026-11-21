import { useState } from "react";
import { meta as metaApi } from "@/lib/api";
import { keys, useApiMutation, useMarks, useSchool, useTemplates } from "@/lib/queries";
import { Badge, Button, Field, Panel, fieldClass } from "../ui";

// 学校 / 模板 / 符号

export function School() {
  const { data: school } = useSchool();
  const { data: templates } = useTemplates();
  const { data: marks } = useMarks();
  const [draft, setDraft] = useState<{ name: string; doc_no: string } | null>(null);
  const current = draft ?? school ?? { name: "", doc_no: "" };

  const save = useApiMutation(() => metaApi.saveSchool(current.name, current.doc_no), {
    success: "已保存",
    invalidate: [keys.school()],
  });
  const downloadTemplate = useApiMutation((key: string) => metaApi.downloadTemplate(key), {
    success: (name) => `已下载 ${name}`,
  });

  return (
    <div className="space-y-4">
      <Panel className="space-y-3">
        <p className="text-sm font-medium">学校信息（导出时写进封面和页眉）</p>
        <Field label="学校名称">
          <input
            className={fieldClass}
            value={current.name}
            onChange={(e) => setDraft({ ...current, name: e.target.value })}
          />
        </Field>
        <Field label="文件编号">
          <input
            className={fieldClass}
            value={current.doc_no}
            onChange={(e) => setDraft({ ...current, doc_no: e.target.value })}
          />
        </Field>
        <p className="text-xs text-muted">
          学校正在更名（长沙环境保护职业技术学院 → 湖南环境职业技术学院）。改这里，
          所有后续导出跟着变，已导出的 Word 不受影响。
        </p>
        <Button tone="primary" disabled={save.isPending} onClick={() => save.mutate(undefined)}>
          保存
        </Button>
      </Panel>

      <Panel className="space-y-2">
        <p className="text-sm font-medium">Word 模板</p>
        <p className="text-xs text-muted">
          导出直接套这些模板的格式。缺哪个就只能导出纯文本结构，格式会跟学校要求不一致。
        </p>
        {(templates ?? []).map((t) => (
          <div
            key={t.key}
            className="flex items-center justify-between gap-3 rounded-md border border-line px-3 py-2"
          >
            <span className="text-sm">
              {t.label}
              <span className="ml-2 font-mono text-xs text-muted">{t.key}</span>
            </span>
            <span className="flex items-center gap-2">
              {t.available ? <Badge tone="ok">在位</Badge> : <Badge tone="danger">缺失</Badge>}
              {t.available ? (
                <Button
                  tone="quiet"
                  className="h-8 px-3 text-xs"
                  onClick={() => downloadTemplate.mutate(t.key)}
                >
                  下载
                </Button>
              ) : null}
            </span>
          </div>
        ))}
      </Panel>

      <Panel>
        <p className="mb-2 text-sm font-medium">进程表符号（附表1 注3，导出时原样写回）</p>
        <ul className="grid gap-1 text-sm md:grid-cols-2">
          {(marks ?? []).map((m) => (
            <li key={m.mark}>
              <span className="mr-2 font-serif text-base">{m.mark}</span>
              {m.meaning}
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}
