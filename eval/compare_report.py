#!/usr/bin/env python3
"""에이전트가 만든 갭 리포트를 골든 리포트와 비교한다.

사용법:
  python3 eval/compare_report.py <골든.md> <후보.md> [--target cb] [--min-p0-recall 0.8] [--min-gap-agreement 0.8] [--json 결과.json]

후보가 --target 으로 만든 리포트면(머리말 '- 대상 영역:') 그 영역만 비교한다. --target 으로 직접 줄 수도 있다.
골든은 전체 리포트를 그대로 쓴다.

지표:
  - 판정 일치율: 체크리스트 기본 항목의 판정(충족/부분/누락/설계 위임/해당 없음)이 같은 비율
  - 갭 일치율: '현업에게 물을 빈칸이 있다(부분, 누락)'와 '없다(충족, 설계 위임, 해당 없음)' 구분이 같은 비율
  - P0/P1 재현율: 골든이 P0(P1)로 물은 항목을 후보도 물었는지 (질문 블록이 있거나 '질문은 <ID>'로 연결)
  - 우선순위 일치율: 둘 다 질문한 항목 중 우선순위가 같은 비율
  - 추가 질문: ID가 임의라서 점수에 넣지 않고 제목만 나란히 보여준다
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "prd-review" / "scripts"))
from gap_report import AREAS, is_added, parse_report, parse_targets, prefix_of, redirect_target  # noqa: E402

GAP = {"부분", "누락"}


def asked(rep) -> dict[str, str]:
    """질문한 항목 -> 우선순위. '질문은 <ID>'로 연결된 항목은 연결 대상의 우선순위를 쓴다."""
    out = {q.id: q.priority for q in rep.questions}
    for item_id, (_, reason) in rep.verdicts.items():
        target = redirect_target(reason)
        if item_id not in out and target in out:
            out[item_id] = out[target]
    return out


def ratio(a: int, b: int) -> float | None:
    return round(a / b, 3) if b else None


def fmt(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:.0f}%"


def compare(golden_path: Path, cand_path: Path, target: str | None = None) -> dict:
    g, c = parse_report(golden_path), parse_report(cand_path)
    targets = parse_targets(target) if target else c.targets
    base = [i for i in g.verdicts if not is_added(i) and prefix_of(i) in targets]
    g_asked = {i: p for i, p in asked(g).items() if prefix_of(i) in targets}
    c_asked = {i: p for i, p in asked(c).items() if prefix_of(i) in targets}

    per_area = {}
    mismatches = []
    for prefix, label, _, _ in AREAS:
        if prefix not in targets:
            continue
        ids = [i for i in base if prefix_of(i) == prefix]
        same = sum(1 for i in ids if c.verdicts.get(i, ("",))[0] == g.verdicts[i][0])
        gap_same = sum(1 for i in ids if (c.verdicts.get(i, ("",))[0] in GAP) == (g.verdicts[i][0] in GAP))
        per_area[label] = {"items": len(ids), "verdict_agreement": ratio(same, len(ids)),
                           "gap_agreement": ratio(gap_same, len(ids))}
        for i in ids:
            gv, cv = g.verdicts[i][0], c.verdicts.get(i, ("없음",))[0]
            if gv != cv:
                mismatches.append({"id": i, "golden": gv, "candidate": cv})

    def recall(priority: str) -> tuple[float | None, list[str]]:
        want = [i for i, p in g_asked.items() if p == priority and not is_added(i)]
        missed = [i for i in want if i not in c_asked]
        return ratio(len(want) - len(missed), len(want)), missed

    p0_recall, p0_missed = recall("P0")
    p1_recall, p1_missed = recall("P1")
    both = [i for i in g_asked if i in c_asked and not is_added(i)]
    prio_same = sum(1 for i in both if g_asked[i] == c_asked[i])
    extra = [i for i in c_asked if i not in g_asked and not is_added(i)]

    same_all = sum(1 for i in base if c.verdicts.get(i, ("",))[0] == g.verdicts[i][0])
    gap_all = sum(1 for i in base if (c.verdicts.get(i, ("",))[0] in GAP) == (g.verdicts[i][0] in GAP))

    gq = [q for q in g.questions if prefix_of(q.id) in targets]
    cq = [q for q in c.questions if prefix_of(q.id) in targets]
    return {
        "golden": str(golden_path),
        "targets": targets,
        "candidate": str(cand_path),
        "counts": {
            "golden": {"total": len(gq), **{p: sum(1 for q in gq if q.priority == p) for p in ("P0", "P1", "P2")}},
            "candidate": {"total": len(cq), **{p: sum(1 for q in cq if q.priority == p) for p in ("P0", "P1", "P2")}},
        },
        "verdict_agreement": ratio(same_all, len(base)),
        "gap_agreement": ratio(gap_all, len(base)),
        "p0_recall": p0_recall,
        "p0_missed": p0_missed,
        "p1_recall": p1_recall,
        "p1_missed": p1_missed,
        "priority_agreement": ratio(prio_same, len(both)),
        "extra_questions": extra,
        "per_area": per_area,
        "verdict_mismatches": mismatches,
        "added": {
            "golden": [f"{q.id} {q.title}" for q in gq if is_added(q.id)],
            "candidate": [f"{q.id} {q.title}" for q in cq if is_added(q.id)],
        },
    }


def print_markdown(r: dict) -> None:
    gc, cc = r["counts"]["golden"], r["counts"]["candidate"]
    print(f"## 골든 비교: {r['candidate']}\n")
    if len(r["targets"]) < len(AREAS):
        print(f"대상 영역: {', '.join(r['targets'])} (골든은 이 영역 질문만 센다. 골든에서 다른 영역으로 넘긴 질문도 이 영역 항목으로 본다)\n")
    print("| 지표 | 값 |\n| --- | --- |")
    print(f"| 질문 수 (골든 → 후보) | {gc['total']} (P0 {gc['P0']}, P1 {gc['P1']}, P2 {gc['P2']}) → {cc['total']} (P0 {cc['P0']}, P1 {cc['P1']}, P2 {cc['P2']}) |")
    print(f"| 판정 일치율 | {fmt(r['verdict_agreement'])} |")
    print(f"| 갭 일치율 | {fmt(r['gap_agreement'])} |")
    print(f"| P0 재현율 | {fmt(r['p0_recall'])} |")
    print(f"| P1 재현율 | {fmt(r['p1_recall'])} |")
    print(f"| 우선순위 일치율 | {fmt(r['priority_agreement'])} |")
    print("\n| 영역 | 항목 | 판정 일치 | 갭 일치 |\n| --- | --- | --- | --- |")
    for label, a in r["per_area"].items():
        print(f"| {label} | {a['items']} | {fmt(a['verdict_agreement'])} | {fmt(a['gap_agreement'])} |")
    if r["p0_missed"]:
        print(f"\n- 놓친 P0: {', '.join(r['p0_missed'])}")
    if r["p1_missed"]:
        print(f"- 놓친 P1: {', '.join(r['p1_missed'])}")
    if r["extra_questions"]:
        print(f"- 골든에 없는 질문: {', '.join(r['extra_questions'])}")
    if r["verdict_mismatches"]:
        print("- 판정 차이: " + ", ".join(f"{m['id']}({m['golden']}→{m['candidate']})" for m in r["verdict_mismatches"]))
    print(f"- 추가 질문(골든): {'; '.join(r['added']['golden']) or '없음'}")
    print(f"- 추가 질문(후보): {'; '.join(r['added']['candidate']) or '없음'}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("golden", type=Path)
    ap.add_argument("candidate", type=Path)
    ap.add_argument("--min-p0-recall", type=float, default=0.8)
    ap.add_argument("--min-gap-agreement", type=float, default=0.8)
    ap.add_argument("--target", help="비교할 영역 (예: cb, 'cb,cbe'). 없으면 후보 머리말의 '대상 영역'")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    r = compare(args.golden, args.candidate, args.target)
    print_markdown(r)
    if args.json:
        args.json.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    fails = []
    if (r["p0_recall"] or 0) < args.min_p0_recall:
        fails.append(f"P0 재현율 {fmt(r['p0_recall'])} < {fmt(args.min_p0_recall)}")
    if (r["gap_agreement"] or 0) < args.min_gap_agreement:
        fails.append(f"갭 일치율 {fmt(r['gap_agreement'])} < {fmt(args.min_gap_agreement)}")
    print("\n결과: " + ("통과" if not fails else "기준 미달 - " + "; ".join(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
