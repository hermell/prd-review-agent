"""Synthetic validator regression. Run: python3 -m unittest discover -s eval -p 'test_cbe_report_validation.py'."""
from pathlib import Path
import sys
import tempfile
import unittest
from collections import Counter

SKILL = Path(__file__).resolve().parents[1] / "skills" / "prd-review"
sys.path.insert(0, str(SKILL / "scripts"))
from gap_report import load_checklist_ids
from validate_report import validate
from number_questions import renumber

CHECKLIST = SKILL / "checklists"


def build_report(questions=(("CBE-05", "P0"), ("CBE-08", "P1")), omitted=None, exception=""):
    """Artificial decisions, not actual bank policy."""
    ids = load_checklist_ids(CHECKLIST)["CBE"]
    questions = list(questions)
    omitted = omitted or {}
    active = {i for i, _ in questions} | set(omitted)
    counts = Counter(p for _, p in questions)
    counts["P2"] += len(omitted)
    missing = len(active & set(ids))
    p0, p1, p2 = (counts[p] for p in ("P0", "P1", "P2"))
    verdict = "P0 해소 후 착수 가능" if p0 else "설계 착수 가능"
    lines = [
        "# 합성 검토",
        "- PRD: synthetic.md, v1",
        "- 검토일: 2026-12-21",
        f"- 판정: {verdict}",
        "- 대상 영역: 채널 백엔드(CBE)",
        "",
        "## 요약",
        f"| 채널 백엔드(CBE) | {len(ids)-missing} | {missing} | 0 | 0 | 0 | {p0} | {p1} | {p2} |",
        f"- 질문 {sum(counts.values())}건(P0 {p0}, P1 {p1}, P2 {p2}).",
        "",
        "## 채널 백엔드 질문",
    ]
    for i, priority in questions:
        lines.extend((
            f"### [{priority}] {i} 합성 업무 결정",
            "- 질문: 이 결과를 어떻게 처리할까요?",
            "- 선택지: ① 허용 — 할 수 있음 ② 제한 — 할 수 없음 ③ 모르겠음 — 담당자 확인 필요",
            "- 추천: 담당자 확인 필요(확정 아님)",
            "- 왜 필요한가: 합성 업무 결과 확인에 필요",
            "- PRD 근거: 합성 2절, 미정",
            "- 담당: 미기재",
        ))
        if ids.get(i) and ids[i] != priority:
            lines.append(f"- 우선순위 조정: {ids[i]}→{priority} — 합성 검증")
        if exception and i == questions[0][0]:
            lines.append(f"- 순서 예외: {exception}")
        lines.append("")
    lines.extend(("## 설계팀 확인 목록", "", "## 판정 상세"))
    for i in ids:
        lines.append(f"| {i} | {'부분' if i in active else '충족'} | 합성 근거 {omitted.get(i, '')} |")
    for i in sorted(active - set(ids)):
        lines.append(f"| {i} | 추가 | 합성 근거 {omitted.get(i, '')} |")
    return renumber("\n".join(lines) + "\n")


class CBEValidation(unittest.TestCase):
    def result(self, report):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "report.md"
            p.write_text(report, encoding="utf-8")
            return validate(p, CHECKLIST)

    def assert_rejected(self, report):
        e, _, _ = self.result(report)
        self.assertTrue(e)

    def test_valid(self):
        e, w, _ = self.result(build_report())
        self.assertEqual((e, w), ([], []))

    def test_invalid_id_suffix(self):
        self.assert_rejected(build_report().replace("CBE-05 합성", "CBE-05-1 합성"))

    def test_invalid_redirect_suffix(self):
        report = build_report()
        start = report.index("### [P1]")
        end = report.index("## 설계팀 확인 목록", start)
        report = renumber(report[:start] + report[end:])
        report = report.replace("| CBE-08 | 부분 | 합성 근거  |", "| CBE-08 | 부분 | 질문은 CBE-05-1 |")
        report = report.replace("| 1 | 1 | 0 |", "| 1 | 0 | 0 |").replace("질문 2건(P0 1, P1 1, P2 0)", "질문 1건(P0 1, P1 0, P2 0)")
        self.assert_rejected(report)

    def test_invalid_priority(self):
        self.assert_rejected(build_report().replace("[P0]", "[P9]"))

    def test_invalid_date(self):
        self.assert_rejected(build_report().replace("2026-12-21", "2026-02-30"))

    def test_noncanonical_date(self):
        self.assert_rejected(build_report().replace("2026-12-21", "20261221"))

    def test_false_ready(self):
        self.assert_rejected(build_report().replace("P0 해소 후 착수 가능", "설계 착수 가능"))

    def test_arbitrary_verdict_no_p0(self):
        self.assert_rejected(build_report(questions=()).replace("설계 착수 가능", "완료"))

    def test_blank_evidence(self):
        self.assert_rejected(build_report().replace("| CBE-01 | 충족 | 합성 근거  |", "| CBE-01 | 충족 | |"))

    def test_target_summary(self):
        self.assert_rejected(build_report().replace("## 채널 백엔드 질문", "| 코어뱅킹(CB) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |\n\n## 채널 백엔드 질문"))

    def test_invalid_omission(self):
        self.assert_rejected(build_report(questions=(), omitted={"CBE-05": "P2 생략"}))

    def test_omission_under_limit(self):
        self.assert_rejected(build_report(omitted={"CBE-12": "P2 생략"}))

    def test_valid_omission(self):
        qs = [(i, "P0") for i in load_checklist_ids(CHECKLIST)["CBE"] if i != "CBE-12"]
        e, _, _ = self.result(build_report(qs, omitted={"CBE-12": "P2 생략"}))
        self.assertEqual(e, [])

    def test_valid_explicit_downgrade(self):
        qs = [(i, "P0") for i in load_checklist_ids(CHECKLIST)["CBE"] if i != "CBE-05"]
        e, _, _ = self.result(build_report(qs, omitted={"CBE-05": "우선순위 조정: P0→P2 — 합성에서 부가 안내만 남음; P2 생략"}))
        self.assertEqual(e, [])

    def test_order_warning(self):
        e, w, _ = self.result(build_report((("CBE-08", "P1"), ("CBE-05", "P0"))))
        self.assertFalse(e)
        self.assertTrue(any("우선순위 순서" in x for x in w))

    def test_invalid_exception(self):
        self.assert_rejected(build_report((("CBE-08", "P1"), ("CBE-05", "P0")), exception="없음"))

    def test_unrelated_exception(self):
        self.assert_rejected(build_report((("CBE-08", "P1"), ("CBE-05", "P0")), exception="CBE-01 — 선행 결정"))

    def test_valid_exception(self):
        e, w, _ = self.result(build_report((("CBE-08", "P1"), ("CBE-05", "P0")), exception="CBE-05 — 결과 분류를 정한 뒤 허용 조건을 정함"))
        self.assertEqual((e, w), ([], []))

    def test_unknown_warning(self):
        e, w, _ = self.result(build_report().replace("모르겠음 — 담당자 확인 필요", "모르겠음(설계팀 추천안으로 진행)"))
        self.assertFalse(e)
        self.assertTrue(any("추천 근거" in x for x in w))

    def test_cooperation_not_counted(self):
        e, w, stats = self.result(build_report() + "\n## 영역 간 협의 사항\n\n| — | 합성 PRD 3절 | CFE | 없음 | 미결 |\n")
        self.assertEqual((e, w, stats["total"]), ([], [], 2))


if __name__ == "__main__":
    unittest.main()
