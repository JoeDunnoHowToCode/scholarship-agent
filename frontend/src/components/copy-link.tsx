import { Check, Link2 } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";

// 複製這一筆獎學金的網址，卡片與詳細頁共用。按下後旁邊顯示「已複製」約 1.8 秒
export function CopyLink({ id, name }: { id: number; name: string }) {
  const [message, setMessage] = useState("");

  // 一段時間後清掉提示；元件消失時也取消計時
  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => setMessage(""), 1800);
    return () => clearTimeout(timer);
  }, [message]);

  async function copy() {
    await navigator.clipboard.writeText(`${window.location.origin}/scholarships/${id}`);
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
          void copy();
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
