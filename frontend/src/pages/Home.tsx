import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";

import { api, unwrap } from "@/api/client";
import { BoardingPass } from "@/components/boarding-pass";
import { DotGrid } from "@/components/dot-grid";
import { RouteMap } from "@/components/route-map";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useIsPhone } from "@/lib/use-is-phone";

// 首頁最多列幾筆；完整的在列表頁
const SHOWN = 6;

// 訪客首頁（ADR-157）：航線大圖、搜尋、最快截止的幾筆開放中獎學金
export default function Home() {
  const navigate = useNavigate();
  const isPhone = useIsPhone();
  const [params] = useSearchParams();
  const [draft, setDraft] = useState("");
  const open = useQuery({
    queryKey: ["scholarships", "home"],
    queryFn: async () => unwrap(await api.GET("/api/scholarships", { params: { query: { open_only: true } } })),
  });
  // 列表以前在首頁，篩選條件寫在網址上（例如 /?open=1）；這種舊網址轉到列表頁，分享過的連結不會壞
  if (params.size > 0) return <Navigate to={`/scholarships?${params}`} replace />;

  const search = (event: FormEvent) => {
    event.preventDefault();
    const q = draft.trim();
    navigate(q ? `/scholarships?${new URLSearchParams({ q })}` : "/scholarships");
  };
  // 截止日近的在前；沒有截止時間的排最後
  const rows = [...(open.data?.rows ?? [])].sort((a, b) => (a.next_deadline ?? "9999").localeCompare(b.next_deadline ?? "9999"));

  return (
    <>
      {/* 大圖區：深綠底在淺色與深色模式都一樣。導覽列由 VisitorShell 疊在這一塊上面 */}
      <section className="relative overflow-hidden bg-primary text-primary-foreground">
        {/* 大圖的深綠底蓋掉了頁面的點陣，所以這裡自己鋪一層米白的點，排在航線圖前面（＝在下面） */}
        <DotGrid tone="hero" className="absolute inset-0 size-full" />
        <RouteMap />
        {/* 這一層蓋滿整張大圖：pointer-events-none 讓滑鼠穿過去碰到航線，只有搜尋框收得到滑鼠。
            手機的下邊距（pb-20）比較大，是把右下角留給飛機的暫停鈕，搜尋框才不會被蓋住 */}
        <div className="pointer-events-none relative mx-auto flex min-h-[656px] max-w-[1040px] flex-col justify-end gap-5 px-6 pt-24 pb-20 sm:min-h-[620px] sm:pb-16">
          <p className="w-fit font-mono text-[13px] font-semibold tracking-[0.18em] text-route">TAIWAN → WORLDWIDE</p>
          <h1 className="w-fit font-heading text-[clamp(38px,8vw,84px)] leading-[1.15] font-black tracking-wide">
            別等存夠錢，
            <br />
            才開始看世界。
          </h1>
          <div className="w-full max-w-[560px] space-y-3">
            <form onSubmit={search} className="pointer-events-auto flex h-15 w-full items-center gap-2 rounded-full bg-primary-foreground pr-2 pl-6 has-[input:focus-visible]:ring-3 has-[input:focus-visible]:ring-route">
              {/* 輸入框為空（顯示提示字）時隱藏原生清除鈕，避免預留寬度切掉 360px 手機提示字；輸入文字後清除鈕照常顯示 */}
              <input
                type="search"
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                aria-label="搜尋獎學金"
                placeholder={isPhone ? "輸入國家、科系或英文校名" : "輸入國家、科系或英文校名（例：德國、資工）"}
                className="min-w-0 flex-1 self-stretch bg-transparent text-base text-primary outline-none placeholder:text-sm placeholder:text-primary/70 sm:placeholder:text-base [&:placeholder-shown::-webkit-search-cancel-button]:hidden"
              />
              <Button type="submit" className="shrink-0 focus-visible:ring-primary">
                找獎學金
              </Button>
            </form>
            <p className="w-fit text-xs text-primary-foreground/80 sm:text-sm">收錄全額津貼與部分減免・標註截止期限與申請門檻</p>
          </div>
        </div>
      </section>
      <section className="mx-auto max-w-[1040px] space-y-5 px-6 pt-12 pb-9">
        <div className="flex items-baseline justify-between gap-4">
          <h2 className="font-heading text-[26px] font-black">開放申請中</h2>
          <span className="text-sm text-muted-foreground">依截止日排序</span>
        </div>
        {open.isPending && (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,440px),1fr))] gap-5" aria-busy="true" aria-label="載入中">
            {[0, 1].map((index) => (
              <Skeleton key={index} className="h-40 w-full rounded-2xl" />
            ))}
          </div>
        )}
        {open.isError && <p className="text-sm">讀不到獎學金，請重新整理頁面再試一次。</p>}
        {open.data && rows.length === 0 && <p className="text-sm text-muted-foreground">目前沒有開放申請中的獎學金。</p>}
        <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,440px),1fr))] gap-5">
          {rows.slice(0, SHOWN).map((row) => (
            <BoardingPass key={row.id} row={row} isAdmin={false} />
          ))}
        </div>
        {open.data && (
          // 文字連結，不是第二顆主要按鈕（一個畫面只有一顆）；高度仍有 44px 好點
          <Link to="/scholarships" className="inline-flex h-11 items-center font-bold text-highlight underline-offset-4 hover:underline">
            {rows.length > SHOWN ? `看全部 ${rows.length} 筆開放中的獎學金` : "看所有獎學金"} →
          </Link>
        )}
      </section>
    </>
  );
}
