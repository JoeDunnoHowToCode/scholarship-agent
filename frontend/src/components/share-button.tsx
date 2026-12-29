import { Check, Link2 } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";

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

// 複製這一筆獎學金的網址，卡片與詳細頁共用。按下後旁邊顯示「已複製」約 1.8 秒
export function ShareButton({ id, name }: { id: number; name: string }) {
  const [message, setMessage] = useState("");

  // 一段時間後清掉提示；元件消失時也取消計時
  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => setMessage(""), 1800);
    return () => clearTimeout(timer);
  }, [message]);

  async function copy(button: HTMLElement) {
    const url = `${window.location.origin}/scholarships/${id}`;
    try {
      // 網址不是 https 時沒有 navigator.clipboard；有的瀏覽器會拒絕。兩種都會丟錯誤
      await navigator.clipboard.writeText(url);
    } catch {
      if (!copyOldWay(url, button)) return setMessage("複製失敗，請從網址列複製");
    }
    setMessage("已複製");
  }

  return (
    <div className="flex min-w-0 items-center gap-1">
      <Button
        variant="ghost"
        size="icon"
        className="size-11 text-muted-foreground"
        aria-label={`複製連結：${name}`}
        onClick={(event) => {
          event.stopPropagation(); // 卡片整張可點，按複製不要換頁
          void copy(event.currentTarget);
        }}
      >
        {message === "已複製" ? <Check aria-hidden="true" /> : <Link2 aria-hidden="true" />}
      </Button>
      {/* role="status"：內容改變時，螢幕閱讀器會唸出來 */}
      <span role="status" className="min-w-0 text-xs">
        {message}
      </span>
    </div>
  );
}
