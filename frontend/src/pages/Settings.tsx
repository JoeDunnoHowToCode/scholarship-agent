import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, unwrap, type Schemas } from "@/api/client";
import { PageSkeleton } from "@/components/page-skeleton";
import { SectionCard } from "@/components/section-card";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { SOURCE_STATUS_NAMES, nameOf, shortUrl, taipeiTime } from "@/lib/labels";

type Settings = Schemas["SettingsOut"];

// 設定頁（第 10 天段 6）：通知門檻、每月 AI 上限、斷路器（ADR-056）、agent 加的來源（ADR-078、095）。
// 畫面上用白話：斷路器 →「AI 自動暫停」、agent 加的來源 →「自動找到的網站」（docs/ui-review-2.md A3）
export default function SettingsPage() {
  const settings = useQuery({
    queryKey: ["settings"],
    queryFn: async () => unwrap(await api.GET("/api/settings")),
  });
  if (settings.isPending) return <PageSkeleton />;
  if (settings.isError)
    return (
      <Alert variant="destructive">
        <AlertTitle>讀不到設定</AlertTitle>
        <AlertDescription>{settings.error.message}</AlertDescription>
      </Alert>
    );
  return (
    <div className="space-y-6">
      <h1 className="font-heading text-[clamp(30px,5vw,44px)] leading-tight font-black">設定</h1>
      {/* 用目前的值當 key：存檔後表單用新的值重新開始 */}
      <SettingsForm key={`${settings.data.notify_threshold}-${settings.data.monthly_cap_ntd}`} initial={settings.data} />
      <BreakerCard breaker={settings.data.breaker} />
      <NotScholarshipReview />
      <AgentSources />
    </div>
  );
}

function SettingsForm({ initial }: { initial: Settings }) {
  const queryClient = useQueryClient();
  const [threshold, setThreshold] = useState(String(initial.notify_threshold));
  const [cap, setCap] = useState(String(initial.monthly_cap_ntd));
  const save = useMutation({
    mutationFn: async (body: Schemas["SettingsIn"]) => unwrap(await api.PUT("/api/settings", { body })),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["settings"] });
      await queryClient.invalidateQueries({ queryKey: ["costs"] });
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate({ notify_threshold: Number(threshold), monthly_cap_ntd: Number(cap) });
  }
  return (
    <SectionCard id="limits" title="通知與費用">
      <form onSubmit={submit} className="space-y-6">
        <div className="space-y-2">
          <Label htmlFor="threshold">適合度達到幾分才通知（0–100）</Label>
          <Input
            id="threshold"
            type="number"
            min={0}
            max={100}
            aria-describedby="threshold-help"
            className={numberClass}
            value={threshold}
            onChange={(e) => setThreshold(e.target.value)}
          />
          <p id="threshold-help" className="text-sm text-muted-foreground">
            達到這個分數的獎學金才送 Telegram 通知；設成 0 就全部通知。
          </p>
        </div>
        <div className="space-y-2">
          <Label htmlFor="cap">每月 AI 費用上限（新台幣）</Label>
          <Input
            id="cap"
            type="number"
            min={1}
            max={initial.cap_limit_ntd}
            step="1"
            aria-describedby="cap-help"
            className={numberClass}
            value={cap}
            onChange={(e) => setCap(e.target.value)}
          />
          <p id="cap-help" className="text-sm text-muted-foreground">
            最多 NT${initial.cap_limit_ntd.toLocaleString()}；達到上限時 AI 自動暫停並通知你。
          </p>
        </div>
        {save.isError && (
          <Alert variant="destructive">
            <AlertTitle>沒有存檔</AlertTitle>
            <AlertDescription>{save.error.message}</AlertDescription>
          </Alert>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? "存檔中…" : "存檔"}
          </Button>
          <p role="status" className="text-sm text-muted-foreground">
            {save.isSuccess ? "已存檔。下一次產生通知、呼叫 AI 時照新的設定。" : ""}
          </p>
        </div>
      </form>
    </SectionCard>
  );
}
const numberClass = "h-12 max-w-40 rounded-xl px-4 font-mono md:text-base";

function BreakerCard({ breaker }: { breaker: Settings["breaker"] }) {
  const queryClient = useQueryClient();
  const reset = useMutation({
    mutationFn: async () => unwrap(await api.POST("/api/settings/breaker/reset")),
    onSuccess: async () => queryClient.invalidateQueries({ queryKey: ["settings"] }),
  });
  return (
    <SectionCard id="breaker" title="AI 自動暫停">
      <p>
        <Badge variant={breaker.open ? "destructive" : "secondary"}>{breaker.open ? "暫停中" : "正常運作"}</Badge>
      </p>
      <p className="text-sm text-muted-foreground">額度用完、金鑰有問題、或達到每月上限時，AI 會自動暫停；暫停時每天只抓網頁、不呼叫 AI。</p>
      {breaker.open && (
        <>
          <p>
            從 {taipeiTime(breaker.opened_at)} 起暫停：{breaker.reason}
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="outline" onClick={() => reset.mutate()} disabled={reset.isPending}>
              處理好了，恢復 AI
            </Button>
            {reset.isError && (
              <p role="alert" className="text-sm text-destructive">
                {reset.error.message}
              </p>
            )}
          </div>
        </>
      )}
    </SectionCard>
  );
}

