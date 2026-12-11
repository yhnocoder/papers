import unittest

from recall import batch_window, chunk_problems, split_options


class RecallTest(unittest.TestCase):
    def test_monday_batch_includes_weekend(self):
        start, end = batch_window("20260608")
        self.assertEqual((start.strftime("%a %H"), end.strftime("%a %H")), ("Fri 14", "Mon 14"))
        self.assertEqual(batch_window("20260604")[0].strftime("%a"), "Wed")
        with self.assertRaises(SystemExit):
            batch_window("20260606")

    def test_model_is_optional_before_extra_request(self):
        self.assertEqual(split_options([]), ("sonnet", ""))
        self.assertEqual(split_options(["opus"]), ("opus", ""))
        self.assertEqual(split_options(["多放一些", "Agent", "记忆"]), ("sonnet", "多放一些 Agent 记忆"))
        self.assertEqual(split_options(["haiku", "对基准宽松一点"]), ("haiku", "对基准宽松一点"))

    def test_chunk_problems_catch_bad_output(self):
        papers = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
        good = [
            {"id": "a", "interest": "want", "reason": None, "direction": "模型", "summary_draft": "甲", "why": "属于后训练"},
            {"id": "b", "interest": "no", "reason": "weak", "direction": "Agent", "summary_draft": "乙", "why": "拼装已有部件"},
            {"id": "c", "interest": "unsure", "reason": "conflict", "direction": "模型", "summary_draft": "丙", "why": "夹在后训练和联邦学习之间"},
        ]
        self.assertEqual(chunk_problems(papers, good), [])
        self.assertTrue(chunk_problems(papers, good[::-1]))
        for broken in (
            {"reason": None},
            {"reason": "weak"},
            {"interest": "want"},
            {"direction": "安全"},
            {"summary_draft": " "},
            {"why": None},
        ):
            self.assertTrue(chunk_problems(papers, good[:2] + [good[2] | broken]), broken)

    def test_chunk_problems_catch_drafts_not_written_per_paper(self):
        papers = [{"id": str(number)} for number in range(12)]
        judged = [{"id": paper["id"], "interest": "no", "reason": "unrelated", "direction": None, "summary_draft": f"论文 {paper['id']} 做医疗影像", "why": "垂直行业"} for paper in papers]
        self.assertEqual(chunk_problems(papers, judged), [])
        self.assertTrue(chunk_problems(papers, [row | {"summary_draft": "一篇范围之外的论文"} for row in judged]))

if __name__ == "__main__":
    unittest.main()
