import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router";

import { api, unwrap } from "@/api/client";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { CYCLE_STATUS_NAMES, nameOf, shortUrl, taipeiTime } from "@/lib/labels";

const ROUTE_NAMES: Record<string, string> = {
  lookup: "查某一筆獎學金",
  filter: "依條件列出",
  semantic: "搜尋原文",
  document: "讀整份文件",
};

// 範例問題（UI 計畫 D1）：點了直接填入問答框，不會自動送出（每題要花一點 AI 費用）
const EXAMPLES = ["DEAI 要交哪些文件？", "有哪些現在開放申請、台灣人可以申請的碩士獎學金？", "Erasmus Mundus 獎學金每月補助多少？"];

export default function Ask() {
  const [question, setQuestion] = useState("");
  const ask = useMutation({
    mutationFn: async (text: string) => unwrap(await api.POST("/api/ask", { body: { question: text } })),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (question.trim() && !ask.isPending) ask.mutate(question.trim()); // 快捷鍵在回答中也按得到，避免重複送出
  };
  const result = ask.data;
  return (
    <div className="space-y-6">
      <h1 className="font-heading text-[clamp(30px,5vw,44px)] leading-tight font-black">問答</h1>
      <form onSubmit={submit} className="space-y-4 rounded-2xl bg-card p-6">
        <div className="space-y-2">
          <label htmlFor="question" className="block font-heading text-[22px] leading-snug font-black">
            想問什麼？
          </label>
          <p id="question-help" className="text-sm text-muted-foreground">
            只根據收集到的官網資料回答，並附上出處。問題會送到 Google 的 AI，每題約 NT$0–0.3。
          </p>
        </div>
        <Textarea
          id="question"
          aria-describedby="question-help"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          maxLength={500}
          className="min-h-28 rounded-2xl px-4 py-3 md:text-base"
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) submit(event);
          }}
        />
        <div className="flex flex-wrap gap-2" role="group" aria-label="範例問題">
          {EXAMPLES.map((example) => (
            <button
              key={example}
              type="button"
              onClick={() => setQuestion(example)}
              className="min-h-11 cursor-pointer rounded-3xl border bg-card px-4 py-2 text-left text-sm outline-none hover:border-brand-text focus-visible:ring-2 focus-visible:ring-ring"
            >
              {example}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <Button type="submit" disabled={ask.isPending || !question.trim()}>
            {ask.isPending ? "AI 回答中…" : "送出"}
          </Button>
          <span className="hidden text-sm text-muted-foreground sm:inline">也可以按 ⌘ / Ctrl + Enter</span>
        </div>
      </form>
      {ask.isError && (
        <Alert variant="destructive">
          <AlertTitle>這一題沒有回答</AlertTitle>
          <AlertDescription>{ask.error.message}</AlertDescription>
        </Alert>
      )}
      {result && (
        <section aria-labelledby="answer-title" className="space-y-4 rounded-2xl bg-card p-6">
          <div className="space-y-1">
            <h2 id="answer-title" className="font-heading text-[22px] leading-snug font-black">
              回答
            </h2>
            <p className="text-sm text-muted-foreground">怎麼找答案：{nameOf(ROUTE_NAMES, result.route)}</p>
          </div>
          {result.notes.map((note) => (
            <p key={note} className="text-sm text-muted-foreground">
              {note}
            </p>
          ))}
          {result.answer && <p className="leading-relaxed whitespace-pre-wrap wrap-anywhere">{result.answer}</p>}
          {result.invalid.length > 0 && (
            <p className="text-sm text-destructive">答案引用了不存在的編號，已略過：{result.invalid.join("、")}</p>
          )}
          {result.listed.length > 0 && (
            <ul className="divide-y">
              {result.listed.map((item, index) => (
                <li key={index} className="space-y-1 py-3">
                  <Link to={`/scholarships/${item.id}`} className={linkClass}>
                    {item.name}
                  </Link>
                  <p className="text-sm text-muted-foreground">
                    截止 <span className="font-mono">{taipeiTime(item.closes_at)}</span>（{nameOf(CYCLE_STATUS_NAMES, item.status)}）
                    {item.nationality_unclear && "（國籍待確認）"}
                    {item.deadline_unverified && "（截止日待確認）"}
                    {item.label && `｜${item.label}`}
                  </p>
                </li>
              ))}
            </ul>
          )}
          {result.candidates.length > 0 && (
            <div>
              <h3 className="text-sm font-bold">最像的獎學金</h3>
              <ul>
                {result.candidates.map((c) => (
                  <li key={c.id}>
                    <Link to={`/scholarships/${c.id}`} className={linkClass}>
                      {c.name}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {result.citations.length > 0 && (
            <div className="border-t pt-4">
              <h3 className="text-sm font-bold">出處</h3>
              <ul>
                {result.citations.map((c) => (
                  <li key={c.id} className="flex items-center gap-2 text-sm text-muted-foreground">
                    <span className="font-mono">[{c.id}]</span>
                    <span className="min-w-0 wrap-anywhere">
                      <Where where={c.where} />
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}
    </div>
  );
}

// 44px 高，手指好按
const linkClass = "inline-flex min-h-11 items-center font-bold text-brand-text wrap-anywhere hover:underline";

// 出處是「網址」或「網址 §段落標題」：網址做成連結
function Where({ where }: { where: string }) {
  const [url, ...rest] = where.split(" §");
  if (!url.startsWith("http")) return <>{where}</>;
  return (
    <>
      <a href={url} target="_blank" rel="noreferrer" className={linkClass}>
        {shortUrl(url)}
      </a>
      {rest.length > 0 && ` §${rest.join(" §")}`}
    </>
  );
}
