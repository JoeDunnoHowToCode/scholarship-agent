import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { api, unwrap, type Schemas } from "@/api/client";
import { SectionCard } from "@/components/section-card";
import { Skeleton } from "@/components/ui/skeleton";
import { CHECK_NAMES, DEGREE_LABELS, nameOf, taipeiTime } from "@/lib/labels";
import { destination, parseDeadline, taipeiDate } from "@/lib/trip";

type Row = Schemas["ScholarshipRow"];

const weekday = (time: Date) => new Intl.DateTimeFormat("zh-TW", { timeZone: "Asia/Taipei", weekday: "long" }).format(time);

// 快截止：開放中、沒有不符合的條件、還沒過截止日，日期近的在前，取 3 筆
function closingSoon(rows: Row[]) {
  return rows
    .filter((row) => row.failed.length === 0 && row.deadline_line?.includes("（開放中"))
    .flatMap((row) => {
      const deadline = parseDeadline(row.deadline_line);
      return deadline?.left ? [{ row, deadline }] : [];
    })
    .sort((a, b) => a.deadline.date.localeCompare(b.deadline.date))
    .slice(0, 3);
}

// 最適合你：時間上還能申請（group 是 pass）、沒有不符合的條件，分數高的在前，取 3 筆。
// group 每天評分時才算一次，申請日期那一行是當下算的；剛截止的以日期那一行為準，不列
function bestMatches(rows: Row[]) {
  return rows
    .filter((row) => row.group === "pass" && row.failed.length === 0 && row.score !== null && !row.deadline_line?.includes("（已截止"))
    .sort((a, b) => (b.score ?? 0) - (a.score ?? 0))
    .slice(0, 3);
}

// 一句理由，例如 unclear 是 ["nationality"] 時寫「國籍待確認」
function reason(row: Row) {
  if (row.unclear.length === 0) {
    const opens = parseDeadline(row.deadline_line)?.notes.find((note) => note.endsWith("開放申請")); // 「2027-01-05 開放申請」
    return `國籍與學位都符合，${opens ?? "現在還能申請"}`;
  }
  return `${row.unclear.map((check) => nameOf(CHECK_NAMES, check)).join("、")}待確認`;
}

// 一塊清單：自己處理載入中、讀取失敗、沒有資料，所以一塊壞掉不會影響別塊
function Block<Data>({ query, items, what, empty }: { query: UseQueryResult<Data>; items: (data: Data) => ReactNode[]; what: string; empty: string }) {
  if (query.isPending) return <Skeleton className="h-40 w-full" aria-label="載入中" />;
  if (query.isError) return <p className="text-sm text-destructive">讀不到{what}，請重新整理頁面再試一次。</p>;
  const shown = items(query.data);
  if (shown.length === 0) return <p className="text-sm text-muted-foreground">{empty}</p>;
  return <ul className="divide-y">{shown}</ul>;
}

// 清單的一列：整列都是連結，手指好按
function Item({ id, children }: { id: number | null; children: ReactNode }) {
  return (
    <li>
      <Link
        to={`/scholarships/${id}`}
        className="group flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg py-4 outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {children}
      </Link>
    </li>
  );
}
const nameClass = "block font-heading text-lg leading-snug font-bold wrap-anywhere group-hover:text-highlight";

function MoreLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link to={to} className="inline-flex h-11 items-center text-sm font-bold text-brand-text hover:underline">
      {children} →
    </Link>
  );
}

// 管理員登入後第一個看到的頁面：快截止的、最適合你的、有變更的
export default function Today() {
  const now = new Date();
  // 快截止與最適合你都從同一份列表挑；查詢鍵和列表頁沒有篩選時相同，共用快取
  const list = useQuery({
    queryKey: ["scholarships", true, {}],
    queryFn: async () => unwrap(await api.GET("/api/scholarships")),
  });
  // 和通知頁同一份資料
  const events = useQuery({
    queryKey: ["events"],
    queryFn: async () => unwrap(await api.GET("/api/events", { params: { query: { limit: 50 } } })),
  });

  return (
    <div className="space-y-6">
      <header className="space-y-1">
        <p className="font-mono text-sm font-semibold text-highlight">
          {taipeiDate(now)} · {weekday(now)}
        </p>
        <h1 className="font-heading text-[clamp(30px,5vw,44px)] leading-tight font-black">今天要處理的事</h1>
      </header>
      <div className="flex flex-wrap items-start gap-6">
        <div className="min-w-0 flex-[999_1_520px] space-y-6">
          <SectionCard id="closing" title="快截止">
            <Block
              query={list}
              what="獎學金"
              empty="目前沒有開放申請中的獎學金。"
              items={(data) =>
                closingSoon(data.rows).map(({ row, deadline }) => (
                  <Item key={row.id} id={row.id}>
                    <span className="min-w-0 flex-[1_1_200px]">
                      <span className={nameClass}>{row.name_zh ?? row.name}</span>
                      <span className="text-sm text-muted-foreground">
                        {[destination(row.countries), row.degrees.map((degree) => nameOf(DEGREE_LABELS, degree)).join("、")].filter(Boolean).join(" · ")}
                      </span>
                    </span>
                    <span className="flex items-baseline gap-3 sm:flex-col sm:items-end sm:gap-0">
                      <span className="font-mono font-semibold tabular-nums">{deadline.date}</span>
                      <span className="text-sm font-bold text-highlight">{deadline.left}</span>
                    </span>
                  </Item>
                ))
              }
            />
            <MoreLink to="/scholarships?open=1&sort=deadline">看全部開放中的</MoreLink>
          </SectionCard>
          <SectionCard id="best" title="最適合你">
            <Block
              query={list}
              what="獎學金"
              empty="目前沒有還能申請又評過分的獎學金。"
              items={(data) =>
                bestMatches(data.rows).map((row, index) => (
                  <Item key={row.id} id={row.id}>
                    <span className="w-6 font-heading text-3xl font-black text-highlight" aria-hidden="true">
                      {index + 1}
                    </span>
                    <span className="min-w-0 flex-[1_1_180px]">
                      <span className={nameClass}>{row.name_zh ?? row.name}</span>
                      <span className="text-sm text-muted-foreground">{reason(row)}</span>
                    </span>
                    <span className="rounded-full bg-secondary px-3 py-1 text-xs font-bold text-brand-text">
                      適合度 <span className="font-mono tabular-nums">{Math.round(row.score ?? 0)} 分</span>
                    </span>
                  </Item>
                ))
              }
            />
            <MoreLink to="/scholarships?open=0">看全部獎學金</MoreLink>
          </SectionCard>
        </div>
        <div className="min-w-0 flex-[1_1_300px]">
          <SectionCard id="changed" title="有變更">
            <Block
              query={events}
              what="通知"
              empty="最近沒有變更。"
              items={(data) =>
                data
                  .filter((event) => event.scholarship_id !== null) // 系統通知不是獎學金的變更，留在通知頁
                  .slice(0, 5)
                  .map((event) => (
                    <Item key={event.id} id={event.scholarship_id}>
                      <span className="min-w-0 space-y-1">
                        <span className="block font-bold wrap-anywhere group-hover:text-highlight">{event.title}</span>
                        {event.lines.map((line, index) => (
                          <span key={index} className="block text-sm wrap-anywhere">
                            {line}
                          </span>
                        ))}
                        <span className="block font-mono text-xs text-muted-foreground">{taipeiTime(event.created_at)}</span>
                      </span>
                    </Item>
                  ))
              }
            />
            <MoreLink to="/notifications">看全部通知</MoreLink>
          </SectionCard>
        </div>
      </div>
    </div>
  );
}
