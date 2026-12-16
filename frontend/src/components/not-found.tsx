import { Link } from "react-router";

import { buttonVariants } from "@/components/ui/button";

// 找不到頁面：打錯網址，或沒登入的人開了工作台的網址，都顯示這個畫面。
// 兩種情況故意長得一樣，訪客看不出哪些網址是工作台的（docs/ui-redesign-plan.md 待決定 2）。
export function NotFound() {
  return (
    <div className="mx-auto max-w-md space-y-4 py-16 text-center">
      <h1 className="font-heading text-3xl font-black">找不到這個頁面</h1>
      <p className="text-muted-foreground">網址可能打錯了，或這個頁面已經移走。</p>
      {/* 這一頁唯一能做的事，所以用主要按鈕 */}
      <Link to="/scholarships" className={buttonVariants()}>
        回獎學金列表
      </Link>
    </div>
  );
}
