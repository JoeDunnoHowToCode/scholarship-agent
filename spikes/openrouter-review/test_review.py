"""用假回應測 review.py，不連網路。執行：python3 -m unittest -v（在這個資料夾）"""

import json
import tempfile
import unittest
from pathlib import Path

import review as r

COMMIT = r.CASES["114"]["commit"]
FREE = r.MODELS[0]
DONE = '```json\n{"verdict": "PASS", "findings": []}\n```'


def ok(content=None, calls=None, cost=0):
    msg = {"role": "assistant", "content": content, "reasoning_details": [{"text": "x"}]}
    if calls:
        msg["tool_calls"] = [
            {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
            for i, (n, a) in enumerate(calls)
        ]
    body = {"model": FREE, "choices": [{"message": msg, "finish_reason": "stop"}], "usage": {"cost": cost}}
    return 200, {}, json.dumps(body)


class ReviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.counter = Path(tmp.name) / "count.json"
        self.sent, self.waits = [], []

    def client(self, replies):
        """replies 是清單就依序回，是單一回應就一直重複。"""
        it = iter(replies) if isinstance(replies, list) else None

        def send(body, key):
            self.sent.append(json.loads(body))
            return next(it) if it else replies

        return r.Client("SECRET", send=send, sleep=self.waits.append, counter=self.counter)

    def review(self, replies, models=r.MODELS):
        return r.review(self.client(replies), r.Tools(COMMIT), "審查", list(models))

    def test_tools_then_verdict(self):
        calls = [("search_text", {"pattern": "ScrollToTop"}), ("read_file", {"path": "README.md", "end_line": 3})]
        log = self.review([ok(calls=calls), ok(DONE)])
        self.assertEqual(log["result"]["verdict"], "PASS")
        tool_msgs = [m for m in self.sent[1]["messages"] if m["role"] == "tool"]
        self.assertIn("frontend/src/App.tsx:", tool_msgs[0]["content"])
        self.assertIn("第 1-3 行", tool_msgs[1]["content"])
        self.assertTrue(self.sent[1]["messages"][1]["reasoning_details"])

    def test_ninth_call_forces_verdict(self):
        log = self.review([ok(calls=[("list_files", {"path": "docs"})])] * 8 + [ok(DONE)])
        self.assertEqual([s["tool_choice"] for s in self.sent], ["auto"] * 8 + ["none"])
        self.assertEqual(log["result"]["verdict"], "PASS")

    def test_total_limit_persists_across_clients(self):
        self.counter.write_text(json.dumps({"2000-01-01": 48, r.today(): 47}))
        self.client(ok(DONE)).call(FREE, [], "auto")
        with self.assertRaises(r.Stop):
            self.client(ok(DONE)).call(FREE, [], "auto")
        self.assertEqual(len(self.sent), 1)

    def test_paid_model_is_never_sent(self):
        with self.assertRaises(r.Stop):
            self.client(ok(DONE)).call("z-ai/glm-5.3", [], "auto")
        self.assertEqual(self.sent, [])

    def test_nonzero_or_missing_cost_stops(self):
        for cost in (0.001, None):
            log = self.review(ok(DONE, cost=cost))
            self.assertIn("停止", log["stopped"])
            self.assertIsNone(log["result"])

    def test_three_failures_switch_model_and_wait(self):
        busy = (429, {"Retry-After": "120"}, '{"error": {"code": 429, "message": "busy SECRET"}}')
        hidden = (200, {}, '{"error": {"code": 502, "message": "upstream"}}')
        log = self.review([busy, hidden, busy, ok(DONE)])
        self.assertEqual([s["model"] for s in self.sent], [r.MODELS[0]] * 3 + [r.MODELS[1]])
        self.assertIn(120, self.waits)
        self.assertIn(r.RETRY_WAIT, self.waits)
        self.assertNotIn("SECRET", json.dumps(log))
        self.assertEqual(json.loads(self.counter.read_text())[r.today()], 4)

    def test_auth_error_stops_at_once(self):
        log = self.review((401, {}, '{"error": {"code": 401, "message": "bad key"}}'))
        self.assertEqual(len(self.sent), 1)
        self.assertIn("401", log["stopped"])

    def test_paths_cannot_leave_repo(self):
        t = r.Tools(COMMIT)
        for bad in ("../x", "/etc/passwd", "a/../../x", "-O/tmp/x", ":(top)x", "~/x"):
            for name, args in (("read_file", {"path": bad}), ("list_files", {"path": bad}), ("search_text", {"pattern": "a", "path": bad})):
                self.assertTrue(t.run(name, json.dumps(args)).startswith("錯誤"), (name, bad))
        # 參數長得像選項或 shell 指令時，只當成要搜尋的文字
        self.assertEqual(t.run("search_text", '{"pattern": "--no-index; ls"}'), "（沒有找到）")
        self.assertIn("regex=true", t.run("search_text", '{"pattern": "zzzq|zzzw"}'))
        self.assertTrue(t.run("rm", "{}").startswith("錯誤"))

    def test_reads_commit_not_working_tree(self):
        self.assertTrue(r.Tools(COMMIT).run("read_file", '{"path": "spikes/openrouter-review/review.py"}').startswith("錯誤"))

    def test_personal_info_is_removed_before_sending(self):
        self.client(ok(DONE)).call(FREE, [{"role": "user", "content": "/Users/abc/x JoeDunnoHowToCode a.b@c.tw\n@pytest.fixture"}], "auto")
        self.assertEqual(self.sent[0]["messages"][0]["content"], "~/x OWNER <email>\n@pytest.fixture")


if __name__ == "__main__":
    unittest.main()
