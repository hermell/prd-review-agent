#!/usr/bin/env python3
"""갭 리포트가 templates/gap-report.md 형식과 규칙을 지키는지 검사한다.

사용법:
  python3 validate_report.py <리포트.md> [--checklists <체크리스트 폴더>] [--prd <PRD>]

머리말에 '- 대상 영역:' 줄이 있으면(--target 으로 만든 리포트) 그 영역만 검사한다.

오류가 있으면 종료 코드 1, 없으면 0. 경고는 종료 코드에 영향을 주지 않는다.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gap_report import (  # noqa: E402
    AREAS,
    CLOSED_KINDS,
    CLOSED_SECTION,
    ID_RE,
    REQUIRED_FIELDS,
    DESIGN_SECTION,
    VERDICTS,
    is_added,
    load_checklist_ids,
    load_checklist_targets,
    parse_report,
    prefix_of,
    redirect_target,
)

from prd_flow import fingerprint, read_text  # noqa: E402

DEFAULT_CHECKLISTS = Path(__file__).resolve().parent.parent / "checklists"
GAP = {"부분", "누락", "추가"}


def validate(report_path: Path, checklist_dir: Path, prd: Path | None = None) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []
    rep = parse_report(report_path)
    try:
        targets_sel = rep.targets
    except ValueError as e:
        errors.append(f"머리말 '- 대상 영역:' 줄: {e}")
        targets_sel = [a[0] for a in AREAS]
    areas = [a for a in AREAS if a[0] in targets_sel]
    checklists = {k: v for k, v in load_checklist_ids(checklist_dir).items() if k in targets_sel}
    targets = load_checklist_targets(checklist_dir)

    # 1. 머리말과 절
    for key in ("PRD", "검토일", "판정"):
        if key not in rep.header:
            errors.append(f"머리말에 '- {key}:' 줄이 없다")
    for name in ["요약"] + [a[2] for a in areas] + [DESIGN_SECTION, "판정 상세"]:
        if name not in rep.sections:
            errors.append(f"'## {name}' 절이 없다")

    stamp = rep.header.get("PRD 지문", "")
    if prd is not None and not stamp:
        warnings.append("머리말에 '- PRD 지문:' 줄이 없다. 다음 검토에서 PRD가 바뀌었는지 알 수 없다")
    elif prd is not None and stamp != fingerprint(read_text(prd)):
        errors.append(f"PRD 지문 {stamp}이 지금 PRD({fingerprint(read_text(prd))})와 다르다")

    review_date = rep.header.get("검토일", "")
    if review_date:
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", review_date):
                raise ValueError
            date.fromisoformat(review_date)
        except ValueError:
            errors.append("검토일은 실제 날짜 YYYY-MM-DD 형식이어야 한다")
    for line in rep.malformed_questions:
        errors.append(f"{line}행: 질문 제목의 우선순위 또는 ID 형식이 잘못됐다")
    for line in rep.malformed_rows:
        errors.append(f"{line}행: 판정/설계팀 확인/가정과 후속 확인 표의 ID 형식이 잘못됐다")
    for label in rep.duplicate_summary:
        errors.append(f"요약 표에 '{label}' 행이 중복된다")
    for prefix, label, title, _ in AREAS:
        if prefix not in targets_sel and (label in rep.summary or title in rep.sections):
            errors.append(f"{label}: 대상 영역 밖 요약 행 또는 질문 절이 있다")

    # 2. 판정 상세: 체크리스트 전 항목
    for dup in rep.duplicate_verdicts:
        errors.append(f"판정 상세에 {dup}가 두 번 있다")
    for prefix, ids in checklists.items():
        for item_id in ids:
            if item_id not in rep.verdicts:
                errors.append(f"판정 상세에 {item_id}가 없다")
    for item_id, (verdict, reason) in rep.verdicts.items():
        if verdict not in VERDICTS:
            errors.append(f"{item_id}: 판정 '{verdict}'는 {VERDICTS} 중 하나가 아니다")
            continue
        if is_added(item_id) != (verdict == "추가"):
            errors.append(f"{item_id}: '추가' 판정은 <영역>-추가-NN ID에만 쓴다")
        if prefix_of(item_id) not in targets_sel:
            errors.append(f"{item_id}: 대상 영역이 아닌 항목이 판정 상세에 있다")
            continue
        if not is_added(item_id) and item_id not in checklists[prefix_of(item_id)]:
            errors.append(f"{item_id}: 체크리스트에 없는 ID다")
        if not reason:
            errors.append(f"{item_id}: 근거 또는 이유가 비어 있다")
        if verdict == "설계 위임":
            if is_added(item_id):
                errors.append(f"{item_id}: '추가' 항목은 설계 위임으로 판정하지 않는다")
            if item_id not in rep.design_items:
                errors.append(f"{item_id}: 설계 위임인데 '{DESIGN_SECTION}' 표에 없다")
            if targets.get(item_id) == "현업":
                warnings.append(f"{item_id}: 질문 대상이 현업인 항목을 설계 위임으로 판정했다")
    for item_id, cells in rep.design_items.items():
        if rep.verdicts.get(item_id, ("",))[0] != "설계 위임":
            errors.append(f"{item_id}: '{DESIGN_SECTION}' 표에 있지만 판정이 설계 위임이 아니다")
        if len(cells) < 2 or not cells[0] or not cells[1]:
            errors.append(f"{item_id}: '{DESIGN_SECTION}' 표의 '설계팀이 정할 것'이나 '산출물'이 비었다")

    closed_ids: set[str] = set()
    open_p0 = 0  # 답을 못 받은 P0. 다시 묻지는 않지만 착수 판정은 막는다
    for line, cells in rep.closed_items:
        item_id, where = cells[0], f"{line}행 {cells[0]}"
        closed_ids.add(item_id)
        if len(cells) != 6 or not all(cells):
            errors.append(f"{where}: '{CLOSED_SECTION}' 표는 여섯 칸(ID, 우선순위, 구분, 내용, 확인할 사람, 근거)을 모두 채운다")
            continue
        if cells[1] not in ("P0", "P1", "P2"):
            errors.append(f"{where}: 우선순위 '{cells[1]}'는 P0, P1, P2 중 하나가 아니다")
        if cells[2] not in CLOSED_KINDS:
            errors.append(f"{where}: 구분 '{cells[2]}'는 {CLOSED_KINDS} 중 하나가 아니다")
        if rep.verdicts.get(item_id, ("",))[0] not in GAP:
            errors.append(f"{where}: '{CLOSED_SECTION}' 표에 있으면 판정은 부분, 누락, 추가 중 하나여야 한다")
        if cells[1] == "P0" and cells[2] == "후속 확인":
            open_p0 += 1

    # 3. 질문 블록
    q_by_id: dict[str, list] = {}
    section_prefix = {a[2]: a[0] for a in AREAS}
    for q in rep.questions:
        q_by_id.setdefault(q.id, []).append(q)
        where = f"{q.line}행 {q.id}"
        expected_section = section_prefix.get(q.section)
        if expected_section is None:
            errors.append(f"{where}: 질문 블록이 질문 절 밖('{q.section}')에 있다")
        elif expected_section != prefix_of(q.id):
            errors.append(f"{where}: '{q.section}' 절에 다른 영역 ID가 있다")
        for f in REQUIRED_FIELDS:
            if not q.fields.get(f):
                errors.append(f"{where}: '- {f}:' 줄이 없거나 비었다")
        verdict = rep.verdicts.get(q.id, ("", ""))[0]
        if q.id not in rep.verdicts:
            errors.append(f"{where}: 판정 상세에 없는 ID의 질문이다")
        elif verdict not in GAP:
            errors.append(f"{where}: 판정이 '{verdict}'인데 질문이 있다")
        choices = q.fields.get("선택지", "")
        if choices and "모르겠음" not in choices:
            warnings.append(f"{where}: 선택지에 '모르겠음'이 없다")
        if choices and len(re.findall(r"[①②③④⑤]", choices)) < 2:
            warnings.append(f"{where}: 선택지가 2개보다 적다")
        if prefix_of(q.id) == "CBE" and "담당자 확인 필요" in q.fields.get("추천", "") and re.search(r"모르겠음[^①②③④⑤]*추천안", choices):
            warnings.append(f"{where}: 추천 근거가 부족한 경우 모르겠음은 담당자 확인 필요로 표시한다")
        if not q.title:
            errors.append(f"{where}: 질문 제목이 비었다")
        default_p = checklists.get(prefix_of(q.id), {}).get(q.id)
        if default_p and default_p != q.priority and "우선순위 조정" not in q.fields:
            warnings.append(f"{where}: 기본 {default_p}에서 {q.priority}로 바꿨는데 '우선순위 조정:' 줄이 없다")
    # 낮은 우선순위의 선행 질문이 실제 뒤의 상위 질문을 가리키는 경우만 예외.
    cbe_questions = [q for q in rep.questions if prefix_of(q.id) == "CBE"]
    ranks = {"P0": 0, "P1": 1, "P2": 2}
    for i, q in enumerate(cbe_questions):
        later_higher = {later.id for later in cbe_questions[i + 1:]
                        if ranks[later.priority] < ranks[q.priority]}
        exception = q.fields.get("순서 예외", "")
        justified = set()
        if exception:
            m = re.fullmatch(rf"({ID_RE}(?:\s*,\s*{ID_RE})*)\s+—\s+(.+)", exception)
            if m:
                justified = {v.strip() for v in m.group(1).split(",")}
            if not m or not justified <= later_higher or m.group(2).strip() in {"없음", "미정", "N/A", "-"}:
                errors.append(f"{q.line}행 {q.id}: 순서 예외는 뒤에 올 상위 우선순위 질문 ID와 선행 이유를 적는다")
                justified = set()
        if later_higher - justified:
            warnings.append(f"{q.line}행 {q.id}: CBE 질문 우선순위 순서 확인 필요 (뒤의 {', '.join(sorted(later_higher - justified))}; 선행 결정 예외가 없으면 재정렬)")
    for item_id, qs in q_by_id.items():
        if len(qs) > 1:
            errors.append(f"{item_id}: 질문 블록이 {len(qs)}개다. 한 ID에 한 블록만 둔다")

    for item_id in sorted(closed_ids & set(q_by_id)):
        errors.append(f"{item_id}: '{CLOSED_SECTION}'으로 닫은 결정을 다시 질문한다")
    # 꼬리 질문은 원래 질문당 1개, 꼬리의 꼬리는 없다
    followups = {q.id: q.fields["꼬리 질문"] for q in rep.questions if "꼬리 질문" in q.fields}
    for item_id, origin in followups.items():
        if not re.fullmatch(ID_RE, origin):
            errors.append(f"{item_id}: '꼬리 질문:' 줄에는 원래 질문의 ID 하나만 적는다")
        elif origin != item_id and origin in followups:
            errors.append(f"{item_id}: 꼬리 질문 {origin}에서 또 꼬리 질문을 만들었다. '{CLOSED_SECTION}'에 적는다")
    for origin, n in Counter(followups.values()).items():
        if n > 1:
            errors.append(f"{origin}: 꼬리 질문이 {n}개다. 원래 질문당 1개만 묻고 나머지는 '{CLOSED_SECTION}'에 적는다")

    # 4. 부분/누락 항목은 질문이 있거나 다른 질문으로 연결되어야 한다
    omitted_p2: Counter = Counter()
    for item_id, (verdict, reason) in rep.verdicts.items():
        if verdict not in GAP or item_id in q_by_id or item_id in closed_ids:
            continue
        target = redirect_target(reason)
        if target:
            if prefix_of(target) not in targets_sel:
                errors.append(f"{item_id}: '질문은 {target}'라고 했지만 {target}는 대상 영역 밖이라 리포트에 질문이 없다. 이 영역에서 직접 묻는다")
            elif target not in q_by_id and target not in closed_ids:
                errors.append(f"{item_id}: '질문은 {target}'라고 했지만 {target} 질문 블록이 없다")
        elif "P2 생략" in reason:
            prefix = prefix_of(item_id)
            default_p = checklists.get(prefix, {}).get(item_id)
            if default_p != "P2":
                pattern = (rf"우선순위 조정:\s*{default_p}\s*→\s*P2\s*—\s*([^;]+);\s*P2 생략"
                           if default_p else r"우선순위:\s*P2\s*—\s*([^;]+);\s*P2 생략")
                adjustment = re.search(pattern, reason)
                if not adjustment or adjustment.group(1).strip() in {"", "없음", "미정", "-"}:
                    errors.append(f"{item_id}: P2 생략 근거가 없다 (기본 {default_p or '추가'}); 우선순위와 이유를 명시한다")
            omitted_p2[prefix] += 1
        else:
            errors.append(f"{item_id}: 판정이 '{verdict}'인데 질문 블록도 '질문은 <ID>' 연결도 '{CLOSED_SECTION}' 행도 없다")

    # 5. 요약 표 건수
    totals = Counter()
    for prefix, label, title, _ in areas:
        row = rep.summary.get(label)
        if row is None:
            errors.append(f"요약 표에 '{label}' 행이 없다")
            continue
        base_ids = [i for i in rep.verdicts if prefix_of(i) == prefix and not is_added(i)]
        actual = Counter(rep.verdicts[i][0] for i in base_ids)
        qs = [q for q in rep.questions if prefix_of(q.id) == prefix]
        pc = Counter(q.priority for q in qs)
        pc["P2"] += omitted_p2[prefix]
        expect = {"충족": actual["충족"], "부분": actual["부분"], "누락": actual["누락"],
                  "설계 위임": actual["설계 위임"], "해당 없음": actual["해당 없음"], "P0": pc["P0"], "P1": pc["P1"], "P2": pc["P2"]}
        for col, want in expect.items():
            got = row.get(col)
            if got is None:
                errors.append(f"요약 표 {label} '{col}' 칸이 숫자가 아니다")
            elif got != want:
                errors.append(f"요약 표 {label} '{col}'={got}, 실제 {want}")
        # 재검토로 질문이 줄어든 리포트에서는 생략한 P2를 되살리지 않는다
        if "재검토" not in rep.header and omitted_p2[prefix] and len(qs) + omitted_p2[prefix] <= 15:
            errors.append(f"{label}: 15건 이하인데 P2를 생략했다")
        if len(qs) + omitted_p2[prefix] > 15 and any(q.priority == "P2" for q in qs):
            warnings.append(f"{label}: 질문이 15건을 넘는데 P2를 생략하지 않았다")
        for k in ("P0", "P1", "P2"):
            totals[k] += pc[k]

    total = sum(totals.values())
    stated = None
    for n in rep.notes:
        m = re.search(r"질문\s*(\d+)건\s*\(P0\s*(\d+),\s*P1\s*(\d+),\s*P2\s*(\d+)\)", n)
        if m:
            stated = tuple(int(x) for x in m.groups())
    if stated is None:
        warnings.append("요약 아래에 '질문 N건(P0 a, P1 b, P2 c)' 줄이 없다")
    elif stated != (total, totals["P0"], totals["P1"], totals["P2"]):
        errors.append(f"요약 문장 {stated}이 실제 (총 {total}, P0 {totals['P0']}, P1 {totals['P1']}, P2 {totals['P2']})와 다르다")

    # 6. 판정 문구
    verdict_line = rep.header.get("판정", "")
    expected_verdict = "P0 해소 후 착수 가능" if totals["P0"] or open_p0 else "설계 착수 가능"
    if verdict_line != expected_verdict:
        errors.append(f"P0 질문 {totals['P0']}건, P0 후속 확인 {open_p0}건: 판정은 '{expected_verdict}'이어야 한다 (현재 '{verdict_line}')")

    # 7. 질문 순번 "(n/N)"
    seqs = [q.seq for q in rep.questions]
    if rep.questions and all(s is None for s in seqs):
        warnings.append("질문 제목에 순번 '(n/N)'이 없다. number_questions.py로 붙인다")
    elif rep.questions:
        n_blocks = len(rep.questions)
        for idx, q in enumerate(rep.questions, 1):
            if q.seq != (idx, n_blocks):
                got = f"({q.seq[0]}/{q.seq[1]})" if q.seq else "없음"
                errors.append(f"{q.line}행 {q.id}: 순번이 {got}인데 ({idx}/{n_blocks})이어야 한다. number_questions.py로 다시 매긴다")
                break

    stats = {"total": total, **totals, "targets": targets_sel}
    return errors, warnings, stats


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("report", type=Path)
    ap.add_argument("--checklists", type=Path, default=DEFAULT_CHECKLISTS)
    ap.add_argument("--prd", type=Path, help="주면 리포트의 PRD 지문이 이 파일과 같은지 본다")
    args = ap.parse_args()
    if args.prd and not args.prd.is_file():
        print(f"PRD 파일이 없다: {args.prd}", file=sys.stderr)
        return 2
    if not args.report.is_file():
        print(f"리포트 파일이 없다: {args.report}", file=sys.stderr)
        return 2
    errors, warnings, stats = validate(args.report, args.checklists, args.prd)
    print(f"검사 대상: {args.report}")
    if len(stats["targets"]) < len(AREAS):
        print(f"대상 영역: {', '.join(stats['targets'])}")
    print(f"질문 {stats['total']}건 (P0 {stats['P0']}, P1 {stats['P1']}, P2 {stats['P2']})")
    for w in warnings:
        print(f"경고: {w}")
    for e in errors:
        print(f"오류: {e}")
    print("통과" if not errors else f"실패: 오류 {len(errors)}건")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
