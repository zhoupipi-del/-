/** 按领域分组的 API 调用。组件只用这里，不直接碰 client。 */

import { api, download } from "./client";
import type {
  Ability,
  AuditLog,
  BatchActionOut,
  Board,
  Certificate,
  CheckResult,
  College,
  CourseAuditOut,
  ImportPreview,
  LibraryCourse,
  MarkLegend,
  Plan,
  PlanAnnotation,
  PlanCert,
  PlanCourse,
  PlanDetail,
  PlanDiff,
  CrossPlanDiff,
  PlanFile,
  RuleConfig,
  RuleSpec,
  ObeMatrixOut,
  AiAssistIn,
  AiAssistOut,
  User,
} from "./types";

export * from "./types";
export { ApiError, download, getToken, setToken, setUnauthorizedHandler } from "./client";

// --------------------------------------------------------------------------
// 登录
// --------------------------------------------------------------------------

export const auth = {
  login: (username: string, password: string) =>
    api.post<{ token: string; user: User }>("/login", { username, password }),
  me: () => api.get<User>("/me"),
  changePassword: (old_password: string, new_password: string) =>
    api.post<{ message: string }>("/me/password", { old_password, new_password }),
};

// --------------------------------------------------------------------------
// 看板与元数据
// --------------------------------------------------------------------------

export const meta = {
  board: (params?: { grade_year?: string; recheck?: boolean }) =>
    api.get<Board>("/board", params),
  marks: () => api.get<MarkLegend[]>("/marks"),
  school: () => api.get<{ name: string; doc_no: string }>("/settings/school"),
  saveSchool: (name: string, doc_no: string) =>
    api.put<{ name: string; doc_no: string }>("/settings/school", { name, doc_no }),
  templates: () => api.get<{ key: string; label: string; available: boolean }[]>("/templates"),
  downloadTemplate: (key: string) =>
    download(`/templates/${encodeURIComponent(key)}`, undefined, `${key}.docx`),
};

// --------------------------------------------------------------------------
// 方案
// --------------------------------------------------------------------------

export const plans = {
  list: (grade_year?: string) => api.get<Plan[]>("/plans", { grade_year }),
  get: (id: number) => api.get<PlanDetail>(`/plans/${id}`),
  create: (major_id: number, grade_year: string, mode: "blank" | "copy" = "blank") =>
    api.post<Plan>("/plans", { major_id, grade_year, mode }),
  saveChapters: (id: number, chapters: Record<string, string>) =>
    api.put<{ chapters: Record<string, string> }>(`/plans/${id}/chapters`, { chapters }),

  addCourse: (id: number, body: Partial<PlanCourse> & { name: string }) =>
    api.post<PlanCourse>(`/plans/${id}/courses`, body),
  addFromLibrary: (id: number, course_id: number, schedules: unknown[] = []) =>
    api.post<PlanCourse>(`/plans/${id}/courses/from-library`, { course_id, schedules }),
  patchCourse: (id: number, courseId: number, body: Record<string, unknown>) =>
    api.patch<PlanCourse>(`/plans/${id}/courses/${courseId}`, body),
  removeCourse: (id: number, courseId: number) => api.del(`/plans/${id}/courses/${courseId}`),
  reorder: (id: number, course_ids: number[]) =>
    api.post<{ courses: PlanCourse[] }>(`/plans/${id}/courses/reorder`, { course_ids }),
  restoreLocked: (id: number) =>
    api.post<{ restored: number }>(`/plans/${id}/courses/restore-locked`),

  saveAbilities: (id: number, items: Partial<Ability>[]) =>
    api.put<Ability[]>(`/plans/${id}/abilities`, items),
  saveCerts: (id: number, items: Partial<PlanCert>[]) =>
    api.put<PlanCert[]>(`/plans/${id}/certs`, items),

  uploadFile: (id: number, kind: string, file: File, courseName = "") => {
    const form = new FormData();
    form.append("file", file);
    return api.upload<PlanFile>(`/plans/${id}/files`, form, {
      kind,
      course_name: courseName,
    });
  },
  downloadFile: (id: number, fileId: number, label: string) =>
    download(`/plans/${id}/files/${fileId}`, undefined, label),
  removeFile: (id: number, fileId: number) => api.del(`/plans/${id}/files/${fileId}`),

  check: (id: number) => api.post<CheckResult>(`/plans/${id}/check`),
  submit: (id: number) => api.post<Plan>(`/plans/${id}/submit`),
  returnPlan: (id: number, comment: string) =>
    api.post<Plan>(`/plans/${id}/return`, { comment }),
  publish: (id: number) => api.post<Plan>(`/plans/${id}/publish`),
  startChange: (id: number, reason: string) => api.post<Plan>(`/plans/${id}/change`, { reason }),
  confirmChange: (id: number) => api.post<Plan>(`/plans/${id}/confirm-change`),
  clone: (id: number, target_grade_year: string) =>
    api.post<Plan>(`/plans/${id}/clone`, { target_grade_year }),
  diff: (id: number, against?: number) => api.get<PlanDiff>(`/plans/${id}/diff`, { against }),
  diffBetween: (id: number, otherId: number) =>
    api.get<CrossPlanDiff>(`/plans/${id}/diff/${otherId}`),
  downloadImportTemplate: () =>
    download("/plans/templates/import-schedule", undefined, "教学进程表导入模板.csv"),
  logs: (id: number) => api.get<AuditLog[]>(`/plans/${id}/logs`),
  batchAction: (plan_ids: number[], action: "publish" | "return", comment = "") =>
    api.post<BatchActionOut>("/plans/batch-action", { plan_ids, action, comment }),

  exportWord: (id: number, label = "人才培养方案.docx") =>
    download(`/plans/${id}/export`, undefined, label),
  exportBatch: (params?: { grade_year?: string; college_id?: number; status?: string }) =>
    download("/plans/export/batch", params, "人才培养方案.zip"),
  exportJw: (id: number, filename = "教务排课导入表.csv") =>
    download(`/plans/${id}/export/jw`, undefined, filename),

  obeMatrix: (id: number) =>
    api.get<ObeMatrixOut>(`/plans/${id}/obe-matrix`),
  aiAssist: (id: number, data: AiAssistIn) =>
    api.post<AiAssistOut>(`/plans/${id}/ai-assist`, data),

  annotations: (id: number) =>
    api.get<PlanAnnotation[]>(`/plans/${id}/annotations`),
  createAnnotation: (id: number, data: { section?: string; quote?: string; content: string }) =>
    api.post<PlanAnnotation>(`/plans/${id}/annotations`, data),
  updateAnnotation: (id: number, annId: number, status: "open" | "resolved" | "rejected") =>
    api.patch<PlanAnnotation>(`/plans/${id}/annotations/${annId}`, { status }),
  deleteAnnotation: (id: number, annId: number) =>
    api.del(`/plans/${id}/annotations/${annId}`),

  importPreview: (id: number, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api.upload<ImportPreview>(`/plans/${id}/import/preview`, form);
  },
  importApply: (
    id: number,
    token: string,
    mode: "replace" | "append" = "replace",
    keep_locked = true,
  ) =>
    api.post<{ added: number; skipped: number; kept_locked: number; courses: number }>(
      `/plans/${id}/import/apply`,
      undefined,
      { token, mode, keep_locked },
    ),
};

