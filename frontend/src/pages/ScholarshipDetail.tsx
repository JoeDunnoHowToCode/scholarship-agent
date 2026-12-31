import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, ExternalLink, TriangleAlert } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router";

import { api, unwrap, type Schemas } from "@/api/client";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { ShareButton } from "@/components/share-button";
import { PageSkeleton } from "@/components/page-skeleton";
import { Fold } from "@/components/fold";
import { Quote } from "@/components/quote";
import { ScholarshipBadges } from "@/components/scholarship-badges";
import { SectionCard } from "@/components/section-card";
import { useAuth } from "@/lib/auth";
import { fundingText } from "@/lib/funding";
import {
  AMOUNT_KIND_NAMES,
  AMOUNT_MISMATCH,
  AMOUNT_PERIOD_NAMES,
  AWARD_TYPE_NOTES,
  CHECK_NAMES,
  DEGREE_LABELS,
  DOC_NAMES,
  FUNDING_NAMES,
  HOW_TO_APPLY_NAMES,
  OTHER_DATE_NAMES,
  RESULT_NAMES,
  SCOPE_NAMES,
  SUB_SCORE_NAMES,
  issueName,
  nameOf,
  shortUrl,
  taipeiTime,
  verificationNote,
} from "@/lib/labels";
import { feedbackFormUrl, siteTitle } from "@/lib/site";
import { destination, parseDeadline, taipeiDate } from "@/lib/trip";
import { cn } from "@/lib/utils";

type Detail = Schemas["ScholarshipDetail"];
type Cycle = Schemas["CycleOut"];
type Score = Schemas["ScoreOut"];
type Check = { result: string; reason: string };
type SubScore = { score: number | null; reason: string };

// 一頁捲到底的各個區塊（ADR-158），順序就是畫面上的順序。admin：只有管理員看得到
const SECTIONS = [
  { id: "fit", jump: "適合度", admin: true },
  { id: "time", jump: "申請時間" },
  { id: "money", jump: "補助" },
  { id: "eligibility", jump: "資格" },
  { id: "docs", jump: "文件" },
  { id: "changes", jump: "變更", admin: true },
  { id: "source", jump: "原文" },
];
// 以前是頁籤，網址是 ?tab=score；舊的通知與書籤還會用到，換成對應的區塊
const OLD_TABS: Record<string, string> = { apply: "time", eligibility: "eligibility", score: "fit", history: "changes" };