// AI 引用的核對結果，換成你看得懂的一句話（ADR-119：標示要說清楚代表什麼）
const REVIEW_CHECKS: Record<string, string> = {
  not_supported: "AI 引用的句子撐不起「這頁沒有獎學金」的判斷",
  quote_not_found: "AI 引用的句子在官網原文裡找不到",
  no_evidence: "AI 沒有附上原文",
};

// 待你確認（ADR-115）：AI 判斷「這頁不是獎學金」，但引用沒核對過，所以沒有自動停用
function NotScholarshipReview() {
  const queryClient = useQueryClient();
  const review = useQuery({
    queryKey: ["settings-review"],
    queryFn: async () => unwrap(await api.GET("/api/settings/review")),
  });
  const decide = useMutation({
    mutationFn: async ({ id, action }: { id: number; action: "disable" | "keep" }) =>
      unwrap(await api.POST("/api/settings/review/{source_id}", { params: { path: { source_id: id } }, body: { action } })),
    onSuccess: async (list) => {
      queryClient.setQueryData(["settings-review"], list);
      await queryClient.invalidateQueries({ queryKey: ["agent-sources"] });
    },
  });
  if (review.data?.length === 0) return null; // 沒有要確認的就不佔位置
  return (
    <SectionCard id="review" title="待你確認：這些網頁可能不是獎學金頁">
      <p className="text-sm text-muted-foreground">
        AI 判斷這些網頁沒有提供獎學金，但它引用的原文核對沒過，所以還沒停用。請打開網頁看一下：真的沒有獎學金就按「停用」；有的話按「保留」，之後就不會再問。
      </p>
      {review.isPending && <Skeleton className="h-24 w-full" />}
      {review.isError && <p className="text-sm text-destructive">{review.error.message}</p>}
      {decide.isError && (
        <p role="alert" className="text-sm text-destructive">
          {decide.error.message}
        </p>
      )}
      <ul className="divide-y">
        {review.data?.map((r) => (
          <li key={r.source_id} className="space-y-1 py-4">
            <p className="font-bold wrap-anywhere">{r.name}</p>
            <SiteLink url={r.url} />
            {r.evidence && <p className="text-sm">AI 引用：「{r.evidence}」</p>}
            <p className="text-sm text-muted-foreground">{REVIEW_CHECKS[r.check ?? ""] ?? "AI 的判斷沒有核對過"}</p>
            <div className="flex flex-wrap gap-2 pt-2">
              <Button variant="outline" disabled={decide.isPending} onClick={() => decide.mutate({ id: r.source_id, action: "disable" })}>
                停用
              </Button>
              <Button variant="ghost" disabled={decide.isPending} onClick={() => decide.mutate({ id: r.source_id, action: "keep" })}>
                保留，這頁有獎學金
              </Button>
            </div>
          </li>
        ))}
      </ul>
    </SectionCard>
  );
}

// 網站的網址：簡短寫法，44px 高，手指好按
function SiteLink({ url }: { url: string }) {
  return (
    <a href={url} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center text-sm text-brand-text wrap-anywhere hover:underline">
      {shortUrl(url)}
    </a>
  );
}

function AgentSources() {
  const queryClient = useQueryClient();
  const sources = useQuery({
    queryKey: ["agent-sources"],
    queryFn: async () => unwrap(await api.GET("/api/discovery/sources")),
  });
  const toggle = useMutation({
    mutationFn: async ({ id, enabled }: { id: number; enabled: boolean }) =>
      unwrap(await api.PATCH("/api/discovery/sources/{source_id}", { params: { path: { source_id: id } }, body: { enabled } })),
    onSuccess: async () => queryClient.invalidateQueries({ queryKey: ["agent-sources"] }),
  });
  return (
    <SectionCard id="sources" title="自動找到的網站">
      <p className="text-sm text-muted-foreground">
        AI 自動找到、經規則評分後加入的獎學金網站，以及被停用的網站（例如目錄換了新網址）。看到不對的就關掉；關掉的可以再打開。
      </p>
      {sources.isPending && <Skeleton className="h-24 w-full" />}
      {sources.isError && <p className="text-sm text-destructive">{sources.error.message}</p>}
      {sources.data?.length === 0 && <p className="text-sm text-muted-foreground">還沒有自動找到的網站。</p>}
      {toggle.isError && (
        <p role="alert" className="text-sm text-destructive">
          {toggle.error.message}
        </p>
      )}
      <ul className="divide-y">
        {sources.data?.map((s) => (
          <li key={s.id} className="flex flex-wrap items-center justify-between gap-x-6 py-4">
            <div className="min-w-0 flex-[1_1_240px]">
              <p className="font-bold wrap-anywhere">{s.name}</p>
              <SiteLink url={s.url} />
              <p className="text-sm text-muted-foreground">
                {nameOf(SOURCE_STATUS_NAMES, s.status)}｜獎學金 {s.scholarships} 筆｜加入於 {taipeiTime(s.created_at)}
                {s.review_note && `｜${s.review_note}`}
              </p>
            </div>
            {/* 整個標籤都能按；狀態寫成文字，不只靠開關的顏色 */}
            <label className="flex h-11 shrink-0 cursor-pointer items-center gap-3 text-sm">
              <span className={s.enabled ? "font-bold" : "text-muted-foreground"}>{s.enabled ? "檢查中" : "已停用"}</span>
              <Switch
                checked={s.enabled}
                disabled={toggle.isPending}
                aria-label={`檢查${s.name}`}
                onCheckedChange={(enabled) => toggle.mutate({ id: s.id, enabled })}
              />
            </label>
          </li>
        ))}
      </ul>
    </SectionCard>
  );
}
