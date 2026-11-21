/**
 * 基础数据。教务处能看全部，专业负责人只看课程库（只读）。
 *
 * 课程库里「锁定」的课是公共课：专业引用它时数字跟着课程库走，专业改
 * 不动。公共课的开课学期各学院不同（公共课教学部按学院排），所以学期
 * 存成 college_id → semester 的表，而不是一个数。
 */
import { useState } from "react";
import { useAuth } from "@/lib/auth";
import { Certs } from "./base-data/certs";
import { Library } from "./base-data/library";
import { Org } from "./base-data/org";
import { School } from "./base-data/school";
import { Users } from "./base-data/users";

type Pane = "courses" | "org" | "users" | "certs" | "school";

export function BaseData() {
  const { user } = useAuth();
  const readOnly = user?.role === "major";
  const [pane, setPane] = useState<Pane>("courses");

  const panes: { id: Pane; label: string }[] = readOnly
    ? [{ id: "courses", label: "课程库" }]
    : [
        { id: "courses", label: "课程库" },
        { id: "org", label: "学院 / 专业群 / 专业" },
        { id: "users", label: "账号" },
        { id: "certs", label: "证书" },
        { id: "school", label: "学校与模板" },
      ];

  return (
    <div className="space-y-4">
      <h1 className="font-serif text-2xl font-medium">{readOnly ? "课程库" : "基础数据"}</h1>

      {panes.length > 1 ? (
        <div className="flex flex-wrap gap-1 border-b border-line">
          {panes.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setPane(item.id)}
              className={
                pane === item.id
                  ? "h-10 rounded-t-md bg-surface px-3 text-sm text-ink"
                  : "h-10 rounded-t-md px-3 text-sm text-muted hover:text-ink"
              }
            >
              {item.label}
            </button>
          ))}
        </div>
      ) : null}

      {pane === "courses" ? <Library readOnly={readOnly} /> : null}
      {pane === "org" ? <Org /> : null}
      {pane === "users" ? <Users /> : null}
      {pane === "certs" ? <Certs /> : null}
      {pane === "school" ? <School /> : null}
    </div>
  );
}
