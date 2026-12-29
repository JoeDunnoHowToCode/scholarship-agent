// 站名、英文副標與分頁標題的唯一來源（docs/rebrand-plan.md 段 A）。
// frontend/index.html 是靜態檔不能 import，修改首頁標題時要同步更新那裡。
export const SITE_NAME = "沒錢也要飛";
export const SITE_SUBTITLE = "FIND SCHOLARSHIP";
export const HOME_TITLE = `${SITE_NAME}｜Find Scholarship 留學獎學金整理`;

// 分頁標題：首頁顯示完整標題，其他頁面顯示「<頁面名稱> · 沒錢也要飛」
export function siteTitle(name?: string): string {
  return name ? `${name} · ${SITE_NAME}` : HOME_TITLE;
}

// 回報資料錯誤的 Google 表單（issue #195）：表單網址與預填欄位代號集中放這裡
export const FEEDBACK_FORM_URL = "https://docs.google.com/forms/d/e/1FAIpQLScIXWtbXJM3vU4tGrnjXy_VuSUc4v5pd01CT_T5OoJiTUEI_Q/viewform";
export const FEEDBACK_URL_ENTRY = "entry.686545283";

// 產生回報表單連結：給了頁面網址時用 Google 表單預填格式帶入；沒給就直接連到空白表單
export function feedbackFormUrl(pageUrl?: string): string {
  if (!pageUrl) return FEEDBACK_FORM_URL;
  const url = new URL(FEEDBACK_FORM_URL);
  url.searchParams.set("usp", "pp_url");
  url.searchParams.set(FEEDBACK_URL_ENTRY, pageUrl);
  return url.toString();
}
