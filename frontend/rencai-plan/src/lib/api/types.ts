/** 后端返回的数据形状。与 FastAPI 的 schema 对齐，改后端记得同步这里。 */

export type Role = "admin" | "college" | "major";

export const ROLE_LABEL: Record<Role, string> = {
  admin: "教务处管理员",
  college: "二级学院管理员",
  major: "专业负责人",
};

export type Category = "公共基础" | "专业基础" | "专业核心" | "专业拓展" | "集中实践";
export const CATEGORIES: Category[] = [
  "公共基础",
  "专业基础",
  "专业核心",
  "专业拓展",
  "集中实践",
];

export type Nature = "必修" | "限选" | "选修";
export const NATURES: Nature[] = ["必修", "限选", "选修"];

export type PlanStatus = "draft" | "submitted" | "returned" | "published" | "archived";
export const STATUS_LABEL: Record<PlanStatus, string> = {
  draft: "草稿",
  submitted: "已提交",
  returned: "已退回",
  published: "已发布",
  archived: "已归档",
};

export type MaterialKind = "编制说明" | "调研报告" | "课程标准";

export type User = {
  id: number;
  username: string;
  name: string;
  role: Role;
  college_id: number | null;
  major_id: number | null;
  active?: boolean;
  college_name?: string | null;
  major_name?: string | null;
};

/** 一门课在某学期的排课。`text` 是附表里的写法，如 `2+※（2-19）`。 */
export type Schedule = {
  semester: number;
  weekly_hours: number | null;
  marks: string;
  start_week: number | null;
  end_week: number | null;
  weeks: number | null;
  text: string;
};

export type PlanCourse = {
  id: number;
  course_id: number | null;
  name: string;
  code: string;
  category: Category;
  nature: Nature;
  credits: number;
  theory_hours: number;
  practice_hours: number;
  total_hours: number;
  exam: string;
  remark: string;
  locked: boolean;
  sort_order: number;
  goal: string;
  content: string;
  requirement: string;
  description_source: string;
  marks: string;
  schedules: Schedule[];
};

export type Ability = {
  id: number;
  post: string;
  task: string;
  quality: string;
  knowledge: string;
  ability: string;
  spec: string;
  course_names: string[];
};

export type PlanCert = {
  id: number;
  certificate_id: number | null;
  certificate_name: string | null;
  credits: number;
  exempt: string;
};

export type PlanFile = {
  id: number;
  kind: MaterialKind;
  course_name: string;
  file_name: string;
  size_bytes: number;
};

export type CategorySummary = {
  category: Category;
  count: number;
  credits: number;
  theory_hours: number;
  practice_hours: number;
  total_hours: number;
};

export type Summary = {
  credits: number;
  theory_hours: number;
  practice_hours: number;
  total_hours: number;
  practice_ratio: number;
  public_ratio: number;
  elective_ratio: number;
  core_count: number;
  by_category: CategorySummary[];
};

export type Plan = {
  id: number;
  major_id: number;
  major_name: string | null;
  grade_year: string;
  version: number;
  status: PlanStatus;
  chapters: Record<string, string>;
  return_comment: string;
  parent_id: number | null;
  change_reason: string;
  updated_at: string | null;
};

/** 选修组的计划值：选修组列出的课比学生实际修的多，小计用这里的数。 */
export type ElectiveQuotas = Record<
  string,
  { count?: number; credits?: number; theory_hours?: number; practice_hours?: number }
>;

export type PlanDetail = Plan & {
  elective_quotas: ElectiveQuotas;
  courses: PlanCourse[];
  abilities: Ability[];
  certs: PlanCert[];
  files: PlanFile[];
  summary: Summary;
};

export type IssueLevel = "error" | "warning";
export type IssueTab = "chapters" | "ability" | "table" | "desc" | "files";

export type Issue = {
  code: string;
  level: IssueLevel;
  tab: IssueTab;
  location: string;
  message: string;
  plan_course_id: number | null;
  suggestion?: string;
};

export type CheckResult = {
  plan_id: number;
  total: number;
  blocking: number;
  can_submit: boolean;
  issues: Issue[];
};

export type BoardRow = {
  plan_id: number | null;
  college_id: number | null;
  college_name: string;
  group_name: string;
  major_id: number;
  major_name: string;
  major_code: string;
  grade_year: string;
  version: number;
  status: PlanStatus | "none";
  status_label: string;
  blocking: number | null;
  warnings: number | null;
  checked: boolean;
  missing_materials: string[];
  missing_count: number;
  credits: number;
  total_hours: number;
  course_count: number;
  updated_at: string | null;
  return_comment: string;
};

export type Board = {
  scope: string;
  totals: {
    majors: number;
    not_started: number;
    draft: number;
    submitted: number;
    returned: number;
    published: number;
    with_blocking: number;
    missing_materials: number;
  };
  rows: BoardRow[];
};

export type College = {
  id: number;
  name: string;
  code: string;
  groups: {
    id: number;
    name: string;
    code: string;
    majors: { id: number; name: string; code: string; lead_user_id: number | null; lead_name: string | null }[];
  }[];
};

