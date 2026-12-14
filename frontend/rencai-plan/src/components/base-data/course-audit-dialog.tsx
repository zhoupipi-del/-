import { useState, useEffect } from "react";
import { toast } from "sonner";
import { base as baseApi, type CourseAuditOut } from "@/lib/api";
import { Badge, Button, Modal, Panel } from "../ui";

export function CourseAuditDialog({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const [auditData, setAuditData] = useState<CourseAuditOut | null>(null);
  const [loading, setLoading] = useState(false);
  const [tab, setTab] = useState<"codes" | "names" | "similars">("codes");

  const runAudit = () => {
    setLoading(true);
    baseApi
      .auditCourses()
      .then((res) => {
        setAuditData(res);
        if (res.duplicate_codes.length > 0) {
          setTab("codes");
        } else if (res.duplicate_names.length > 0) {
          setTab("names");
        } else if (res.similar_names.length > 0) {
          setTab("similars");
        }
      })
      .catch((err) => toast.error("课程库体检失败: " + (err.message || "请求失败")))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    if (!open) return;
    runAudit();
  }, [open]);

  const hasIssues =
    (auditData?.duplicate_codes.length ?? 0) > 0 ||
    (auditData?.duplicate_names.length ?? 0) > 0 ||
    (auditData?.similar_names.length ?? 0) > 0;

  return (
    <Modal open={open} title="课程库规范与查重体检" onClose={onClose} wide>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
          <p className="text-sm text-muted">
            检测全校课程库中的同码异课、同名异码及高相似度疑似重复课程，保障培养方案引用的准确性。
          </p>
          <Button tone="ghost" className="h-8 text-xs" disabled={loading} onClick={runAudit}>
            {loading ? "体检中…" : "重新体检"}
          </Button>
        </div>

        {loading && !auditData ? (
          <div className="py-12 text-center text-sm text-muted">正在进行课程库全量体检…</div>
        ) : !auditData ? null : (
          <div className="space-y-4">
            {/* 概览指标卡片 */}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Panel className="p-3">
                <p className="text-xs text-muted">总课程数</p>
                <p className="mt-1 font-serif text-2xl text-ink">{auditData.total_courses}</p>
              </Panel>
              <Panel className="p-3">
                <p className="text-xs text-muted">课程编码重复</p>
                <p className={`mt-1 font-serif text-2xl ${auditData.duplicate_codes.length ? "text-danger" : "text-ok"}`}>
                  {auditData.duplicate_codes.length}
                </p>
              </Panel>
              <Panel className="p-3">
                <p className="text-xs text-muted">课程名称重复</p>
                <p className={`mt-1 font-serif text-2xl ${auditData.duplicate_names.length ? "text-warn" : "text-ok"}`}>
                  {auditData.duplicate_names.length}
                </p>
              </Panel>
              <Panel className="p-3">
                <p className="text-xs text-muted">疑似高相似度对</p>
                <p className={`mt-1 font-serif text-2xl ${auditData.similar_names.length ? "text-warn" : "text-ok"}`}>
                  {auditData.similar_names.length}
                </p>
              </Panel>
            </div>

            {!hasIssues ? (
              <Panel className="border-ok/30 bg-ok/5 py-8 text-center">
                <p className="text-base font-medium text-ok">✓ 课程库健康状况良好</p>
                <p className="mt-1 text-xs text-muted">
                  全库 {auditData.total_courses} 门课程未检测到编码重复、同名重复或高相似度异常。
                </p>
              </Panel>
            ) : (
              <div>
                <div className="flex border-b border-line gap-2 text-sm">
                  <button
                    type="button"
                    className={`pb-2 px-1 font-medium transition-colors ${
                      tab === "codes" ? "border-b-2 border-accent text-accent" : "text-muted hover:text-ink"
                    }`}
                    onClick={() => setTab("codes")}
                  >
                    编码重复 ({auditData.duplicate_codes.length})
                  </button>
                  <button
                    type="button"
                    className={`pb-2 px-1 font-medium transition-colors ${
                      tab === "names" ? "border-b-2 border-accent text-accent" : "text-muted hover:text-ink"
                    }`}
                    onClick={() => setTab("names")}
                  >
                    名称重复 ({auditData.duplicate_names.length})
                  </button>
                  <button
                    type="button"
                    className={`pb-2 px-1 font-medium transition-colors ${
                      tab === "similars" ? "border-b-2 border-accent text-accent" : "text-muted hover:text-ink"
                    }`}
                    onClick={() => setTab("similars")}
                  >
                    疑似高相似 ({auditData.similar_names.length})
                  </button>
                </div>

                <div className="mt-3 max-h-[420px] overflow-y-auto space-y-3">
                  {tab === "codes" ? (
                    auditData.duplicate_codes.length === 0 ? (
                      <p className="py-6 text-center text-sm text-muted">无课程编码重复</p>
                    ) : (
                      auditData.duplicate_codes.map((item) => (
                        <Panel key={item.key} className="p-3 border-danger/30">
                          <div className="flex items-center justify-between mb-2">
                            <div className="flex items-center gap-2">
                              <Badge tone="danger">重复编码: {item.key}</Badge>
                              <span className="text-xs text-muted">共 {item.count} 门课程占用此编码</span>
                            </div>
                          </div>
                          <div className="overflow-x-auto">
                            <table className="w-full text-xs text-left">
                              <thead className="text-muted border-b border-line/50">
                                <tr>
                                  <th className="py-1 px-2">课程名称</th>
                                  <th className="py-1 px-2">类别</th>
                                  <th className="py-1 px-2">学分/学时</th>
                                  <th className="py-1 px-2">属性</th>
                                </tr>
                              </thead>
                              <tbody>
                                {item.details.map((d, i) => (
                                  <tr key={i} className="border-b border-line/20">
                                    <td className="py-1 px-2 font-medium">{String(d.name ?? "")}</td>
                                    <td className="py-1 px-2 text-muted">{String(d.category ?? "")}</td>
                                    <td className="py-1 px-2 text-muted">
                                      {String(d.credits ?? "")}学分 / {String(d.total_hours ?? "")}学时
                                    </td>
                                    <td className="py-1 px-2 text-muted">
                                      {d.is_public ? "公共课" : d.is_group ? "群平台课" : "专业课"}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </Panel>
                      ))
                    )
                  ) : null}

                  {tab === "names" ? (
                    auditData.duplicate_names.length === 0 ? (
                      <p className="py-6 text-center text-sm text-muted">无课程名称重复</p>
                    ) : (
                      auditData.duplicate_names.map((item) => (
                        <Panel key={item.key} className="p-3 border-warn/30">
                          <div className="flex items-center justify-between mb-2">
                            <div className="flex items-center gap-2">
                              <Badge tone="warn">同名课程: {item.key}</Badge>
                              <span className="text-xs text-muted">共 {item.count} 个不同编码记录</span>
                            </div>
                          </div>
                          <div className="overflow-x-auto">
                            <table className="w-full text-xs text-left">
                              <thead className="text-muted border-b border-line/50">
                                <tr>
                                  <th className="py-1 px-2">课程编码</th>
                                  <th className="py-1 px-2">类别</th>
                                  <th className="py-1 px-2">学分/学时</th>
                                  <th className="py-1 px-2">属性</th>
                                </tr>
                              </thead>
                              <tbody>
                                {item.details.map((d, i) => (
                                  <tr key={i} className="border-b border-line/20">
                                    <td className="py-1 px-2 font-mono">{String(d.code ?? "未编码")}</td>
                                    <td className="py-1 px-2 text-muted">{String(d.category ?? "")}</td>
                                    <td className="py-1 px-2 text-muted">
                                      {String(d.credits ?? "")}学分 / {String(d.total_hours ?? "")}学时
                                    </td>
                                    <td className="py-1 px-2 text-muted">
                                      {d.is_public ? "公共课" : d.is_group ? "群平台课" : "专业课"}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </Panel>
                      ))
                    )
                  ) : null}

                  {tab === "similars" ? (
                    auditData.similar_names.length === 0 ? (
                      <p className="py-6 text-center text-sm text-muted">未检出高相似度疑似重复课程</p>
                    ) : (
                      auditData.similar_names.map((sim, i) => (
                        <div
                          key={i}
                          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-surface p-3 text-xs hover:border-accent"
                        >
                          <div className="space-y-1">
                            <div className="flex items-center gap-2">
                              <span className="font-semibold text-ink">{sim.name_a}</span>
                              <span className="font-mono text-muted">({sim.code_a || "无编码"})</span>
                            </div>
                            <div className="flex items-center gap-2">
                              <span className="font-semibold text-ink">{sim.name_b}</span>
                              <span className="font-mono text-muted">({sim.code_b || "无编码"})</span>
                            </div>
                          </div>
                          <div className="flex items-center gap-2">
                            <Badge tone="warn">相似度 {Math.round(sim.similarity * 100)}%</Badge>
                            <span className="text-muted">疑似命名不规范或重复录入</span>
                          </div>
                        </div>
                      ))
                    )
                  ) : null}
                </div>
              </div>
            )}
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
