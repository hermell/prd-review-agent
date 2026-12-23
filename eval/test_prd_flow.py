"""PRD 변경 감지, 답변 파일, 보강본 검사 테스트. 합성 자료만 쓴다."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "prd-review" / "scripts"))
import prd_flow as pf  # noqa: E402
from validate_report import DEFAULT_CHECKLISTS, validate  # noqa: E402

PRD = "# 합성 PRD\n\n## 1. 신청\n\n고객이 신청한다.\n\n| 항목 | 값 |\n| --- | --- |\n| 한도 | 미정 |\n\n끝 문장.\n"


def block(key, state="답변", extra=""):
    return (f"## {key} C-06 한도\n- 질문: 한도는?\n- 답: 10만원\n- 상태: {state}\n- 검토 범위: CBE\n"
            f"- 날짜: 2026-12-23\n- PRD 지문: abc\n{extra}\n")


class PrdFlowTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.prd = self.dir / "master-prd.md"
        self.prd.write_text(PRD, encoding="utf-8")
        self.report = self.dir / "master-prd.gap-report.md"

    def write_report(self, fp):
        self.report.write_text(f"# r\n\n- PRD: x\n- PRD 지문: {fp}\n\n## 요약\n", encoding="utf-8")

    def write_answers(self, *blocks):
        pf.answers_path(self.prd).write_text("# 답변\n\n" + "\n".join(blocks), encoding="utf-8")

    def make(self, body_line="> **보강 (답변 A-01):** 한도는 10만원이다.", row="| A-01 | 답변 | 10만원 |", anchor="| 한도 | 미정 |\n"):
        out = pf.enhance(self.prd)
        text = out.read_text(encoding="utf-8")
        if body_line:
            text = text.replace(anchor, f"{anchor}\n{body_line}\n", 1)
        out.write_text(text + "\n| 번호 | 상태 | 내용 |\n| --- | --- | --- |\n" + row + "\n", encoding="utf-8")
        return out

    def test_same_prd_ignores_line_endings_and_bom(self):
        self.write_report(pf.snapshot(self.prd))
        self.prd.write_bytes(b"\xef\xbb\xbf" + PRD.replace("\n", "\r\n").encode("utf-8"))
        self.assertEqual(pf.changed(self.prd, self.report)[0], 0)

    def test_changed_prd_shows_lines(self):
        self.write_report(pf.snapshot(self.prd))
        self.prd.write_text(PRD.replace("미정", "10만원"), encoding="utf-8")
        code, message = pf.changed(self.prd, self.report)
        self.assertEqual(code, 1)
        self.assertIn("-| 한도 | 미정 |", message)
        self.assertIn("+| 한도 | 10만원 |", message)

    def test_report_without_fingerprint(self):
        self.report.write_text("# r\n\n- PRD: x\n\n## 요약\n", encoding="utf-8")
        self.assertEqual(pf.changed(self.prd, self.report)[0], 3)

    def test_archive_keeps_every_copy(self):
        self.write_report("a")
        first, second = pf.archive(self.prd, self.report), pf.archive(self.prd, self.report)
        self.assertNotEqual(first, second)
        self.assertTrue(first.is_file() and second.is_file() and self.report.is_file())

    def test_replaced_answer_is_not_effective(self):
        self.write_answers(block("A-01", "가정"), block("A-02", "답변", "- 대체: A-01\n"))
        answers, errors = pf.load_answers(pf.answers_path(self.prd))
        self.assertEqual(([a.key for a in answers], errors), (["A-02"], []))

    def test_answer_errors(self):
        self.write_answers("- C-06: 10만원 (2026-12-20)\n", block("A-01", "확정"), block("A-01"))
        errors = "\n".join(pf.load_answers(pf.answers_path(self.prd))[1])
        for text in ("이전 형식", "상태 '확정'", "중복"):
            self.assertIn(text, errors)

    def test_valid_enhanced(self):
        self.write_answers(block("A-01"))
        self.assertEqual(pf.check(self.prd, self.make()), [])

    def test_original_change_and_loss_detected(self):
        self.write_answers(block("A-01"))
        for old, new in (("고객이 신청한다.", "고객이 신청할 수 있다."), ("끝 문장.\n", "")):
            out = self.make()
            out.write_text(out.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
            self.assertTrue(any("원문이" in e for e in pf.check(self.prd, out)), old)

    def test_line_inside_table_detected(self):
        self.write_answers(block("A-01"))
        out = self.make(anchor="| --- | --- |\n")
        self.assertTrue(any("표 중간" in e for e in pf.check(self.prd, out)))

    def test_missing_answer_and_wrong_state_detected(self):
        self.write_answers(block("A-01"), block("A-02", "가정"))
        errors = "\n".join(pf.check(self.prd, self.make()))
        self.assertIn("A-02: '## 보강 목록' 표에 없다", errors)
        self.write_answers(block("A-01", "가정"))
        self.assertIn("본문에 '보강 (가정 A-01)'", "\n".join(pf.check(self.prd, self.make())))

    def test_follow_up_must_not_look_decided(self):
        self.write_answers(block("A-01", "후속 확인"))
        row = "| A-01 | 후속 확인 | 한도 |"
        self.assertTrue(any("정해진 내용처럼" in e for e in pf.check(self.prd, self.make(row=row))))
        self.assertEqual(pf.check(self.prd, self.make(body_line="", row=row)), [])

    def test_user_edited_enhanced_is_kept(self):
        self.write_answers(block("A-01"))
        out = self.make()
        self.assertEqual(pf.check(self.prd, out), [])
        pf.mark_generated(self.prd, out)
        self.assertEqual(pf.enhance(self.prd), out)  # 손대지 않은 것은 같은 이름으로 다시 만든다
        out.write_text("사용자가 고침\n", encoding="utf-8")
        again = pf.enhance(self.prd)
        self.assertNotEqual(again, out)
        self.assertEqual(out.read_text(encoding="utf-8"), "사용자가 고침\n")

    def test_check_does_not_claim_user_edits(self):
        self.write_answers(block("A-01"))
        out = self.make()
        self.assertEqual(pf.check(self.prd, out), [])
        pf.mark_generated(self.prd, out)
        edited = out.read_text(encoding="utf-8").replace("10만원이다.", "10만원이다. 사용자가 고침.")
        out.write_text(edited, encoding="utf-8")
        self.assertEqual(pf.check(self.prd, out), [])
        self.assertNotEqual(pf.enhance(self.prd), out)
        self.assertEqual(out.read_text(encoding="utf-8"), edited)

    def test_markdown_hard_break_is_preserved(self):
        self.prd.write_text(PRD.replace("고객이 신청한다.", "고객이 신청한다.  \n다음 줄."), encoding="utf-8")
        self.write_answers(block("A-01"))
        out = self.make()
        self.assertIn("고객이 신청한다.  \n", out.read_text(encoding="utf-8"))
        self.assertEqual(pf.check(self.prd, out), [])
        out.write_text(out.read_text(encoding="utf-8").replace("신청한다.  \n", "신청한다.\n"), encoding="utf-8")
        self.assertTrue(any("원문이" in e for e in pf.check(self.prd, out)))

    def test_enhanced_can_be_enhanced_again(self):
        self.write_answers(block("A-01"))
        first = self.make()
        self.assertEqual(pf.check(self.prd, first), [])
        self.prd = first
        self.write_answers(block("A-01"))
        out = pf.enhance(first)
        text = out.read_text(encoding="utf-8").replace("끝 문장.\n", "끝 문장.\n\n> **보강 (답변 A-01):** 추가.\n")
        out.write_text(text + "\n| A-01 | 답변 | 추가 |\n", encoding="utf-8")
        self.assertEqual(pf.check(first, out), [])

    def test_validator_compares_fingerprint(self):
        golden = ROOT / "examples" / "upbit-lounge" / "master-prd.gap-report.md"
        self.report.write_text(golden.read_text(encoding="utf-8").replace("- 검토일:", "- PRD 지문: 000000000000\n- 검토일:", 1), encoding="utf-8")
        self.assertEqual(validate(self.report, DEFAULT_CHECKLISTS)[0], [])
        self.assertTrue(any("PRD 지문" in e for e in validate(self.report, DEFAULT_CHECKLISTS, self.prd)[0]))


if __name__ == "__main__":
    unittest.main()