export type LibraryCourse = {
  id: number;
  code: string;
  name: string;
  category: Category;
  nature: Nature;
  credits: number;
  theory_hours: number;
  practice_hours: number;
  total_hours: number;
  exam: string;
  is_public: boolean;
  is_group: boolean;
  group_id: number | null;
  locked: boolean;
  semester_by_college: Record<string, number>;
};

export type Certificate = { id: number; name: string; type: string; level: string };

export type RuleSpec = {
  code: string;
  title: string;
  description: string;
  default_level: IssueLevel;
  tab: IssueTab;
  default_params: Record<string, unknown>;
};

export type RuleConfig = {
  year: string;
  rule_code: string;
  title: string;
  params: Record<string, unknown>;
  level: IssueLevel;
  enabled: boolean;
};

export type MarkLegend = { mark: string; meaning: string };

/** 导入预览里的一行。`issues` 非空表示要人工确认。 */
export type ImportedCourse = {
  row: number;
  name: string;
  code: string;
  category: Category | null;
  nature: Nature;
  credits: number;
  theory_hours: number;
  practice_hours: number;
  total_hours: number;
  exam: string;
  remark: string;
  locked: boolean;
  /** 锁定课和课程库对不上时，课程库那边的值；上面的字段始终是文件里的原值 */
  library_values: {
    credits: number;
    theory_hours: number;
    practice_hours: number;
    exam: string;
    category: Category;
    nature: Nature;
  } | null;
  schedules: { semester: number; text: string; weekly_hours: number | null }[];
  issues: string[];
};

export type ImportPreview = {
  token: string;
  source_name: string;
  needs_review: boolean;
  warnings: string[];
  total: number;
  with_issues: number;
  elective_quotas: Record<string, Record<string, number>>;
  courses: ImportedCourse[];
};

export type DiffField = { field: string; before: unknown; after: unknown };

export type DiffMetric = {
  before: number;
  after: number;
  diff: number;
};

export type DiffCourseItem = {
  name: string;
  code?: string;
  category?: string;
  nature?: string;
  credits?: number;
  total_hours?: number;
  changes?: Record<string, { before: unknown; after: unknown }>;
};

export type DiffChapterItem = {
  key: string;
  title: string;
  status: "added" | "removed" | "modified" | "unchanged";
  before_len: number;
  after_len: number;
};

export type CrossPlanDiff = {
  plan_a: {
    id: number;
    major_id: number;
    major_name?: string | null;
    grade_year: string;
    version: number;
    status: PlanStatus;
  };
  plan_b: {
    id: number;
    major_id: number;
    major_name?: string | null;
    grade_year: string;
    version: number;
    status: PlanStatus;
  };
  summary_diff: Record<string, DiffMetric>;
  courses_diff: {
    added: DiffCourseItem[];
    removed: DiffCourseItem[];
    modified: DiffCourseItem[];
    unchanged_count: number;
  };
  chapters_diff: DiffChapterItem[];
};

export type PlanDiff = {
  from: { plan_id: number; version: number; status: PlanStatus };
  to: { plan_id: number; version: number; status: PlanStatus };
  chapters: { key: string; label: string; before: string; after: string; change: string }[];
  courses: {
    added: { id: number; name: string; category: Category; credits: number }[];
    removed: { id: number; name: string; category: Category; credits: number }[];
    changed: { id: number; name: string; fields: DiffField[] }[];
  };
  summary: { field: string; before: number; after: number; delta: number }[];
  text: string;
};

export type AuditLog = {
  id: number;
  plan_id: number | null;
  user_id: number | null;
  user_name: string;
  action: string;
  detail: string;
  created_at: string;
};

export type BatchActionResult = {
  plan_id: number;
  success: boolean;
  message: string;
};

export type BatchActionOut = {
  success_count: number;
  failed_count: number;
  results: BatchActionResult[];
};

export type DuplicateItem = {
  key: string;
  count: number;
  course_ids: number[];
  course_names: string[];
  details: Record<string, unknown>[];
};

export type CourseAuditOut = {
  total_courses: number;
  duplicate_codes: DuplicateItem[];
  duplicate_names: DuplicateItem[];
  similar_names: {
    course_a_id: number;
    course_b_id: number;
    name_a: string;
    name_b: string;
    code_a: string;
    code_b: string;
    similarity: number;
  }[];
};

export type PlanAnnotation = {
  id: number;
  plan_id: number;
  user_id: number | null;
  user_name: string;
  user_role: string;
  section: string;
  quote: string;
  content: string;
  status: "open" | "resolved" | "rejected";
  created_at: string;
  resolved_at: string | null;
  resolved_by: string | null;
};

export type ObeMatrixItem = {
  indicator_id: number;
  indicator_name: string;
  indicator_type: string;
  task: string;
  courses: string[];
  supported_credits: number;
  supported_hours: number;
  course_count: number;
  status: "dangling" | "weak" | "good" | "strong";
};

export type ObeMatrixOut = {
  total_indicators: number;
  covered_indicators: number;
  coverage_rate: number;
  indicators: ObeMatrixItem[];
  unmapped_courses: string[];
  issues: {
    level: "error" | "warn" | "info";
    indicator: string;
    message: string;
    suggestion: string;
  }[];
};

export type AiAssistIn = {
  field: string;
  course_name?: string;
  prompt_extra?: string;
};

export type AiAssistOut = {
  field: string;
  content: string;
  suggestions: string[];
};


