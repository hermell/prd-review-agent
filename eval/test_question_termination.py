"""질문이 끝나는 기준 검사. Run: python3 -m unittest discover -s eval -p 'test_*.py'."""
import re
import unittest

import test_cbe_report_validation as cbe
from gap_report import load_checklist_ids
from number_questions import renumber

HEAD = "| ID | 우선순위 | 구분 | 내용 | 확인할 사람 | 근거 |\n| --- | --- | --- | --- | --- | --- |\n"
result = cbe.CBEValidation.result
CHECKLIST, build_report = cbe.CHECKLIST, cbe.build_report


def drop_question(report, item_id):
    """질문 블록 하나를 지우고 순번과 건수를 맞춘다."""
    report = re.sub(rf"### \[P\d\] {item_id} .*?(?=\n### |\n## )", "", report, flags=re.S)
    n = {p: len(re.findall(rf"^### \[{p}\]", report, flags=re.M)) for p in ("P0", "P1", "P2")}
    n["P2"] += report.count("P2 생략 |")
    report = re.sub(r"\d+ \| \d+ \| \d+ \|\n- 질문 .*", f"{n['P0']} | {n['P1']} | {n['P2']} |\n- 질문 {sum(n.values())}건(P0 {n['P0']}, P1 {n['P1']}, P2 {n['P2']}).", report)
    return renumber(report)


def close(report, *rows):
    return report.replace("## 설계팀 확인 목록", "## 가정과 후속 확인 목록\n\n" + HEAD + "\n".join(rows) + "\n\n## 설계팀 확인 목록")


class Termination(unittest.TestCase):
    def errors(self, report):
        return result(self, report)[0]

    def test_unknown_with_recommendation_closes_question(self):
        r = close(drop_question(build_report(), "CBE-05"), "| CBE-05 | P0 | 가정 | 처리 중으로 안내 | 미기재 | 모르겠음 답변 |")
        self.assertEqual(self.errors(r.replace("P0 해소 후 착수 가능", "설계 착수 가능")), [])

    def test_unknown_without_recommendation_keeps_verdict(self):
        r = close(drop_question(build_report(), "CBE-05"), "| CBE-05 | P0 | 후속 확인 | 결과 확인 기준 | 업무 담당 | 모르겠음 답변 |")
        self.assertEqual(self.errors(r), [])
        self.assertTrue(self.errors(r.replace("P0 해소 후 착수 가능", "설계 착수 가능")))

    def test_closed_question_asked_again(self):
        r = close(build_report(), "| CBE-05 | P0 | 가정 | 처리 중으로 안내 | 미기재 | 모르겠음 답변 |")
        self.assertTrue(any("다시 질문한다" in e for e in self.errors(r)))

    def test_link_to_closed_question(self):
        r = drop_question(drop_question(build_report(), "CBE-05"), "CBE-08")
        r = r.replace("| CBE-08 | 부분 | 합성 근거  |", "| CBE-08 | 부분 | 질문은 CBE-05 |")
        r = close(r, "| CBE-05 | P0 | 가정 | 처리 중으로 안내 | 미기재 | 모르겠음 답변 |")
        self.assertEqual(self.errors(r.replace("P0 해소 후 착수 가능", "설계 착수 가능")), [])

    def test_incomplete_or_unknown_closed_row(self):
        base = drop_question(build_report(), "CBE-08")
        for row in ("| CBE-08 | P1 | 가정 | | 미기재 | 답변 |", "| CBE-08 | P1 | 승인 | 내용 | 미기재 | 답변 |", "| CBE-08-1 | P1 | 가정 | 내용 | 미기재 | 답변 |"):
            self.assertTrue(self.errors(close(base, row)), row)

    def followup(self, *pairs):
        ids = [("CBE-05", "P0")] + [(i, "P0") for i, _ in pairs]
        r = build_report(ids)
        for i, origin in pairs:
            r = re.sub(rf"(### \[P0\] {i} .*\n)", rf"\1- 꼬리 질문: {origin}\n", r)
        return self.errors(r)

    def test_one_followup_allowed(self):
        self.assertEqual(self.followup(("CBE-추가-01", "CBE-05")), [])
        self.assertEqual(self.followup(("CBE-추가-01", "CBE-추가-01")), [])

    def test_second_followup_rejected(self):
        self.assertTrue(any("2개" in e for e in self.followup(("CBE-추가-01", "CBE-05"), ("CBE-추가-02", "CBE-05"))))

    def test_followup_of_followup_rejected(self):
        self.assertTrue(any("또 꼬리 질문" in e for e in self.followup(("CBE-추가-01", "CBE-05"), ("CBE-추가-02", "CBE-추가-01"))))

    def test_omitted_p2_not_revived_after_rereview(self):
        """16건 이상이던 질문이 답변으로 줄어도 생략한 P2를 다시 묻게 하지 않는다."""
        qs = [(i, "P0") for i in load_checklist_ids(CHECKLIST)["CBE"] if i != "CBE-12"]
        r = build_report(qs, omitted={"CBE-12": "P2 생략"})
        for i, _ in qs[:3]:
            r = drop_question(r, i)
            r = r.replace(f"| {i} | 부분 | 합성 근거  |", f"| {i} | 충족 | 답변 2026-12-23 |")
        r = r.replace("| 0 | 17 | 0 |", "| 3 | 14 | 0 |")
        self.assertTrue(any("P2를 생략했다" in e for e in self.errors(r)))
        self.assertEqual(self.errors(r.replace("- 판정:", "- 재검토: 2026-12-23, 처음 질문 17건\n- 판정:")), [])


if __name__ == "__main__":
    unittest.main()
