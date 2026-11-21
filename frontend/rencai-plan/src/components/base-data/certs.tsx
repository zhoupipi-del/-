import { useState } from "react";
import { base as baseApi, type Certificate } from "@/lib/api";
import { keys, useApiMutation, useCertificates } from "@/lib/queries";
import { Button, Field, Modal, fieldClass } from "../ui";

// 证书

export function Certs() {
  const { data: list, isLoading } = useCertificates();
  const [editing, setEditing] = useState<Certificate | null>(null);
  const [creating, setCreating] = useState(false);
  const remove = useApiMutation((id: number) => baseApi.removeCertificate(id), {
    success: "已删除",
    invalidate: [keys.certificates()],
  });

  return (
    <div className="space-y-3">
      <Button tone="primary" onClick={() => setCreating(true)}>
        新增证书
      </Button>
      <p className="text-sm text-muted">
        方案里的「证书置换」从这个表里选。1+X 和职业技能等级证书都放这里。
      </p>
      {isLoading ? <p className="text-sm text-muted">加载中…</p> : null}
      <div className="overflow-x-auto rounded-lg border border-line bg-surface">
        <table className="w-full min-w-[520px] border-collapse text-left text-sm">
          <thead className="bg-inset text-muted">
            <tr>
              {["证书名称", "类型", "等级", ""].map((h) => (
                <th key={h} className="px-3 py-2 font-medium">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(list ?? []).map((cert) => (
              <tr key={cert.id} className="border-t border-line">
                <td className="px-3 py-2">{cert.name}</td>
                <td className="px-3 py-2">{cert.type}</td>
                <td className="px-3 py-2">{cert.level}</td>
                <td className="px-3 py-2">
                  <span className="flex gap-2 text-xs">
                    <button
                      type="button"
                      className="text-accent hover:underline"
                      onClick={() => setEditing(cert)}
                    >
                      改
                    </button>
                    <button
                      type="button"
                      className="text-danger hover:underline"
                      onClick={() => remove.mutate(cert.id)}
                    >
                      删
                    </button>
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <CertModal
        open={creating || editing !== null}
        cert={editing}
        onClose={() => {
          setCreating(false);
          setEditing(null);
        }}
      />
    </div>
  );
}

function CertModal({
  open,
  cert,
  onClose,
}: {
  open: boolean;
  cert: Certificate | null;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState({
    name: cert?.name ?? "",
    type: cert?.type ?? "1+X",
    level: cert?.level ?? "中级",
  });
  const save = useApiMutation(
    () =>
      cert
        ? baseApi.patchCertificate(cert.id, draft.name, draft.type, draft.level)
        : baseApi.createCertificate(draft.name, draft.type, draft.level),
    { success: "已保存", invalidate: [keys.certificates()], onDone: onClose },
  );

  return (
    <Modal open={open} title={cert ? "改证书" : "新增证书"} onClose={onClose}>
      <div className="space-y-3">
        <Field label="证书名称">
          <input
            className={fieldClass}
            value={draft.name}
            onChange={(e) => setDraft({ ...draft, name: e.target.value })}
          />
        </Field>
        <Field label="类型">
          <select
            className={fieldClass}
            value={draft.type}
            onChange={(e) => setDraft({ ...draft, type: e.target.value })}
          >
            <option value="1+X">1+X</option>
            <option value="职业技能等级">职业技能等级</option>
            <option value="行业资格">行业资格</option>
          </select>
        </Field>
        <Field label="等级">
          <select
            className={fieldClass}
            value={draft.level}
            onChange={(e) => setDraft({ ...draft, level: e.target.value })}
          >
            <option value="初级">初级</option>
            <option value="中级">中级</option>
            <option value="高级">高级</option>
          </select>
        </Field>
        <div className="flex justify-end gap-2">
          <Button tone="ghost" onClick={onClose}>
            取消
          </Button>
          <Button
            tone="primary"
            disabled={!draft.name.trim() || save.isPending}
            onClick={() => save.mutate(undefined)}
          >
            保存
          </Button>
        </div>
      </div>
    </Modal>
  );
}
