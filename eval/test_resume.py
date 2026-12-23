"""끊긴 검토와 인터뷰를 이어서 하는 기능 테스트. 합성 자료만 쓴다."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "prd-review" / "scripts"))
import prd_flow as pf  # noqa: E402
import resume as rs  # noqa: E402
from gap_report import PREFIXES, load_checklist_ids  # noqa: E402


class ResumeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.prd = self.dir / "master-prd.md"
        self.prd.write_text("# 합성 PRD\n\n신청한다.\n", encoding="utf-8")
        self.report = self.dir / "master-prd.gap-report.md"

    # --- 검토 ---
    def area(self, prefix, cut=False):
        rows = "".join(f"| {i} | 충족 | 근거 |\n" for i in load_checklist_ids(rs.CHECKLISTS)[prefix])
        text = f"## 질문\n\n## 판정\n\n| ID | 판정 | 근거 |\n| --- | --- | --- |\n{rows}"
        if not cut:
            text += "\n## 설계팀 확인 목록\n\n## 다른 영역과 겹칠 수 있는 질문\n"
        (pf.work_dir(self.prd) / rs.OUTPUTS[prefix]).write_text(text, encoding="utf-8")

    def review(self, targets=PREFIXES, refs=(), restart=False):
        return rs.start_review(self.prd, list(targets), list(refs), restart)

    def test_review_continues_with_missing_and_cut_areas(self):
        self.review()
        self.area("C")
        self.area("UX", cut=True)
        resumed, finished, left, _ = self.review()
        self.assertEqual((resumed, finished, left), (True, ["C"], ["UX", "CFE", "CBE", "CB"]))

    def test_changed_input_starts_over_and_keeps_old_files(self):
        ref = self.dir / "ref.md"
        ref.write_text("a", encoding="utf-8")
        for change in ("prd", "target", "ref", "restart"):
            self.review(restart=True)
            self.area("C")
            kwargs = {"target": {"targets": ["C"]}, "ref": {"refs": [ref]}, "restart": {"restart": True}}.get(change, {})
            if change == "prd":
                self.prd.write_text("# 바뀐 PRD\n", encoding="utf-8")
            resumed, finished, _, _ = self.review(**kwargs)
            self.assertEqual((resumed, finished), (False, []), change)
        self.assertEqual(len(list(pf.work_dir(self.prd).glob("history/*/common.md"))), 4)

    def test_status_shows_target_only_for_partial_review(self):
        self.review()
        self.assertIn("검토(전체 영역)", rs.status(self.prd)[0])
        self.assertNotIn("--target", rs.status(self.prd)[0])
        self.review(targets=["CB"])
        self.assertIn("검토(--target cb)", rs.status(self.prd)[0])

    def test_references_are_restored_when_resuming(self):
        ref = self.dir / "ref.md"
        ref.write_text("a", encoding="utf-8")
        self.review(refs=[ref])
        self.area("C")
        self.assertIn(str(ref.resolve()), rs.status(self.prd)[0])
        self.assertEqual(self.review()[:2], (True, ["C"]))
        ref.unlink()
        resumed, _, _, reason = self.review()
        self.assertEqual((resumed, reason), (False, "참고자료가 다름"))

    def test_finished_review_is_not_resumed(self):
        self.review(["CB"])
        self.area("CB")
        self.assertIn("합치는 단계부터", rs.status(self.prd)[0])
        path = pf.work_dir(self.prd) / "review.json"
        rs.save(path, {**rs.load(path), "done": True})
        self.assertEqual(rs.status(self.prd), [])
        self.assertFalse(self.review(["CB"])[0])

    # --- 인터뷰 ---
    def write_report(self, *questions):
        blocks = "\n".join(f"### [{p}] {i} 제목{i}\n- 질문: {q}\n{extra}" for p, i, q, extra in questions)
        self.report.write_text(f"# r\n\n- PRD: x\n- PRD 지문: {pf.snapshot(self.prd)}\n\n## 공통 질문\n\n{blocks}\n", encoding="utf-8")

    def default_report(self):
        self.write_report(("P0", "C-02", "범위는?", ""), ("P1", "C-01", "지표는?", ""),
                          ("P0", "C-03", "대상은?", ""), ("P0", "C-06", "한도는?", ""))

    def answer(self, key, qid, question, extra=""):
        path = pf.answers_path(self.prd)
        old = path.read_text(encoding="utf-8") if path.exists() else "# 답변\n"
        path.write_text(old + f"\n## {key} {qid} t\n- 질문: {question}\n- 답: 네\n- 상태: 답변\n- 검토 범위: 전체\n"
                        f"- 날짜: 2026-12-23\n- PRD 지문: x\n{extra}", encoding="utf-8")

    def go(self, **kwargs):
        return rs.interview(self.prd, self.report, **kwargs)

    def test_interview_continues_with_same_numbers(self):
        self.default_report()
        resumed, _, p = self.go()
        self.assertEqual((resumed, p["total"], p["left"][0]["id"]), (False, 3, "C-02"))
        self.answer("A-01", "C-02", "범위는?")
        resumed, _, p = self.go()
        self.assertEqual((resumed, p["total"], len(p["done"])), (True, 3, 1))
        self.assertEqual((p["left"][0]["id"], p["left"][0]["n"]), ("C-03", 2))

    def test_same_id_with_other_question_is_not_answered(self):
        self.default_report()
        self.answer("A-01", "C-02", "다른 검토의 다른 질문?")
        self.assertEqual(self.go()[2]["left"][0]["id"], "C-02")

    def test_answer_from_other_area_counts_by_text(self):
        self.default_report()
        self.answer("A-01", "CBE-03", "대상은?")
        self.assertEqual([i["id"] for i in self.go()[2]["left"]], ["C-02", "C-06"])

    def test_skipped_comes_last_and_survives_p1(self):
        self.default_report()
        self.go(skip="C-02")
        self.answer("A-01", "C-03", "대상은?")
        self.answer("A-02", "C-06", "한도는?")
        p = self.go()[2]
        self.assertEqual(([i["id"] for i in p["skipped"]], p["left"]), (["C-02"], []))
        self.assertEqual(self.go(stage="p1")[2]["left"][0]["id"], "C-01")
        self.assertEqual(self.go()[1]["stage"], "p1")
        self.answer("A-03", "C-01", "지표는?")
        self.assertEqual(self.go()[2]["skipped"][0]["id"], "C-02")

    def test_pending_followup_is_asked_again_until_answered(self):
        self.default_report()
        self.answer("A-01", "C-02", "범위는?")
        self.go(followup=("A-01", "언제까지?"))
        self.assertEqual(self.go()[2]["followup"]["question"], "언제까지?")
        self.answer("A-02", "C-02", "언제까지?", "- 꼬리 질문: A-01\n")
        self.assertIsNone(self.go()[2]["followup"])

    def test_question_closed_by_review_is_not_asked(self):
        self.default_report()
        self.go()
        self.write_report(("P0", "C-03", "대상은?", ""), ("P0", "C-06", "한도는?", ""))
        self.assertEqual([i["id"] for i in self.go()[2]["left"]], ["C-03", "C-06"])

    def test_followup_under_same_id_is_asked(self):
        self.default_report()
        self.go()
        self.answer("A-01", "C-02", "범위는?")
        self.write_report(("P0", "C-02", "제외 범위는?", "- 꼬리 질문: C-02\n"), ("P0", "C-03", "대상은?", ""), ("P0", "C-06", "한도는?", ""))
        p = self.go()[2]
        self.assertEqual((p["total"], len(p["done"])), (4, 1))
        self.assertIn("제외 범위는?", [i["question"] for i in p["left"]])
        p = self.go(skip="C-02")[2]  # 답한 옛 질문이 아니라 남은 질문을 건너뛴다
        self.assertEqual([i["question"] for i in p["skipped"]], ["제외 범위는?"])

    def test_reworded_unanswered_question_keeps_number(self):
        self.default_report()
        self.go()
        self.write_report(("P0", "C-02", "범위는 어디까지?", ""), ("P0", "C-03", "대상은?", ""), ("P0", "C-06", "한도는?", ""))
        p = self.go()[2]
        self.assertEqual((p["total"], p["left"][0]["question"], p["left"][0]["n"]), (3, "범위는 어디까지?", 1))

    def test_changed_prd_stops_interview(self):
        self.default_report()
        self.go()
        self.prd.write_text("# 바뀐 PRD\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.go()
        self.assertIn("PRD가 바뀌어", rs.status(self.prd)[0])

    def test_new_review_drops_old_interview(self):
        self.default_report()
        self.go(skip="C-02")
        self.review(restart=True)
        self.assertFalse(any("인터뷰" in line for line in rs.status(self.prd)))

    def test_prerequisite_question_included(self):
        self.write_report(("P1", "CBE-02", "먼저?", "- 순서 예외: CBE-03 — 먼저 정해야 함\n"), ("P0", "CBE-03", "다음?", ""))
        self.assertEqual([i["id"] for i in self.go()[2]["left"]], ["CBE-02", "CBE-03"])

    def test_find_prd_from_folder(self):
        self.default_report()
        self.go()
        self.assertEqual(rs.find_prds(self.dir), [self.prd])


if __name__ == "__main__":
    unittest.main()
