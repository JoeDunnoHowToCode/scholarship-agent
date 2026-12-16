import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { fakeBackend, openApp, owner } from "@/test/app";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const answer: Schemas["AskOut"] = {
  route: "document",
  notes: [],
  answer: "要交履歷與成績單。[1]",
  citations: [{ id: "1", where: "https://www.example.org/apply §Documents" }],
  invalid: [],
  listed: [],
  candidates: [],
};

test("送出問題後顯示回答與來源連結", async () => {
  fakeBackend({ "/api/auth/me": owner, "/api/ask": answer });
  await openApp("/ask");
  await userEvent.type(await screen.findByLabelText("想問什麼？"), "要交哪些文件？");
  await userEvent.click(screen.getByRole("button", { name: "送出" }));

  const result = within(await screen.findByRole("region", { name: "回答" }));
  expect(result.getByText("要交履歷與成績單。[1]")).toBeTruthy();
  expect(result.getByRole("link", { name: "example.org/apply" }).getAttribute("href")).toBe("https://www.example.org/apply");
});

test("點範例問題只填入輸入框，不會自動送出", async () => {
  const calls = fakeBackend({ "/api/auth/me": owner, "/api/ask": answer });
  await openApp("/ask");
  const input = (await screen.findByLabelText("想問什麼？")) as HTMLTextAreaElement;
  await userEvent.click(screen.getByRole("button", { name: "DEAI 要交哪些文件？" }));
  expect(input.value).toBe("DEAI 要交哪些文件？");
  expect(calls).not.toContain("/api/ask");
});

test("沒有回答時說明原因，問題還留在輸入框裡", async () => {
  fakeBackend({ "/api/auth/me": owner });
  await openApp("/ask");
  const input = (await screen.findByLabelText("想問什麼？")) as HTMLTextAreaElement;
  await userEvent.type(input, "要交哪些文件？");
  await userEvent.click(screen.getByRole("button", { name: "送出" }));
  expect(within(await screen.findByRole("alert")).getByText("這一題沒有回答")).toBeTruthy();
  expect(input.value).toBe("要交哪些文件？");
});
