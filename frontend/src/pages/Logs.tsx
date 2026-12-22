import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "@/api/client";
import { PageSkeleton } from "@/components/page-skeleton";
import { SectionCard } from "@/components/section-card";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AGENT_RESULT_NAMES, AGENT_TASK_NAMES, FEATURE_NAMES, nameOf, taipeiTime } from "@/lib/labels";

// agent 用的工具（backend/prompts/tool-*）
const TOOL_NAMES: Record<string, string> = { search: "搜尋", read_page: "讀網頁", submit: "提交結果" };

const ntd = (value: number) => `NT$${value.toLocaleString(undefined, { maximumFractionDigits: 2 })}`;

// 紀錄頁（第 10 天段 6，ADR-089）：本月 AI 費用、依功能分、最近 7 天，以及 agent 每一次執行做了什麼
export default function Logs() {
  const costs = useQuery({ queryKey: ["costs"], queryFn: async () => unwrap(await api.GET("/api/costs")) });
  const runs = useQuery({
    queryKey: ["agent-runs"],
    queryFn: async () => unwrap(await api.GET("/api/agent-runs", { params: { query: { limit: 30 } } })),
  });
  const misses = useQuery({ queryKey: ["search-misses"], queryFn: async () => unwrap(await api.GET("/api/search-misses")) });
  const unmapped = useQuery({ queryKey: ["unmapped-fields"], queryFn: async () => unwrap(await api.GET("/api/field-tags/unmapped")) });
  if (costs.isPending) return <PageSkeleton cards={2} />;
  if (costs.isError)
    return (
      <Alert variant="destructive">
        <AlertTitle>讀不到費用紀錄</AlertTitle>
        <AlertDescription>{costs.error.message}</AlertDescription>
      </Alert>
    );
  const used = costs.data.cap_ntd > 0 ? Math.min(100, (costs.data.month_ntd / costs.data.cap_ntd) * 100) : 0;
  return (
    <div className="space-y-6">
      <h1 className="font-heading text-[clamp(30px,5vw,44px)] leading-tight font-black">紀錄</h1>
      <SectionCard id="costs" title="本月 AI 費用">
        <p className="font-mono text-3xl font-semibold tabular-nums">
          {ntd(costs.data.month_ntd)} <span className="font-sans text-sm font-normal text-muted-foreground">／ 上限 {ntd(costs.data.cap_ntd)}</span>
        </p>
        <div
          className="h-2 w-full overflow-hidden rounded-full bg-muted"
          role="progressbar"
          aria-label="本月已用的費用比例"
          aria-valuenow={Math.round(used)}
          aria-valuemin={0}
          aria-valuemax={100}
        >
          <div className="h-2 rounded-full bg-brand-text" style={{ width: `${used}%` }} />
        </div>
        <p className="text-sm text-muted-foreground">以台灣時間的月份計算；每次 AI 呼叫都記一筆。</p>
        <div className="flex flex-wrap gap-x-12 gap-y-6">
          <CostList title="本月，依功能分" rows={costs.data.by_feature.map((f) => ({ label: `${nameOf(FEATURE_NAMES, f.feature)}（${f.calls} 次）`, ntd: f.ntd }))} />
          <CostList title="最近 7 天" rows={costs.data.by_day.map((d) => ({ label: d.day.slice(5), ntd: d.ntd }))} />
        </div>
      </SectionCard>
      <SectionCard id="runs" title="自動找網站的紀錄">
        <p className="text-sm text-muted-foreground">最近 30 次；點「看每一步」看它搜了什麼、打開了哪些網頁。全文只留 30 天，之後只剩摘要。</p>
        {runs.isPending && <Skeleton className="h-24 w-full" />}
        {runs.isError && <p className="text-sm text-destructive">{runs.error.message}</p>}
        {runs.data?.length === 0 && <p className="text-sm text-muted-foreground">還沒有紀錄。</p>}
        <ul className="divide-y">
          {runs.data?.map((run) => (
            <RunRow key={run.id} run={run} />
          ))}
        </ul>
      </SectionCard>
      {/* issue #118：訪客只用搜尋字、搜到 0 筆時記下的字，看大家想找卻找不到什麼 */}
      <SectionCard id="search-misses" title="搜不到排行">
        <p className="text-sm text-muted-foreground">訪客搜了卻沒有結果的字，次數最多的前 50 個。只記字本身，不記是誰搜的。</p>
        {misses.isPending && <Skeleton className="h-24 w-full" />}
        {misses.isError && <p className="text-sm text-destructive">{misses.error.message}</p>}
        {misses.data?.length === 0 && <p className="text-sm text-muted-foreground">還沒有訪客搜不到東西。</p>}
        <ol className="divide-y">
          {misses.data?.map((miss) => (
            <li key={miss.query} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-2 text-sm">
              <span className="min-w-0 font-bold wrap-anywhere">{miss.query}</span>
              <span className="text-muted-foreground">
                <span className="font-mono tabular-nums text-foreground">{miss.count} 次</span>｜最後一次{" "}
                <span className="font-mono">{taipeiTime(miss.last_seen_at)}</span>
              </span>
            </li>
          ))}
        </ol>
      </SectionCard>
      {/* issue #134：領域分類對照表認不得的寫法；補到 backend 的 field_tags.py 之後就會從這裡消失 */}
      <SectionCard id="unmapped-fields" title="還沒分類的領域寫法">
        <p className="text-sm text-muted-foreground">這些領域還沒有對應的中文分類，訪客用分類搜尋時找不到；補進對照表後就會從這裡消失。</p>
        {unmapped.isPending && <Skeleton className="h-24 w-full" />}
        {unmapped.isError && <p className="text-sm text-destructive">{unmapped.error.message}</p>}
        {unmapped.data?.length === 0 && <p className="text-sm text-muted-foreground">目前的寫法都有分類了。</p>}
        <ul className="divide-y">
          {unmapped.data?.map((row) => (
            <li key={row.writing} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-2 text-sm">
              <span className="min-w-0 font-bold wrap-anywhere">{row.writing}</span>
              <span className="font-mono tabular-nums">{row.count} 筆</span>
            </li>
          ))}
        </ul>
      </SectionCard>
    </div>
  );
}

