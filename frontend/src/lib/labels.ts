// 代號換成中文；後端的代號見 backend/app/features/scholarships/schemas.py 與 matching/score.py

export const DEGREE_NAMES: Record<string, string> = { bachelor: "學士", master: "碩士", phd: "博士" };
// 顯示用：獎學金的學位多一種「其他」（不是學士、碩士、博士的課程，ADR-107 F1 B）；個人資料與篩選照舊只用上面三種
export const DEGREE_LABELS: Record<string, string> = { ...DEGREE_NAMES, other: "其他" };

export const CHECK_NAMES: Record<string, string> = { nationality: "國籍", degree: "學位", time: "時間" };
export const RESULT_NAMES: Record<string, string> = { pass: "符合", unclear: "待確認", fail: "不符合" };
export const SUB_SCORE_NAMES: Record<string, string> = { field: "領域契合", country: "想去的國家" };

export const SCOPE_NAMES: Record<string, string> = {
  all: "不限國籍",
  listed: "只限下列國家",
  excluded: "除了下列國家，其他國籍都可以",
  unclear: "官網沒寫",
};

// 申請方式（ADR-119，取代「要先錄取」）：寫「你要怎麼做」
export const HOW_TO_APPLY_NAMES: Record<string, string> = {
  separate: "另外申請獎學金，不用先錄取",
  after_offer: "先拿到入學許可，再另外申請獎學金",
  with_admission: "和入學申請一起申請；申請表裡可能要勾選獎學金或多附文件，送出前先看官網",
  automatic: "不用申請，符合條件就自動給",
  after_enrolment: "入學後才申請（例如依第一年成績）",
  unclear: "官網沒寫怎麼申請",
};

// 不是申請入學時能爭取的獎學金（API 的 award_type，issue #164）；一般獎學金沒有這個值，不顯示標籤
export const AWARD_TYPE_NAMES: Record<string, string> = { after_enrolment: "入學後才能申請", discount: "學費折扣" };
export const AWARD_TYPE_NOTES: Record<string, string> = {
  after_enrolment: "這筆要先入學成為在校生才能申請，申請入學時還拿不到",
  discount: "這是學費折扣（例如提早繳費、校友或推薦），不是另外審核的獎學金",
};

export const CYCLE_STATUS_NAMES: Record<string, string> = {
  open: "開放中",
  upcoming: "即將開放",
  closed: "已截止",
  estimated: "預估",
};

// 不是申請獎學金的日期（ADR-105）
export const OTHER_DATE_NAMES: Record<string, string> = {
  admission_only: "入學申請",
  document: "補件與文件",
  payment: "繳費",
  other: "其他",
};

// 申請期給誰（段 9）：「不限」是正常狀態，不顯示
export const FUNDING_NAMES: Record<string, string> = { scholarship: "給申請獎學金的人", self_funded: "給自費生", any: "" };

// 核對結果（ADR-008、045、053）換成「這代表什麼、你要做什麼」（段 9）；
// 核對通過（supported）與沒有值（empty）是正常狀態，不顯示
export const MISMATCH = "AI 讀的結果和官網原文對不上，請看下面的原文";
export const VERIFICATION_NAMES: Record<string, string> = {
  catalogue: "依歐盟 Erasmus Mundus 目錄",
  no_evidence: "這一項沒有附上官網原文，請到官網確認",
  quote_not_found: "附上的原文和官網寫法不同，請到官網確認",
  not_supported: "附上的原文不足以確認這一項，請看下面的原文",
  year_not_in_quote: "原文沒寫年份，請到官網確認",
  conflict: "官網不同段落的說法不一樣，請看原文",
  degree_not_in_quote: "官網原文沒寫到這個學位，可能不能讀",
  incomplete: "官網沒寫完整日期",
  closes_before_opens: "截止日比開放日早，請看官網確認",
};

// 要不要顯示核對結果：通過、沒有值、年份是推算的（另外寫成一句）都不顯示
export function verificationNote(check: string | null | undefined): string | null {
  if (!check || ["supported", "empty", "year_inferred", "opens_year_inferred"].includes(check)) return null;
  return VERIFICATION_NAMES[check] ?? MISMATCH;
}

