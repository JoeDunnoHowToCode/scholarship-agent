import type { Schemas } from "@/api/client";
import { Badge } from "@/components/ui/badge";
import { AWARD_TYPE_NAMES, DEGREE_LABELS, nameOf } from "@/lib/labels";

// 這筆獎學金可以用在哪裡（API 的 tie）；unclear 和還沒判斷的不在這裡，就不顯示
const TIE_LABELS: Record<string, string> = { portable: "可帶去多所學校", school: "限該校", programme: "限該學程" };
// 膠囊單獨出現，只寫「其他」看不懂是什麼；這個代號是指不是學士、碩士、博士的課程
const DEGREE_BADGES: Record<string, string> = { ...DEGREE_LABELS, other: "其他課程" };
// 段 9：「資料過舊」看不出多舊；ADR-058 的判斷是最近一次截止日超過兩年
const STALE = "最近一次截止日在兩年前，官網可能沒更新";

type Item = Pick<Schemas["ScholarshipRow"], "degrees" | "tie" | "award_type" | "stale" | "status">;

// 卡片與詳細頁共用的膠囊標籤：學位、適用範圍、獎學金類型、資料過舊、已封存
export function ScholarshipBadges({ item }: { item: Item }) {
  const tie = item.tie && TIE_LABELS[item.tie];
  return (
    <>
      {item.degrees.map((degree) => (
        <Badge key={degree} variant="secondary">
          {nameOf(DEGREE_BADGES, degree)}
        </Badge>
      ))}
      {tie && <Badge variant="secondary">{tie}</Badge>}
      {item.award_type && <Badge variant="secondary">{nameOf(AWARD_TYPE_NAMES, item.award_type)}</Badge>}
      {item.stale && <Badge variant="destructive">{STALE}</Badge>}
      {item.status === "archived" && <Badge variant="secondary">已封存</Badge>}
    </>
  );
}