// 費用清單：左邊是項目，右邊是金額
function CostList({ title, rows }: { title: string; rows: { label: string; ntd: number }[] }) {
  return (
    <div className="min-w-0 flex-[1_1_260px]">
      <h3 className="pb-1 text-sm font-bold">{title}</h3>
      {rows.length === 0 && <p className="text-sm text-muted-foreground">還沒有</p>}
      <dl className="divide-y">
        {rows.map((row) => (
          <div key={row.label} className="flex justify-between gap-4 py-2 text-sm">
            <dt>{row.label}</dt>
            <dd className="font-mono tabular-nums">{ntd(row.ntd)}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function RunRow({ run }: { run: { id: number; task: string; target: string | null; started_at: string; result: string | null; steps: number; ntd: number; final_text: string | null } }) {
  const [open, setOpen] = useState(false);
  const steps = useQuery({
    queryKey: ["agent-steps", run.id],
    queryFn: async () => unwrap(await api.GET("/api/agent-runs/{run_id}/steps", { params: { path: { run_id: run.id } } })),
    enabled: open, // 點開才抓
  });
  return (
    <li className="space-y-2 py-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="font-bold">{nameOf(AGENT_TASK_NAMES, run.task)}</span>
        <Badge variant={run.result === "done" ? "secondary" : run.result === "error" ? "destructive" : "outline"}>
          {run.result ? nameOf(AGENT_RESULT_NAMES, run.result) : "進行中"}
        </Badge>
        <Button variant="outline" className="ml-auto" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "收起" : "看每一步"}
        </Button>
      </div>
      <p className="text-sm text-muted-foreground wrap-anywhere">
        <span className="font-mono">{taipeiTime(run.started_at)}</span>｜{run.steps} 步｜{ntd(run.ntd)}
        {run.target && `｜${run.target}`}
      </p>
      {run.final_text && <p className="text-sm wrap-anywhere">{run.final_text}</p>}
      {open && (
        <ol className="space-y-4 rounded-xl bg-muted p-4">
          {steps.isPending && <Skeleton className="h-16 w-full" />}
          {steps.isError && <p className="text-sm text-destructive">{steps.error.message}</p>}
          {steps.data?.map((step, index) => (
            <li key={index} className="space-y-1">
              <p className="text-sm font-bold wrap-anywhere">
                第 {step.number} 步・{step.kind === "tool" ? nameOf(TOOL_NAMES, step.tool) : "AI 回覆"}
                {/* 工具的參數只列值（例如搜尋字、網址），不顯示 JSON */}
                {step.args && <span className="font-normal">　{Object.values(step.args).map(String).join("、")}</span>}
              </p>
              <p className="text-sm wrap-anywhere whitespace-pre-wrap">{step.full_text ?? step.summary}</p>
            </li>
          ))}
        </ol>
      )}
    </li>
  );
}
