#!/usr/bin/env python3
"""갭 리포트의 질문 블록 제목 끝에 순번 "(n/N)"을 붙인다.

질문이 몇 개이고 지금 몇 번째인지 바로 보이게 하려고 쓴다. 이미 붙은 순번은
지우고 리포트에 보이는 순서대로 다시 매긴다. N은 블록으로 보이는 질문 수이고,
블록 없이 건수만 센 P2(생략)는 들어가지 않는다.

사용법:
  python3 number_questions.py <리포트.md>          # 파일을 고쳐 쓴다
  python3 number_questions.py <리포트.md> --check  # 고칠 것이 있으면 종료 코드 1
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gap_report import QUESTION_HEAD, QUESTION_SEQ  # noqa: E402


def renumber(text: str) -> str:
    lines = text.split("\n")
    heads = [i for i, line in enumerate(lines) if QUESTION_HEAD.match(line.rstrip())]
    total = len(heads)
    for n, i in enumerate(heads, 1):
        base = QUESTION_SEQ.sub("", lines[i].rstrip())
        lines[i] = f"{base} ({n}/{total})"
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("report", type=Path)
    ap.add_argument("--check", action="store_true", help="파일을 고치지 않고 순번이 맞는지만 본다")
    args = ap.parse_args()
    if not args.report.is_file():
        print(f"리포트 파일이 없다: {args.report}", file=sys.stderr)
        return 2
    old = args.report.read_text(encoding="utf-8")
    new = renumber(old)
    total = sum(1 for line in new.split("\n") if QUESTION_HEAD.match(line.rstrip()))
    if args.check:
        print("순번 맞음" if new == old else "순번을 다시 매겨야 한다")
        return 0 if new == old else 1
    if new != old:
        args.report.write_text(new, encoding="utf-8")
    print(f"질문 {total}개에 순번을 매겼다: {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
