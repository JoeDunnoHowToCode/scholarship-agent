import { Check, Share2 } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

// 舊的複製方法：把文字放進看不見的輸入框、選取、複製，再把焦點還給按下的按鈕。回傳有沒有成功
function copyOldWay(text: string, button: HTMLElement): boolean {
  const field = document.createElement("textarea");
  field.value = text;
  field.className = "fixed top-0 opacity-0"; // 固定在畫面上，選取時頁面才不會捲走
  document.body.append(field);
  field.focus();
  field.select();
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    field.remove();
    button.focus();
  }
}

const COPIED = "已複製連結";

// 分享這一筆獎學金，卡片與詳細頁共用。先開手機或電腦內建的分享選單（LINE、訊息等）；
// 瀏覽器不支援時改成複製網址，按鈕上的字換成「已複製」約 1.8 秒。className 調整按鈕與提示的排列方向
export function ShareButton({ id, name, className }: { id: number; name: string; className?: string }) {
  const [message, setMessage] = useState("");

  // 一段時間後清掉提示；元件消失時也取消計時
  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => setMessage(""), 1800);
    return () => clearTimeout(timer);
  }, [message]);

  async function share(button: HTMLElement) {
    const url = `${window.location.origin}/scholarships/${id}`;
    if (navigator.share) {
      try {
        return await navigator.share({ title: name, url });
      } catch (error) {
        // AbortError：使用者自己關掉選單，不用做事；其他錯誤代表選單打不開，往下改成複製
        if (error instanceof DOMException && error.name === "AbortError") return;
      }
    }
    try {
      // 網址不是 https 時沒有 navigator.clipboard；有的瀏覽器會拒絕。兩種都會丟錯誤
      await navigator.clipboard.writeText(url);
    } catch {
      if (!copyOldWay(url, button)) return setMessage("複製失敗，請到詳細頁的網址列複製");
    }
    setMessage(COPIED);
  }

  const copied = message === COPIED;
  return (
    <div className={cn("flex min-w-0 flex-wrap items-center gap-2", className)}>
      <Button
        variant="outline"
        aria-label={`分享：${name}`}
        onClick={(event) => {
          event.stopPropagation(); // 卡片整張可點，按分享不要換頁
          void share(event.currentTarget);
        }}
      >
        {copied ? <Check aria-hidden="true" /> : <Share2 aria-hidden="true" />}
        {copied ? "已複製" : "分享"}
      </Button>
      {/* role="status"：內容改變時，螢幕閱讀器會唸出來。成功時按鈕上已經有字，這裡就只給螢幕閱讀器 */}
      <span role="status" className={copied ? "sr-only" : "min-w-0 text-xs"}>
        {message}
      </span>
    </div>
  );
}