export const DOC_NAMES: Record<string, string> = {
  cv: "履歷",
  motivation_letter: "動機信",
  recommendation_letter: "推薦信",
  transcript: "成績單",
  degree_certificate: "學位證書",
  language_test: "語言檢定",
  passport: "護照",
  research_proposal: "研究計畫",
  portfolio: "作品集",
  admission_letter: "入學許可",
  financial_proof: "財力證明",
  application_form: "申請表",
  other: "其他",
};

// 金額（ADR-070）
export const AMOUNT_KIND_NAMES: Record<string, string> = {
  living_allowance: "生活津貼",
  tuition_coverage: "學費補助",
  travel: "旅費",
  other: "其他",
};
export const AMOUNT_PERIOD_NAMES: Record<string, string> = {
  month: "每月",
  year: "每年",
  total: "總額",
  once: "一次",
  first_year: "第一年", // 只有第一年才有的減免或折扣（ADR-107 C4 C）
  unclear: "",
};
// 金額的核對沒通過時只有一句話（段 9）；通過的不顯示
export const AMOUNT_MISMATCH = "AI 讀的金額和官網原文對不上，請看原文";

export const EVENT_KIND_NAMES: Record<string, string> = {
  new_scholarship: "新獎學金",
  new_cycle: "新年度公布",
  cycle_opened: "已開放",
  deadline: "截止提醒",
  change: "資料變更",
  system: "系統",
};
export const EVENT_STATUS_NAMES: Record<string, string> = { pending: "待送", sent: "已送", failed: "失敗" };

// 類別的程式檢查發現的問題（ADR-045），例如 degree_not_in_quote:bachelor
const ISSUE_NAMES: Record<string, string> = {
  name_not_in_source: "官網原文找不到這個類別名稱",
  name_too_long: "類別名稱太長，可能把資格說明當成了名稱，請看原文",
  quota_not_in_source: "官網沒寫這個名額數字",
};

export function issueName(issue: string): string {
  const [code, detail] = issue.split(":");
  if (code === "degree_not_in_quote" && detail) return `官網原文沒寫到「${nameOf(DEGREE_LABELS, detail)}」，可能不能讀`;
  return nameOf(ISSUE_NAMES, code);
}

// 代號換成中文；沒有對應的照原樣顯示，空值顯示「—」
export function nameOf(names: Record<string, string>, code: string | null | undefined): string {
  return code ? (names[code] ?? code) : "—";
}

const TAIPEI = new Intl.DateTimeFormat("zh-TW", {
  timeZone: "Asia/Taipei",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

// API 的時間都是 UTC；畫面上換成台灣時間。「台灣時間」寫在頁尾一次，不在每個時間後面重複（docs/ui-review-2.md A4）
export function taipeiTime(iso: string | null | undefined): string {
  return iso ? TAIPEI.format(new Date(iso)) : "—";
}

// 第 10 天段 6：發掘 agent 的任務與結果、來源狀態
export const AGENT_TASK_NAMES: Record<string, string> = {
  universities: "逐校找",
  search: "搜尋補漏",
  new_url: "找新網址",
  smoke: "測試",
};
export const AGENT_RESULT_NAMES: Record<string, string> = {
  done: "完成",
  step_limit: "步數到上限",
  cost_limit: "費用到上限",
  stopped: "停止",
  error: "出錯",
};
// 每月 AI 費用依功能分（llm_calls.feature，紀錄頁）
export const FEATURE_NAMES: Record<string, string> = {
  extract: "抽取",
  outline: "長文件大綱",
  section: "長文件分段抽取",
  verify: "核對",
  table: "表格說明",
  links: "找子頁",
  topics: "段落主題",
  score: "評分",
  route: "問答分類",
  answer: "問答回答",
  dedup: "重複比對",
  summary: "說明",
  "summary-check": "說明核對",
  amounts: "金額補抽",
  transcribe: "PDF 轉錄",
  "agent-university": "逐校找網站",
  "agent-search": "搜尋補漏",
  "agent-new-url": "找新網址",
  "agent-smoke": "測試",
};
export const SOURCE_STATUS_NAMES: Record<string, string> = { candidate: "候選", approved: "已加入", rejected: "已排除" };

// 網址的簡短寫法：網站＋路徑，不要 https:// 與 www.，例如 multicom-em.eu/how-to-apply（ADR-113）
export function shortUrl(url: string): string {
  try {
    const parsed = new URL(url);
    return (parsed.hostname.replace(/^www\./, "") + parsed.pathname).replace(/\/$/, "");
  } catch {
    return url; // 不是合法網址就照原樣
  }
}
