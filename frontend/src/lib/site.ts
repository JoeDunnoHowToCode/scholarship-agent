// 站名、英文副標與分頁標題的唯一來源（docs/rebrand-plan.md 段 A）。
// frontend/index.html 是靜態檔不能 import，修改首頁標題時要同步更新那裡。
export const SITE_NAME = "沒錢也要飛";
export const SITE_SUBTITLE = "FIND SCHOLARSHIP";
export const HOME_TITLE = `${SITE_NAME}｜Find Scholarship 留學獎學金整理`;

// 分頁標題：首頁顯示完整標題，其他頁面顯示「<頁面名稱> · 沒錢也要飛」
export function siteTitle(name?: string): string {
  return name ? `${name} · ${SITE_NAME}` : HOME_TITLE;
}
