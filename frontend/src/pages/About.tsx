import type { ReactNode } from "react";
import { Link } from "react-router";

import { feedbackFormUrl } from "@/lib/site";

// 一段說明：標題加內文
function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-3 border-t-2 border-dashed pt-8">
      <h2 className="font-heading text-[26px] leading-snug font-black">{title}</h2>
      {children}
    </section>
  );
}

// 關於頁（ADR-157）：文字由使用者審過。這裡寫的做法改變時（例如多久看一次官網、核對哪些欄位），這頁也要跟著改：
// 多久看一次見 backend/app/features/pipeline/due.py，核對的三關見 backend/app/features/scholarships/verify.py
export default function About() {
  return (
    <article className="max-w-[680px] space-y-8 text-[17px] leading-relaxed">
      <h1 className="font-heading text-[clamp(30px,5vw,44px)] leading-tight font-black">關於這個網站</h1>
      <Part title="這個網站是什麼">
        <p>這裡整理歐洲的留學獎學金，讓你在同一個地方看到截止日、金額、申請條件和要交的文件。</p>
        <p>這不是主辦單位的網站，也不能在這裡申請。要申請時，請到每一筆附上的官方網站。</p>
      </Part>
      <Part title="資料從哪裡來">
        <p>資料來自主辦單位自己的公開網頁，例如政府、基金會和大學。Erasmus Mundus 的學程另外參考歐盟的官方目錄。</p>
        <p>還能申請的獎學金，大約每週回官網看一次。網頁有變時，AI 會重新讀過，再整理成固定的欄位。</p>
      </Part>
      <Part title="怎麼核對">
        <p>AI 有時會讀錯，所以截止日、國籍和學位要再過三關：</p>
        <ol className="list-decimal space-y-2 pl-6 marker:font-mono marker:font-semibold marker:text-highlight">
          <li>程式檢查有沒有明顯的錯，例如截止日比開放日還早。</li>
          <li>程式確認 AI 引用的句子，真的出現在官網的原文裡。</li>
          <li>再請 AI 判斷，那句話是不是真的支持這個答案。</li>
        </ol>
        <p>沒通過的不會藏起來，旁邊會寫出哪裡要再看原文。官網沒提到國籍限制時，會直接寫「官網沒寫」，不會猜你可以申請。</p>
        <p>
          資料還是可能有錯或過時。申請前，請以官方網站為準。發現哪裡不對，可以用
          <a
            href={feedbackFormUrl()}
            target="_blank"
            rel="noreferrer"
            className="inline-flex min-h-11 items-center -my-2 text-highlight underline underline-offset-4"
          >
            這份表單
          </a>
          告訴我們。
        </p>
      </Part>
      <Link to="/scholarships" className="inline-flex h-11 items-center font-bold text-highlight underline-offset-4 hover:underline">
        看所有獎學金 →
      </Link>
    </article>
  );
}