// --------------------------------------------------------------------------
// 基础数据
// --------------------------------------------------------------------------

export const base = {
  colleges: () => api.get<College[]>("/base/colleges"),
  createCollege: (name: string, code: string) =>
    api.post<{ id: number }>("/base/colleges", { name, code }),
  patchCollege: (id: number, name: string, code: string) =>
    api.patch(`/base/colleges/${id}`, { name, code }),
  removeCollege: (id: number) => api.del(`/base/colleges/${id}`),

  createGroup: (college_id: number, name: string, code: string) =>
    api.post<{ id: number }>("/base/groups", { college_id, name, code }),
  patchGroup: (id: number, college_id: number, name: string, code: string) =>
    api.patch(`/base/groups/${id}`, { college_id, name, code }),
  removeGroup: (id: number) => api.del(`/base/groups/${id}`),

  createMajor: (group_id: number, name: string, code: string, lead_user_id?: number | null) =>
    api.post<{ id: number }>("/base/majors", { group_id, name, code, lead_user_id }),
  patchMajor: (
    id: number,
    group_id: number,
    name: string,
    code: string,
    lead_user_id?: number | null,
  ) => api.patch(`/base/majors/${id}`, { group_id, name, code, lead_user_id }),
  removeMajor: (id: number) => api.del(`/base/majors/${id}`),

  users: (params?: { role?: string; keyword?: string }) => api.get<User[]>("/base/users", params),
  createUser: (body: Record<string, unknown>) =>
    api.post<User & { initial_password?: string }>("/base/users", body),
  patchUser: (id: number, body: Record<string, unknown>) =>
    api.patch<User>(`/base/users/${id}`, body),

  courses: (params?: { kind?: string; keyword?: string }) =>
    api.get<LibraryCourse[]>("/base/courses", params),
  createCourse: (body: Record<string, unknown>) =>
    api.post<LibraryCourse>("/base/courses", body),
  patchCourse: (id: number, body: Record<string, unknown>) =>
    api.patch<LibraryCourse>(`/base/courses/${id}`, body),
  removeCourse: (id: number) => api.del(`/base/courses/${id}`),
  auditCourses: () => api.get<CourseAuditOut>("/base/courses/audit"),
  setSemesters: (id: number, semester_by_college: Record<string, number>) =>
    api.put<LibraryCourse>(`/base/courses/${id}/semesters`, { semester_by_college }),

  certificates: () => api.get<Certificate[]>("/base/certificates"),
  createCertificate: (name: string, type: string, level: string) =>
    api.post<Certificate>("/base/certificates", { name, type, level }),
  patchCertificate: (id: number, name: string, type: string, level: string) =>
    api.patch<Certificate>(`/base/certificates/${id}`, { name, type, level }),
  removeCertificate: (id: number) => api.del(`/base/certificates/${id}`),
};

// --------------------------------------------------------------------------
// 规则
// --------------------------------------------------------------------------

export const rules = {
  catalog: () => api.get<RuleSpec[]>("/rules"),
  forYear: (year: string) => api.get<RuleConfig[]>(`/rules/${year}`),
  patch: (year: string, code: string, body: Record<string, unknown>) =>
    api.patch<RuleConfig>(`/rules/${year}/${code}`, body),
  copy: (from_year: string, to_year: string) =>
    api.post<{ copied: number }>("/rules/copy", { from_year, to_year }),
};
