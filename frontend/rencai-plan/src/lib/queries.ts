/** TanStack Query 的 key 与常用 hook。服务端状态统一从这里取。 */

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationOptions,
} from "@tanstack/react-query";
import { toast } from "sonner";
import { ApiError, base, meta, plans, rules } from "./api";

export const keys = {
  board: (year?: string) => ["board", year ?? "all"] as const,
  plans: (year?: string) => ["plans", year ?? "all"] as const,
  plan: (id: number) => ["plan", id] as const,
  check: (id: number) => ["check", id] as const,
  diff: (id: number, against?: number) => ["diff", id, against ?? "parent"] as const,
  colleges: () => ["colleges"] as const,
  users: (params?: unknown) => ["users", params ?? null] as const,
  courses: (params?: unknown) => ["courses", params ?? null] as const,
  certificates: () => ["certificates"] as const,
  ruleCatalog: () => ["rule-catalog"] as const,
  rules: (year: string) => ["rules", year] as const,
  school: () => ["school"] as const,
  templates: () => ["templates"] as const,
  marks: () => ["marks"] as const,
  obeMatrix: (id: number) => ["obe-matrix", id] as const,
  annotations: (id: number) => ["annotations", id] as const,
};

/** 统一把后端的报错弹出来，省得每处 mutation 都写一遍 catch。 */
export function useApiMutation<TData, TVars>(
  fn: (vars: TVars) => Promise<TData>,
  options: {
    success?: string | ((data: TData, vars: TVars) => string);
    invalidate?: readonly (readonly unknown[])[];
    onDone?: (data: TData, vars: TVars) => void;
  } & Omit<UseMutationOptions<TData, Error, TVars>, "mutationFn"> = {},
) {
  const client = useQueryClient();
  const { success, invalidate, onDone, ...rest } = options;
  return useMutation<TData, Error, TVars>({
    mutationFn: fn,
    ...rest,
    onSuccess: (...args) => {
      const [data, vars] = args;
      for (const key of invalidate ?? []) {
        void client.invalidateQueries({ queryKey: key as unknown[] });
      }
      const message = typeof success === "function" ? success(data, vars) : success;
      if (message) toast.success(message);
      onDone?.(data, vars);
      rest.onSuccess?.(...args);
    },
    onError: (...args) => {
      const [error] = args;
      toast.error(error instanceof ApiError ? error.message : "操作失败，请重试");
      rest.onError?.(...args);
    },
  });
}

// --------------------------------------------------------------------------

export const useBoard = (year?: string, recheck = false) =>
  useQuery({
    queryKey: keys.board(year),
    queryFn: () => meta.board({ grade_year: year, recheck }),
  });

export const usePlans = (year?: string) =>
  useQuery({ queryKey: keys.plans(year), queryFn: () => plans.list(year) });

export const usePlan = (id: number | null) =>
  useQuery({
    queryKey: keys.plan(id ?? 0),
    queryFn: () => plans.get(id as number),
    enabled: id !== null,
  });

export const useCheck = (id: number | null, enabled = false) =>
  useQuery({
    queryKey: keys.check(id ?? 0),
    queryFn: () => plans.check(id as number),
    enabled: id !== null && enabled,
    staleTime: 0,
  });

export const useColleges = () =>
  useQuery({ queryKey: keys.colleges(), queryFn: base.colleges });

export const useUsers = (params?: { role?: string; keyword?: string }) =>
  useQuery({ queryKey: keys.users(params), queryFn: () => base.users(params) });

export const useLibrary = (params?: { kind?: string; keyword?: string }) =>
  useQuery({ queryKey: keys.courses(params), queryFn: () => base.courses(params) });

export const useCertificates = () =>
  useQuery({ queryKey: keys.certificates(), queryFn: base.certificates });

export const useRuleCatalog = () =>
  useQuery({ queryKey: keys.ruleCatalog(), queryFn: rules.catalog });

export const useRules = (year: string, enabled = true) =>
  useQuery({ queryKey: keys.rules(year), queryFn: () => rules.forYear(year), enabled });

export const useSchool = () =>
  useQuery({ queryKey: keys.school(), queryFn: meta.school });

export const useTemplates = () =>
  useQuery({ queryKey: keys.templates(), queryFn: meta.templates });

export const useMarks = () =>
  useQuery({ queryKey: keys.marks(), queryFn: meta.marks, staleTime: Infinity });

export const useObeMatrix = (id: number | null) =>
  useQuery({
    queryKey: keys.obeMatrix(id ?? 0),
    queryFn: () => plans.obeMatrix(id as number),
    enabled: id !== null,
  });

export const useAnnotations = (id: number | null) =>
  useQuery({
    queryKey: keys.annotations(id ?? 0),
    queryFn: () => plans.annotations(id as number),
    enabled: id !== null,
  });