export default function ScholarshipDetail() {
  const auth = useAuth();
  const isAdmin = auth.isAdmin;
  const id = Number(useParams().id);
  const location = useLocation();
  const [params] = useSearchParams();
  const detail = useQuery({
    queryKey: ["scholarship", id, isAdmin],
    queryFn: async () =>
      unwrap(await api.GET("/api/scholarships/{scholarship_id}", { params: { path: { scholarship_id: id } } })),
    enabled: !auth.isLoading,
  });
  const queryClient = useQueryClient();
  const markedSeenIdRef = useRef<number | null>(null);
  const navigate = useNavigate();

  // 打開的是線索卡時，後端改給官網那張（id 不同，issue #127）：把網址換成官網那張的，「上一頁」不會回到線索卡
  const shownId = detail.data?.id;
  useEffect(() => {
    if (shownId !== undefined && shownId !== id) {
      void navigate(`/scholarships/${shownId}${location.hash}`, { replace: true, state: location.state });
    }
  }, [shownId, id, navigate, location.hash, location.state]);

  useEffect(() => {
    const scholarship = detail.data;
    if (!isAdmin || !scholarship?.has_unseen_changes || markedSeenIdRef.current === scholarship.id) {
      return;
    }
    const scholarshipId = scholarship.id;
    markedSeenIdRef.current = scholarshipId;
    void (async () => {
      try {
        unwrap(
          await api.POST("/api/scholarships/{scholarship_id}/seen", {
            params: { path: { scholarship_id: scholarshipId } },
          }),
        );
        void queryClient.invalidateQueries({ queryKey: ["scholarships"] });
      } catch {
        markedSeenIdRef.current = null;
      }
    })();
  }, [detail.data, isAdmin, queryClient]);

  // 網址有 #money（按了跳轉鈕）或舊的 ?tab=score 時，捲到那一區。
  // location.key 每次按連結都會變，所以同一顆按第二次也會捲
  const target = location.hash.slice(1) || OLD_TABS[params.get("tab") ?? ""];
  const loaded = detail.isSuccess;
  useEffect(() => {
    const section = loaded && target ? document.getElementById(target) : null;
    section?.scrollIntoView();
    section?.focus({ preventScroll: true });
  }, [loaded, target, location.key]);

  // 分頁標題用短名，沒有短名就用原名；還在讀或讀不到時先寫「獎學金」
  const pageTitle = <title>{siteTitle(detail.data ? (detail.data.short_name ?? detail.data.name) : "獎學金")}</title>;
  if (auth.isLoading || detail.isPending)
    return (
      <>
        {pageTitle}
        <PageSkeleton cards={2} />
      </>
    );
  if (detail.isError)
    return (
      <Alert variant="destructive">
        {pageTitle}
        <AlertTitle>讀不到這筆獎學金</AlertTitle>
        <AlertDescription>{detail.error.message}</AlertDescription>
      </Alert>
    );
  const d = detail.data;
  const title = d.short_name ?? d.name;
  return (
    <div className="space-y-6">
      {pageTitle}
      {/* 分享鈕放左邊：字換成「已複製」時往右變寬，按鈕不會移動 */}
      <div className="mb-4 flex items-center gap-4">
        <BackToList />
        <ShareButton id={d.id} name={title} />
      </div>
      <header className="space-y-3">
        <p className="font-mono text-[13px] font-semibold tracking-[0.12em] text-brand-text">台灣 → {destination(d.countries)}</p>
        <h1 className="font-heading text-[clamp(30px,5vw,44px)] leading-tight font-black wrap-anywhere">{title}</h1>
        {/* 短名是我們寫的，完整原名要列出來，才能拿去官網對照 */}
        {title !== d.name && <p className="wrap-anywhere">{d.name}</p>}
        {d.provider && <p className="text-muted-foreground">{d.provider}</p>}
        {/* empty:hidden：一個標籤都沒有時，不留一條空白 */}
        <div className="flex flex-wrap gap-2 empty:hidden">
          {isAdmin && d.has_unseen_changes && (
            <span className="flex items-center gap-1 text-sm font-bold text-highlight">
              <Bell className="size-4" aria-hidden="true" />
              有變更
            </span>
          )}
          <ScholarshipBadges item={d} />
          {/* ADR-105：原文寫明這次不提供 */}
          {d.offered === "no" && <Badge variant="destructive">這次不提供</Badge>}
        </div>
        {d.award_type && <p className="max-w-prose text-sm text-muted-foreground">{nameOf(AWARD_TYPE_NOTES, d.award_type)}</p>}
        {d.offered === "no" && d.offered_evidence && <p className="max-w-prose text-sm text-muted-foreground">「{d.offered_evidence}」</p>}
      </header>
      <Summary detail={d} isAdmin={isAdmin} />
      {/* 跳轉鈕：replace 讓「上一頁」仍然是列表，不會變成上一個錨點 */}
      <nav aria-label="本頁內容" className="flex flex-wrap gap-2">
        {SECTIONS.filter((section) => isAdmin || !section.admin).map((section) => (
          <Link
            key={section.id}
            to={{ hash: section.id }}
            replace
            state={location.state}
            className="flex h-11 items-center rounded-full border bg-card px-4 text-sm outline-none hover:border-brand-text focus-visible:ring-2 focus-visible:ring-ring"
          >
            {section.jump}
          </Link>
        ))}
      </nav>
      {/* 獎學金說明（docs/summary-plan.md）：每句中文附原文引用；只顯示通過核對的句子，一句都沒有就不顯示 */}
      {d.summary.length > 0 && (
        // E2 B（ADR-107）：原文寫明這次不提供時，說明與補助是過去的資訊
        <SectionCard id="about" title={d.offered === "no" ? "這是什麼獎學金（過去的資訊）" : "這是什麼獎學金"}>
          <ul className="divide-y">
            {d.summary.map((s, index) => (
              <li key={index} className="space-y-1 py-3 first:pt-0 last:pb-0">
                <p className="max-w-prose">{s.text}</p>
                <p className="max-w-prose text-xs text-muted-foreground">原文：「{s.evidence}」</p>
              </li>
            ))}
          </ul>
        </SectionCard>
      )}
      {isAdmin && (
        <SectionCard id="fit" title="你的適合度">
          <Fit detail={d} />
        </SectionCard>
      )}
      {/* 寬螢幕兩欄，放不下時自動疊成一欄（MASTER.md 第 6 節） */}
      <div className="flex flex-wrap items-start gap-6">
        <div className="min-w-0 flex-[999_1_520px] space-y-6">
          <SectionCard id="time" title="申請時間">
            {/* ADR-119：沒有還能申請的申請期時照實寫原因，不用假的日期繞過；自費生的申請期不算（issue #170） */}
            {d.cycles.every((c) => c.status === "closed" || c.funding === "self_funded") && (
              <p className="text-sm text-muted-foreground">
                {d.no_date_text ??
                  (d.cycles.length === 0 ? "官網這幾頁都沒寫截止日，請看官網" : "目前沒有開放中或即將開放的申請期")}
              </p>
            )}
            <CycleList cycles={d.cycles.filter((c) => c.status !== "closed")} />
            {/* B1 B（ADR-107）：下一屆還沒公布日期時，原文怎麼說 */}
            {d.next_cycle_note && !d.cycles.some((c) => c.status === "open" || c.status === "upcoming") && (
              <div className="space-y-1 text-sm">
                <p>下一屆：{d.next_cycle_note}</p>
              </div>
            )}
            {/* 已截止的收起來（docs/ui-review-2.md C1）：只在對照往年時間時有用，不該排在最前面 */}
            {d.cycles.some((c) => c.status === "closed") && (
              <Fold title={`過去的申請期（${d.cycles.filter((c) => c.status === "closed").length}）`}>
                <CycleList cycles={d.cycles.filter((c) => c.status === "closed")} />
              </Fold>
            )}
            {/* ADR-105：補件、繳費、只有入學的日期不算申請期，另外列出來；分類錯了也看得到 */}
            {d.other_dates.length > 0 && (
              <div className="space-y-3 border-t pt-4">
                <h3 className="text-sm font-bold">學校的其他日期（入學申請、繳費等），不是獎學金的截止日</h3>
                <ul className="divide-y">
                  {d.other_dates.map((o, index) => (
                    <li key={index} className="space-y-1 py-3 text-sm first:pt-0 last:pb-0">
                      <p className="font-medium">
                        {[o.closes ?? "官網沒寫完整日期", nameOf(OTHER_DATE_NAMES, o.kind), o.label].filter(Boolean).join("｜")}
                      </p>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </SectionCard>
          <SectionCard id="money" title={d.offered === "no" ? "補助內容（過去的資訊）" : "補助內容"}>
            <Fact label="包含"><span className="whitespace-pre-line">{d.coverage ?? "—"}</span></Fact>
            {d.amounts.length > 0 ? (
              // 11-07：原本是表格，手機上要左右捲動；改成一筆一塊，和申請期一樣
              <ul className="divide-y">
                {d.amounts.map((a, index) => (
                  <li key={index} className="space-y-1 py-3 text-sm first:pt-0 last:pb-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">
                        {`${nameOf(AMOUNT_PERIOD_NAMES, a.period)} ${amountText(a)}`.trim()}
                      </span>
                      <span>{nameOf(AMOUNT_KIND_NAMES, a.kind)}</span>
                    </div>
                    {/* 段 9：核對通過的不標；沒通過的寫一句話，原文直接展開 */}
                    {a.status && a.status !== "supported" && <Warning>{AMOUNT_MISMATCH}</Warning>}
                    {a.applies_to && <p className="text-muted-foreground">適用：{a.applies_to}</p>}
                    {a.status && a.status !== "supported" && a.evidence && <Quote text={a.evidence} />}
                  </li>
                ))}
              </ul>
            ) : (
              // 第 9 天改版前抽的資料還沒有金額清單，先顯示原本的文字
              <Fact label="金額">{d.amount ?? "—"}</Fact>
            )}
          </SectionCard>
          <SectionCard id="eligibility" title="資格">
            <div className="divide-y">
              <Fact label="國籍" check={d.nationality_check} quote={d.nationality_evidence}>
                <Nationality detail={d} />
              </Fact>
              <Fact label="可讀學位" check={d.degrees_check} quote={d.degrees_evidence}>
                {d.degrees.map((degree) => nameOf(DEGREE_LABELS, degree)).join("、") || "原文沒寫"}
              </Fact>
              <Fact label="語言"><span className="whitespace-pre-line">{d.language_requirements ?? "—"}</span></Fact>
              <Fact label="其他資格"><span className="whitespace-pre-line">{d.other_eligibility ?? "—"}</span></Fact>
              {(isAdmin || !unsureHowToApply(d)) && (
                <Fact label="申請方式" check={d.how_to_apply_check} quote={d.how_to_apply_evidence}>
                  {howToApply(d, true)}
                </Fact>
              )}
              <Fact label="留學國家">{d.countries.map((c) => c.name).join("、") || "—"}</Fact>
              <Fact label="領域">{d.fields.join("、") || "不限或沒寫"}</Fact>
            </div>
            {d.categories.length > 1 && (
              <div className="space-y-3 border-t pt-4">
                <h3 className="text-sm font-bold">名額類別</h3>
                {/* 11-08：原本是表格，改成一筆一塊，和申請期、補助、文件一樣（UI 計畫 B6） */}
                <ul className="divide-y">
                  {d.categories.map((c) => (
                    <li key={c.name} className="space-y-1 py-3 text-sm first:pt-0 last:pb-0">
                      <p className="font-medium">{c.name}</p>
                      <p className="text-muted-foreground">
                        {[`名額 ${c.quota ?? "原文沒寫"}`, c.degrees.map((x) => nameOf(DEGREE_LABELS, x)).join("、")]
                          .filter(Boolean)
                          .join("｜")}
                      </p>
                      {(c.degree_conditions || c.eligibility) && (
                        <p className="max-w-prose">{[c.degree_conditions, c.eligibility].filter(Boolean).join("；")}</p>
                      )}
                      {c.issues.length > 0 && <p className="text-destructive">待確認：{c.issues.map(issueName).join("、")}</p>}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </SectionCard>
        </div>
        <div className="min-w-0 flex-[1_1_300px] space-y-6">
          <SectionCard id="docs" title="要交的文件">
            {/* 11-07：原本是表格，改成一筆一塊，和申請期、補助一樣 */}
            {d.requirements.length === 0 && (
              <p className="text-sm text-muted-foreground">原文沒有列出要交的文件，請看官方網站。</p>
            )}
            <ul className="divide-y">
              {d.requirements.map((r, index) => (
                <li key={index} className="space-y-1 py-3 text-sm first:pt-0 last:pb-0">
                  <p className="font-medium">
                    {nameOf(DOC_NAMES, r.doc_type)}
                    {r.count && ` ×${r.count}`}
                    {r.required === false && <span className="font-normal text-muted-foreground">（選填）</span>}
                  </p>
                  {r.category && <p className="text-muted-foreground">只限：{r.category}</p>}
                  {r.details && <p className="max-w-prose">{r.details}</p>}
                </li>
              ))}
            </ul>
          </SectionCard>
          {isAdmin && (
            <SectionCard id="changes" title="變更紀錄">
              {d.changes.length === 0 ? (
                <p className="text-sm text-muted-foreground">沒有（只列截止日、國籍、學位的變更）</p>
              ) : (
                <ul className="divide-y text-sm">
                  {d.changes.map((c, index) => (
                    <li key={index} className="flex flex-wrap items-center gap-2 py-3 first:pt-0 last:pb-0">
                      <span>
                        {taipeiTime(c.changed_at)}：{c.text}
                      </span>
                      {c.unseen && <Badge variant="destructive">新</Badge>}
                    </li>
                  ))}
                </ul>
              )}
            </SectionCard>
          )}
        </div>
      </div>
      <SectionCard id="source" title="原文出處">
        {d.official_url ? (
          <p className="text-sm">
            以上內容整理自{" "}
            <a href={d.official_url} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center wrap-anywhere text-brand-text underline underline-offset-4">
              {shortUrl(d.official_url)}
            </a>
          </p>
        ) : (
          <p className="text-sm text-muted-foreground">沒有記下官方網址。</p>
        )}
        <p className="text-sm">
          <a
            href={feedbackFormUrl(`${window.location.origin}/scholarships/${d.id}`)}
            target="_blank"
            rel="noreferrer"
            className="inline-flex min-h-11 items-center text-brand-text underline underline-offset-4"
          >
            資料有錯？告訴我們
          </a>
        </p>
        <SourceQuotes detail={d} />
        {/* issue #127：同校（同網域組）或同學程（同網站）看得到的其他卡，每張可點；跟人走的卡沒有這區（決定 3） */}
        {d.siblings.length > 0 && (d.tie === "school" || d.tie === "programme") && (
          <div className="space-y-3 border-t pt-4">
            <h3 className="text-sm font-bold">{d.tie === "school" ? "同校的其他獎學金" : "同學程的其他獎學金"}</h3>
            <ul className="divide-y">
              {d.siblings.map((sibling) => (
                <li key={sibling.id} className="text-sm">
                  <Link
                    to={`/scholarships/${sibling.id}`}
                    className="flex min-h-11 items-center wrap-anywhere text-brand-text underline underline-offset-4"
                  >
                    {sibling.name}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}
      </SectionCard>
    </div>
  );
}

// 從列表點進來的用「上一頁」，篩選和捲動位置都保留；直接打開網址的才連到列表頁（UI 計畫 A4）
function BackToList() {
  const fromList = (useLocation().state as { fromList?: boolean } | null)?.fromList;
  const navigate = useNavigate();
  return (
    <Link
      to="/scholarships"
      onClick={(event) => {
        if (!fromList) return;
        event.preventDefault();
        navigate(-1);
      }}
      className="flex h-11 w-fit shrink-0 items-center text-sm font-bold hover:text-highlight"
    >
      ← 回列表
    </Link>
  );
}

// 摘要卡（ADR-158）：左邊是金額、截止、怎麼申請；右邊（登機證的票根）是下一步「前往官方網站」
function Summary({ detail, isAdmin }: { detail: Detail; isAdmin: boolean }) {
  const deadline = parseDeadline(detail.deadline_line);
  const funding = fundingText(detail);
  return (
    <section aria-label="重點" className="flex flex-col gap-5 rounded-2xl bg-card p-6 sm:flex-row sm:items-center sm:gap-6">
      <dl className="grid min-w-0 flex-1 gap-5 sm:grid-cols-3">
        <Highlight label="金額">
          {funding.main}
          {funding.tag && (
            <Badge variant="secondary" className="mt-1 flex">
              {funding.tag}
            </Badge>
          )}
        </Highlight>
        <Highlight label={deadline?.label ?? "申請截止"}>
          {deadline ? (
            <>
              <span className="font-mono tabular-nums">{deadline.date}</span>
              {deadline.left && <span className="block text-sm text-highlight">{deadline.left}</span>}
              {deadline.notes.map((note) => (
                <span key={note} className="block text-xs font-normal text-muted-foreground">
                  {note}
                </span>
              ))}
            </>
          ) : (
            (detail.deadline_line ?? detail.no_date_text ?? "官網沒寫")
          )}
        </Highlight>
        {(isAdmin || !unsureHowToApply(detail)) && <Highlight label="怎麼申請">{howToApply(detail)}</Highlight>}
      </dl>
      {(detail.official_url || detail.last_verified_at) && (
        <div className="flex shrink-0 flex-col gap-2 border-t-2 border-dashed pt-5 sm:max-w-56 sm:border-t-0 sm:border-l-2 sm:pt-0 sm:pl-6">
          {detail.official_url && (
            <>
              <a href={detail.official_url} target="_blank" rel="noreferrer" className={cn(buttonVariants({ size: "lg" }), "w-full sm:w-auto")}>
                前往官方網站
                <ExternalLink aria-hidden="true" />
              </a>
              {/* ADR-113：連到的是哪一頁（學程首頁或申請頁），點之前就看得出來 */}
              <p className="wrap-anywhere text-xs text-muted-foreground">{shortUrl(detail.official_url)}</p>
            </>
          )}
          {detail.last_verified_at && <p className="text-xs text-muted-foreground">上次核對 {taipeiDate(new Date(detail.last_verified_at))}</p>}
        </div>
      )}
    </section>
  );
}

function Highlight({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="space-y-1">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-[17px] leading-snug font-bold">{children}</dd>
    </div>
  );
}

// 評分結果用文字寫，顏色只是輔助（MASTER.md 第 2 節）
const RESULT_COLORS: Record<string, string> = { pass: "text-brand-text", unclear: "text-highlight", fail: "text-destructive" };

// 只完整顯示分數最高的類別（API 已依分數由高到低排），其他類別各一行
function Fit({ detail }: { detail: Detail }) {
  if (detail.scores.length === 0) return <p className="text-sm text-muted-foreground">還沒評分：先到「個人資料」填國籍與想讀的學位。</p>;
  const [best, ...others] = detail.scores;
  return (
    <>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="font-mono text-[44px] leading-none font-semibold text-brand-text tabular-nums">{Math.round(best.total)}</span>
        <span className="text-sm text-muted-foreground">滿分 100</span>
        {best.category !== detail.name && <span className="text-sm">{best.category}</span>}
        {best.cap !== null && <span className="text-sm text-muted-foreground">{capText(best)}</span>}
      </div>
      <ul className="divide-y border-t text-[15px]">
        {Object.entries(best.checks as Record<string, Check>).map(([name, check]) => (
          <FitItem key={name} result={nameOf(RESULT_NAMES, check.result)} color={RESULT_COLORS[check.result]}>
            {nameOf(CHECK_NAMES, name)}：{check.reason}
          </FitItem>
        ))}
        {Object.entries(best.sub_scores as Record<string, SubScore>).map(([name, sub]) => (
          <FitItem key={name} result={`${sub.score ?? "—"} / 10`}>
            {nameOf(SUB_SCORE_NAMES, name)}：{sub.reason}
          </FitItem>
        ))}
      </ul>
      {others.length > 0 && (
        <div className="space-y-2 border-t pt-4 text-sm">
          <h3 className="font-bold">其他類別</h3>
          <ul className="space-y-1">
            {others.map((other) => (
              <li key={other.category}>
                {Math.round(other.total)} 分｜{other.category}
                {flagsOf(other).length > 0 && `（${flagsOf(other).join("、")}）`}
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

function FitItem({ result, color, children }: { result: string; color?: string; children: ReactNode }) {
  return (
    <li className="flex items-baseline gap-3 py-3">
      <span className={cn("w-14 shrink-0 text-[13px] font-bold tabular-nums", color)}>{result}</span>
      <span className="min-w-0 max-w-prose">{children}</span>
    </li>
  );
}

// 分數上限（ADR-059）的原因：不符合最多 20 分、待確認最多 80 分（段 9：不寫「上限 80」這種內部機制）
function capText(score: Score): string {
  const checks = (list: string[]) => list.map((check) => nameOf(CHECK_NAMES, check)).join("、");
  if (score.failed.length > 0) return `因為${checks(score.failed)}不符合，分數最多算到 ${score.cap}`;
  if (score.unclear.length > 0) return `因為${checks(score.unclear)}還不確定，分數最多算到 ${score.cap}`;
  return `分數最多算到 ${score.cap}`;
}

function flagsOf(score: Score): string[] {
  return [
    ...score.unclear.map((check) => `${nameOf(CHECK_NAMES, check)}待確認`),
    ...score.failed.map((check) => `${nameOf(CHECK_NAMES, check)}不符合`),
  ];
}

function Fact({
  label,
  check,
  quote,
  children,
}: {
  label: string;
  check?: string | null;
  quote?: string | null;
  children: ReactNode;
}) {
  return (
    <div className="space-y-1 py-3 text-sm first:pt-0 last:pb-0">
      <p className="text-xs text-muted-foreground">{label}</p>
      <div className="max-w-prose text-[15px]">{children}</div>
      {/* 核對通過的不標；依目錄的寫小字；沒通過的寫一句話，原文直接放在下面（其餘的原文在「原文出處」） */}
      {check === "catalogue" ? (
        <p className="text-xs text-muted-foreground">{verificationNote(check)}</p>
      ) : (
        verificationNote(check) && <Warning>{verificationNote(check)}</Warning>
      )}
      {quote && needsReading(check) && <Quote text={quote} />}
    </div>
  );
}

// 申請期一期一塊：第一行是日期與狀態，第二行是適用對象與核對結果，下面是原文引用
// 一筆錢的數字：「1,400 EUR」「減免 50%」，兩個都有時「4,500 EUR（減免 50%）」（ADR-107 C1 B）
function amountText(a: { value: number | null; percent?: number | null; currency: string }): string {
  const percent = a.percent != null ? `減免 ${a.percent}%` : null;
  if (a.value == null) return percent ?? "";
  const number = `${a.value.toLocaleString("en-US")} ${a.currency}`;
  return percent ? `${number}（${percent}）` : number;
}

function CycleList({ cycles }: { cycles: Cycle[] }) {
  return (
    <ul className="divide-y">
      {cycles.map((c, index) => (
        <li key={index} className="space-y-1 py-3 text-sm first:pt-0 last:pb-0">
          {/* 例如「2026-10-20 → 2027-01-11（開放中）Grant application period」：狀態已經在括號裡 */}
          <p className="font-medium">{c.description}</p>
          <p className="text-muted-foreground">
            {[
              // 原文沒寫時區時，存的是 UTC+14 的當天結束，換成台灣時間的時刻（例如 17:59）是假的，不顯示（docs/ui-review-2.md C4）
              !c.timezone_assumed && `台灣時間 ${taipeiTime(c.closes_at)} 截止`,
              cycleScope(c),
              FUNDING_NAMES[c.funding] ?? c.funding,
            ]
              .filter(Boolean)
              .join("｜")}
          </p>
          {/* 預估的申請期，evidence 是推估的說明（例如「依 2022 年的日期推估」），不是原文引用 */}
          {!c.estimated && verificationNote(c.verification) && <Warning>{verificationNote(c.verification)}</Warning>}
          {c.estimated ? (
            c.evidence && <p className="text-muted-foreground">{c.evidence}</p>
          ) : (
            c.evidence && needsReading(c.verification) && <Quote text={c.evidence} />
          )}
        </li>
      ))}
    </ul>
  );
}

// 核對沒通過，要使用者自己讀原文（依歐盟目錄填的不算沒通過）
const needsReading = (check: string | null | undefined) => check !== "catalogue" && verificationNote(check) !== null;

// 「原文出處」要列的原文：核對沒通過的已經放在那一項旁邊，這裡列其餘的。
// 同一句話支持好幾項時合成一段，例如「已核對 · 可讀學位、申請方式」
function sourceQuotes(d: Detail) {
  const all = [
    ...d.cycles.filter((c) => !c.estimated).map((c) => ({ name: "申請時間", text: c.evidence, check: c.verification })),
    { name: "下一屆", text: d.next_cycle_evidence, check: null },
    ...d.other_dates.map((o) => ({ name: `其他日期：${nameOf(OTHER_DATE_NAMES, o.kind)}`, text: o.evidence, check: null })),
    ...d.amounts.map((a) => ({ name: `金額：${nameOf(AMOUNT_KIND_NAMES, a.kind)}`, text: a.evidence, check: a.status })),
    { name: "國籍", text: d.nationality_evidence, check: d.nationality_check },
    { name: "可讀學位", text: d.degrees_evidence, check: d.degrees_check },
    { name: "申請方式", text: d.how_to_apply_evidence, check: d.how_to_apply_check },
    // 約三成的文件說明和原文一字不差，上面已經看得到，不重複列
    ...d.requirements
      .filter((r) => r.evidence?.trim() !== r.details?.trim())
      .map((r) => ({ name: `文件：${nameOf(DOC_NAMES, r.doc_type)}`, text: r.evidence, check: null })),
  ];
  const byText = new Map<string, { names: Set<string>; verified: boolean }>();
  for (const { name, text, check } of all) {
    if (!text || needsReading(check)) continue;
    const quote = byText.get(text) ?? { names: new Set(), verified: true };
    quote.names.add(name);
    quote.verified &&= check === "supported";
    byText.set(text, quote);
  }
  return [...byText].map(([text, { names, verified }]) => ({ text, label: `${verified ? "已核對 · " : ""}${[...names].join("、")}` }));
}

function SourceQuotes({ detail }: { detail: Detail }) {
  const [first, ...rest] = sourceQuotes(detail);
  if (!first) return null;
  return (
    <>
      <Quote {...first} />
      {rest.length > 0 && (
        <Fold title={`其他 ${rest.length} 段原文`}>
          <div className="space-y-3">
            {rest.map((quote) => (
              <Quote key={quote.text} {...quote} />
            ))}
          </div>
        </Fold>
      )}
    </>
  );
}

// AI 有答申請方式、但和原文對不上（被改成 unclear）；這一列只給工作台看（issue #120）
function unsureHowToApply(detail: Detail): boolean {
  return detail.how_to_apply === "unclear" && verificationNote(detail.how_to_apply_check) !== null;
}

// 申請方式：AI 有答、但和原文對不上（被改成 unclear）時，不是「官網沒寫」，要你看原文
function howToApply(detail: Detail, inEligibility = false): string {
  if (unsureHowToApply(detail))
    return inEligibility ? "AI 讀不出確定的申請方式" : "AI 讀不出確定的申請方式，請看下面「資格」的原文";
  return nameOf(HOW_TO_APPLY_NAMES, detail.how_to_apply);
}


// 核對沒通過、要你看原文的一句話
function Warning({ children }: { children: ReactNode }) {
  return (
    <p className="flex items-start gap-1 text-xs font-bold text-highlight">
      <TriangleAlert className="mt-px size-3.5 shrink-0" aria-hidden="true" />
      {children}
    </p>
  );
}

// 申請期適用的國籍：不用自己數「列出的國家以外（27 國）」是哪些國家
function cycleScope(c: Cycle): string {
  const count = c.nationalities.length;
  if (c.nationality_scope === "excluded" && count > 0) return `除了 ${count} 個國家，其他國籍都可以`;
  if (c.nationality_scope === "listed" && count > 0) return `只限 ${count} 個國家`;
  return nameOf(SCOPE_NAMES, c.nationality_scope);
}

// 獎學金的國籍：寫成群組時先寫群組名稱（例如「除了歐盟、歐洲經濟區」），國家清單點開才看（段 9）
function Nationality({ detail }: { detail: Detail }) {
  const names = detail.nationalities.map((c) => c.name);
  const groups = detail.nationality_groups.join("、");
  const scope = detail.nationality_scope;
  let text = nameOf(SCOPE_NAMES, scope);
  if (scope === "excluded" && groups) text = `除了${groups}，其他國籍都可以`;
  if (scope === "listed" && groups) text = `只限${groups}`;
  const list = names.join("、");
  return (
    <>
      {text}
      {detail.nationality_conditions && `（${detail.nationality_conditions}）`}
      {names.length > 0 &&
        (names.length <= 5 && !groups ? (
          `：${list}`
        ) : (
          <Fold title={`看 ${names.length} 個國家`}>
            <p>{list}</p>
          </Fold>
        ))}
    </>
  );
}
